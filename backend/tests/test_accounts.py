"""Password reset, email confirmation and account deletion, through the real
routes, PostgreSQL and a real (loopback) mail server."""

from __future__ import annotations

import re
import socketserver
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from typer.testing import CliRunner

from app.auth import account_links
from app.auth.account_links import Purpose
from app.caller.artefacts import AudioArtefactStore
from app.cli import app as cli_app
from app.core.config import Settings
from app.models import BotTest, BotTestStatus, Project, Role, Scenario, User, Workspace
from app.models import TestRun as RunModel
from app.models import TestSuite as SuiteModel
from app.models.test_run import RunStatus
from app.services import retention_service
from app.utils.timing import utc_now
from tests.auth_helpers import PASSWORD, default_project, login_headers, make_user
from tests.conftest import PRODUCTION_SAFE
from tests.test_access_control import SPEC

AUTH = "/api/v1/auth"
NEW_PASSWORD = "another long passphrase"


class _Mail(socketserver.StreamRequestHandler):
    """Just enough SMTP to receive a message."""

    def handle(self) -> None:
        self.wfile.write(b"220 ready\r\n")
        to: list[str] = []
        while line := self.rfile.readline():
            word = line.split()[0].upper() if line.split() else b""
            if word == b"RCPT":
                to.append(line.decode().split("<")[1].split(">")[0])
            if word == b"DATA":
                self.wfile.write(b"354 go on\r\n")
                body = b""
                while (part := self.rfile.readline()) != b".\r\n":
                    body += part
                self.server.inbox.append((to, body.decode()))  # type: ignore[attr-defined]
            self.wfile.write(b"221 bye\r\n" if word == b"QUIT" else b"250 ok\r\n")
            if word == b"QUIT":
                return


@pytest.fixture
def mail() -> Iterator[socketserver.ThreadingTCPServer]:
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Mail) as server:
        server.inbox = []  # type: ignore[attr-defined]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield server
        server.shutdown()


@pytest.fixture
def settings(
    settings: Settings, mail: socketserver.ThreadingTCPServer, tmp_path: object
) -> Settings:
    return settings.model_copy(
        update={
            "smtp_host": "127.0.0.1",
            "smtp_port": mail.server_address[1],
            "smtp_starttls": False,
            "email_from": "bench@example.test",
            "public_url": "https://bench.example",
            "auth_allow_signup": True,
            "caller_audio_storage_dir": str(tmp_path),
        }
    )


@pytest.fixture(autouse=True)
def _no_default_credential(anonymous: TestClient) -> None:
    """These tests present their own credentials, or deliberately none."""


def _token(mail: socketserver.ThreadingTCPServer, page: str) -> str:
    """The token in the newest email, which must be for `page`."""
    _, body = mail.inbox[-1]  # type: ignore[attr-defined]
    found = re.search(rf"https://bench\.example/{page}#(\S+)", body.replace("=\r\n", ""))
    assert found is not None, body
    return found[1]


class TestPasswordReset:
    def test_an_emailed_link_sets_a_new_password_once(
        self, api_client: TestClient, db_session: Session, settings: Settings, mail: object
    ) -> None:
        actor, _ = make_user(db_session, settings, api_client)
        actor.user.locked_until = utc_now() + timedelta(minutes=5)
        db_session.flush()
        sent = api_client.post(f"{AUTH}/password/forgot", json={"email": actor.user.email.upper()})
        assert sent.status_code == 202
        assert mail.inbox[-1][0] == [actor.user.email]  # type: ignore[attr-defined]
        body = {"token": _token(mail, "reset-password"), "password": NEW_PASSWORD}  # type: ignore[arg-type]

        weak = api_client.post(f"{AUTH}/password/reset", json={**body, "password": "short"})
        assert weak.status_code == 422
        assert api_client.post(f"{AUTH}/password/reset", json=body).status_code == 204
        # Every old session is out, the lockout is lifted, and the link is spent.
        assert api_client.get(f"{AUTH}/me", headers=actor.headers).status_code == 401
        headers = login_headers(api_client, actor.user.email, NEW_PASSWORD)
        assert not api_client.get(f"{AUTH}/me", headers=headers).json()["email_confirmation_needed"]
        again = api_client.post(f"{AUTH}/password/reset", json=body)
        assert again.status_code == 422
        assert "already used" in again.json()["error"]["message"]

    def test_the_answer_does_not_say_whether_an_account_exists(
        self, api_client: TestClient, db_session: Session, settings: Settings, mail: object
    ) -> None:
        actor, _ = make_user(db_session, settings, api_client)
        known = api_client.post(f"{AUTH}/password/forgot", json={"email": actor.user.email})
        unknown = api_client.post(f"{AUTH}/password/forgot", json={"email": "no@example.test"})
        assert (known.status_code, known.content) == (unknown.status_code, unknown.content)
        assert len(mail.inbox) == 1  # type: ignore[attr-defined]

    def test_one_address_gets_three_emails_an_hour(self, api_client: TestClient) -> None:
        asked = [
            api_client.post(f"{AUTH}/password/forgot", json={"email": e}).status_code
            for e in ("a@example.test", "A@example.test", " a@example.test", "a@example.test")
        ]
        assert asked == [202, 202, 202, 429]

    def test_a_link_is_for_one_purpose_one_account_and_a_limited_time(
        self, api_client: TestClient, db_session: Session, settings: Settings
    ) -> None:
        one, _ = make_user(db_session, settings, api_client)
        two, _ = make_user(db_session, settings, api_client)
        secret, now = settings.secret_key, utc_now()
        good = account_links.mint(secret, Purpose.RESET, one.user, now=now)
        _, expires, signature = good.split(".")
        for bad in (
            account_links.mint(secret, Purpose.VERIFY, one.user, now=now),
            account_links.mint(secret, Purpose.RESET, one.user, now=now - timedelta(hours=2)),
            f"{two.user.id.hex}.{expires}.{signature}",
            f"{one.user.id.hex}.{int(expires) + 60}.{signature}",
            f"{one.user.id.hex}.{expires}.\u00e9",
            "nonsense",
            "a.b.c",
        ):
            response = api_client.post(
                f"{AUTH}/password/reset", json={"token": bad, "password": NEW_PASSWORD}
            )
            assert response.status_code == 422, bad
        assert account_links.valid(secret, Purpose.RESET, one.user, good, now=now)

    def test_the_operator_can_make_a_link_without_email(
        self,
        api_client: TestClient,
        db_session: Session,
        settings: Settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        actor, _ = make_user(db_session, settings, api_client)

        @contextmanager
        def scoped() -> Iterator[Session]:
            yield db_session

        monkeypatch.setattr("app.cli.main.session_scope", scoped)
        monkeypatch.setattr("app.cli.main.get_settings", lambda: settings)
        made = CliRunner().invoke(cli_app, ["users", "reset-link", "--email", actor.user.email])
        assert made.exit_code == 0, made.output
        token = made.output.strip().split("#")[1]
        body = {"token": token, "password": NEW_PASSWORD}
        assert api_client.post(f"{AUTH}/password/reset", json=body).status_code == 204
        missing = CliRunner().invoke(cli_app, ["users", "reset-link", "--email", "no@x.test"])
        assert missing.exit_code == 1


class TestEmailConfirmation:
    def test_a_new_account_confirms_before_it_can_reach_a_bot(
        self, api_client: TestClient, db_session: Session, mail: object
    ) -> None:
        email = f"new-{uuid.uuid4().hex[:8]}@example.test"
        made = api_client.post(
            f"{AUTH}/signup",
            json={
                "email": email,
                "display_name": "New",
                "password": PASSWORD,
                "workspace_name": "New",
            },
        )
        assert made.status_code == 201, made.text
        headers = login_headers(api_client, email)
        me = api_client.get(f"{AUTH}/me", headers=headers).json()
        assert me["email_confirmation_needed"] is True
        workspace = db_session.get(Workspace, uuid.UUID(me["workspaces"][0]["workspace_id"]))
        assert workspace is not None
        bot = api_client.post(
            f"/api/v1/projects/{default_project(db_session, workspace).id}/bot-integrations",
            headers=headers,
            json={
                "name": "Bot",
                "protocol": "http",
                "url": "https://bot.example.com",
                "token": "a-test-token-0123456789",
            },
        ).json()["id"]
        for path, body in (("check", {}), ("tests", {"languages": ["en-IN"]})):
            refused = api_client.post(
                f"/api/v1/bot-integrations/{bot}/{path}", headers=headers, json=body
            )
            assert refused.status_code == 403, refused.text
            assert "confirm your email" in refused.json()["error"]["message"]

        token = _token(mail, "confirm-email")  # type: ignore[arg-type]
        for _ in range(2):  # opening it twice is fine
            done = api_client.post(f"{AUTH}/email/confirm", json={"token": token})
            assert done.status_code == 204
        me = api_client.get(f"{AUTH}/me", headers=headers).json()
        assert me["email_confirmation_needed"] is False
        # Nothing left to confirm, so nothing is sent.
        sent = len(mail.inbox)  # type: ignore[attr-defined]
        assert api_client.post(f"{AUTH}/email/send", headers=headers).status_code == 202
        assert len(mail.inbox) == sent  # type: ignore[attr-defined]


class TestWithoutEmail:
    @pytest.fixture
    def settings(self, settings: Settings) -> Settings:
        return settings.model_copy(update={"smtp_host": ""})

    def test_nothing_is_asked_for_and_the_reason_is_given(
        self, api_client: TestClient, db_session: Session, settings: Settings
    ) -> None:
        actor, _ = make_user(db_session, settings, api_client)
        me = api_client.get(f"{AUTH}/me", headers=actor.headers).json()
        assert me["email_confirmation_needed"] is False
        assert api_client.get(f"{AUTH}/options").json()["email_enabled"] is False
        refused = api_client.post(f"{AUTH}/password/forgot", json={"email": actor.user.email})
        assert refused.status_code == 409
        assert "cannot send email" in refused.json()["error"]["message"]

    def test_half_configured_email_is_refused_at_startup(self) -> None:
        with pytest.raises(ValueError, match="EMAIL_FROM"):
            Settings(_env_file=None, smtp_host="mail.example")
        with pytest.raises(ValueError, match="unencrypted"):
            Settings(
                _env_file=None,
                app_env="production",
                secret_key="x" * 40,
                smtp_host="mail.example",
                smtp_starttls=False,
                email_from="a@bench.example",
                public_url="https://bench.example",
                **PRODUCTION_SAFE,
            )


class TestDeleteAccount:
    def _delete(self, client: TestClient, headers: dict[str, str], password: str = PASSWORD) -> int:
        return client.post(
            f"{AUTH}/delete-account", headers=headers, json={"password": password}
        ).status_code

    def test_everything_only_they_could_reach_is_gone_and_nothing_else(
        self,
        api_client: TestClient,
        db_session: Session,
        settings: Settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        leaving, own = make_user(db_session, settings, api_client)
        other, shared = make_user(db_session, settings, api_client)
        from app.repositories import identity as repo

        repo.add_membership(
            db_session, workspace_id=shared.id, user_id=leaving.user.id, role=Role.OWNER
        )
        user_id, own_id, shared_id = leaving.user.id, own.id, shared.id
        runs = {}
        for workspace in (own, shared):
            project = default_project(db_session, workspace)
            suite = SuiteModel(name="s", project_id=project.id)
            db_session.add(suite)
            db_session.flush()
            scenario = Scenario(
                suite_id=suite.id,
                name="c",
                description="d",
                language=SPEC["language"],
                spec=SPEC,
                spec_version=1,
            )
            db_session.add(scenario)
            db_session.flush()
            talk = api_client.post(
                "/api/v1/caller/conversations",
                headers=leaving.headers,
                json={"suite_id": str(suite.id), "scenario_id": str(scenario.id)},
            )
            assert talk.status_code == 201, talk.text
            run = db_session.scalars(select(RunModel).where(RunModel.suite_id == suite.id)).one()
            run.status, run.finished_at = RunStatus.COMPLETED, utc_now()
            db_session.add(
                BotTest(
                    project_id=project.id,
                    bot_name="b",
                    pack_key="appointment",
                    pack_version=1,
                    languages=["en-IN"],
                    status=BotTestStatus.COMPLETED,
                    finished_at=utc_now(),
                    created_by=user_id,
                )
            )
            db_session.flush()
            runs[workspace.id] = (run.id, uuid.UUID(talk.json()["conversation_id"]))
        removed: list[uuid.UUID] = []
        monkeypatch.setattr(
            AudioArtefactStore,
            "delete_conversation",
            lambda _self, conversation: removed.append(conversation) or 0,
        )

        assert self._delete(api_client, leaving.headers, "the wrong passphrase") == 401
        assert self._delete(api_client, leaving.headers) == 204
        db_session.expire_all()
        assert db_session.get(User, user_id) is None
        assert db_session.get(Workspace, own_id) is None
        assert db_session.get(RunModel, runs[own_id][0]) is None
        assert removed == [runs[own_id][1]]
        assert api_client.get(f"{AUTH}/me", headers=leaving.headers).status_code == 401
        # The shared workspace is untouched, for the person who is still in it.
        assert db_session.get(RunModel, runs[shared_id][0]) is not None
        left = select(func.count()).select_from(BotTest).join(Project)
        assert db_session.scalar(left.where(Project.workspace_id == shared_id)) == 1
        assert db_session.scalar(left.where(Project.workspace_id == own_id)) == 0
        assert db_session.scalar(select(func.count()).select_from(Scenario)) == 1
        assert api_client.get(f"{AUTH}/me", headers=other.headers).status_code == 200

    def test_it_waits_for_a_running_test_and_never_strands_a_team(
        self, api_client: TestClient, db_session: Session, settings: Settings
    ) -> None:
        owner, workspace = make_user(db_session, settings, api_client)
        test = BotTest(
            project_id=default_project(db_session, workspace).id,
            bot_name="b",
            pack_key="appointment",
            pack_version=1,
            languages=["en-IN"],
            status=BotTestStatus.RUNNING,
        )
        db_session.add(test)
        db_session.flush()
        assert self._delete(api_client, owner.headers) == 409
        test.status, test.finished_at = BotTestStatus.COMPLETED, utc_now()
        member, _ = make_user(
            db_session, settings, api_client, workspace=workspace, role=Role.MEMBER
        )
        assert self._delete(api_client, owner.headers) == 409
        assert self._delete(api_client, member.headers) == 204
        assert self._delete(api_client, owner.headers) == 204

    def test_files_that_cannot_be_removed_are_reported(self) -> None:
        class Broken:
            def delete_conversation(self, _: uuid.UUID) -> int:
                raise OSError("disk")

        one = uuid.uuid4()
        assert retention_service.delete_files(Broken(), [one]) == (0, [str(one)])  # type: ignore[arg-type]

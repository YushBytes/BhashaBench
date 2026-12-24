"""An account's email links, and deleting it.

Emails are returned to the route, which sends them after answering: a reply
that waited for the mail server would tell a stranger which addresses have an
account.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import account_links, passwords
from app.auth.account_links import Purpose
from app.caller.artefacts import AudioArtefactStore
from app.core.config import Settings
from app.models.identity import Role, User
from app.repositories import identity as repo
from app.services import auth_service, retention_service
from app.services.auth_service import Principal
from app.services.errors import (
    ConflictError,
    InvalidRequestError,
    PermissionDeniedError,
    UnauthenticatedError,
)
from app.utils.timing import utc_now

LINK_REFUSED = "this link has expired or was already used; ask for a new one"


@dataclass(frozen=True, slots=True)
class Email:
    to: str
    subject: str
    body: str


def _link(settings: Settings, page: str, purpose: Purpose, user: User) -> str:
    # In the fragment, which a browser never sends, so no server logs it.
    token = account_links.mint(settings.secret_key, purpose, user, now=utc_now())
    return f"{settings.public_url.rstrip('/')}/{page}#{token}"


def reset_link(session: Session, settings: Settings, email: str) -> str | None:
    """`None` when no active account has this address."""
    user = repo.get_user_by_email(session, auth_service.normalise_email(email))
    if user is None or not user.is_active:
        return None
    return _link(settings, "reset-password", Purpose.RESET, user)


def _require_email(settings: Settings) -> None:
    if not settings.email_enabled:
        raise ConflictError("this site cannot send email; ask the person who runs it")


def reset_email(session: Session, settings: Settings, email: str) -> Email | None:
    _require_email(settings)
    link = reset_link(session, settings, email)
    if link is None:
        return None
    return Email(
        auth_service.normalise_email(email),
        "Reset your BhashaBench password",
        f"Open this link to choose a new password:\n\n{link}\n\n"
        "It works once, for one hour. If you did not ask for it, ignore this email.\n",
    )


def confirmation_email(session: Session, settings: Settings, user_id: uuid.UUID) -> Email | None:
    """`None` when the address is confirmed already."""
    _require_email(settings)
    user = repo.get_user(session, user_id)
    if user is None or user.email_verified_at is not None:
        return None
    return Email(
        user.email,
        "Confirm your email for BhashaBench",
        "Open this link to confirm your email address:\n\n"
        f"{_link(settings, 'confirm-email', Purpose.VERIFY, user)}\n\n"
        "It works for three days. If you did not make this account, ignore this email.\n",
    )


def _user_of(session: Session, settings: Settings, purpose: Purpose, token: str) -> User:
    user_id = account_links.user_id_of(token)
    # Locked, so two uses of one reset link at the same moment cannot both work.
    user = repo.get_user(session, user_id, lock=True) if user_id else None
    if (
        user is None
        or not user.is_active
        or not account_links.valid(settings.secret_key, purpose, user, token, now=utc_now())
    ):
        raise InvalidRequestError(LINK_REFUSED)
    return user


def reset_password(session: Session, settings: Settings, token: str, password: str) -> None:
    """Set a new password, sign every session out and lift a lockout. Commits."""
    user = _user_of(session, settings, Purpose.RESET, token)
    auth_service.set_password(user, settings, password)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.email_verified_at = user.email_verified_at or utc_now()  # the link proved it
    repo.revoke_sessions(session, user.id, now=utc_now())
    session.commit()


def confirm_email(session: Session, settings: Settings, token: str) -> None:
    """Commits. Opening the link twice is fine."""
    user = _user_of(session, settings, Purpose.VERIFY, token)
    user.email_verified_at = user.email_verified_at or utc_now()
    session.commit()


def confirmation_needed(session: Session, settings: Settings, user_id: uuid.UUID) -> bool:
    user = repo.get_user(session, user_id)
    return settings.email_enabled and user is not None and user.email_verified_at is None


def require_confirmed(session: Session, settings: Settings, principal: Principal) -> None:
    """Before this server contacts anyone's bot. Asks for nothing where the
    site cannot send email, because nobody could comply."""
    if confirmation_needed(session, settings, principal.user_id):
        raise PermissionDeniedError(
            "confirm your email address first: open the link we sent you, "
            "or ask for a new one in Settings"
        )


def delete_account(
    session: Session, settings: Settings, principal: Principal, *, password: str
) -> None:
    """Delete the user, and every workspace only they belong to with all of
    its bots, tests and recordings. A shared workspace stays. Commits.

    Rows first, then files, as in `retention_service`.
    """
    user = repo.get_user(session, principal.user_id, lock=True)
    if user is None or not passwords.verify_password(password, user.password_hash):
        raise UnauthenticatedError("the password is incorrect")
    alone: list[uuid.UUID] = []
    for membership, workspace in repo.memberships_of_user(session, user.id):
        repo.lock_workspace(session, workspace.id)  # nobody joins while we count
        if len(repo.members_of_workspace(session, workspace.id)) == 1:
            alone.append(workspace.id)
        elif membership.role is Role.OWNER and repo.count_owners(session, workspace.id) == 1:
            raise ConflictError(
                f"other people use '{workspace.name}' and you are its only owner; "
                "make one of them an owner first"
            )
    if repo.has_work_in_progress(session, alone):
        raise ConflictError("a test is still running; stop it first, then delete your account")
    conversations = repo.conversation_ids(session, alone)
    try:
        repo.delete_workspaces(session, alone)
        session.delete(user)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictError("something was still being saved; try again in a moment") from exc
    retention_service.delete_files(
        AudioArtefactStore(blobs=settings.artefact_store_blobs()), conversations
    )


__all__ = [
    "Email",
    "confirm_email",
    "confirmation_email",
    "confirmation_needed",
    "delete_account",
    "require_confirmed",
    "reset_email",
    "reset_link",
    "reset_password",
]

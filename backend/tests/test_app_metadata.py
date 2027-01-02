"""Tests for application metadata and the generated OpenAPI document."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import AppEnv, Settings
from app.main import create_app
from tests.conftest import PRODUCTION_SAFE


class TestApplicationMetadata:
    """The app object must carry correct identity metadata."""

    def test_title_summary_and_version(self, test_app: FastAPI, settings: Settings) -> None:
        assert test_app.title == "BhashaBench"
        assert test_app.summary == "Find out where your chatbot fails, before your customers do."
        assert test_app.version == settings.app_version

    def test_license_and_contact_are_declared(self, test_app: FastAPI) -> None:
        assert test_app.license_info is not None
        assert test_app.license_info["name"] == "All rights reserved"
        assert test_app.contact is not None


class TestOpenApiDocument:
    """OpenAPI output must describe exactly the endpoints this phase ships."""

    def test_schema_is_served(self, client: TestClient) -> None:
        response = client.get("/openapi.json")

        assert response.status_code == 200
        assert response.json()["openapi"].startswith("3.")

    def test_declares_every_implemented_path(self, client: TestClient) -> None:
        """The documented surface must match exactly what is implemented.

        Phase 1 shipped three paths; Phase 2 added the suite and scenario
        endpoints; Phase 3 added library search, copy/move, bundle
        import/export and the language catalogue; Phase 4 added batch
        transcription and provider capabilities; Phase 5 added speech synthesis
        and its provider capabilities.

        Asserting the exact set - rather than a subset - is what catches a
        route added without being documented, or one left mounted after being
        removed.

        The transcription WebSocket at `/api/v1/transcription/stream` is
        deliberately absent: OpenAPI 3.1 has no way to describe a WebSocket,
        so it is documented in `docs/architecture/PROVIDERS.md` instead. A path appearing
        here that is not in that set is still a failure.
        """
        paths = client.get("/openapi.json").json()["paths"]

        assert set(paths) == {
            # Phase 1
            "/",
            "/health",
            "/api/v1/health",
            # Phase 2
            "/api/v1/suites",
            "/api/v1/suites/{suite_id}",
            "/api/v1/suites/{suite_id}/scenarios",
            "/api/v1/scenarios/validate",
            "/api/v1/scenario-library",
            "/api/v1/scenarios/{scenario_id}/archive",
            "/api/v1/scenarios/{scenario_id}/restore",
            "/api/v1/scenarios/{scenario_id}",
            # Phase 3
            "/api/v1/languages",
            "/api/v1/scenarios",
            "/api/v1/scenarios/{scenario_id}/copy",
            "/api/v1/scenarios/{scenario_id}/move",
            "/api/v1/suites/{suite_id}/scenarios/import",
            "/api/v1/suites/{suite_id}/scenarios/export",
            # Phase 4
            "/api/v1/transcription",
            "/api/v1/transcription/providers",
            # Phase 5
            "/api/v1/speech/generate",
            "/api/v1/speech/providers",
            # Phase 6
            "/api/v1/caller/conversations",
            "/api/v1/caller/conversations/{conversation_id}",
            "/api/v1/caller/conversations/{conversation_id}/turns",
            "/api/v1/caller/conversations/{conversation_id}/bot-text",
            "/api/v1/caller/conversations/{conversation_id}/bot-audio",
            "/api/v1/caller/conversations/{conversation_id}/terminate",
            "/api/v1/caller/providers",
            # Phase 7
            "/api/v1/test-runs",
            "/api/v1/test-runs/{run_id}",
            "/api/v1/test-runs/{run_id}/start",
            "/api/v1/test-runs/{run_id}/bot-audio",
            "/api/v1/test-runs/{run_id}/bot-text",
            "/api/v1/test-runs/{run_id}/cancel",
            "/api/v1/test-runs/{run_id}/turns",
            "/api/v1/test-runs/{run_id}/artifacts",
            # Phase 8: the audio the inspector plays.
            "/api/v1/test-runs/{run_id}/artifacts/{turn_index}/audio",
            "/api/v1/test-runs/{run_id}/report",
            "/api/v1/test-runs/bot-adapters/available",
            # Phase 11: evaluation.
            "/api/v1/test-runs/{run_id}/evaluations",
            "/api/v1/test-runs/{run_id}/opinion",
            "/api/v1/test-runs/{run_id}/turns/{turn_index}/reference",
            "/api/v1/evaluation/metrics",
            "/api/v1/evaluation/error-rate",
            # Phase 12: reporting and export.
            "/api/v1/analytics/summary",
            "/api/v1/analytics/compare",
            "/api/v1/analytics/regressions",
            "/api/v1/analytics/trend",
            "/api/v1/analytics/runs.csv",
            "/api/v1/test-runs/{run_id}/export",
            # Phase 14: authentication.
            "/api/v1/auth/signup",
            "/api/v1/auth/options",
            "/api/v1/auth/login",
            "/api/v1/auth/logout",
            "/api/v1/auth/me",
            "/api/v1/auth/password/forgot",
            "/api/v1/auth/password/reset",
            "/api/v1/auth/email/send",
            "/api/v1/auth/email/confirm",
            "/api/v1/auth/delete-account",
            "/api/v1/auth/password",
            "/api/v1/workspaces",
            "/api/v1/workspaces/{workspace_id}",
            "/api/v1/workspaces/{workspace_id}/members",
            "/api/v1/workspaces/{workspace_id}/members/{user_id}",
            "/api/v1/workspaces/{workspace_id}/projects",
            "/api/v1/projects/{project_id}",
            "/api/v1/projects/{project_id}/bot-integrations",
            "/api/v1/projects/{project_id}/bot-integrations/detect",
            "/api/v1/bot-integrations/{integration_id}",
            "/api/v1/bot-integrations/{integration_id}/check",
            "/api/v1/bot-integrations/{integration_id}/tests",
            "/api/v1/test-packs",
            "/api/v1/projects/{project_id}/bot-tests",
            "/api/v1/bot-tests/{bot_test_id}",
            "/api/v1/bot-tests/{bot_test_id}/cancel",
            "/api/v1/bot-integrations/{integration_id}/profile-draft",
            "/api/v1/bot-integrations/{integration_id}/test-plans",
            "/api/v1/bot-tests/{bot_test_id}/follow-ups",
            "/api/v1/test-plans/{plan_id}",
            "/api/v1/test-plans/{plan_id}/tests/{key}",
            "/api/v1/test-plans/{plan_id}/tests/{key}/rewrite",
            # Phase 10: the full-conversation recording.
            "/api/v1/test-runs/{run_id}/recording",
            "/api/v1/test-runs/{run_id}/recording/audio",
            "/api/v1/test-runs/{run_id}/audio-links",
            # Phase 8: telephony (mocked provider only).
            "/api/v1/telephony/events/{provider}",
            "/api/v1/test-runs/{run_id}/telephony/calls",
        }

    def test_info_block_matches_settings(self, client: TestClient, settings: Settings) -> None:
        info = client.get("/openapi.json").json()["info"]

        assert info["title"] == "BhashaBench"
        assert info["version"] == settings.app_version

    def test_response_models_are_referenced(self, client: TestClient) -> None:
        schemas = client.get("/openapi.json").json()["components"]["schemas"]

        assert {"ServiceIdentity", "HealthResponse", "ApiHealthResponse"} <= set(schemas)

    def test_swagger_ui_is_available(self, client: TestClient) -> None:
        assert client.get("/docs").status_code == 200


class TestApplicationFactory:
    """`create_app` must honour the settings it is given."""

    def test_production_app_hides_documentation(self) -> None:
        production_settings = Settings(
            app_env=AppEnv.PRODUCTION,
            secret_key="a-real-looking-secret",
            _env_file=None,
            **PRODUCTION_SAFE,
        )

        app = create_app(settings=production_settings)

        with TestClient(app) as client:
            assert client.get("/docs").status_code == 404
            assert client.get("/openapi.json").status_code == 404
            # The service itself must still work.
            assert client.get("/health").json()["status"] == "ok"

    def test_each_call_returns_an_independent_app(self, settings: Settings) -> None:
        assert create_app(settings=settings) is not create_app(settings=settings)

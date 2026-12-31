"""Database models.

Every model is imported here so that a single `import app.models` populates
`Base.metadata` completely. Alembic's `env.py` relies on this: autogenerate
can only see tables whose classes have been imported, and a model that is
missing from this list silently disappears from migrations.
"""

from app.db.base import Base
from app.models.bot_integration import BotIntegration, CheckStatus, IntegrationProtocol
from app.models.bot_test import BotTest, BotTestStatus
from app.models.call_session import CallSession, CallStatus
from app.models.conversation_turn import ConversationTurn, Speaker
from app.models.evaluation import RunEvaluation, TranscriptReference, Verdict
from app.models.identity import AuthSession, Project, Role, User, Workspace, WorkspaceMembership
from app.models.scenario import Scenario
from app.models.suite import TestSuite
from app.models.telephony import TelephonyCall
from app.models.test_plan import BotTestPlan, PlanStatus
from app.models.test_run import RunStatus, TestRun

__all__ = [
    "AuthSession",
    "Base",
    "BotIntegration",
    "BotTest",
    "BotTestPlan",
    "BotTestStatus",
    "CallSession",
    "CallStatus",
    "CheckStatus",
    "ConversationTurn",
    "IntegrationProtocol",
    "PlanStatus",
    "Project",
    "Role",
    "RunEvaluation",
    "RunStatus",
    "Scenario",
    "Speaker",
    "TelephonyCall",
    "TestRun",
    "TestSuite",
    "TranscriptReference",
    "User",
    "Verdict",
    "Workspace",
    "WorkspaceMembership",
]

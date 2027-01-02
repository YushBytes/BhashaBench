"""Authentication endpoints: sign-up, login, logout, the current user, password.

Cookie attributes are chosen here, once: `HttpOnly` (page script cannot read
the token), `SameSite=Strict` (a cross-site request does not carry it),
`Secure` outside local development, `Path=/`, and a `Max-Age` equal to the
session's absolute lifetime. See docs/architecture/AUTH.md.
"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Request, Response, status

from app.api.deps import SESSION_COOKIE, CurrentPrincipal, DbSession, SettingsDep
from app.core import mailer
from app.core.config import Settings
from app.core.security import client_key
from app.models.identity import AuthSession
from app.repositories import identity as repo
from app.schemas.auth import (
    ConfirmEmailRequest,
    DeleteAccountRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LoginResponse,
    MembershipRead,
    MeResponse,
    PasswordChangeRequest,
    PasswordChangeResponse,
    PasswordResetRequest,
    SignupRequest,
    UserRead,
)
from app.schemas.common import ErrorResponse
from app.services import account_service, auth_service
from app.services.account_service import Email
from app.services.errors import RateLimitedError

router = APIRouter(prefix="/auth", tags=["auth"])

_401 = {status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse}}


def _set_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(settings.auth_session_ttl_hours * 3600),
        path="/",
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="strict",
    )


def _clear_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=settings.auth_cookie_secure,
        httponly=True,
        samesite="strict",
    )


def _send(tasks: BackgroundTasks, settings: Settings, email: Email | None) -> None:
    if email is not None:
        tasks.add_task(mailer.send, settings, to=email.to, subject=email.subject, body=email.body)


def _limit_emails(request: Request, address: str) -> None:
    wait = request.app.state.email_limiter.hit(auth_service.normalise_email(address))
    if wait is not None:
        raise RateLimitedError(int(wait))


@router.get(
    "/options",
    summary="What this deployment allows before sign-in",
    description=(
        "Public. `signup_enabled` says whether POST /auth/signup is open "
        "(AUTH_ALLOW_SIGNUP), so a sign-in page offers sign-up only where it works. "
        "`email_enabled` says whether a forgotten password can be reset by email."
    ),
)
def options(settings: SettingsDep) -> dict[str, bool]:
    return {
        "signup_enabled": settings.auth_allow_signup,
        "email_enabled": settings.email_enabled,
    }


@router.post(
    "/signup",
    status_code=status.HTTP_201_CREATED,
    summary="Create an account and its own workspace",
    description=(
        "Disabled unless `AUTH_ALLOW_SIGNUP=true` (403 otherwise). The new user owns a new "
        "workspace with a `Default` project. Does not sign in; call /auth/login next."
    ),
    responses={
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
        status.HTTP_409_CONFLICT: {"model": ErrorResponse},
    },
)
def signup(
    body: SignupRequest, session: DbSession, settings: SettingsDep, tasks: BackgroundTasks
) -> UserRead:
    user, _ = auth_service.signup(
        session,
        settings,
        email=body.email,
        display_name=body.display_name,
        password=body.password.get_secret_value(),
        workspace_name=body.workspace_name,
    )
    if settings.email_enabled:
        _send(tasks, settings, account_service.confirmation_email(session, settings, user.id))
    return UserRead(id=user.id, email=user.email, display_name=user.display_name)


@router.post(
    "/login",
    summary="Sign in",
    description=(
        "Every failure is the same 401 with the same message - unknown email, wrong "
        "password, deactivated or locked account - so the endpoint cannot be used to "
        "learn which accounts exist. Repeated failures lock the account temporarily."
    ),
    responses=_401,
)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    session: DbSession,
    settings: SettingsDep,
) -> LoginResponse:
    limiter = request.app.state.login_limiter
    address = client_key(request, trust_forwarded_for=settings.trust_forwarded_for)
    for key in (f"login-ip:{address}", f"login-email:{auth_service.normalise_email(body.email)}"):
        wait = limiter.hit(key)
        if wait is not None:
            raise RateLimitedError(int(wait))
    issued = auth_service.login(
        session, settings, email=body.email, password=body.password.get_secret_value()
    )
    user = UserRead(
        id=issued.user.id, email=issued.user.email, display_name=issued.user.display_name
    )
    if body.session_type == "cookie":
        _set_cookie(response, issued.token, settings)
        return LoginResponse(user=user, expires_at=issued.record.expires_at, session_type="cookie")
    return LoginResponse(
        user=user, expires_at=issued.record.expires_at, session_type="bearer", token=issued.token
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sign out: revoke this session and clear the cookie",
    responses=_401,
)
def logout(principal: CurrentPrincipal, session: DbSession, settings: SettingsDep) -> Response:
    auth_service.logout(session, principal)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_cookie(response, settings)
    return response


@router.get("/me", summary="The signed-in user and their workspaces", responses=_401)
def me(principal: CurrentPrincipal, session: DbSession, settings: SettingsDep) -> MeResponse:
    record = session.get(AuthSession, principal.session_id) if principal.session_id else None
    return MeResponse(
        user=UserRead(
            id=principal.user_id, email=principal.email, display_name=principal.display_name
        ),
        workspaces=[
            MembershipRead(
                workspace_id=w.id, workspace_name=w.name, workspace_slug=w.slug, role=m.role
            )
            for m, w in repo.memberships_of_user(session, principal.user_id)
        ],
        session_expires_at=None if record is None else record.expires_at,
        email_confirmation_needed=account_service.confirmation_needed(
            session, settings, principal.user_id
        ),
    )


@router.post(
    "/password",
    summary="Change the password and sign out every other session",
    responses={**_401, status.HTTP_409_CONFLICT: {"model": ErrorResponse}},
)
def change_password(
    body: PasswordChangeRequest,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
) -> PasswordChangeResponse:
    revoked = auth_service.change_password(
        session,
        settings,
        principal,
        current_password=body.current_password.get_secret_value(),
        new_password=body.new_password.get_secret_value(),
    )
    return PasswordChangeResponse(other_sessions_revoked=revoked)


@router.post(
    "/password/forgot",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Email a link to choose a new password",
    description=(
        "The answer is the same whether or not the address has an account. 409 where the "
        "site cannot send email (`SMTP_HOST`)."
    ),
    responses={status.HTTP_409_CONFLICT: {"model": ErrorResponse}},
)
def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    session: DbSession,
    settings: SettingsDep,
    tasks: BackgroundTasks,
) -> None:
    address = client_key(request, trust_forwarded_for=settings.trust_forwarded_for)
    wait = request.app.state.login_limiter.hit(f"forgot-ip:{address}")
    if wait is not None:
        raise RateLimitedError(int(wait))
    _limit_emails(request, body.email)
    _send(tasks, settings, account_service.reset_email(session, settings, body.email))


@router.post(
    "/password/reset",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Choose a new password with an emailed link",
    description="Works once per link, and signs every session out.",
)
def reset_password(body: PasswordResetRequest, session: DbSession, settings: SettingsDep) -> None:
    account_service.reset_password(
        session, settings, body.token.get_secret_value(), body.password.get_secret_value()
    )


@router.post(
    "/email/send",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Email the confirmation link again",
    responses={**_401, status.HTTP_409_CONFLICT: {"model": ErrorResponse}},
)
def send_confirmation(
    principal: CurrentPrincipal,
    request: Request,
    session: DbSession,
    settings: SettingsDep,
    tasks: BackgroundTasks,
) -> None:
    _limit_emails(request, principal.email)
    email = account_service.confirmation_email(session, settings, principal.user_id)
    _send(tasks, settings, email)


@router.post(
    "/email/confirm",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Confirm an email address with an emailed link",
)
def confirm_email(body: ConfirmEmailRequest, session: DbSession, settings: SettingsDep) -> None:
    account_service.confirm_email(session, settings, body.token.get_secret_value())


@router.post(
    "/delete-account",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete the signed-in account and everything only it can reach",
    description=(
        "Deletes the workspaces this person is the only member of, with their bots, tests, "
        "conversations and recordings. Cannot be undone. 409 while a test runs, or while "
        "they are the only owner of a workspace other people use."
    ),
    responses={**_401, status.HTTP_409_CONFLICT: {"model": ErrorResponse}},
)
def delete_account(
    body: DeleteAccountRequest,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
) -> Response:
    account_service.delete_account(
        session, settings, principal, password=body.password.get_secret_value()
    )
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_cookie(response, settings)
    return response


__all__ = ["router"]

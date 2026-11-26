from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import decode_access_token
from app.core.config import Settings, get_settings
from app.db.models import UserAccount
from app.db.session import get_db_session


@dataclass(slots=True)
class AuthenticatedUser:
    """Verified caller identity extracted from JWT bearer authentication."""

    id: str
    email: str
    name: str
    role: str

    @property
    def actor_label(self) -> str:
        return f"{self.name} <{self.email}>"


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """Authenticate caller via Authorization: Bearer JWT token."""
    auth_header = request.headers.get("authorization", "").strip()
    if not auth_header:
        if not settings.auth_required and settings.app_env.strip().lower() != "production":
            return AuthenticatedUser(
                id="local-dev",
                email="dev@local",
                name="Local Dev",
                role="executive",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    scheme, _, token = auth_header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header format. Expected Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        claims = decode_access_token(token.strip(), settings)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_id = str(claims.get("sub", ""))
    user = await db.get(UserAccount, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return AuthenticatedUser(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
    )


def require_roles(
    *allowed_roles: str,
) -> Callable[[AuthenticatedUser], Coroutine[Any, Any, AuthenticatedUser]]:
    """Dependency factory enforcing RBAC role membership on protected routes."""
    allowed = {role.strip().lower() for role in allowed_roles}

    async def _role_guard(
        current_user: AuthenticatedUser = Depends(get_current_user),
    ) -> AuthenticatedUser:
        if current_user.role.lower() not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Role '{current_user.role}' is not authorized for this action. "
                    f"Required: {', '.join(sorted(allowed))}."
                ),
            )
        return current_user

    return _role_guard

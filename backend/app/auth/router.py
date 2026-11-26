from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.approvals.service import record_audit_event
from app.auth.dependencies import AuthenticatedUser, get_current_user, require_roles
from app.auth.schemas import (
    DemoAccountHint,
    DemoAuthInfoRead,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserRead,
)
from app.auth.security import create_access_token, hash_password, verify_password
from app.core.config import Settings, get_settings
from app.db.models import UserAccount
from app.db.session import get_db_session

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/demo-info", response_model=DemoAuthInfoRead)
async def get_demo_auth_info(
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> DemoAuthInfoRead:
    """Expose auth requirement state and non-production demo account metadata."""
    is_prod = settings.app_env.strip().lower() == "production"
    if is_prod or not settings.auto_seed_demo_data:
        return DemoAuthInfoRead(
            auth_required=settings.auth_required,
            demo_accounts_enabled=False,
            demo_accounts=[],
        )

    is_dev = settings.app_env.strip().lower() == "development"
    users = list(
        (await db.scalars(select(UserAccount).order_by(UserAccount.created_at.asc()))).all()
    )
    return DemoAuthInfoRead(
        auth_required=settings.auth_required,
        demo_accounts_enabled=bool(users),
        demo_passcode=settings.demo_seed_password if (is_dev and users) else None,
        demo_accounts=[
            DemoAccountHint(name=u.name, email=u.email, role=u.role) for u in users[:5]
        ],
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    payload: RegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Register a new workspace operator account and issue an access token."""
    normalized_email = payload.email.strip().lower()
    existing = await db.scalar(
        select(UserAccount).where(UserAccount.email == normalized_email)
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user_count = int((await db.scalar(select(func.count()).select_from(UserAccount))) or 0)
    assigned_role = "executive" if user_count == 0 else "assistant"

    user = UserAccount(
        name=payload.name.strip(),
        email=normalized_email,
        password_hash=hash_password(payload.password),
        role=assigned_role,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    request_id = getattr(request.state, "request_id", None)
    await record_audit_event(
        db,
        event_type="auth.user_registered",
        domain="auth",
        entity_id=user.id,
        actor=f"{user.name} <{user.email}>",
        request_id=request_id,
        details={"role": assigned_role},
    )
    await db.commit()
    await db.refresh(user)

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        settings=settings,
    )
    return TokenResponse(
        access_token=token,
        expires_in_seconds=settings.auth_access_token_expire_minutes * 60,
        user=UserRead.model_validate(user),
    )


@router.post("/login", response_model=TokenResponse)
async def login_user(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Authenticate credentials and issue an HS256 JWT bearer token."""
    normalized_email = payload.email.strip().lower()
    user = await db.scalar(
        select(UserAccount).where(UserAccount.email == normalized_email)
    )
    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.password_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    request_id = getattr(request.state, "request_id", None)
    await record_audit_event(
        db,
        event_type="auth.login_succeeded",
        domain="auth",
        entity_id=user.id,
        actor=f"{user.name} <{user.email}>",
        request_id=request_id,
        details={"role": user.role},
    )
    await db.commit()

    token = create_access_token(
        user_id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        settings=settings,
    )
    return TokenResponse(
        access_token=token,
        expires_in_seconds=settings.auth_access_token_expire_minutes * 60,
        user=UserRead.model_validate(user),
    )


@router.get("/me", response_model=UserRead)
async def get_me(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_session),
) -> UserRead:
    """Return the currently authenticated user profile."""
    user = await db.get(UserAccount, current_user.id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Authenticated user record not found.",
        )
    return UserRead.model_validate(user)


@router.get("/users", response_model=list[UserRead])
async def list_users(
    _reviewer: AuthenticatedUser = Depends(require_roles("executive", "chief_of_staff", "admin")),
    db: AsyncSession = Depends(get_db_session),
) -> list[UserAccount]:
    """List workspace users (restricted to executive/chief_of_staff/admin roles)."""
    stmt = select(UserAccount).order_by(UserAccount.created_at.asc())
    return list((await db.scalars(stmt)).all())

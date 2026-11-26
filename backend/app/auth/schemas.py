from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class UserRead(BaseModel):
    """Serialized operator profile without sensitive credential material."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    email: str
    role: str
    is_active: bool
    created_at: datetime


class LoginRequest(BaseModel):
    """Email and password authentication payload."""

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=256)


class RegisterRequest(BaseModel):
    """New workspace user registration payload."""

    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=256)


class TokenResponse(BaseModel):
    """Issued bearer access token and user metadata."""

    access_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    user: UserRead


class DemoAccountHint(BaseModel):
    """Non-production demo persona metadata for quick local login."""

    name: str
    email: str
    role: str


class DemoAuthInfoRead(BaseModel):
    """Authentication mode and optional non-production demo hints."""

    auth_required: bool
    demo_accounts_enabled: bool
    demo_passcode: str | None = None
    demo_accounts: list[DemoAccountHint] = Field(default_factory=list)

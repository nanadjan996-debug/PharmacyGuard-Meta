"""Pydantic schemas for authentication and authorization."""
from pydantic import BaseModel, Field, field_validator


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=50, description="Demo username (e.g., pharmacist_demo)")
    password: str = Field(..., min_length=1, max_length=100, description="User password")


class UserProfileResponse(BaseModel):
    id: str
    username: str
    email: str
    full_name: str
    roles: list[str]
    is_active: bool
    must_change_password: bool = False


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserProfileResponse


class LogoutResponse(BaseModel):
    status: str = "logged_out"
    message: str = (
        "Client session terminated. Notice: Stateless JWT tokens cannot be revoked server-side without a distributed "
        "blocklist; they expire automatically at their scheduled expiration time."
    )


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=100)
    new_password: str = Field(..., min_length=12, max_length=72)

    @field_validator("new_password")
    @classmethod
    def fit_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be no more than 72 UTF-8 bytes.")
        return value


class ChangePasswordResponse(BaseModel):
    status: str = "password_changed"

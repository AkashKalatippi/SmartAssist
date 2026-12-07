from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    """
    Public self-registration request. Deliberately has no `role`
    field: every self-registered account becomes a CAREGIVER
    (enforced in auth_service.register_user), so a caller can never
    grant itself ADMIN by passing a role in the request body.
    """

    name: str = Field(min_length=1, max_length=150)
    email: EmailStr
    # A minimum length is enforced (documented here) rather than a
    # complex character-class policy — reasonable for this project
    # without being arbitrarily strict.
    password: str = Field(min_length=8, max_length=128)
    phone: str | None = Field(default=None, max_length=30)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UnifiedTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    must_change_password: bool = False


class AdminLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)
    totp_code: str | None = None


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=128)

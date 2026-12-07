from pydantic import BaseModel, ConfigDict, EmailStr, Field


class LoginIn(BaseModel):
    email: EmailStr
    password: str
    code: str | None = Field(default=None, max_length=16)


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=10)


class EnabledOut(BaseModel):
    user: "UserOut"
    backup_codes: list[str]


class MfaDisableIn(CodeIn):
    password: str


class ResetRequestIn(BaseModel):
    email: EmailStr


class ResetConfirmIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=12, max_length=128)


class PasswordChangeIn(BaseModel):
    current_password: str
    new_password: str = Field(min_length=12, max_length=128)


class PasswordResetIn(BaseModel):
    new_password: str = Field(min_length=12, max_length=128)


class PreferencesIn(BaseModel):
    email_notifications: bool


class RoleIn(BaseModel):
    role: str


class BootstrapIn(BaseModel):
    organization_name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=12, max_length=128)


class UserCreateIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=12, max_length=128)
    role: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: str
    is_active: bool
    mfa_enabled: bool = False
    email_notifications: bool = True
    whatsapp_number: str | None = None
    roles: list[str] = []
    permissions: list[str] = []

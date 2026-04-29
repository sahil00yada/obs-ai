from pydantic import BaseModel, EmailStr, model_validator
from uuid import UUID
from typing import Optional
from app.models.org import UserRole


class RegisterRequest(BaseModel):
    org_name: str
    name: Optional[str] = None   # display name — defaults to email prefix if omitted
    email: EmailStr
    password: str

    @model_validator(mode="after")
    def default_name(self) -> "RegisterRequest":
        if not self.name:
            self.name = self.email.split("@")[0]
        return self


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: UUID
    org_id: UUID
    name: str
    role: UserRole

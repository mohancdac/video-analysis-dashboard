"""Request schemas for the users (admin) module."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=8, max_length=72)
    role: str = Field(pattern="^(admin|analyst|m_admin)$")
    email: EmailStr | None = None
    full_name: str | None = Field(default=None, max_length=200)


class PasswordReset(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_password: str = Field(min_length=8, max_length=72)

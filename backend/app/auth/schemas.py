"""Pydantic schemas for authentication, user profiles, addresses, and eval tokens."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.auth.constants import normalize_city, normalize_diet


class AddressOut(BaseModel):
    id: uuid.UUID
    label: str
    address_line: str
    city: str
    lat: float | None
    lng: float | None
    is_default: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class AddressCreateRequest(BaseModel):
    label: str = Field(default="Home", min_length=1, max_length=64)
    address_line: str = Field(min_length=3, max_length=500)
    city: str
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    is_default: bool = False

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str) -> str:
        return normalize_city(value)


class UserProfileOut(BaseModel):
    user_id: uuid.UUID
    email: str | None
    is_eval_user: bool
    name: str
    city: str
    lat: float | None
    lng: float | None
    diet: str
    allergens: list[str]
    unsupported_allergens: list[str]
    has_unsupported_allergens: bool
    default_budget: int | None
    addresses: list[AddressOut] = Field(default_factory=list)


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=120)
    city: str
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: int | None = Field(default=None, gt=0)
    address_line: str | None = Field(default=None, min_length=3, max_length=500)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str) -> str:
        return normalize_city(value)

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value: str) -> str:
        return normalize_diet(value)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    city: str | None = None
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)
    diet: str | None = None
    allergens: list[str] | None = None
    default_budget: int | None = Field(default=None, gt=0)

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str | None) -> str | None:
        return normalize_city(value) if value is not None else None

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value: str | None) -> str | None:
        return normalize_diet(value) if value is not None else None


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfileOut


class EvalTokenRequest(BaseModel):
    diet: str
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int | None = Field(default=None, gt=0)

    @field_validator("city")
    @classmethod
    def validate_city(cls, value: str) -> str:
        return normalize_city(value)

    @field_validator("diet")
    @classmethod
    def validate_diet(cls, value: str) -> str:
        return normalize_diet(value)


class EvalTokenResponse(BaseModel):
    token: str

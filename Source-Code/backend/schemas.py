from datetime import date
import re
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator


DeliveryStatus = Literal["pending", "shipped", "delivered", "delayed", "cancelled"]


def clean_required_text(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("This field cannot be blank.")
    return cleaned


class DeliveryCreate(BaseModel):
    tracking_number: str | None = Field(default=None, max_length=40)
    product_name: str | None = Field(default=None, max_length=120)
    shopping_platform: str | None = Field(default=None, max_length=80)
    product_category: str | None = Field(default=None, max_length=80)
    order_date: date | None = None
    actual_delivery_date: date | None = None
    order_notes: str | None = Field(default=None, max_length=2000)
    recipient: str = Field(default="", max_length=70)
    destination: str = Field(default="", max_length=100)
    carrier: str = Field(default="", max_length=50)
    eta: date
    status: DeliveryStatus = "shipped"

    @field_validator("recipient", "destination", "carrier")
    @classmethod
    def strip_optional_identity(cls, value: str) -> str:
        return value.strip()

    @field_validator("tracking_number")
    @classmethod
    def strip_tracking_number(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @field_validator(
        "product_name",
        "shopping_platform",
        "product_category",
        "order_notes",
    )
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None


class DeliveryUpdate(DeliveryCreate):
    """Complete order details for replacing an existing order."""


class DeliveryStatusUpdate(BaseModel):
    status: DeliveryStatus


class UserRegistration(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=8, max_length=128)
    password_confirmation: SecretStr = Field(min_length=8, max_length=128)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return clean_required_text(value)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@(?:[^@\s.]+\.)+[^@\s.]+", normalized):
            raise ValueError("Enter a valid email address.")
        return normalized

    @model_validator(mode="after")
    def confirm_password(self) -> "UserRegistration":
        if self.password.get_secret_value() != self.password_confirmation.get_secret_value():
            raise ValueError("Passwords do not match.")
        return self


class UserLogin(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: SecretStr = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@(?:[^@\s.]+\.)+[^@\s.]+", normalized):
            raise ValueError("Enter a valid email address.")
        return normalized


class UserProfileUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=254)

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        return clean_required_text(value)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@(?:[^@\s.]+\.)+[^@\s.]+", normalized):
            raise ValueError("Enter a valid email address.")
        return normalized


class UserRegistrationResponse(BaseModel):
    id: int
    name: str
    email: str
    created_at: str

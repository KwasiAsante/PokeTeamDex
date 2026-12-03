from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    """Body of `POST /auth/register`."""

    email: EmailStr = Field(..., description="Email address for the new account.")
    password: str = Field(..., description="Plain-text password (hashed server-side before storage).")


class LoginRequest(BaseModel):
    """Body of `POST /auth/login`."""

    email: EmailStr = Field(..., description="Registered email address.")
    password: str = Field(..., description="Account password.")


class TokenResponse(BaseModel):
    """A JWT for the `Authorization: Bearer <token>` header."""

    access_token: str = Field(..., description="JWT bearer token. Pass as 'Authorization: Bearer <token>' on all protected endpoints.")
    token_type: str = Field("bearer", description="Token scheme — always 'bearer'.")


class UserResponse(BaseModel):
    """The signed-in user."""

    id: int = Field(..., description="Database ID of the user.")
    email: str = Field(..., description="Registered email address.")

    model_config = {"from_attributes": True}

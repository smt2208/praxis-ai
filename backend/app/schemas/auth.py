from pydantic import BaseModel, EmailStr, Field


class Email(BaseModel):
    email: EmailStr


class Credentials(Email):
    password: str = Field(min_length=8, max_length=256)


class Register(Credentials):
    full_name: str = Field("", max_length=100)


class EmailToken(BaseModel):
    token: str = Field(min_length=20, max_length=256)


class Reset(EmailToken):
    new_password: str = Field(min_length=8, max_length=256)


class Logout(BaseModel):
    logout_all_devices: bool = False


class Profile(BaseModel):
    full_name: str = Field("", max_length=100)
    age: int | None = Field(None, ge=1, le=120)
    profession: str = Field("", max_length=100)
    city: str = Field("", max_length=100)
    state: str = Field("", max_length=100)
    country: str = Field("", max_length=100)

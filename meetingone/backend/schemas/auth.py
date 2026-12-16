"""Request bodies of /auth and /me."""
from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _names(v: list[str] | None) -> list[str]:
    out: list[str] = []
    for n in v or []:
        n = " ".join(n.split())
        if n and n.lower() not in [x.lower() for x in out]:
            out.append(n[:60])
    return out[:10]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SignupIn(Strict):
    email: str = Field(max_length=200)
    password: str = Field(min_length=8, max_length=200)
    full_name: str = Field(min_length=1, max_length=100)
    display_name: str = Field(min_length=1, max_length=40)
    nicknames: list[str] = []

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        if not EMAIL.match(v):
            raise ValueError("not a valid email address")
        return v.lower()

    @field_validator("nicknames")
    @classmethod
    def _nick(cls, v: list[str]) -> list[str]:
        return _names(v)


class LoginIn(Strict):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class MeUpdate(Strict):
    full_name: str | None = Field(default=None, min_length=1, max_length=100)
    display_name: str | None = Field(default=None, min_length=1, max_length=40)
    nicknames: list[str] | None = None
    current_password: str | None = None
    new_password: str | None = Field(default=None, min_length=8, max_length=200)
    trello_username: str | None = Field(default=None, max_length=101)  # "" or null unlinks (D20)

    @field_validator("nicknames")
    @classmethod
    def _nick(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _names(v)

    @field_validator("trello_username")
    @classmethod
    def _trello(cls, v: str | None) -> str | None:
        """Trello shows usernames as @name and stores them in lower case."""
        return (v or "").removeprefix("@").lower() or None

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.modules.identity.service import AuthenticatedUser


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=64)
    password: SecretStr = Field(min_length=1, max_length=256)


class MeUser(BaseModel):
    id: str
    username: str
    display_name: str | None
    kind: str


class MeResponse(BaseModel):
    user: MeUser
    roles: list[str]
    permissions: list[str]

    @classmethod
    def of(cls, u: AuthenticatedUser) -> MeResponse:
        return cls(
            user=MeUser(
                id=str(u.id), username=u.username, display_name=u.display_name, kind=u.kind
            ),
            roles=list(u.roles),
            permissions=sorted(u.permissions),
        )

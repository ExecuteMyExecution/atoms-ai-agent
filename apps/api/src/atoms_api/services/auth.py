import asyncio
import re
from dataclasses import dataclass
from typing import Any, Protocol

import jwt

from atoms_api.core.errors import ForbiddenError, UnauthorizedError


@dataclass(frozen=True)
class Principal:
    user_id: str
    tenant_id: str
    role: str = "member"


class Authenticator(Protocol):
    async def authenticate(
        self,
        *,
        authorization: str | None,
        requested_tenant: str | None,
        development_user: str | None,
    ) -> Principal: ...


class DevelopmentAuthenticator:
    """Explicit local-only identity provider used when AUTH_MODE=development."""

    # A client-asserted tenant becomes a primary key in every table, so it has to look
    # like an identifier rather than whatever the caller felt like sending.
    TENANT_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{5,63}$")

    def __init__(self, *, user_id: str, tenant_id: str) -> None:
        self._user_id = user_id
        self._tenant_id = tenant_id

    async def authenticate(
        self,
        *,
        authorization: str | None,
        requested_tenant: str | None,
        development_user: str | None,
    ) -> Principal:
        del authorization
        tenant_id = self._tenant_id
        if requested_tenant:
            if not self.TENANT_PATTERN.fullmatch(requested_tenant):
                raise ForbiddenError("Malformed tenant identifier")
            tenant_id = requested_tenant
        return Principal(
            user_id=development_user or self._user_id,
            tenant_id=tenant_id,
            role="owner",
        )


class SupabaseJWTAuthenticator:
    """Verifies Supabase access tokens locally using the project's JWKS endpoint."""

    def __init__(self, *, jwks_url: str, issuer: str, audience: str) -> None:
        self._jwks = jwt.PyJWKClient(jwks_url, cache_keys=True)
        self._issuer = issuer
        self._audience = audience

    async def authenticate(
        self,
        *,
        authorization: str | None,
        requested_tenant: str | None,
        development_user: str | None,
    ) -> Principal:
        del development_user
        if not authorization or not authorization.startswith("Bearer "):
            raise UnauthorizedError()
        token = authorization.removeprefix("Bearer ").strip()
        if not token:
            raise UnauthorizedError()
        try:
            signing_key = await asyncio.to_thread(self._jwks.get_signing_key_from_jwt, token)
            claims: dict[str, Any] = jwt.decode(
                token,
                signing_key.key,
                algorithms=["ES256", "RS256"],
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["exp", "iat", "sub"]},
            )
        except jwt.PyJWTError as error:
            raise UnauthorizedError("Invalid or expired access token") from error

        app_metadata = claims.get("app_metadata") or {}
        allowed_tenants = set(app_metadata.get("tenant_ids") or [])
        primary_tenant = app_metadata.get("tenant_id")
        if primary_tenant:
            allowed_tenants.add(primary_tenant)
        tenant_id = requested_tenant or primary_tenant
        if not tenant_id:
            raise ForbiddenError("The access token has no tenant membership")
        if tenant_id not in allowed_tenants:
            raise ForbiddenError("The selected tenant is not present in app_metadata")
        return Principal(
            user_id=str(claims["sub"]),
            tenant_id=str(tenant_id),
            role=str(app_metadata.get("role") or "member"),
        )

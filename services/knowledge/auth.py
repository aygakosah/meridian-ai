"""Sign-in: check the caller's Entra ID access token on every protected request (Week 5).

Order matters, and every step must pass:
  1. signature  - made with Entra's private key? (checked with Entra's published public keys)
  2. issuer/tid - issued by Meridian's tenant?
  3. audience   - issued for THIS API (our client id), not for some other app?
  4. expiry     - still valid?
  5. scope      - did the user allow this app to ask on their behalf (scp has Knowledge.Ask)?
Claims mean nothing until step 1 passes: anyone can write a token with any claims.

Why in our code and not Container Apps built-in sign-in: see docs/architecture/week5-permissions.md.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

import jwt
from jwt import PyJWKClient

ENTRA = "https://login.microsoftonline.com"


class AuthError(Exception):
    """401 (who are you?) or 403 (I know who you are, but no). Detail is safe to return."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass(frozen=True)
class User:
    oid: str  # Entra object id: stable, pseudonymous; what the audit log records
    # The raw token, needed for the on-behalf-of exchange. Never logged or printed.
    token: str = field(repr=False)


class Authenticator(Protocol):
    async def authenticate(self, token: str) -> User: ...


KeyResolver = Callable[[str], Any]  # token -> public key that should have signed it


class EntraTokenValidator:
    """Validates v2 access tokens for one app registration in one tenant."""

    def __init__(
        self,
        tenant_id: str,
        client_id: str,
        scope: str = "Knowledge.Ask",
        key_resolver: KeyResolver | None = None,
    ) -> None:
        self._tenant_id = tenant_id
        self._client_id = client_id
        self._scope = scope
        self._issuer = f"{ENTRA}/{tenant_id}/v2.0"
        if key_resolver is None:
            # Entra rotates signing keys; PyJWKClient fetches them by key id and caches them.
            jwks = PyJWKClient(f"{ENTRA}/{tenant_id}/discovery/v2.0/keys", cache_keys=True)
            key_resolver = lambda token: jwks.get_signing_key_from_jwt(token).key  # noqa: E731
        self._key_resolver = key_resolver

    async def authenticate(self, token: str) -> User:
        try:
            # Key lookup can make a network call (first use, key rotation): keep it off the loop.
            key = await asyncio.to_thread(self._key_resolver, token)
        except jwt.PyJWKClientConnectionError as err:
            raise AuthError(503, "Sign-in service unavailable, try again shortly") from err
        except (jwt.PyJWKClientError, jwt.InvalidTokenError) as err:
            raise AuthError(401, "Invalid token") from err
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=["RS256"],  # never "none" or a symmetric algorithm
                audience=self._client_id,
                issuer=self._issuer,
                leeway=60,  # small clock differences between machines
                options={"require": ["exp", "iat", "aud", "iss", "tid", "oid"]},
            )
        except jwt.ExpiredSignatureError as err:
            raise AuthError(401, "Token expired") from err
        except jwt.InvalidTokenError as err:
            raise AuthError(401, "Invalid token") from err
        if claims["tid"] != self._tenant_id:
            raise AuthError(401, "Invalid token")
        scopes = str(claims.get("scp", "")).split()
        if not scopes:
            # App-only tokens carry "roles", not "scp". OBO needs a real user, so refuse them.
            raise AuthError(403, "A signed-in user is required")
        if self._scope not in scopes:
            raise AuthError(403, f"Token lacks the {self._scope} permission")
        return User(oid=str(claims["oid"]), token=token)


def bearer_token(authorization: str | None) -> str:
    """'Bearer <token>' -> token, or 401."""
    if not authorization:
        raise AuthError(401, "Sign-in required")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthError(401, "Sign-in required")
    return token.strip()

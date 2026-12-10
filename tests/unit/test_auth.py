"""Token checks (services/knowledge/auth.py) with real RS256 tokens signed by test keys.

Each test changes ONE thing about an otherwise valid token, so a failure points at one check.
"""

import asyncio
import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from services.knowledge.auth import AuthError, EntraTokenValidator, bearer_token

TENANT = "11111111-1111-1111-1111-111111111111"
CLIENT = "22222222-2222-2222-2222-222222222222"
ENTRA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)  # "Entra's" key
ATTACKER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def claims(**overrides: Any) -> dict[str, Any]:
    now = int(time.time())
    base = {
        "iss": f"https://login.microsoftonline.com/{TENANT}/v2.0",
        "aud": CLIENT,
        "tid": TENANT,
        "oid": "user-oid-1",
        "scp": "Knowledge.Ask",
        "iat": now,
        "nbf": now,
        "exp": now + 3600,
    }
    base.update(overrides)
    return {k: v for k, v in base.items() if v is not None}  # None = leave the claim out


def token(key: Any = ENTRA_KEY, alg: str = "RS256", **overrides: Any) -> str:
    return jwt.encode(claims(**overrides), key, algorithm=alg)


VALIDATOR = EntraTokenValidator(TENANT, CLIENT, key_resolver=lambda _: ENTRA_KEY.public_key())


def check(raw: str) -> Any:
    return asyncio.run(VALIDATOR.authenticate(raw))


def status_of(raw: str) -> int:
    with pytest.raises(AuthError) as err:
        check(raw)
    return err.value.status


def test_valid_token_gives_the_user() -> None:
    user = check(token())
    assert user.oid == "user-oid-1"
    assert user.token not in repr(user)  # the raw token is never printed or logged


def test_forged_token_signed_by_another_key_is_rejected() -> None:
    # Same claims, wrong private key: exactly what an attacker could produce.
    assert status_of(token(key=ATTACKER_KEY)) == 401


def test_unsigned_token_is_rejected() -> None:
    unsigned = jwt.encode(claims(), key=None, algorithm="none")  # type: ignore[arg-type]
    assert status_of(unsigned) == 401


def test_tampered_claims_break_the_signature() -> None:
    header, _, signature = token().split(".")
    other_body = token(oid="procurement-user").split(".")[1]
    assert status_of(f"{header}.{other_body}.{signature}") == 401


@pytest.mark.parametrize(
    "overrides",
    [
        {"aud": "33333333-3333-3333-3333-333333333333"},  # a token for another app
        {"aud": "https://graph.microsoft.com"},
        {"iss": "https://login.microsoftonline.com/other-tenant/v2.0"},
        {"tid": "other-tenant"},
        {"exp": int(time.time()) - 3600},  # expired an hour ago
        {"oid": None},  # who is this?
        {"exp": None},  # never expires? no
    ],
    ids=["other-app", "graph", "other-issuer", "other-tenant", "expired", "no-oid", "no-exp"],
)
def test_wrong_claims_are_401(overrides: dict[str, Any]) -> None:
    assert status_of(token(**overrides)) == 401


def test_app_only_token_is_403() -> None:
    # Client-credentials tokens have roles, no scp: OBO needs a real user.
    assert status_of(token(scp=None, roles=["Knowledge.Smoke"])) == 403


def test_missing_scope_is_403() -> None:
    assert status_of(token(scp="User.Read")) == 403


def test_scope_must_match_exactly() -> None:
    assert check(token(scp="openid Knowledge.Ask profile")).oid == "user-oid-1"
    assert status_of(token(scp="Knowledge.AskAnything")) == 403


@pytest.mark.parametrize("header", [None, "", "Bearer", "Bearer   ", "Basic abc", "token abc"])
def test_bearer_token_requires_bearer_scheme(header: str | None) -> None:
    with pytest.raises(AuthError) as err:
        bearer_token(header)
    assert err.value.status == 401


def test_bearer_token_extracts_token() -> None:
    assert bearer_token("Bearer abc.def.ghi") == "abc.def.ghi"
    assert bearer_token("bearer abc") == "abc"

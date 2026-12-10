"""Shared fakes for sign-in in endpoint tests (the real checks are tested in test_auth.py)."""

from services.knowledge.auth import AuthError, User

TEST_TOKEN = "test-user-token"
AUTH = {"Authorization": f"Bearer {TEST_TOKEN}"}


class AcceptTestToken:
    """Accepts exactly one token; anything else is a 401, like a bad signature."""

    def __init__(self, oid: str = "user-oid-1") -> None:
        self.oid = oid

    async def authenticate(self, token: str) -> User:
        if token != TEST_TOKEN:
            raise AuthError(401, "Invalid token")
        return User(oid=self.oid, token=token)


class FakeSearchTokens:
    """Stands in for the OBO exchange: returns a recognisable token per user."""

    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[str] = []

    async def token_for(self, user: User) -> str:
        from services.knowledge.search_tokens import SearchTokenError

        self.calls.append(user.oid)
        if self.fail:
            raise SearchTokenError("ClientAuthenticationError")
        return f"search-token-for-{user.oid}"

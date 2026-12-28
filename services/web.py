"""Sign-in for a FastAPI app: the caller is whoever the signed Entra token says, or 401."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException

from services.knowledge.auth import Authenticator, AuthError, User, bearer_token


def sign_in(app: FastAPI) -> Callable[..., Awaitable[User]]:
    """A dependency that reads `app.state.authenticator`. Unset = 503, never "no sign-in"."""

    async def user(authorization: Annotated[str | None, Header()] = None) -> User:
        checker: Authenticator | None = app.state.authenticator
        if checker is None:
            raise HTTPException(503, "Sign-in is not configured")
        try:
            return await checker.authenticate(bearer_token(authorization))
        except AuthError as err:
            raise HTTPException(err.status, err.detail) from err

    return user

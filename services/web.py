"""What the web page needs from a FastAPI app: sign-in, and permission to call it from a browser."""

import os
from collections.abc import Awaitable, Callable
from typing import Annotated, Literal

from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from services.knowledge.auth import Authenticator, AuthError, User, bearer_token

# Which data a request is about: Meridian's, or the orders a company imported. The page sends it in
# the X-Workspace header, and each has its own database.
Workspace = Literal["demo", "trial"]


def allow_web(app: FastAPI) -> None:
    """Let our own web page call this app. WEB_ORIGINS lists exact addresses, separated by spaces.

    Unset = no page may. This is not a login: every request still needs the person's token.
    """
    if origins := os.environ.get("WEB_ORIGINS", "").split():
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "X-Workspace"],
        )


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

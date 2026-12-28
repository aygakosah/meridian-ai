"""Swap a user's token for our API into a token for another API, as the same user (OBO).

    user's token for app A  ──app A proves who it is──▶  Entra  ──▶  the same user's token for app B

The app proves its own identity with its managed identity (a federated credential on the app
registration), so there is no client secret anywhere. Used for AI Search and the ERP tools.
"""

from typing import Protocol

from azure.core.exceptions import ClientAuthenticationError
from azure.identity import ManagedIdentityCredential
from azure.identity.aio import OnBehalfOfCredential

from services.knowledge.auth import User

TOKEN_EXCHANGE_SCOPE = "api://AzureADTokenExchange/.default"


class TokenExchangeError(Exception):
    """The exchange failed. Never carry on without the user's token instead (fail closed)."""


class TokenProvider(Protocol):
    async def token_for(self, user: User) -> str: ...


class OboTokens:
    def __init__(
        self, tenant_id: str, client_id: str, managed_identity_client_id: str, scope: str
    ) -> None:
        self._tenant_id = tenant_id
        self._client_id = client_id
        self._scope = scope
        # Sync credential: azure-identity calls the assertion function synchronously. It caches
        # its token, so only the first call (and one per hour) reaches the identity endpoint.
        self._mi = ManagedIdentityCredential(client_id=managed_identity_client_id)

    def _assertion(self) -> str:
        token: str = self._mi.get_token(TOKEN_EXCHANGE_SCOPE).token
        return token

    async def token_for(self, user: User) -> str:
        credential = OnBehalfOfCredential(
            self._tenant_id,
            self._client_id,
            user_assertion=user.token,
            client_assertion_func=self._assertion,
        )
        try:
            return (await credential.get_token(self._scope)).token
        except ClientAuthenticationError as err:
            # The message can include Entra trace ids; it never includes the tokens.
            raise TokenExchangeError(type(err).__name__) from err
        finally:
            await credential.close()

    def close(self) -> None:
        self._mi.close()

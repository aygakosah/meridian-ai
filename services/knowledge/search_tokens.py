"""Swap the user's token for our API into a token for AI Search, as the same user (OBO).

AI Search trims results to the user's Entra groups only if it sees a token *for Search*
(audience https://search.azure.com) belonging to that user (ADR-003, spike test B2).

The app proves its own identity to Entra with its managed identity (federated credential on the
app registration, infra/envs/dev/auth.tf), so there is no client secret anywhere.
"""

from typing import Protocol

from azure.core.exceptions import ClientAuthenticationError
from azure.identity import ManagedIdentityCredential
from azure.identity.aio import OnBehalfOfCredential

from services.knowledge.auth import User

SEARCH_SCOPE = "https://search.azure.com/.default"
TOKEN_EXCHANGE_SCOPE = "api://AzureADTokenExchange/.default"


class SearchTokenError(Exception):
    """The exchange failed. Never query Search without the user's token instead (fail closed)."""


class SearchTokenProvider(Protocol):
    async def token_for(self, user: User) -> str: ...


class OboSearchTokens:
    def __init__(self, tenant_id: str, client_id: str, managed_identity_client_id: str) -> None:
        self._tenant_id = tenant_id
        self._client_id = client_id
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
            return (await credential.get_token(SEARCH_SCOPE)).token
        except ClientAuthenticationError as err:
            # The message can include Entra trace ids; it never includes the tokens.
            raise SearchTokenError(type(err).__name__) from err
        finally:
            await credential.close()

    def close(self) -> None:
        self._mi.close()

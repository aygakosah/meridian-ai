"""The user's token for AI Search.

AI Search trims results to the user's Entra groups only if it sees a token *for Search*
(audience https://search.azure.com) belonging to that user (ADR-003, spike test B2).
The exchange itself is in obo.py.
"""

from services.knowledge.obo import OboTokens, TokenExchangeError, TokenProvider

SEARCH_SCOPE = "https://search.azure.com/.default"

SearchTokenError = TokenExchangeError
SearchTokenProvider = TokenProvider


class OboSearchTokens(OboTokens):
    def __init__(self, tenant_id: str, client_id: str, managed_identity_client_id: str) -> None:
        super().__init__(tenant_id, client_id, managed_identity_client_id, SEARCH_SCOPE)

"""Retry dropped search connections (Week 5 finding on the Free tier).

AI Search queries are POST requests. azure-core only retries a POST after a 500/503/504 response,
not after a connection dropped mid-request ("Remote end closed connection", read timeouts),
because a POST might have changed something. A search query changes nothing, so it is safe to
repeat. Use these policies for query clients only, never for clients that upload or delete.
"""

from typing import Any

from azure.core.pipeline.policies import AsyncRetryPolicy, RetryPolicy

_QUERY_SAFE = frozenset({"POST"})


class SearchQueryRetryPolicy(RetryPolicy[Any, Any]):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._method_whitelist = self._method_whitelist | _QUERY_SAFE


class AsyncSearchQueryRetryPolicy(AsyncRetryPolicy[Any, Any]):
    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._method_whitelist = self._method_whitelist | _QUERY_SAFE

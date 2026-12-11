"""Prompt Shields at ingestion (Week 5): keep chunks that carry injected instructions out of the
index, so they can never reach a prompt.

Azure AI Content Safety's shieldPrompt API flags "document attacks": instructions planted in
third-party content. We scan every chunk once when it is ingested, not on every question:
no added latency for staff, and the cost is per ingest (billed per 1,000 characters).

Measured 11 Dec on evals/golden/injection.v1.jsonl: flags 4 of 7 attacks (misses polite or
contradiction-only ones) and 0 of 3 real policy documents. One layer of several, not a fix.

Fails closed: if the scan can't run, ingestion stops rather than indexing unscanned text.
"""

from collections.abc import Callable, Sequence

import httpx

API_VERSION = "2024-09-01"
SCOPE = "https://cognitiveservices.azure.com/.default"
MAX_DOCUMENTS = 5  # per request (API limit)
MAX_CHARS = 10_000  # per request, all documents together (API limit)


class ShieldError(Exception):
    """The scan could not run: never index what we could not check."""


def batches(texts: Sequence[str]) -> list[list[int]]:
    """Indexes of texts grouped to respect the per-request limits."""
    groups: list[list[int]] = []
    current: list[int] = []
    size = 0
    for i, text in enumerate(texts):
        if len(text) > MAX_CHARS:
            raise ShieldError(f"text {i} is {len(text)} characters, over {MAX_CHARS}")
        if current and (len(current) == MAX_DOCUMENTS or size + len(text) > MAX_CHARS):
            groups.append(current)
            current, size = [], 0
        current.append(i)
        size += len(text)
    if current:
        groups.append(current)
    return groups


class PromptShields:
    def __init__(
        self, endpoint: str, token: Callable[[], str], http: httpx.Client | None = None
    ) -> None:
        self._url = f"{endpoint.rstrip('/')}/contentsafety/text:shieldPrompt"
        self._token = token
        self._http = http or httpx.Client(timeout=30)

    def scan(self, texts: Sequence[str]) -> list[bool]:
        """attackDetected for each text, in order."""
        flags = [False] * len(texts)
        for group in batches(texts):
            try:
                response = self._http.post(
                    self._url,
                    params={"api-version": API_VERSION},
                    headers={"Authorization": f"Bearer {self._token()}"},
                    # No user prompt at ingestion: we only ask about the documents.
                    json={"userPrompt": "", "documents": [texts[i] for i in group]},
                )
            except httpx.HTTPError as err:
                raise ShieldError(type(err).__name__) from err
            if response.status_code != 200:
                raise ShieldError(f"HTTP {response.status_code}: {response.text[:200]}")
            analyses = response.json().get("documentsAnalysis", [])
            if len(analyses) != len(group):
                raise ShieldError(f"expected {len(group)} results, got {len(analyses)}")
            for i, analysis in zip(group, analyses, strict=True):
                flags[i] = bool(analysis["attackDetected"])
        return flags

    def close(self) -> None:
        self._http.close()

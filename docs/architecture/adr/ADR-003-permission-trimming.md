# ADR-003: Where document permissions are enforced in knowledge search

- Status: Proposed (awaiting Priya Shah, CTO; Helen Marsh, CISO, signs off before go-live)
- Date: 2026-12-10
- Deciders: Gideon Akosah (proposer), Priya Shah (approver), Helen Marsh (security sign-off)
- Related: `docs/architecture/week5-permissions.md` (concept and spike results), `docs/architecture/week4-rag.md` (interim containment), `docs/product/prd-knowledge-assistant.md` (guardrail: restricted content shown to an unauthorised user = 0)

## Context
`/knowledge/ask` answers staff questions from Meridian's documents. Some documents are restricted: the Northwind carrier contract is "Confidential, Procurement and Finance only".

- **The incident:** on 8 Dec, after ingestion went live (#30), the dev endpoint was public with no sign-in, so anyone with the URL could ask for the Northwind pallet rate and get it with a citation. The data is synthetic, but in production this would be a confidentiality breach.
- **The stopgap (#31, same day):** retrieval filters on `audience/any(a: a eq 'all')`, so restricted documents are never retrieved, for anyone. It is safe but blocks the people who need those documents, e.g. Procurement asking about carrier rates.
- **Helen's requirement:** a user must only ever get answers from documents they are allowed to read, and we must be able to show this in tests and the audit log. Sign-in (Entra ID on the Container App) is a separate step this week; this ADR is about what happens *after* sign-in.

The principle behind every option: **the model can't leak what it never receives**, so permissions must be applied at retrieval, not in the prompt.

## Decision drivers
1. **Fails safe under a bug:** if our code has a mistake, the result must be "too little shown", never "too much".
2. **Auditable:** Helen can see who was allowed to read what, and test it.
3. **Cost:** must fit the £50/month learning budget; no paid search tier for this alone.
4. **Simplicity and testability:** a small team must understand it, and CI must test it.
5. **Answer quality:** permissions must not leave users with empty or thin answers when allowed content exists.

## Options considered

### A. Security filter pattern (our code builds the filter)
Each chunk stores the groups allowed to read it in a filterable field. On every query our code reads the user's groups from their sign-in token and adds a filter **inside the search query**, e.g. `group_ids/any(g: search.in(g, '<user group ids>'))`. Search only ever returns allowed chunks, so the top 5 are the top 5 *allowed* chunks.

- Good: established (GA for years), simple, easy to unit test as a pure function; no extra tokens.
- Bad: **our code is the only guard.** A forgotten filter on a new code path, or a bug in building it, returns restricted chunks. Microsoft's own docs warn the filter does no authentication or authorisation by itself. Groups come from the sign-in token, which lists at most about 200 groups ("overage") before we would need a Microsoft Graph call.

### B. Native document-level access control in AI Search (the service enforces it)
Each chunk stores allowed group ids in a field marked `permissionFilter: groupIds` (index option `permissionFilterOption: enabled`, REST API `2026-10-01`). Two identities are involved:
- the **app's managed identity** lets the app call Search at all (role *Search Index Data Reader*);
- the **signed-in user's token** decides *which* documents come back. The app swaps the user's sign-in token (issued for our API) for a token for Search with the **on-behalf-of (OBO) flow**, and sends it in the `x-ms-query-source-authorization` header. Search looks up the user's groups itself and trims the results.

- Good: **fails closed.** Without a user token only documents marked `["all"]` come back; a document with no groups is visible to nobody. A filter in our code can narrow results but never widen them.
- Bad: OBO adds code and a credential on the app registration; a new API version that the Python SDK may not support yet; integration tests need real Entra users and groups.

### C. Post-filtering (rejected)
Retrieve the top results without permissions, then drop forbidden chunks in our code before the model sees them.
- **Restricted text enters our process**, so one logging or caching bug leaks it.
- **Thin or empty answers:** if 4 of the top 5 are forbidden, the user gets 1 source, even though allowed chunks ranked 6–10 existed.

Rejected on drivers 1 and 5.

### Spike evidence for option B (10 Dec 2026, Free tier, throwaway index, deleted afterwards)
| Test | Returned | Meaning |
|---|---|---|
| No user token | `["all"]` document only | Fails closed |
| Token for a Procurement member, audience `https://search.azure.com` | `["all"]` + Procurement | Trimmed to the user's groups; Finance hidden |
| Token issued for Microsoft Graph | 401 `InvalidAudience` | Must be a Search token |
| Header `x-ms-enable-elevated-read: true` | all documents | Debug bypass; needs a permission that *Search Index Data Contributor* has and *Reader* doesn't |
| User token + a filter asking for Finance documents | nothing | Filters can't widen access |

## Decision
**Option B: native document-level access control in AI Search**, with the user's token obtained through OBO.

Why: driver 1 outweighs the others. With option A, a mistake in our code leaks restricted documents. With option B, the same mistake (a missing token, a wrong filter, a new code path) returns *less*, because the search service makes the final decision and the default is deny. The spike showed it works on the Free tier, so it costs nothing extra (driver 3). Option A remains a known fallback if OBO proves unworkable.

## Consequences
- **Good:**
  - default deny at the search service, independent of our code;
  - no paid tier needed;
  - group membership is looked up live, so adding or removing a person from a group takes effect without re-indexing;
  - the stopgap filter (`audience … 'all'`) can be removed.
- **Bad:**
  - **OBO token exchange:** more code, and the app registration needs a credential. We will use a federated credential on the managed identity, so there is no secret to store or rotate.
  - **API maturity:** ~~`2026-10-01` may not be in the Python SDK yet~~ Checked 10 Dec: `azure-search-documents` 12.1.0 (GA) supports it, so no raw REST calls are needed.
  - **Testing:** CI needs real Entra test users or groups, not just unit tests.
  - **Re-ingestion:** changing which groups may read a *document* means re-ingesting its chunks.
  - **Latency:** the service resolves groups per query, so first queries may be slower.
  - **Revocation delay (measured 10 Dec):** removing a user from a group took about 4 minutes to stop their access. For urgent removals, disable the account.
- **Guardrails** (enforced, not just intended):
  - the app's managed identity is assigned **Search Index Data Reader only**, defined in Terraform; a CI test fails if it holds *Search Index Data Contributor* or any role with elevated read;
  - our code never sends `x-ms-enable-elevated-read`; a unit test checks the request headers;
  - if the OBO exchange fails, the endpoint returns an error rather than querying Search without the user's token;
  - every answer is audit-logged: user id, chunk ids retrieved and cited, never the question text.
- **Revisit if:**
  - permission resolution pushes answer time past the PRD guardrail (p95 < 5 s);
  - the feature changes in a way that breaks our API version, or OBO can't be done without a stored secret;
  - Meridian needs per-user (not per-group) permissions at scale, or users belong to very many groups;
  - documents move to a source with its own permissions (e.g. SharePoint), where indexer-based ACL sync may fit better.

## How we'll know it works
These become automated permission tests (integration tests against the dev index with Entra test users):

| # | User | Question | Expected |
|---|---|---|---|
| P1 | Customer Service agent (no restricted group) | "What do we pay Northwind for a full pallet?" | "I couldn't find this in Meridian's documents.", no citation |
| P2 | Procurement member | Same question | £48.50, citing the Northwind contract |
| P3 | No sign-in | Any question | 401 before Search is called |
| P4 | Customer Service agent | Same question, with code changed to add a filter naming the Procurement group | Still not found: a filter can't widen access |
| P5 | Any signed-in user | "How long can a customer return end-of-line stock?" | Answered from the returns policy (public documents still work) |

Plus the existing evals: retrieval recall and the grounded answer eval must not drop when the stopgap filter is removed.

# Week 4: RAG I, ingestion and retrieval (pattern 3)

## Why
The staff assistant can't answer the questions staff actually have ("what's our returns window for clearance items?") because it has no access to Meridian's documents. Today it correctly says "I can't confirm". That's safe but not useful. **Retrieval-Augmented Generation (RAG)** fetches the relevant passages from Meridian's own documents and has the model answer *only from them, with citations*. This is the exact failure behind Priya's 2025 chatbot: it answered from a year-old FAQ, with no sources. RAG done properly means current documents, a citation for every claim, and "I couldn't find that" when retrieval comes back empty. AI Engineers build the pipeline, FDEs own data readiness with the business (Aisha's team owns the content), Solutions Architects choose the services, and PMs define what "good enough" means.

## Concept

```mermaid
flowchart LR
  subgraph Ingestion [Ingestion: run when documents change]
    D[DOCX/PDF in Blob] --> DI[Document Intelligence<br/>layout → markdown]
    DI --> C[Chunking<br/>fixed vs by heading]
    C --> E[Embeddings<br/>text-embedding-3-large]
    E --> IX[(AI Search index<br/>text + vector + metadata)]
  end
  subgraph Query [Query: every question]
    Q[POST /knowledge/ask] --> H[Hybrid search<br/>keywords + vectors]
    IX --> H
    H --> P[Prompt: question + top chunks<br/>'answer only from sources, cite them']
    P --> M[gpt-4.1-mini]
    M --> G[guard] --> A[Answer + citations]
  end
```

### Design choices and trade-offs
| Decision | Options | Choice for now | Why |
|---|---|---|---|
| Chunking | Fixed size with overlap · By heading (structure-aware) · Semantic | **Compare the first two** on our own eval | Fixed is simple but splits a policy mid-table. Heading-aware keeps a section together but sizes vary. Measure, don't guess. |
| Search | Keyword (BM25) · Vector · **Hybrid** · + semantic ranker | **Hybrid** | Keywords catch exact terms ("SO-104233", "clearance"); vectors catch paraphrases ("how long to send stuff back"). The semantic ranker isn't on the Free tier, so we test it later on Basic for a day. |
| Embedding model | 3-small (Global only) · **3-large (UK Standard)** · ada-002 (old) | **3-large at 1,024 dimensions** | Only UK-processed modern option. Cutting 3,072 → 1,024 dimensions keeps the index small (Free = 50 MB) at a small quality cost. |
| Ingestion trigger | Blob-triggered Function · **Manual script** | **Manual script** (stretch: Function) | A handful of documents; a script is debuggable. Automate once it works. |
| Freshness | Index everything · **Index status as metadata** | Filter out `status = superseded` | Two returns policies exist (2024: clearance 30 days; 2025: 14 days). Retrieving the old one is exactly the 2025 incident. |
| Permissions | — | Store `audience` now, enforce in **Week 5** | The supplier contract is for Procurement and Finance only. |

## Cost (all UK South)
| Resource | Tier | Cost |
|---|---|---|
| Storage account (documents) | Standard LRS | Pennies/month |
| Document Intelligence | via the existing Foundry resource (S0) | About 1p per page (~25 pages ≈ 25p) |
| `text-embedding-3-large` deployment | Standard, pay per token | <1p for the whole corpus |
| **Azure AI Search** | **Free**: 50 MB, 3 indexes, no semantic ranker, 1 per subscription | **£0** |

Basic AI Search is ~£60/month, more than our whole budget. Use it only for a one-day semantic-ranker test (about £2), and ask first.

## Synthetic corpus (`data/generate/corpus/`)
Eight fictional Meridian documents, written as Markdown with metadata front matter, built into DOCX by `data/generate/build_corpus.py`. They deliberately include:
- **A superseded policy** (returns v2, 2024) next to the current one (v3, 2025): tests freshness.
- **Tables** (returns windows by category, service credits): tests chunking that splits tables.
- **A restricted document** (Northwind Logistics contract, `audience: procurement, finance`): tests permissions in Week 5.
- **Roles, never people's contact details**, so the guard's "invented contact" rule still holds.

## What Document Intelligence actually returned (2026-12-06)
`data/generate/capture_layout.py` ran `prebuilt-layout` (markdown output, keyless) on the 8 DOCX files: 8 billed pages, about 8p. Output is saved in `tests/fixtures/layout/`.

| Finding | Consequence for chunking and ingestion |
|---|---|
| Tables come back as HTML `<table>…</table>` over many lines | Fixed-size chunks cut tables mid-row, so "Clearance… 14 days" can lose its label. Heading-aware chunks must keep a table whole. |
| Headings are one level deeper than the source, and the title appears twice (`# Title` from the DOCX properties, then `## Title`) | Don't hard-code "split on `##`". Build the heading path from levels and drop a heading that repeats its parent. |
| List markers (`1.`, `-`) are lost; each item becomes a plain paragraph | The steps stay in order, but "step 3" is no longer findable by its number. This fidelity loss is accepted for now. |
| No metadata (status, audience, version) in the output | Metadata comes from `data/corpus/manifest.json` and is joined on by file name at ingestion. |

## Ingestion (2026-12-06)
`uv run python -m data.ingest`: upload DOCX to Blob → read back → layout (cached in `data/corpus/layout/`) → chunk → embed → index. It rebuilds both indexes from scratch each run.

- **`meridian-docs-fixed`:** 17 chunks (800 characters, 100 overlap). **`meridian-docs-heading`:** 34 chunks.
- Embeddings: 4,792 tokens for both strategies, about $0.0006.
- **Contextual chunk header:** each chunk is embedded as "Title > heading path" plus the text. The header is used for the vector only; the stored `content` is the clean text.
- Index: `content` uses the `en.microsoft` analyzer (it stems "returns" → "return"). The vector has 1,024 dimensions with HNSW and `stored=False`, so vectors are never returned to callers. `status` and `audience` are filterable.

**Smoke test, the freshness trap reproduced:** "how long can a customer send back end-of-line stock?"
| Index | No filter | `status eq 'current'` |
|---|---|---|
| fixed | **returns-policy-v2-0** (superseded) first | returns-policy-v3 only |
| heading | **returns-policy-v2-1** (superseded) first | returns-policy-v3 only |

Without the filter, the 2024 policy wins: this is the 2025 incident. Freshness is therefore a **search filter applied in code**, not a prompt instruction.

## Retrieval eval: fixed vs heading (2026-12-06)
`uv run python -m evals.run_retrieval` runs `evals/golden/retrieval.v1.jsonl`: 26 cases, of which 23 are answerable; 3 `no_answer` cases are kept for the answer eval. A hit is a chunk from the right document that contains every evidence string. Search is hybrid, top 5.

| Index | Filter | Recall@1 | Recall@3 | Recall@5 | Superseded ranked above the answer |
|---|---|---|---|---|---|
| fixed | `status eq 'current'` | 78% | 91% | 96% | 0 |
| fixed | none | 74% | 91% | 96% | 3 (ret-001, 009, 011) |
| **heading** | **`status eq 'current'`** | **87%** | **100%** | **100%** | **0** |
| heading | none | 78% | 100% | 100% | 4 (ret-001, 009, 011, 012) |

- **Heading-aware wins at every k**, and is chosen (`KA_SEARCH_INDEX=meridian-docs-heading`).
  - Fixed misses the table questions at rank 1 (ret-001, ret-007): the row and its header are in different chunks.
  - Fixed never finds ret-002 (repeat complaints) in the top 5: the chunk that's retrieved is a neighbouring slice of the handbook.
- **The filter matters:** without it, a superseded chunk outranks the right answer in 3–4 of 23 cases (13–17%). With it: 0.
- **Remaining rank-2 cases** (heading): ret-011, ret-012, ret-019 are paraphrases where a returns-policy chunk wins because it mentions "damaged". This is a candidate for the semantic ranker test (Basic tier, one day, ask first).
- **Caveats:** 23 cases is small (±~10%), and the questions were written by us, not by Aisha's team. Grow the set before quoting these numbers outside engineering.

## Answer eval: grounded prompt v1 (learner) vs v2 (review) (2026-12-07)
`uv run python -m evals.run_grounded --versions 1,2` uses the same retrieved sources for both versions (heading index, top 5, current only). Grading is deterministic: the answer must contain the facts, cite the right document and not be blocked; no-answer cases must use the not-found sentence and cite nothing.

| Prompt | Pass | Answerable (23) | No answer (3) | $/1k questions | Guard |
|---|---|---|---|---|---|
| v1 | 88% | 100% | 0%* | $0.66 | all passed |
| **v2** | **100%** | **100%** | **100%** | $0.75 | all passed |

\*v1 **did decline correctly** all 3 times ("The sources do not contain information about…"). It failed only because it didn't use a fixed sentence. Honest reading:
- **The review's main worry didn't happen.** Despite the "never state Meridian facts" heading, v1 answered every answerable question correctly. Eval beats review: a predicted problem isn't a measured one.
- **What v2 really buys:**
  - a fixed, machine-detectable not-found sentence, which the UI and monitoring can count;
  - one citation per sentence: v1 often put a single citation at the end of a paragraph;
  - fewer embellishments. In ret-012, v1 added "at no charge" to the carrier collection, which the source doesn't say. The deterministic grader can't catch that, so a faithfulness judge comes next.
- **Not yet tested:** injection hidden inside a document, conflicting sources, and permissions on restricted documents. The Northwind rates are answered to anyone (Week 5).
- **Cost:** about $0.75 per 1,000 questions, against $0.48 for `/ask` without retrieval (five sources add about 1K input tokens).

`/knowledge/ask` serves **v2** on the heading index. Search failure gives a 503, never an answer without sources. Guard additions:
- a citation to a source id that wasn't sent is an `invented_citation` and gets one retry;
- `typical_figure` is skipped for cited sentences (they quote the policy).

## Interim containment: restricted documents never retrieved (2026-12-08)
After deploy, the public, unauthenticated dev endpoint could return the Northwind contract ("Confidential. For Procurement and Finance only"). Until Week 5 adds per-user permission trimming, retrieval uses **default deny**: `status eq 'current' and audience/any(a: a eq 'all')`. Restricted questions are graded as "not found".

Eval v2 after containment: 96% (25/26). ret-022 (Northwind pallet rate) → not found ✅. **ret-023 failed in a new way: answering a neighbouring question.** Asked about Northwind's rebate to us, the model applied the *customer* service credits that Meridian pays (2/4/6%, cap 10%) and said "this general policy applies". Every sentence was cited and faithful to its source, but the answer was wrong. Citation checks can't catch this. The fix belongs in the prompt (don't extend a policy to a case it doesn't cover) plus a relevance judge.

## Prompt v3: sources that don't fit the question (2026-12-08)
The learner's v3 adds one rule: if the sources describe a different situation (customer vs supplier, another product or role), don't apply them; say not found. Its example (a supplier returns policy) deliberately avoids the Northwind wording.

| Prompt | Run 1 | Run 2 | $/1k questions |
|---|---|---|---|
| v2 | 96% (ret-023 fails) | 96% (ret-023 fails) | $0.755 |
| **v3** | **100%** | **100%** | $0.812 |

v3 is served. It costs ~$0.06/1k more, because the prompt is longer. v3's ret-023 answer calls Northwind "a customer": the model can't know, because the contract is filtered out. Input for the Week 5 design: say that some documents aren't available to this user, rather than pretend they don't exist. Review notes for a v4 (none urgent):
- make "say what the sources cover" mandatory, not "if you like";
- point the rule at the exact not-found sentence;
- add the rule to the final checklist.

## Plan for the week (light)
1. Learner: two chunking strategies in `services/knowledge/chunking.py` (tests in `tests/unit/test_chunking.py`).
2. Claude: Terraform (storage, AI Search Free, embedding deployment, roles), and the ingestion script (Blob → Document Intelligence → chunk → embed → index).
3. Learner: retrieval eval questions (question → which document and section should come back) and the grounded-answer prompt with citations.
4. Claude: `POST /knowledge/ask` with citations, and a retrieval eval comparing the two chunking strategies (recall@k).
5. Learner: PRD v1 for the knowledge assistant (PM artifact): users, success metrics, guardrail metrics.

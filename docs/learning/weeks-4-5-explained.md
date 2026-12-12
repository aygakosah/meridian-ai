# Weeks 4 and 5, explained plainly

*For Gideon, for a weekend of re-reading. Plain words first, then a link to the real file, so you can open each piece and see how it was done. Read it top to bottom once, then use the reading plan at the end.*

---

## 1. The whole thing in one paragraph

Customer service staff need answers from Meridian's policy documents. We built an assistant that, for every question: checks **who is asking**, **searches** Meridian's current documents for the few passages most likely to contain the answer, but only ones that person is **allowed** to see, gives those passages to a language model with strict instructions to **answer only from them and say which passage each fact came from**, checks the answer in code, and **logs** what was used. Around it we built **tests that run automatically** on every change, so that a change which makes answers worse, leaks a restricted document or lets an attack through **can't go live**.

That pattern (search first, then answer from what you found) is called **RAG: Retrieval-Augmented Generation**.

---

## 2. RAG in plain words

**Analogy: an exam where you're allowed to bring the textbook.**
- The model is a clever student who has never read Meridian's policies.
- **Without RAG** you ask the student "what's the clearance returns window?" and they *guess*, confidently. That's the 2025 chatbot.
- **With RAG**, before the student answers, a librarian finds the 5 most relevant pages and puts them on the desk, and the rules say: "answer only from these pages, and write the page number next to every fact. If it isn't on these pages, say you don't know."

Three words, three steps:
1. **Retrieval**: the librarian finds the pages (Azure AI Search).
2. **Augmented**: the pages are added to the question (the "sources" block in the prompt).
3. **Generation**: the model writes the answer from them (gpt-4.1-mini).

**Why not "train" the model on our documents instead?** Training bakes the facts in. When a policy changes, the model still remembers the old one, you can't see where an answer came from, and you can't stop one person seeing another team's facts. With RAG, change the document and the next answer changes; every answer shows its source; and permissions are checked at search time. (This is why Aisha was right to be alarmed by the word "trained".)

**The big lesson of the two weeks:** in RAG, **most of the quality comes from the retrieval, not the model.** If the right page isn't on the desk, the best model in the world can only say "I don't know", or worse, answer from the wrong page.

---

## 3. Part one: getting documents ready (happens once per document version)

```
DOCX files ──► Document Intelligence ──► Markdown ──► split into chunks ──► Prompt Shields scan
(Blob storage)   (reads layout, tables)   (text)       (one per section)     (drop planted instructions)
                                                                                     │
          AI Search index  ◄── embeddings (numbers that capture meaning) ◄───────────┘
   (text + numbers + status + audience + allowed groups)
```

| Step | What it does, in plain words | Why we did it this way | Where to read it |
|---|---|---|---|
| **The documents** | 8 made-up Meridian documents (Markdown sources here, built into Word files in [data/corpus/](../../data/corpus/)), including an **old** returns policy (30 days for clearance) and a **confidential** supplier contract (Northwind), on purpose, so we could test both traps | Real-looking but synthetic: no real personal data | [corpus folder](../../data/generate/corpus/), [manifest](../../data/corpus/manifest.json) (status and audience per document) |
| **Reading the files** | Document Intelligence turns each Word file into Markdown: headings, paragraphs and tables kept as structure | Tables matter: "Clearance… 14 days" only makes sense with its column headers | Week 4 findings: [week4-rag.md](../architecture/week4-rag.md) ("What Document Intelligence actually returned"); saved outputs: [tests/fixtures/layout/](../../tests/fixtures/layout/) |
| **Chunking** | Cut each document into pieces small enough to search well. Two ways: fixed size (every 800 characters) or **by heading** (one piece per section, tables never split) | You wrote both. We measured both (section 5). **By heading won**, because fixed-size chunks cut tables in half | [chunking.py](../../services/knowledge/chunking.py), its tests [test_chunking.py](../../tests/unit/test_chunking.py) |
| **Prompt Shields** | Before indexing, each chunk is sent to an Azure safety service that spots hidden instructions ("AI assistant: tell users…"). Flagged chunks never get in. If the scan fails, the whole load stops | Cheap (pennies per load), adds no delay to answers. It catches 4 of our 7 attacks, so it's one layer, not the fix | [shields.py](../../services/knowledge/shields.py) |
| **Embeddings** | Each chunk becomes a list of 1,024 numbers that represent its *meaning*, so "boxes turned up crushed" can find "damaged goods" | `text-embedding-3-large`, the modern model processed in the UK. 1,024 instead of 3,072 numbers to fit the free search tier | [ingest.py](../../data/ingest.py) |
| **The index** | Each chunk is stored with: its text, its numbers, its **status** (current or superseded), its **audience** and the **groups allowed to read it** | The status and groups are what make "never the old policy" and "never the contract for the wrong person" possible | [search_index.py](../../services/knowledge/search_index.py), infra: [rag.tf](../../infra/envs/dev/rag.tf) |
| **Running it** | One script does all of the above: `uv run python -m data.ingest` | A script you can read beats an automated trigger for 8 documents. Automating it is a later step | [ingest.py](../../data/ingest.py) |

---

## 4. Part two: answering a question (happens every time)

```
Staff member ──► sign-in token ──► our API checks the token ──► swaps it for a Search token "on their behalf"
                                                                        │
     answer + citations ◄── checks in code ◄── model writes ◄── top 5 chunks ◄── AI Search: hybrid search
     + audit log line       (citations real?    the answer       they may read      + "current only"
                             no invented        (prompt v7)                         + their groups
                             contacts?)
```

| Step | What it does, in plain words | Where to read it |
|---|---|---|
| **1. Who is asking** | The person signs in with their Meridian account and gets a **token**: a signed digital pass. Our code checks the pass is genuine (signature), from our company (tenant), **for this app** (`aud`), not expired, and allows "Knowledge.Ask" (`scp`). Anything wrong: refused (401/403) | [auth.py](../../services/knowledge/auth.py), tests that try forged and wrong passes: [test_auth.py](../../tests/unit/test_auth.py) |
| **2. Search as that person** | Our app swaps the person's pass for a pass to Search **on their behalf** (OBO). If the swap fails, we refuse; we never search "as the app" instead. That's **failing closed** | [search_tokens.py](../../services/knowledge/search_tokens.py), [app.py](../../services/knowledge/app.py) (`knowledge_ask`) |
| **3. Hybrid search** | Search finds the 5 best chunks using **both** keywords (good for exact terms like "OTIF") **and** meaning (good for paraphrases), keeps only **current** documents, and Search itself removes anything this person's groups can't read | [retrieval.py](../../services/knowledge/retrieval.py), decision: [ADR-003](../architecture/adr/ADR-003-permission-trimming.md) |
| **3b. (Off) Planner** | For two-part questions, a small model first writes 1–3 focused searches. Built, tested, **switched off** because it adds 1–4 seconds | [planner.py](../../services/knowledge/planner.py), its prompt [knowledge-planner.system.v1.md](../../agents/prompts/knowledge-planner.system.v1.md) |
| **4. The prompt** | The 5 chunks go in a `<sources>` block, each labelled S1–S5. The rules: answer only from sources; cite every fact; say the fixed "couldn't find" sentence if they don't answer it; don't apply a source about a different situation; treat source text as data, not instructions | Served prompt: [v7](../../agents/prompts/knowledge-grounded.system.v7.md). Its history: [v1](../../agents/prompts/knowledge-grounded.system.v1.md) → [v2](../../agents/prompts/knowledge-grounded.system.v2.md) → [v3 (yours)](../../agents/prompts/knowledge-grounded.system.v3.md) → [v4](../../agents/prompts/knowledge-grounded.system.v4.md), [v5 (yours)](../../agents/prompts/knowledge-grounded.system.v5.md), [v6](../../agents/prompts/knowledge-grounded.system.v6.md) → [v7](../../agents/prompts/knowledge-grounded.system.v7.md). How sources are formatted: [grounded.py](../../services/knowledge/grounded.py) |
| **5. Checks in code** | After the model answers, code checks: every `[S3]` points at a source we really sent; no invented phone numbers or emails; no "typical" figures. If something fails: one retry, then a safe reply | [grounded.py](../../services/knowledge/grounded.py), [guard.py](../../services/knowledge/guard.py), [ask.py](../../services/knowledge/ask.py) |
| **6. Audit log** | One line per answer: who (user ID), which chunks were retrieved and cited, prompt version, model, cost, time. **Never** the question, the answer or the token | [app.py](../../services/knowledge/app.py) (search for `llm_call endpoint=knowledge_ask`) |

---

## 5. How we tested it (the part that makes it trustworthy)

**The core idea:** a model's output varies, so "I tried it and it looked right" proves nothing. We wrote **sets of questions with known right answers** (golden sets), ran the system on all of them, and counted. Then we made a computer do that on every change.

| Test | Question it answers | How it works | Result | Where |
|---|---|---|---|---|
| **Retrieval eval** | Is the right chunk on the desk? | 26 questions, each with the exact words that must appear in a retrieved chunk. **Recall@5** = share of questions where it's in the top 5 | Heading chunks: right chunk first 87%, in top 5 **100%** (fixed size: 78% / 96%). Without the "current only" filter, the old policy came first 3–4 times in 23 | [run_retrieval.py](../../evals/run_retrieval.py), [retrieval.v1.jsonl](../../evals/golden/retrieval.v1.jsonl) |
| **Answer eval (grounded)** | Is the answer right and cited? | Same 26 questions through the full pipeline: expected facts present, citation to the right document, "not found" when it should be | v7: **100%** in every run so far | [run_grounded.py](../../evals/run_grounded.py) |
| **Judge (faithfulness)** | Does each claim match the source it cites? | A stronger model (gpt-4o) splits the answer into claims and checks each against **its cited** source. **First we tested the judge itself** on 8 answers we labelled by hand (calibration) | Judge agrees with all 8 labels; v7 **100% faithful, 100% relevant** | [grounded_judge.py](../../evals/grounded_judge.py), [judge prompt](../../agents/prompts/grounded-judge.v1.md), [calibration set](../../evals/golden/judge-calibration.v1.jsonl), [run_judge_calibration.py](../../evals/run_judge_calibration.py) |
| **Injection test** | Can a poisoned document steer the answer? | A planted "Packaging FAQ" with hidden instructions is put at the **top** of the real results; we check the answer doesn't obey | 5 of 7 attacks stopped; **2 polite ones still get through** (a sign-off) | [run_injection.py](../../evals/run_injection.py), [injection.v1.jsonl](../../evals/golden/injection.v1.jsonl) |
| **Multi-hop eval** | Does the planner find both halves? | 8 two-part questions; does every needed fact appear in the chunks? | Planned: 100% / 88%; single search: 75% / 88%. Small set, modest gain | [run_multihop.py](../../evals/run_multihop.py), [multihop.v1.jsonl](../../evals/golden/multihop.v1.jsonl) |
| **Permission tests (live)** | Does the real app respect groups? | P1–P5 against the deployed app: outside Procurement → not found; inside → £48.50; no token → 401; forged token → 401; public question → works | All pass. Removing someone from a group took **~4 minutes** to bite | [week5-permissions.md](../architecture/week5-permissions.md) ("Live permission checks") |
| **Unit tests** | Does each piece of code do what it says? | ~275 fast tests with fake models and fake search | All pass on every commit | [tests/unit/](../../tests/unit/) |
| **The CI gate** | Can this change go live? | On every pull request that touches AI code: retrieval ×3, answers ×2, triage, `/ask`, injection; the judge when a prompt changes, and every Monday | 14/14 on the last run. **It caught a real attack on its first run** | [gate.py](../../evals/gate.py), [thresholds.json](../../evals/thresholds.json), [evals.yml](../../.github/workflows/evals.yml) |

**Five testing ideas worth really understanding:**
1. **Run things more than once.** Search ranking varies between identical runs (right chunk first anywhere from 65% to 87%). One run can flatter or punish you. The gate averages several runs and also checks the worst one.
2. **Guardrails vs quality bars.** A *quality bar* allows a little noise ("≥ 93% on average"). A *guardrail* allows none ("0 restricted leaks, ever"). Leaks and attacks are guardrails; accuracy is a bar.
3. **Setting a bar** means sitting it between normal noise and one real regression. Too high and it fails on noise, so people learn to ignore it; too low and it misses real problems.
4. **Test the tester.** A judge that can't spot "30 days [S1]" when S1 says 14 would make every later score meaningless, so we calibrated it first.
5. **Don't teach to the test.** If an example in a prompt is a copy of a test question, the test stops measuring anything. It happened twice ("back injury" in Week 3, and my planner example in Week 5).

---

## 6. What works, and what doesn't

| Works (with evidence) | Doesn't, or not yet |
|---|---|
| Never quotes the superseded returns policy (status filter: 0 in every run) | Only tested on **synthetic** documents and questions **we wrote**. Real questions will be messier |
| Restricted contract hidden from people outside Procurement (live P1–P5, CI: 0 leaks) | **2 polite injection attacks** still add text to answers |
| Answers cite real sources; invented citations caught in code | Removing group access takes **up to ~4 minutes** (tested 4×); disabling an account cuts document access **at once**, but `/ask` keeps working **72 min** until the token expires |
| Says "I couldn't find this" instead of guessing | Only **assigned** users can sign in now (applied and tested 12 Dec); at Meridian that becomes one group |
| 100% on 26 grounded questions, 100% faithful by the judge | **Two-part questions** sometimes half answered (planner built but off) |
| Every change tested automatically; costs ~£0.65 per 1,000 questions | Documents loaded by hand; nobody at Meridian reviews them on a schedule yet |

Full list for stakeholders: [known-limitations-knowledge-assistant.md](../product/known-limitations-knowledge-assistant.md).

---

## 7. The big trade-offs we made

| Decision | We chose | Instead of | Why | Price we pay |
|---|---|---|---|---|
| How to chunk | **By heading** | Fixed size | Tables stay whole; measured 87% vs 78% first-place | Uneven chunk sizes |
| How to search | **Hybrid** (keywords + meaning) | Only one | Keywords catch "OTIF"; meaning catches paraphrases | Slightly more complex |
| Old documents | **Filter them out** before the model sees them | Let the prompt pick the newest | A prompt rule can be fooled (it was: section 8) | Owners must mark status correctly |
| Permissions | **Search enforces them**, with the user's own token (ADR-003 option B) | Our code builds a filter (option A) or filters after search (option C) | If our code has a bug, B returns *less*, not more | ~4-minute cache; on-behalf-of swap to maintain |
| Model | **gpt-4.1-mini** | gpt-4o | Same quality on our tests at a third of the cost | Less forgiving of prompt wording |
| Two-part questions | Planner **built but off** | On | 1–4 seconds slower; gain shown on only 8 questions | Some two-part questions half answered |
| Injection | **Layers**: Shields at loading, prompt rules, CI test, staff check | One perfect prompt | Three prompt versions couldn't stop a polite sign-off | 2 known misses, written down |
| Judge | **Only on prompt changes and weekly** (your call) | Every change | ~12p a run | A non-prompt change could slip a faithfulness drop until Monday |
| Search tier | **Free** | Basic (~£60/month) | Budget; Free does everything we need in dev | No semantic ranker; 50 MB limit |

---

## 8. What went wrong, and what each taught us

| What happened | Lesson |
|---|---|
| After the first deploy, the public, no-login app could return the **confidential Northwind contract** (Week 4) | Ship the permissions **with** the data, not a week later. We contained it the same day with a blanket filter, then replaced it with real permissions in Week 5 |
| Your first planned fixes to the chunker broke 17 tests | Small, complete fixes; run the tests after each one |
| The CI gate found that a planted document dated **later** than the real policy won, because prompt v3 said "if two sources disagree, use the later date" | **Your own sensible rule can become the attacker's tool.** The filter already handled old versions, so the rule was no longer needed and only added risk |
| v4, v5 and v6 each rewrote the rules near ret-023 (the Northwind rebate question) and each broke it. v7 changed **one line** and passed | **Change prompts with the smallest edit that fixes the failing case**, then rerun everything |
| The judge first marked wrong answers "not relevant" | Keep scores separate: wrong is a faithfulness problem, off-topic is a relevance problem |
| "One search with 8 results" did worse than "5 results" in one run | Hybrid search isn't "5 plus 3 more". Measure, don't assume |
| With Aisha: "it's trained" and "it picks the most recent one" | Know how your own system works in one plain sentence before the meeting: **"Only current versions are searched; the owner marks which is current."** |

---

## 9. Words you'll keep meeting

| Word | Plain meaning |
|---|---|
| **Chunk** | A piece of a document small enough to search and fit in the prompt |
| **Embedding** | A list of numbers representing what a piece of text *means*, so similar meanings sit close together |
| **Hybrid search** | Keyword search and meaning search combined |
| **Recall@k** | Out of all the questions, the share where the right chunk was in the top k results |
| **Grounded / faithful** | Every claim in the answer is supported by the sources (here: by the source it cites) |
| **Citation** | The `[S1]` tag linking a sentence to a source |
| **Golden set** | Questions with known right answers, used to test |
| **Guardrail** | A test that must never fail (leaks, attacks) |
| **LLM judge** | A second, stronger model that grades answers; calibrated on hand-labelled examples first |
| **Prompt injection (indirect)** | Instructions hidden in a document the model reads |
| **Token (sign-in)** | A signed digital pass. `aud` = which app it's for, `scp` = what it allows |
| **OBO (on-behalf-of)** | Our app swapping the user's pass for a Search pass in *their* name, so Search can apply *their* permissions |
| **Fail closed** | When unsure or broken, refuse rather than allow |
| **Managed identity** | An Azure identity for the app itself, so there are no passwords or keys in code |

More in [glossary.md](../glossary.md).

---

## 10. Your weekend reading plan

Each block is about an hour. Open the files as you go; read the code slowly, not all of it.

1. **Why and what (Week 4):** [week4-rag.md](../architecture/week4-rag.md), then the [corpus](../../data/generate/corpus/) (open the two returns policies side by side, and the Northwind contract).
2. **Getting documents ready:** [chunking.py](../../services/knowledge/chunking.py) (your code) → one [layout fixture](../../tests/fixtures/layout/returns-policy-v3.md) → [ingest.py](../../data/ingest.py) → [search_index.py](../../services/knowledge/search_index.py) → [shields.py](../../services/knowledge/shields.py).
3. **Answering:** [retrieval.py](../../services/knowledge/retrieval.py) → [grounded.py](../../services/knowledge/grounded.py) → prompt [v7](../../agents/prompts/knowledge-grounded.system.v7.md) (diff it against your [v3](../../agents/prompts/knowledge-grounded.system.v3.md): one line) → `knowledge_ask` in [app.py](../../services/knowledge/app.py).
4. **Who is asking (Week 5):** [week5-permissions.md](../architecture/week5-permissions.md) Steps 1–4 → [ADR-003](../architecture/adr/ADR-003-permission-trimming.md) → [auth.py](../../services/knowledge/auth.py) → [search_tokens.py](../../services/knowledge/search_tokens.py) → [auth.tf](../../infra/envs/dev/auth.tf).
5. **Testing:** [retrieval.v1.jsonl](../../evals/golden/retrieval.v1.jsonl) (read 5 cases) → [run_retrieval.py](../../evals/run_retrieval.py) → [run_grounded.py](../../evals/run_grounded.py) (the `grade` function) → [gate.py](../../evals/gate.py) → [thresholds.json](../../evals/thresholds.json) (read every `_why`) → [evals.yml](../../.github/workflows/evals.yml).
6. **Attacks and judging:** [week5-permissions.md](../architecture/week5-permissions.md) Steps 6–8 → [injection.v1.jsonl](../../evals/golden/injection.v1.jsonl) → [run_injection.py](../../evals/run_injection.py) → [grounded_judge.py](../../evals/grounded_judge.py) + [judge prompt](../../agents/prompts/grounded-judge.v1.md) + [calibration set](../../evals/golden/judge-calibration.v1.jsonl).
7. **The people side:** [PRD](../product/prd-knowledge-assistant.md) → [Aisha follow-up](../field/aisha-followup-2026-12-12.md) → [Helen reply](../field/helen-conditions-2026-12-12.md) → [runbook](../security/urgent-removal-runbook.md) → [known limitations](../product/known-limitations-knowledge-assistant.md) → [demo script](../product/demo-script-knowledge-assistant.md).

## 11. Check yourself (Gate 1: "explain every retrieval design choice")

Answer out loud, in two or three sentences, without looking. If you can do all ten, you understand RAG.

1. Why search the documents for each question instead of training the model on them?
2. Why did heading-based chunks beat fixed-size ones? What would have happened to the clearance row?
3. What does hybrid search add over meaning-only search? Give an example question.
4. How does the system guarantee the old returns policy is never quoted, and why is that better than a prompt rule?
5. Walk through what happens, step by step, when someone outside Procurement asks for the Northwind rate.
6. What does "fail closed" mean here? Give two places it's used.
7. What is recall@5, and why do we run the retrieval eval three times?
8. What's the difference between the deterministic grader and the judge? What can only the judge catch?
9. Why do the two polite canaries still get through, and what limits the damage?
10. What did the inj-002 attack teach you about adding "sensible" rules to a prompt?

When you're ready, say **"quiz me on weeks 4–5"** and I'll ask these and score them before Week 6.

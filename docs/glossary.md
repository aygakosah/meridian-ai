# Glossary

| Term | Meaning |
|---|---|
| ADR | Architecture Decision Record: a short document recording one decision, the options considered and the consequences. |
| async / await | Lets one program wait on many slow I/O calls (network, LLM, database) at once instead of one after another. `asyncio.gather` runs them concurrently. |
| CI/CD | Continuous Integration / Continuous Delivery: automatically test every change, and automatically deploy changes that pass. |
| Deployment type (Foundry) | Where prompts are processed. **Standard** = in the deployment's region; **Data Zone** = within a US/EU/APAC zone; **Global Standard** = any Azure region. Affects data residency, price and which models are available. |
| Drift | When what exists in the cloud no longer matches the IaC code (e.g. Azure added a setting, or someone clicked in the portal). `terraform plan` shows it; fix by changing code or the resource. |
| Federated credential (OIDC) | A trust rule on an Azure identity: "accept tokens from issuer X with subject Y". GitHub signs in with a short-lived token instead of a stored secret. The subject must match exactly (AADSTS700213 if not). |
| Managed identity | An Azure-managed identity for a resource (e.g. a Container App). No password exists to leak; Azure rotates its credentials. User-assigned = a standalone resource you can attach and grant roles to. |
| Resource provider | The Azure service behind a resource type (e.g. `Microsoft.App`). Must be registered per subscription before use; the portal does it silently, CLI/Terraform don't. |
| Revision (Container Apps) | An immutable snapshot of an app's image + settings. Each deploy creates one; traffic can be split between revisions for canary releases. |
| Terraform state / lock | State = Terraform's record of what it manages (kept in Azure Storage). Lock = stops two runs changing it at once. Only force-unlock a lock you've identified as dead. |
| Container image / layer | An image is a packaged app plus everything it needs to run. It's built in layers; unchanged layers are reused from cache, so put rarely changing steps (dependencies) before often changing ones (code). |
| Pre-commit hook | A check that runs on your machine before `git commit` and refuses the commit if it fails (e.g. gitleaks finds a secret). CI runs the same checks in case a hook was skipped. |
| Required status check | A GitHub branch rule: a PR can't merge until the named CI job passes. This is what turns CI from advice into a gate. |
| DefaultAzureCredential | Azure SDK helper that tries sign-in methods in order (environment, managed identity, Azure CLI, …) and uses the first that works. The same code runs on your laptop (`az login`) and in Azure (managed identity). |
| Lifespan (FastAPI) | Code that runs once at startup and shutdown: open clients and load config, then close them cleanly. |
| Protocol (Python) | A type that describes the methods an object must have, without inheritance. Lets a fake and a real client be swapped freely. |
| Dependency injection | Passing in things a function depends on (the clock, an LLM client, a database) instead of creating them inside it, so tests can supply fakes. |
| Fixture (pytest) | A ready-made helper pytest passes to a test that names it as a parameter, e.g. `caplog` captures log output. |
| FDE | Forward Deployed Engineer: an engineer who works with a customer to turn their problem into a deployed solution. |
| HTTP status codes | 200 OK · 422 input failed validation · 429 rate-limited · 500 server bug · 503 temporarily unavailable. |
| disableLocalAuth | Foundry/Cognitive Services setting that turns API keys off, so only Entra ID tokens work. |
| IaC | Infrastructure as Code: cloud resources defined in files (e.g. Terraform) and created by tooling, not by clicking in the portal. |
| LLM | Large Language Model, e.g. GPT or Claude models. |
| MCP | Model Context Protocol: an open standard for exposing tools and data to AI agents. |
| Tokens | The units models read and write (about ¾ of an English word). You pay per input and output token; output costs more. |
| TPM | Tokens per minute: the rate limit (capacity) on a deployment. A ceiling, not a charge. |
| TTFT / TTLT | Time to first token / time to last token. TTFT is how fast a response *feels*; TTLT grows with answer length. |
| Type narrowing | After a check like `if x is None: return`, the type checker knows `x` can't be `None` below it. |
| OIDC | OpenID Connect. Used here so GitHub Actions can sign in to Azure without a stored secret. |
| Permanent vs temporary failure | Temporary (429 rate-limited, 503 unavailable): retry with backoff. Permanent (invalid input, content filter): don't retry; record it for review. |
| RBAC | Role-based access control: permissions granted as roles (e.g. *Cognitive Services OpenAI User*) to an identity at a scope (subscription, resource group, one resource). Least privilege = smallest role at the smallest scope. |
| RAG | Retrieval-Augmented Generation: fetch relevant documents first, then have the LLM answer using them. |
| Structured output | The API is given a JSON schema and the model is constrained to reply in exactly that shape. Guarantees the *shape*, not that the values are right. |
| Golden set | A fixed list of inputs with the correct answers, labelled by people. Every prompt or model change is scored against it, so "better" is a number. |
| Prompt injection | Text inside the input (an email, a document) that tries to give the model new instructions. Defend with clear data boundaries, rules in the system prompt, and code that doesn't trust the model's output blindly. |
| Model router | Code (or a model) that sends each request to the cheapest model able to handle it well. Worth it only if the eval shows the strong model is meaningfully better on the requests routed to it. |
| LLM-as-judge | A second model scores answers against a description of good behaviour. Scales where people can't, but it has its own blind spots (it missed a health-detail leak that a string check caught), so check it against human judgement. |
| Self-preference bias | A judge model tends to score its own model's answers higher. Mitigate by using a different model family as judge, or by spot-checking with people. |
| Content filter / Prompt Shields | Azure's safety layer in front of the model. It can block a request (HTTP 400, code `content_filter`), e.g. a jailbreak attempt. Treat it as an expected outcome, not a server error. |
| Output guard | Deterministic code that checks a model's answer before it's returned (e.g. no NI numbers, no repeated health details). It enforces what must never happen, which prompts can only make less likely. |
| Over-refusal | A model declining requests it should answer, often after a prompt is made stricter (gpt-4o refused a pricing calculation as "off-topic"). Measure it as carefully as harmful answers. |
| Teaching to the test | Putting test-set wording into a prompt, so the eval improves without the model getting better. Keep prompts and golden cases independent. |
| Run-to-run variance | The same eval gives different results on different runs, even at temperature 0. Repeat runs before trusting a small difference. |
| Chunk | A piece of a document small enough to embed and to fit, with others, in a prompt. Retrieval returns chunks, not whole documents, so where you cut decides what the model sees. |
| Chunk overlap | Repeating the last N characters of one chunk at the start of the next, so a sentence cut at a boundary survives whole in at least one chunk. It costs extra index space. |
| Heading path | The headings above a chunk ("Customer Returns Policy > Return windows"). It's stored with the chunk for citations and often prepended before embedding, so the vector knows the topic. |
| Layout model (Document Intelligence) | `prebuilt-layout`: turns PDF, DOCX or scans into text with structure (headings, tables, paragraphs), optionally as markdown. Billed per page; for DOCX, a page is 3,000 characters. |
| Test fixture file | Saved real output (here, Document Intelligence markdown) used as test input, so tests check what the service returns without calling it on every run. |
| Hybrid search | Running keyword (BM25) and vector search together and merging the rankings (AI Search uses Reciprocal Rank Fusion). Keywords catch exact terms like "SO-104233"; vectors catch paraphrases like "send back" for "return". |
| Contextual chunk header | The document title and heading path put in front of a chunk's text before embedding, so a short chunk ("Not returnable") still carries its topic. |
| Search filter | A condition applied by the search service (e.g. `status eq 'current'`) before ranking. Code enforces it, so it can't be talked around the way a prompt instruction can. |
| Security trimming | Returning only the documents the signed-in user may read. Done at retrieval, so the model never sees forbidden text. |
| Access token (JWT) | A signed set of claims Entra ID issues to a caller: header, claims and signature, base64-encoded. Claims are only trustworthy after the signature is checked. |
| `aud` (audience) | The token claim saying which API the token is for. Our API rejects tokens whose `aud` isn't its own client id. |
| `scp` (scope) | The token claim listing what the user allowed the app to do for them (here `Knowledge.Ask`). App-only tokens have `roles` instead. |
| Signing keys (JWKS) | Entra's published public keys. Our code checks each token's signature with them; only Entra holds the matching private keys. |
| On-behalf-of (OBO) flow | A middle-tier API swaps a user's token for one to call another API as the same user (here: our API → AI Search). Works only for user tokens. |
| Federated identity credential | Lets an app registration prove its identity with a token from something it trusts (here, our managed identity) instead of a stored secret. |
| Fail closed | When a check can't be completed, deny rather than allow. E.g. OBO fails → 503, never search without the user. |
| Elevated read | An AI Search header that bypasses document permissions, for debugging. Needs *Search Index Data Contributor*; our app has *Reader* only. |
- **Faithfulness (groundedness):** every claim in an answer is supported by the sources; here, by the specific source it cites.
- **Judge calibration:** testing an LLM judge on hand-labelled examples before trusting its scores.
- **Indirect prompt injection:** instructions planted in content the model reads (documents, emails, web pages) rather than typed by the user.
- **Prompt Shields:** Azure AI Content Safety API that flags jailbreaks in user prompts and injected instructions in documents.
- **Query decomposition:** splitting one question into several focused searches (agentic RAG).

## Week 6: agents and tools
- **Agent:** a model that chooses actions (tool calls) in a loop until it can answer.
- **Function / tool calling:** the model replies "call tool X with these inputs" instead of text; code runs the tool and sends the result back.
- **Tool description:** the text the model reads to choose a tool and fill in its inputs. It is part of the prompt, so it is versioned and reviewed like one.
- **Agent loop:** ask the model → run the tool it asked for → send the result back → repeat until it answers. Limits on calls and time belong in code.
- **MCP (Model Context Protocol):** an open standard for offering tools to AI applications ("USB for agent tools"); one server, many clients.
- **Streamable HTTP:** the MCP transport over plain HTTPS (POST to `/mcp`).
- **Text-to-SQL:** the model writes SQL from a question (pattern 7). Treat every query it writes as hostile.
- **Allow-list:** permit only named things (views, functions); anything new is blocked until added. Fails safe, unlike a deny-list.
- **Least privilege:** each identity can do only what it needs, and nothing more.
- **Defence in depth:** several independent layers, so one bug isn't a breach.
- **View (database):** a saved query that looks like a table; limits which columns are visible and usually can't be written to.
- **`SET ROLE`:** switches a Postgres session to a narrower role. Only protects if the login has no stronger role to switch back to.
- **Read-only transaction / statement timeout:** Postgres refuses any write inside the transaction / cancels a query that runs too long.
- **Bound parameters:** values sent separately from the SQL text, so they can never change the query (the fix for SQL injection).
- **Oracle (evals):** code that works out the expected answer when the test runs, for data that changes.
- **Deterministic grader:** pass/fail decided by code, so the same input always gets the same verdict.
- **False positive (grader):** a grader failing a good answer; test graders for these as well as for real failures.
- **Scale to zero / cold start:** no running copies when idle (£0), at the price of a start-up delay on the next request.
- **Workflow vs agent:** in a workflow code chooses the next step; in an agent the model does.
- **Orchestrator-workers / parallelisation:** split a job, do the parts at the same time, combine the results.
- **Evaluator-optimizer:** one model drafts, another judges, repeated up to a limit.
- **Durable human-in-the-loop:** waiting for a person is saved state, so it survives restarts.
- **Straight-through processing (STP):** the share of items handled with nobody involved.
- **Idempotent:** doing it again changes nothing.
- **At-least-once delivery:** a queue promises a message arrives, perhaps more than once.
- **Transactional outbox:** a message saved in the same transaction as the change it describes, and sent afterwards.
- **Dead-letter queue (DLQ):** where messages go when they can't be handled, with the reason.
- **Separation of duties:** the person who raises an order can't approve its payment.
- **Three-way match:** order, delivery and invoice must agree.
- **Orchestration:** deciding which agent works, when, and with what.
- **Sequential / concurrent / handoff:** agents work one after another / all at once / a model passes control to the next one.
- **Shared state (blackboard):** one place where all agents read and save work, instead of retelling it in chat.
- **Agent memory:** facts we save and put back in a later prompt. The model itself remembers nothing.
- **Memory poisoning:** getting something false or hostile saved in long-term memory, so it is believed from then on.
- **A2A (agent-to-agent):** an open protocol for agents to work with other agents. MCP connects an agent to tools.
- **Held-out cases:** test cases never looked at while tuning.
- **Control (experiment):** the same test with one thing removed, to show what caused the result.
- **Observability:** being able to tell what a system is doing from the outside.
- **Span / trace:** one timed step / all the steps of one request, as a tree.
- **OpenTelemetry:** the shared standard for recording spans, metrics and logs.
- **Cost per task:** everything one question or invoice cost, added up.
- **p50 / p95:** the middle time / the time that 95% of requests beat.
- **Red teaming:** attacking your own system to find holes before others do.
- **Threat model:** what we protect, from whom, what stops them and what is still open.
- **STRIDE:** a checklist of six threats: spoofing, tampering, repudiation, information disclosure, denial of service, elevation of privilege.
- **Residual risk:** what is left after the defences, accepted by a named person.

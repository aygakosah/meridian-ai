# ADR-001: Hosting and container registry for the knowledge service

- Status: Proposed (awaiting Priya Shah, CTO; Helen Marsh, CISO, signs off before go-live)
- Date: 2026-12-04
- Deciders: Gideon Akosah (proposer), Priya Shah (approver)
- Related: `docs/architecture/week2-platform.md`, `docs/field/discovery-01.md`

## Context
We are deploying the knowledge assistant: one stateless HTTP container (FastAPI) used by customer
service and other internal staff. Traffic is low and office-hours only, so it sits idle most of the day.
Discovery constraints: resources in **UK South**; **no keys or passwords** anywhere (Entra ID and
managed identities only); **Helen Marsh must sign off** security before go-live; production run cost
must stay under **£3k/month** (Priya). The dev environment also has a learning budget of about **£39/month**.

## Decision drivers
1. **Security and identity**: Helen's sign-off is a gate; keyless access and least privilege are non-negotiable.
2. **Monthly cost**: dev must fit about £39/month; idle cost matters because usage is bursty.
3. **Simplicity**: a small team with no Kubernetes experience must run it.
4. **Safe releases**: our standards require canary deploys for staging/prod.

## Options considered

### 1. Where the container runs
| Option | How it works | Pros | Cons | Cost (dev) |
|---|---|---|---|---|
| **Azure Container Apps** | Serverless containers; Azure runs the platform | Scales to zero; HTTPS built in; managed identity; revisions with traffic split for canary | Cold start of a few seconds after idle; less control than Kubernetes | **£0** within the free monthly grant |
| App Service (container) | Web app on an always-on plan | Mature, simple; deployment slots | Pays 24/7 even when idle; no scale to zero | About £10/month (B1) |
| AKS | Managed Kubernetes | Full control; suits many services | Heavy operations; skills the team lacks; over-engineered for one service | £30+/month (at least one node always on) |

### 2. Where the image is stored
| Option | How it works | Pros | Cons | Cost |
|---|---|---|---|---|
| **Azure Container Registry (Basic)** | Private registry in our tenant | Private; Container App pulls with its managed identity (AcrPull role), so no registry password; audit logs in Azure; scanning available | Small fixed cost; 10 GB storage on Basic | About £4/month |
| GitHub Container Registry | Registry next to the code | Free for public images; simple | Image must be public for keyless pulls; outside Azure's audit trail; harder sell to Helen | £0 |

## Decision
1. **Azure Container Apps** (Consumption plan, min replicas 0 in dev). It scores best on every driver: £0 idle cost, managed identity, and built-in revisions for canary releases.
2. **Azure Container Registry, Basic tier.** Private images pulled by managed identity keep us keyless and inside Azure's audit trail, which gives Helen less to object to. £4/month is about 10% of the dev budget and a negligible share of the £3k production ceiling.

## Consequences
- Good: no passwords anywhere in the deploy path; dev costs about £4/month; canary releases are available for staging/prod.
- Bad: cold starts after idle (warm the app up before demos, or set min replicas to 1 for the day); one more resource to manage.
- **Revisit if:**
  - Helen requires **private networking** (no public endpoints): needs a Container Apps VNet environment and ACR **Premium** for private endpoints (about £40/month), so the cost must be re-approved.
  - The platform grows past **about 10 services** or needs Kubernetes-only features: reconsider AKS.
  - Steady traffic keeps the app awake all day: compare always-on cost with App Service.
  - Images exceed **10 GB** in total: clean up old tags, or move to ACR Standard.

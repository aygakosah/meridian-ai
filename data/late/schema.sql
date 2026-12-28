-- Late-delivery plans (Week 8, as a service). A schema of its own, because loading the ERP drops
-- and recreates `erp`, and that must never wipe an approval. Safe to run again.
CREATE SCHEMA IF NOT EXISTS late;

CREATE TABLE IF NOT EXISTS late.cases (
    case_id     bigserial PRIMARY KEY,
    po_id       text NOT NULL,
    new_date    date NOT NULL,                 -- when the supplier now says it will arrive
    status      text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'dismissed')),
    facts       jsonb NOT NULL,                -- the case as the plan was made from it
    plan        jsonb NOT NULL,                -- order id -> transfer, express or wait
    brief       text NOT NULL,
    messages    jsonb NOT NULL,                -- order id -> what the customer will be told
    written_by  jsonb NOT NULL DEFAULT '{}',   -- order id or 'brief' -> model, template or person
    sku         text NOT NULL,
    from_site   text NOT NULL,                 -- where the spare stock is
    moved_qty   integer NOT NULL CHECK (moved_qty >= 0),
    created_by  text NOT NULL,                 -- Entra object id
    created_at  timestamptz NOT NULL DEFAULT now(),
    decided_by  text,
    decided_at  timestamptz,
    -- The last line of defence: nothing is approved without a person.
    CONSTRAINT approval_needs_a_person CHECK (status <> 'approved' OR decided_by IS NOT NULL)
);
-- One live plan for one delivery.
CREATE UNIQUE INDEX IF NOT EXISTS one_live_plan ON late.cases (po_id) WHERE status <> 'dismissed';

-- What a customer has asked us to remember. A model never sees a note nobody approved.
CREATE TABLE IF NOT EXISTS late.notes (
    note_id     bigserial PRIMARY KEY,
    customer    text NOT NULL,
    text        text NOT NULL CHECK (length(text) BETWEEN 1 AND 200),
    proposed_by text NOT NULL,
    expires     date NOT NULL,
    approved_by text
);
CREATE INDEX IF NOT EXISTS notes_customer ON late.notes (customer);

-- Every change and every refusal. Nobody can edit it (see roles.sql).
CREATE TABLE IF NOT EXISTS late.events (
    id      bigserial PRIMARY KEY,
    at      timestamptz NOT NULL DEFAULT now(),
    case_id bigint,
    actor   text NOT NULL,
    action  text NOT NULL,
    detail  text NOT NULL DEFAULT ''
);

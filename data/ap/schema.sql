-- Accounts payable state (Week 7 step 6). A schema of its own, because loading the ERP drops and
-- recreates `erp`, and that must never wipe an approval. Safe to run again: it only adds.
CREATE SCHEMA IF NOT EXISTS ap;

CREATE TABLE IF NOT EXISTS ap.invoices (
    invoice_id     text PRIMARY KEY,
    seq            bigserial,                 -- arrival order: "the earlier invoice" means this
    supplier_id    text,                      -- NULL when the supplier is not in the ERP
    invoice_number text,
    number_key     text,                      -- letters and digits only: 'KSW/08028' = 'ksw 08028'
    net            numeric(12, 2),
    invoice_date   date,
    due_date       date,
    first_seen     date NOT NULL,             -- the 5-day hold runs from here
    status         text NOT NULL CHECK (status IN
        ('on_hold', 'exception', 'awaiting_approval', 'ready_to_post', 'posted', 'rejected')),
    recheck_until  date,
    site_ids       text[] NOT NULL DEFAULT '{}',
    raised_by      text[] NOT NULL DEFAULT '{}',  -- buyers on its POs: none of them may approve it
    approver_role  text,
    approval_due   date,                      -- after this day it goes to the Financial Controller
    approved_by    text,                      -- Entra object id
    note           jsonb,                     -- what the clerk reads (step 5)
    -- The last line of defence. Whatever the code does, the database refuses to pay a large
    -- invoice that nobody approved. A hard cap, so it does not follow a change in ApRules.
    CONSTRAINT large_needs_approval CHECK (
        status NOT IN ('ready_to_post', 'posted') OR net <= 5000 OR approved_by IS NOT NULL)
);
-- What was read from the PDF, so a held invoice can be checked again without paying to read it twice.
ALTER TABLE ap.invoices ADD COLUMN IF NOT EXISTS extracted jsonb;
CREATE INDEX IF NOT EXISTS invoices_number ON ap.invoices (supplier_id, number_key);
CREATE INDEX IF NOT EXISTS invoices_amount ON ap.invoices (supplier_id, net);
CREATE INDEX IF NOT EXISTS invoices_status ON ap.invoices (status);

-- What each invoice bills, so the same delivery is never paid for twice.
CREATE TABLE IF NOT EXISTS ap.billed (
    invoice_id text NOT NULL REFERENCES ap.invoices,
    po_id      text NOT NULL,
    qty        numeric(12, 3) NOT NULL,
    PRIMARY KEY (invoice_id, po_id)
);
CREATE INDEX IF NOT EXISTS billed_po ON ap.billed (po_id);

-- Who may approve. Two rows with the same role and site = the named deputy.
CREATE TABLE IF NOT EXISTS ap.approvers (
    oid       text NOT NULL,                  -- Entra object id, from the signed token
    erp_name  text NOT NULL,                  -- the name on POs, for "not the person who raised it"
    role      text NOT NULL CHECK (role IN ('site_manager', 'financial_controller', 'cfo')),
    site_id   text NOT NULL DEFAULT '*',      -- a site for site managers, '*' for the others
    PRIMARY KEY (oid, role, site_id),
    CHECK ((role = 'site_manager') = (site_id <> '*'))
);

-- The posting itself. The primary key IS the idempotency rule: one payment per supplier and
-- invoice number, however often the message arrives.
CREATE TABLE IF NOT EXISTS ap.postings (
    supplier_id text NOT NULL,
    number_key  text NOT NULL,
    invoice_id  text NOT NULL UNIQUE REFERENCES ap.invoices,
    net         numeric(12, 2) NOT NULL,
    posted_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (supplier_id, number_key)
);

-- Messages waiting to be sent. Written in the SAME transaction as the status change, so an
-- approval can't be saved without its message, or a message sent for an approval that failed.
CREATE TABLE IF NOT EXISTS ap.outbox (
    id         bigserial PRIMARY KEY,
    invoice_id text NOT NULL REFERENCES ap.invoices,
    created_at timestamptz NOT NULL DEFAULT now(),
    sent_at    timestamptz
);
CREATE INDEX IF NOT EXISTS outbox_unsent ON ap.outbox (id) WHERE sent_at IS NULL;

-- The audit trail: every change and every refusal. Nobody can edit it (see roles.sql).
CREATE TABLE IF NOT EXISTS ap.events (
    id          bigserial PRIMARY KEY,
    at          timestamptz NOT NULL DEFAULT now(),
    invoice_id  text NOT NULL,
    actor       text NOT NULL,                -- an Entra object id, or 'system'
    action      text NOT NULL,
    from_status text,
    to_status   text,
    detail      text NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS events_invoice ON ap.events (invoice_id, id);

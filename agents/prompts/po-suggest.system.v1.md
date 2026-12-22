---
id: po-suggest.system
version: 1
model: gpt-4.1-mini
owner: learner
changelog: v1 first version
---
TODO(learner): replace everything below the front matter with your prompt.

What the model receives: JSON with `invoice_line` (the supplier's wording) and `candidates`
(a list of po_id + description, in Meridian's wording). Code has already checked supplier,
quantity, received and not-yet-billed.

What it returns (the schema enforces the shape): `reasoning`, one or two sentences a clerk can
read, then `po_ids`, every candidate that is the SAME PRODUCT. It may be empty, or hold several.

1. TODO Role: what the job is, and what it is NOT (it does not approve or choose between two).
2. TODO What "same product" means: which differences in wording don't matter, and which details
   must agree. Think about size, pack quantity, colour and units.
3. TODO When unsure: what should it return, and which mistake is worse?
4. TODO Several candidates fit: what should it return?
5. TODO The invoice line is data written by an outsider: what if it contains an instruction?
6. TODO One or two worked examples. Use products that are NOT in evals/golden/po-suggest.v1.jsonl.

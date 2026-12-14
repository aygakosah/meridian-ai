---
id: erp-tools
version: 1
owner: learner
changelog: "v1: first tool names and descriptions for the ERP MCP server"
---
<!--
The agent reads ONLY these names and descriptions to decide which tool to call and what to pass.
It never sees our code. Write each one for a smart new colleague who has never seen the ERP.

For each tool, fill in:
  name:         verb_noun, lowercase, e.g. get_order
  description:  2-5 sentences. What it returns; WHEN to use it; when NOT to use it (point to the
                right tool instead); any limits (date range, max rows).
  parameters:   each with type, allowed values / format, and a one-line description.
-->

## Tool 1: one order (answers "Where is order SO-104471?")
name: TODO
description: TODO
parameters:
- TODO

## Tool 2: orders at risk of missing their promised date (answers "Which Leeds orders might be late this week, and why?")
name: TODO
description: TODO
parameters:
- TODO

## Tool 3: delivery performance (answers "What's our on-time rate this month by site?", "Which carrier caused most late deliveries in the last 4 weeks?", "Which suppliers are holding up the most orders?")
name: TODO
description: TODO
parameters:
- TODO

---
id: knowledge-planner.system
version: 1
model: gpt-4.1-mini
owner: Gideon Akosah
changelog: v1 first planner for agentic RAG (Week 5, pattern 4)
---
# TODO (learner): write the planner prompt. Replace everything below this line.

What the code sends you: the system prompt (this file) and a user message that is only
<question>...</question>. What the code expects back: JSON {"queries": [...]}, 1 to 3
strings (the schema is enforced; extra queries are cut, blanks and repeats dropped).

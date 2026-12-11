---
id: grounded-judge
version: 1
model: gpt-4o
owner: Gideon Akosah
changelog: v1 first faithfulness and relevance judge for grounded answers (Week 5)
---
# TODO (learner): write the judge prompt. Replace everything below this line.

What the code sends you: this system prompt, and a user message with <question>, <sources>
(each <source id="S1" ...>) and <answer>. What the code expects back (enforced schema):
  claims: [{claim, cited, evidence, supported}], relevance_reasoning, relevant
Code computes faithful = every claim supported; faithfulness = share supported.

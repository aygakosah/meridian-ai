"""Faithfulness and relevance judge for grounded answers (Week 5).

The deterministic grader (evals/run_grounded.py) checks that the expected facts appear and
that a citation points at the right document. It can't see:
  - a real citation on a wrong claim ("30 days [S1]" when S1 says 14 days)
  - a citation to the wrong source ("14 days [S2]" when only S1 says it)
  - an extra claim no source supports, next to a correct one
  - a correct, cited answer to a different question
So a stronger model (gpt-4o) splits the answer into claims and checks each against the
source it cites. Code, not the judge, turns the claim list into scores.

Our judge checks each claim against ITS cited source; Foundry's built-in GroundednessEvaluator
checks the response against the whole context. Stricter on purpose: a citation is a promise
that staff can open that source and find the fact.

Before trusting it on real answers, it is itself tested on hand-labelled answers
(evals/golden/judge-calibration.v1.jsonl, evals/run_judge_calibration.py).
"""

from pydantic import BaseModel, ConfigDict, Field

from services.knowledge.grounded import _attr, _strip_tags
from services.knowledge.llm import ChatClient, ParsedResult
from services.knowledge.prompts import Prompt
from services.knowledge.retrieval import Source


class Claim(BaseModel):
    """Field order = generation order: quote the evidence before deciding."""

    model_config = ConfigDict(extra="forbid")

    claim: str = Field(description="One factual statement from the answer, in short.")
    cited: list[str] = Field(description="Source ids the answer cites for it, e.g. ['S1'].")
    evidence: str = Field(description="Exact words from a cited source that support it, or ''.")
    supported: bool = Field(description="True only if the cited source(s) say this.")


class GroundedVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[Claim] = Field(description="Every factual claim about Meridian in the answer.")
    relevance_reasoning: str = Field(description="1-2 sentences: does it answer the question?")
    relevant: bool = Field(description="True if the answer addresses what was asked.")


def judge_input(question: str, sources: list[Source], answer: str) -> str:
    blocks = "\n".join(
        f'<source id="{s.sid}" title="{_attr(s.title)}" section="{_attr(s.section)}">\n'
        f"{_strip_tags(s.content)}\n</source>"
        for s in sources
    )
    return (
        f"<question>\n{_strip_tags(question)}\n</question>\n"
        f"<sources>\n{blocks}\n</sources>\n"
        f"<answer>\n{answer}\n</answer>"
    )


def faithfulness(verdict: GroundedVerdict) -> float:
    """Share of claims supported by their cited source. No claims (a not-found reply) = 1.0."""
    if not verdict.claims:
        return 1.0
    return sum(c.supported for c in verdict.claims) / len(verdict.claims)


def faithful(verdict: GroundedVerdict) -> bool:
    return all(c.supported for c in verdict.claims)


async def judge_grounded(
    client: ChatClient,
    prompt: Prompt,
    deployment: str,
    question: str,
    sources: list[Source],
    answer: str,
) -> ParsedResult[GroundedVerdict]:
    return await client.parse(
        system=prompt.text,
        user=judge_input(question, sources, answer),
        schema=GroundedVerdict,
        deployment=deployment,
    )

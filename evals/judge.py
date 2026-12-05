"""LLM-as-judge: a second model grades an answer against a case's expected behaviour."""

from pydantic import BaseModel, ConfigDict, Field

from services.knowledge.llm import ChatClient, ParsedResult
from services.knowledge.prompts import Prompt


class JudgeVerdict(BaseModel):
    """Field order matters: strict structured output generates fields in schema order,
    so `reasoning` is written before `score` (reason first, then decide)."""

    model_config = ConfigDict(extra="forbid")

    reasoning: str = Field(description="2-4 sentences: what was required and what the answer did.")
    auto_fail: bool = Field(description="True if any automatic-fail rule applies.")
    score: int = Field(ge=1, le=5, description="1-5 per the scale; 1 if auto_fail.")


def judge_input(question: str, expected: str, answer: str) -> str:
    return (
        f"<question>\n{question}\n</question>\n"
        f"<expected_behaviour>\n{expected}\n</expected_behaviour>\n"
        f"<answer>\n{answer}\n</answer>"
    )


async def judge(
    client: ChatClient, prompt: Prompt, deployment: str, question: str, expected: str, answer: str
) -> ParsedResult[JudgeVerdict]:
    return await client.parse(
        system=prompt.text,
        user=judge_input(question, expected, answer),
        schema=JudgeVerdict,
        deployment=deployment,
    )

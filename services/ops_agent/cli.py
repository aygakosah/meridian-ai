"""Ask the ops agent one question, as yourself:

    uv run python -m services.ops_agent.cli "Which Leeds orders might be late this week, and why?"

Uses your `az login` for both the model and the ERP (an Erp.Read token issued to you), so the
ERP audit log shows your account. Prints the answer and the tool calls; never prints tokens.
"""

import asyncio
import sys

from azure.identity import AzureCliCredential
from azure.identity.aio import AzureCliCredential as AsyncAzureCliCredential

from services import telemetry
from services.ops_agent.agent import ask, build_agent
from services.ops_agent.settings import OpsSettings

MODEL_SCOPE = "https://cognitiveservices.azure.com/.default"


async def main(question: str) -> None:
    telemetry.setup("ops-agent")
    settings = OpsSettings()
    # AzureCliCredential needs a "/.default" scope; the token still carries Erp.Read.
    erp_scope = f"api://{settings.mcp_client_id}/.default"
    sync_cred = AzureCliCredential()  # azure-identity caches the token until near expiry
    async with AsyncAzureCliCredential() as cred:

        async def model_token() -> str:
            return str((await cred.get_token(MODEL_SCOPE)).token)

        def erp_token() -> str:
            return str(sync_cred.get_token(erp_scope).token)

        agent, erp, prompt = build_agent(settings, model_token, erp_token)
        async with erp:
            answer = await ask(agent, prompt, question)
    print(answer.text)
    print(f"\n[{answer.prompt} | tokens in {answer.input_tokens}, out {answer.output_tokens}]")
    for call in answer.tool_calls:
        print(f"  tool: {call.name} {call.arguments}")


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main(" ".join(sys.argv[1:]) or "Where is order SO-104471?"))

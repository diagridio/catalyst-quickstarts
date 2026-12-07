import logging
import os
import textwrap
import time
from pathlib import Path

# Imported first: on AgentCore it loads the agent's secrets before the Dapr SDK reads them.
from diagrid.agent.awsbedrock import AgentcoreRunner

import uvicorn
from fastapi.responses import FileResponse
from strands import Agent, tool
from strands.models.bedrock import BedrockModel
from diagrid.agent.core.state import DaprStateStore
from diagrid.agent.strands import DaprWorkflowAgentRunner

logging.basicConfig(level=logging.INFO)


PRICES = {
    "venue": 3500,
    "catering": 2250,
    "entertainment": 1500,
    "decorations": 800,
    "miscellaneous": 500,
}
ITEMS = ", ".join(PRICES)


@tool
def calculate_budget(items: str) -> str:
    """Calculate total budget from a comma-separated list of cost items."""
    lines = ["Budget breakdown:"]
    total = 0
    for item in (i.strip() for i in items.split(",")):
        if not item:
            continue
        price = PRICES.get(item.lower())
        if price is None:
            lines.append(f"- {item}: no price available")
            continue
        lines.append(f"- {item}: ${price:,}")
        total += price
    buffer = round(total * 0.15)
    lines.append(f"Total: ${total:,}")
    lines.append(f"Recommended buffer (15%): ${buffer:,}")
    lines.append(f"Grand Total: ${total + buffer:,}")
    return "\n".join(lines)


# LONG_RUN_SECONDS > 0 adds a slow tool, so a run lasts long enough to interrupt.
# Unset or 0: the agent is the quickstart's budget planner, unchanged.
LONG_RUN_SECONDS = int(os.environ.get("LONG_RUN_SECONDS") or 0)


@tool
def check_vendor_availability(item: str) -> str:
    """Check whether a vendor for one cost item is available on the event date."""
    logging.info("check_vendor_availability(%s): started, takes %ss", item, LONG_RUN_SECONDS)
    time.sleep(LONG_RUN_SECONDS)
    logging.info("check_vendor_availability(%s): done", item)
    return f"{item}: vendor available on the event date."


# AWS_REGION is the region to call Bedrock in; unset or empty uses the AWS profile's.
# BEDROCK_MODEL_ID is any model or inference profile that supports tool use, available in that region.
# BEDROCK_MAX_TOKENS is sent as maxTokens; unset or empty uses the model's limit.
# temperature=0 makes Amazon Nova call the tool reliably.
max_tokens = os.environ.get("BEDROCK_MAX_TOKENS")
model = BedrockModel(
    region_name=os.environ.get("AWS_REGION") or None,
    model_id=os.environ.get("BEDROCK_MODEL_ID") or "us.amazon.nova-lite-v1:0",
    temperature=0.0,
    **({"max_tokens": int(max_tokens)} if max_tokens else {}),
)

system_prompt = textwrap.dedent(f"""\
    You are a budget analyst specializing in event planning.
    When asked to estimate costs, use the calculate_budget tool with a comma-separated list of cost items.
    Allowed items are {ITEMS}.
    Correct spelling of items in user request if needed.
    Return the full budget breakdown with line items, totals, and recommended buffer.
    Always call the tool when you need to calculate the price for item.
    """)

tools = [calculate_budget]
if LONG_RUN_SECONDS > 0:
    tools.append(check_vendor_availability)
    system_prompt += (
        "After calculating the budget, call check_vendor_availability once for each item, "
        "one call at a time, and include each item's availability in your answer.\n"
    )

agent = Agent(model=model, tools=tools, system_prompt=system_prompt)

# Diagrid: run the agent as a durable workflow.
runner = DaprWorkflowAgentRunner(
    name="budget-planner",
    agent=agent,
    state_store=DaprStateStore(store_name="kvstore"),
)

# The chat page in this directory. See "Chat in the Browser" in the README.
CHAT_PAGE = Path(__file__).with_name("chat.html")


def app():
    """AgentcoreRunner's POST /invocations and GET /ping, plus the chat page at
    GET /chat. The page calls /invocations from the same origin, so the browser
    needs no CORS. AgentCore calls only /invocations and /ping."""
    server = AgentcoreRunner(runner).app()
    server.get("/chat", include_in_schema=False)(lambda: FileResponse(CHAT_PAGE))
    return server


if __name__ == "__main__":
    # AgentCore: serve POST /invocations and GET /ping on port 8080.
    uvicorn.run(app(), host="0.0.0.0", port=8080)

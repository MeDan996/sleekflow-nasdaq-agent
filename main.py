"""
main.py
-------
Entry point for the NASDAQ Stock Analysis AI Agent.

Run from the project root:
    python main.py

The agent will:
  1. Identify the top NASDAQ gainer for the day
  2. Dynamically generate + execute a 5-day stock analysis
  3. Email the findings to the configured recipient
"""

import logging
import sys

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

import config
from agent.graph import create_agent

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  [%(levelname)s]  %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Task description sent to the agent
# ---------------------------------------------------------------------------
TASK = (
    "Perform the complete NASDAQ stock analysis workflow: "
    "1) Identify today's top NASDAQ gainer, "
    f"2) Write and execute Python code to analyse its {config.ANALYSIS_DAYS}-day performance, "
    "3) Send the findings by email."
)


def main() -> None:
    # ── Pre-flight checks ──────────────────────────────────────────────────
    if not config.USE_AZURE and not config.OPENAI_API_KEY:
        logger.error(
            "No LLM credentials found. Set either:\n"
            "  - OPENAI_API_KEY  (standard OpenAI), or\n"
            "  - AZURE_OPENAI_API_KEY + AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_DEPLOYMENT  (Azure OpenAI)"
        )
        sys.exit(1)

    if not all([config.EMAIL_SENDER, config.EMAIL_PASSWORD, config.EMAIL_RECIPIENT]):
        logger.warning(
            "Email credentials are incomplete (EMAIL_SENDER / EMAIL_PASSWORD / "
            "EMAIL_RECIPIENT). The send_email_report step will fail gracefully."
        )

    # ── Agent setup ────────────────────────────────────────────────────────
    logger.info("Initialising NASDAQ Stock Analysis Agent...")
    agent = create_agent()

    # ── Execution with step-by-step streaming ─────────────────────────────
    logger.info("Starting agent run...")
    print("\n" + "=" * 65)
    print("  NASDAQ STOCK ANALYSIS AGENT — Starting")
    print("=" * 65)

    final_response: str = ""

    try:
        for update in agent.stream(
            {"messages": [HumanMessage(content=TASK)]},
            stream_mode="updates",
            config={"recursion_limit": 30},
        ):
            for node_name, node_data in update.items():
                messages = node_data.get("messages", [])

                if node_name == "agent":
                    for msg in messages:
                        if isinstance(msg, AIMessage):
                            # Tool call decisions
                            if msg.tool_calls:
                                for tc in msg.tool_calls:
                                    args_preview = str(tc.get("args", {}))
                                    if len(args_preview) > 100:
                                        args_preview = args_preview[:100] + "…"
                                    print(f"\n[Agent → Tool] {tc['name']}")
                                    print(f"  Args: {args_preview}")
                            # Final narrative response
                            elif msg.content:
                                final_response = str(msg.content)

                elif node_name == "tools":
                    for msg in messages:
                        if isinstance(msg, ToolMessage):
                            preview = str(msg.content)
                            if len(preview) > 200:
                                preview = preview[:200] + "\n  … (truncated)"
                            print(f"\n[Tool Result ← {msg.name}]\n{preview}")

    except KeyboardInterrupt:
        print("\nAgent run interrupted by user.")
        sys.exit(0)
    except Exception as exc:
        logger.error("Agent run failed: %s", exc, exc_info=True)
        sys.exit(1)

    # ── Summary ────────────────────────────────────────────────────────────
    print("\n" + "=" * 65)
    print("  AGENT COMPLETED")
    print("=" * 65)
    # if final_response:
    #     print(final_response)
    # else:
    #     print("Workflow finished. Check your inbox for the report.")


if __name__ == "__main__":
    main()

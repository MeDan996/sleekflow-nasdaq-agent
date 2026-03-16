"""
agent/graph.py
--------------
Defines the LangGraph ReAct agent that orchestrates the three-step workflow:
  1. Fetch the top NASDAQ gainer (get_top_nasdaq_gainer tool)
  2. Dynamically generate + execute 5-day analysis code (execute_analysis_code tool)
  3. Email the report (send_email_report tool)

Uses LangGraph's create_react_agent which implements the ReAct (Reasoning + Acting)
pattern: at each step the LLM reasons about the current state and decides which
tool to invoke next until the task is complete.
"""

import logging

from langchain_core.messages import SystemMessage
from langchain_openai import AzureChatOpenAI, ChatOpenAI
from langgraph.prebuilt import create_react_agent

import config
from tools import execute_analysis_code, generate_chart_url, get_top_nasdaq_gainer, search_stock_by_keyword, send_email_report

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# System prompt — built at runtime so key parameters come from config.
# ---------------------------------------------------------------------------

def _build_system_prompt() -> str:
    days = config.ANALYSIS_DAYS
    return f"""\
You are a financial analysis AI agent. Execute the following workflow in order:

STEP 1 — IDENTIFY
Use the `get_top_nasdaq_gainer` tool to find today's top-performing NASDAQ stock
(highest percentage increase). Extract and remember the stock SYMBOL from the result.

SELF-CORRECTION — SYMBOL RESOLUTION
If `get_top_nasdaq_gainer` returns an error, or the returned symbol looks
malformed (e.g. contains unexpected characters, is very long, or is not
recognisable as a ticker), do NOT proceed to Step 2 immediately. Instead:
  1. Use `search_stock_by_keyword` with the company name (or a keyword from
     the error context) to find a valid NASDAQ ticker.
  2. Confirm the resolved symbol before continuing.
  3. Use the resolved symbol for all subsequent steps.

SELF-CORRECTION — CODE EXECUTION
If `execute_analysis_code` returns an error or traceback:
  1. Read the error message carefully to diagnose the root cause.
  2. Fix the code (e.g. correct the ticker string, fix a syntax error,
     adjust the yfinance API call).
  3. Re-run the corrected code with `execute_analysis_code` exactly once.
  4. If it fails again, explain the failure in the email report and
     continue to Steps 3 and 4 with whatever data is available.

STEP 2 — ANALYZE
Write Python code that uses the `yfinance` library to analyse that stock over the
last {days} trading days, then execute it with the `execute_analysis_code` tool.

Guidelines for the code:
  • Fetch history with period="1mo" (covers ~21 trading days, fast to retrieve),
    then trim to the last {days} rows with .tail({days}).
    Do NOT use period="{days}d" — that counts calendar days and under-counts
    trading sessions near weekends or public holidays.
  • yfinance history() rows represent ONLY real trading days. Never fill in
    weekend or holiday dates manually, and never label any row "Market Closed".
  • After trimming, check how many rows were returned (call it `available`):
      - If available < {days}: print a note such as
        "Note: Only <available> trading session(s) found — <SYMBOL> may be
        recently listed or data is limited."
      - If the most recent row's date (in US/Eastern time) is earlier than
        today's date: print a note such as
        "Note: Market is closed today (<today>) — showing last <available>
        completed trading session(s)."
  • Print a header: "=== {days}-Day Analysis: <SYMBOL> ==="
  • Print a date / close-price / daily-%-change table for each row
    (first row has no prior close, so show "—" for its change column).
  • Print average daily % change (excluding the first row's NaN).
  • Print the {days}-day price range (min close → max close).
  • Print overall trend: "Upward" if last close > first close by >0.5%,
    "Downward" if <-0.5%, otherwise "Sideways".
  • At the end, print ALL_LABELS and ALL_PRICES as plain Python lists containing
    only the real rows from hist (no None values).

STEP 3 — VISUALISE
Call the `generate_chart_url` tool with:
  • labels: the list of date strings from the analysis (e.g. ["2026-03-09", ...])
  • prices: the corresponding list of closing prices (floats)
  • symbol: the stock ticker symbol
Save the returned URL — you will embed it in the email.

STEP 4 — REPORT
Use the `send_email_report` tool to send a well-formatted email with:
  • subject: a concise subject line
  • body: plain-text summary including the gainer info, full {days}-day analysis
    output, and a one-sentence momentum conclusion
  • chart_url: the URL returned by `generate_chart_url` in Step 3

Always complete all four steps. Use the exact stock symbol from Step 1 when
writing the code in Step 2.
"""


def create_agent():
    """Instantiate and return the LangGraph ReAct agent executor."""
    if config.USE_AZURE:
        llm = AzureChatOpenAI(
            azure_deployment=config.AZURE_OPENAI_DEPLOYMENT,
            azure_endpoint=config.AZURE_OPENAI_ENDPOINT,
            api_key=config.AZURE_OPENAI_API_KEY,
            api_version=config.AZURE_OPENAI_API_VERSION,
            temperature=config.LLM_TEMPERATURE,
        )
        logger.info("Using Azure OpenAI deployment: %s", config.AZURE_OPENAI_DEPLOYMENT)
    else:
        llm = ChatOpenAI(
            model=config.LLM_MODEL,
            temperature=config.LLM_TEMPERATURE,
            api_key=config.OPENAI_API_KEY,
        )
        logger.info("Using OpenAI model: %s", config.LLM_MODEL)

    tools = [get_top_nasdaq_gainer, search_stock_by_keyword, execute_analysis_code, generate_chart_url, send_email_report]

    agent_executor = create_react_agent(
        model=llm,
        tools=tools,
        prompt=SystemMessage(content=_build_system_prompt()),
    )

    model_id = config.AZURE_OPENAI_DEPLOYMENT if config.USE_AZURE else config.LLM_MODEL
    logger.info(
        "Agent created with model=%s and %d tools: %s",
        model_id,
        len(tools),
        [t.name for t in tools],
    )
    return agent_executor

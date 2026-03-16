# Technical Report — NASDAQ Stock Analysis AI Agent

## 1. Framework & Architecture

### Framework: LangGraph (ReAct Agent)

I chose **LangGraph** (built on LangChain) for its first-class support for stateful, multi-step agentic workflows. Specifically, I used `create_react_agent` from `langgraph.prebuilt`, which implements the **ReAct** (Reasoning + Acting) pattern:

1. The LLM receives the current state (conversation history + system prompt).
2. It reasons about what to do next and either calls a tool or produces a final answer.
3. The tool result is appended to the state and the LLM reasons again.
4. This loop continues until the task is complete.

This is a genuine agentic design: the LLM autonomously decides *which* tool to call, *when* to call it, and *what arguments* to pass — rather than following a hard-coded pipeline.

### Architecture Diagram

```
Human Task
    │
    ▼
┌─────────────────────────────────────────────────────┐
│  LangGraph ReAct Agent  (GPT-4o)                    │
│                                                     │
│  State: { messages: [...] }                         │
│                                                     │
│  ┌──────────┐   ┌───────────────────────────────┐  │
│  │  agent   │──▶│  tools (ToolNode)              │  │
│  │  (LLM)   │◀──│  • get_top_nasdaq_gainer       │  │
│  └──────────┘   │  • search_stock_by_keyword     │  │
│       │         │  • execute_analysis_code       │  │
│       │         │  • generate_chart_url          │  │
│       │         │  • send_email_report           │  │
│       │         └───────────────────────────────┘  │
│       ▼                                             │
│    END (AIMessage, no tool calls)                   │
└─────────────────────────────────────────────────────┘
```

The graph has two nodes — **agent** and **tools** — connected by a conditional edge: if the LLM response contains tool calls, control flows to the ToolNode; otherwise the graph ends.

---

## 2. How the Agent Plans and Executes the Task

### System Prompt Engineering

The system prompt is built dynamically at runtime via `_build_system_prompt()` in `agent/graph.py`, reading `ANALYSIS_DAYS` and `REPORT_MAX_ROWS` from `config.py`. This means the agent's instructions always reflect the current configuration without hardcoded values.

The prompt covers four steps plus two self-correction protocols, giving the agent a clear mandate while leaving it free to adapt when things go wrong.

### Information Flow

```
Step 1: get_top_nasdaq_gainer()
  → Returns: "Symbol: NVDA\nCompany: NVIDIA Corporation\n+5.23%\n..."
  → LLM extracts: symbol = "NVDA"
  [if error] search_stock_by_keyword(query=<company name>)
  → Returns: up to 5 matching tickers; LLM picks the best one

Step 2: execute_analysis_code(code="import yfinance as yf\n...")
  → LLM writes code referencing the resolved symbol "NVDA"
  → Subprocess executes it and captures stdout
  → Returns: N-day table, avg change, trend, price range
  [if error] LLM fixes the code and retries once

Step 3: generate_chart_url(labels=[...], prices=[...], symbol="NVDA")
  → LLM extracts date labels and closing prices from Step 2 output
  → Returns: QuickChart.io URL encoding a line chart of closing prices

Step 4: send_email_report(subject="...", body="...", chart_url="https://...")
  → LLM synthesises Step 1 + Step 2 outputs into a formatted report
  → Embeds the chart URL as an <img> tag in the HTML email part
  → Sends via SMTP; returns delivery confirmation
```

The agent implicitly passes information between steps through its **message history** — each tool result becomes part of the context the LLM uses when deciding the next action.

---

## 3. Dynamic Code Generation and Execution

This is the most distinctive agentic behaviour in the system. Rather than having a fixed analysis script, the LLM **writes novel Python code** tailored to the specific stock it just identified.

### How it works

1. After receiving the top-gainer result (e.g., `Symbol: NVDA`), the LLM composes a complete Python script that:
   - Imports `yfinance` and `pandas`
   - Calls `yf.Ticker("NVDA").history(period="Nd")` where N = `ANALYSIS_DAYS`
   - Computes daily % changes, average change, N-day trend
   - Prints a structured analysis table (capped at `REPORT_MAX_ROWS` rows)

2. This code string is passed to `execute_analysis_code`, which:
   - Writes it to a temporary `.py` file
   - Runs it via `subprocess.run([sys.executable, temp_file])`
   - Captures stdout and stderr
   - Returns the output (or a descriptive error message)

3. The subprocess runs in the **same Python environment** as the parent, so `yfinance` and `pandas` are available without installation.

### Why subprocess over `exec()`?

Using `subprocess` instead of Python's built-in `exec()` provides:
- **Process isolation**: a crash in the analysis code cannot corrupt the agent's state.
- **Stdout capture**: `subprocess.PIPE` cleanly captures all printed output.
- **Timeout enforcement**: `subprocess.run(..., timeout=60)` prevents runaway scripts.

---

## 4. Robustness & Adaptability

### Fallback Data Sources

`get_top_nasdaq_gainer` tries three data sources in order:

| Priority | Source | Description |
|----------|--------|-------------|
| 1 | `yf.screen("day_gainers")` | Primary: Yahoo Finance daily gainers screener |
| 2 | `yf.screen("most_actives")` | Secondary: most actively traded stocks |
| 3 | Per-ticker `fast_info` fetch | Last resort: curated list of 7 well-known NASDAQ tickers |

If a source returns no valid NASDAQ quotes (or raises an exception), the next source is tried automatically without surfacing intermediate errors to the agent.

### Data Validation

Every quote from any source passes through `_validate_quote()` before use:
- `symbol` must be non-empty
- `regularMarketPrice` must be a positive number
- `regularMarketChangePercent` must be numeric
- `regularMarketPreviousClose` must be a positive number

Invalid quotes are skipped and logged at `WARNING` level. The first fully valid quote is used.

### Rate-Limit Backoff

All Yahoo Finance network calls (`_fetch_screener`, `_fetch_ticker_info`) are decorated with a `tenacity` retry policy:
- **Attempts**: up to 3
- **Backoff**: exponential, 2s minimum, 30s maximum
- **Logging**: each retry sleep is logged at `WARNING` with the exception that triggered it

---

## 5. Configuration & Flexibility

Key parameters are exposed as environment variables in `config.py` and never hardcoded:

| Variable | Default | Effect |
|----------|---------|--------|
| `ANALYSIS_DAYS` | `5` | Number of trading days fetched and analysed |
| `REPORT_MAX_ROWS` | `10` | Maximum rows shown in the analysis table |
| `LLM_MODEL` | `gpt-4o` | OpenAI model used for the agent |
| `LLM_TEMPERATURE` | `0` | Sampling temperature (0 = deterministic) |

`_build_system_prompt()` reads these at agent-creation time and interpolates them into every relevant instruction in the prompt, so the LLM always writes analysis code that matches the configured window.

---

## 6. Richer Reporting — Chart Generation

`generate_chart_url` turns the closing-price series into a [QuickChart.io](https://quickchart.io) URL:

1. The LLM extracts date labels and closing prices from Step 2's output.
2. It calls `generate_chart_url(labels, prices, symbol)`.
3. The tool builds a Chart.js configuration (line chart, styled axes and title) and URL-encodes it into a single GET URL — no API key required.
4. `send_email_report` receives the URL as `chart_url` and embeds it as an `<img>` tag in the HTML email part.

The email is sent as `multipart/alternative`: HTML-capable clients render the chart inline; plain-text clients receive the full report unaffected. Body text is HTML-escaped before insertion to prevent injection.

---

## 7. Agent Self-Correction / Refinement

Two explicit correction protocols are built into the system prompt:

**Symbol Resolution** — triggered when `get_top_nasdaq_gainer` returns an error or an unrecognised symbol:
- The agent calls `search_stock_by_keyword(query=<company name>)` which uses `yf.Search` to find matching tickers.
- Results are ranked with NASDAQ-listed symbols first.
- The agent picks the best match and uses it for all subsequent steps.

**Code Execution Retry** — triggered when `execute_analysis_code` returns a traceback:
- The agent examines the error message, identifies the root cause, and produces a corrected version of the code.
- It re-runs the corrected code exactly once.
- If the second attempt also fails, the agent documents the failure in the email body and continues to Steps 3 and 4 with whatever data is available — ensuring a report is always sent.

---

## 8. Challenges and Solutions

| Challenge | Solution |
|-----------|----------|
| **Yahoo Finance screener outages / rate limits** | Three-tier fallback (day_gainers → most_actives → manual ticker list); tenacity exponential-backoff retries on every network call |
| **Invalid or incomplete quote data** | `_validate_quote()` checks all required numeric fields; invalid quotes are skipped rather than propagated |
| **Ambiguous or unexpected stock symbol** | `search_stock_by_keyword` tool added; self-correction protocol in prompt directs the agent to resolve the ticker before writing analysis code |
| **Analysis code bugs** | Explicit code-retry protocol: agent diagnoses the error, fixes the code, retries once, then gracefully degrades to reporting the failure |
| **Static analysis window** | `ANALYSIS_DAYS` / `REPORT_MAX_ROWS` env vars; system prompt built dynamically so LLM instructions always match config |
| **Plain-text email limits** | `multipart/alternative` email: HTML part includes chart `<img>`, plain-text part is the original body |
| **Chart service dependency** | QuickChart.io is open-source and self-hostable; the tool is isolated in `chart_tool.py` and easily swappable |
| **Multi-ticker yfinance `MultiIndex` DataFrames** | Detect `pd.MultiIndex` at runtime and select the `"Close"` level explicitly |
| **LLM forgetting the symbol** between steps | System prompt explicitly instructs the agent to extract and remember the symbol |
| **Gmail 2FA requirement** for SMTP | Documented App Password setup; error message includes the direct link to Google's App Password page |
| **Over-recursion** in the ReAct loop | `recursion_limit=30` in `main.py`; tools return descriptive error strings so the agent can self-correct rather than crash |

---

## 9. Error Handling and Reliability

Every tool is wrapped in a `try/except` hierarchy:

- **`get_top_nasdaq_gainer`**: three-source fallback with per-source exception handling; `tenacity` retries on network calls; `_validate_quote` guards against missing/malformed fields.
- **`search_stock_by_keyword`**: catches `yf.Search` failures; returns a structured result list or a human-readable error string.
- **`execute_analysis_code`**: handles `TimeoutExpired`, non-zero exit codes (reports stderr), and filesystem errors. The temporary file is always deleted in a `finally` block.
- **`generate_chart_url`**: validates list lengths and emptiness; truncates to 30 points to stay within URL length limits; returns an error string rather than raising.
- **`send_email_report`**: distinguishes `SMTPAuthenticationError`, `SMTPConnectError`, `socket.timeout`, and generic SMTP failures to give actionable remediation; HTML-escapes body text before embedding in the HTML part.
- **`main.py`**: validates LLM credentials at startup; catches `KeyboardInterrupt` cleanly; logs tracebacks for unexpected exceptions.

Since tools return strings (including error strings) rather than raising exceptions, the LLM can observe failures and decide how to proceed — keeping the agent robust without rigid retry logic at the orchestration level.

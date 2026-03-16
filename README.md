# NASDAQ Stock Analysis AI Agent

An autonomous AI agent built with **LangGraph** that identifies the day's top-performing NASDAQ stock, dynamically generates and executes a configurable-window analysis, and emails an HTML report with an embedded price chart — all driven by an LLM.

---

## Project Structure

```
sleekflow/
├── agent/
│   ├── __init__.py
│   └── graph.py          # LangGraph ReAct agent definition + system prompt
├── tools/
│   ├── __init__.py
│   ├── stock_data.py     # Tools: fetch top NASDAQ gainer + keyword symbol search
│   ├── code_executor.py  # Tool: execute dynamically generated Python code
│   ├── chart_tool.py     # Tool: generate QuickChart.io price-chart URL
│   └── email_tool.py     # Tool: send HTML report via SMTP
├── config.py             # Loads .env and exposes all settings
├── main.py               # Entry point with streaming progress display
├── requirements.txt
├── .env.example
├── README.md
└── REPORT.md
```

---

## Prerequisites

- **Python 3.10+**
- An **OpenAI API key** (GPT-4o recommended) or **Azure OpenAI** credentials
- A **Gmail account** with an App Password (for email delivery)

---

## Setup

### 1. Install dependencies

```bash
cd sleekflow
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

```env
# LLM — choose one block
OPENAI_API_KEY=sk-...

# Azure OpenAI (alternative)
# AZURE_OPENAI_API_KEY=...
# AZURE_OPENAI_ENDPOINT=https://....openai.azure.com/
# AZURE_OPENAI_DEPLOYMENT=gpt-4o
# AZURE_OPENAI_API_VERSION=2024-12-01-preview

# Email
EMAIL_SENDER=you@gmail.com
EMAIL_PASSWORD=xxxx xxxx xxxx xxxx   # Gmail App Password — see below
EMAIL_RECIPIENT=recipient@example.com

# Optional overrides (defaults shown)
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
LLM_MODEL=gpt-4o
LLM_TEMPERATURE=0

# Analysis configuration — change without touching any code
ANALYSIS_DAYS=5        # Number of trading days to analyse
REPORT_MAX_ROWS=10     # Maximum table rows shown in the report
```

#### Getting a Gmail App Password

1. Enable **2-Factor Authentication** on your Google account.
2. Visit [Google Account → Security → App Passwords](https://myaccount.google.com/apppasswords).
3. Create an App Password for **Mail / Other (custom name)**.
4. Paste the 16-character password as `EMAIL_PASSWORD` (spaces are fine).

> Other SMTP providers (Outlook, SendGrid, etc.) work by changing `SMTP_HOST`, `SMTP_PORT`, and credentials accordingly.

---

## Running the Agent

```bash
python main.py
```

To change the analysis window without editing any code:

```bash
ANALYSIS_DAYS=10 REPORT_MAX_ROWS=15 python main.py
```

The agent streams each step to the terminal in real time:

```
=================================================================
  NASDAQ STOCK ANALYSIS AGENT — Starting
=================================================================

[Agent → Tool] get_top_nasdaq_gainer
  Args: {}

[Tool Result ← get_top_nasdaq_gainer]
Top NASDAQ Gainer Today:
Symbol: NVDA
Company: NVIDIA Corporation
...

[Agent → Tool] execute_analysis_code
  Args: {'code': 'import yfinance as yf\nimport pandas as pd\n...'}

[Tool Result ← execute_analysis_code]
=== 5-Day Analysis: NVDA ===
...

[Agent → Tool] generate_chart_url
  Args: {'labels': [...], 'prices': [...], 'symbol': 'NVDA'}

[Tool Result ← generate_chart_url]
https://quickchart.io/chart?c=...

[Agent → Tool] send_email_report
  Args: {'subject': '...', 'body': '...', 'chart_url': 'https://...'}

[Tool Result ← send_email_report]
Report successfully sent to recipient@example.com
=================================================================
  AGENT COMPLETED
=================================================================
```

---

## How the Agent Works

| Step | Tool Called | What Happens |
|------|-------------|--------------|
| 1 | `get_top_nasdaq_gainer` | Queries the Yahoo Finance `day_gainers` screener for the top NASDAQ stock by % gain |
| *(if needed)* | `search_stock_by_keyword` | If Step 1 returns an error or ambiguous symbol, the agent resolves a valid ticker via keyword search |
| 2 | `execute_analysis_code` | LLM writes Python (yfinance + pandas) for the identified stock and runs it in an isolated subprocess |
| *(if needed)* | `execute_analysis_code` | If the code raises an error, the agent diagnoses it, fixes the code, and retries once |
| 3 | `generate_chart_url` | Encodes the closing-price series into a QuickChart.io URL for inline display in the email |
| 4 | `send_email_report` | LLM composes a formatted report and sends it via SMTP as a plain-text + HTML multipart email with the chart embedded |

---

## Features

### Robustness & Adaptability
- **Fallback data sources** — if the primary `day_gainers` screener fails or returns no valid NASDAQ quotes, the agent automatically falls back to the `most_actives` screener, then to a curated list of well-known NASDAQ tickers.
- **Data validation** — every quote is validated for required numeric fields (`price`, `previousClose`, `changePercent`) before being used. Invalid quotes are skipped with a warning.
- **Rate-limit backoff** — all Yahoo Finance network calls are wrapped with `tenacity` exponential-backoff retries (up to 3 attempts, 2s–30s delay) to handle transient errors and rate limits gracefully.

### Configuration & Flexibility
- `ANALYSIS_DAYS` and `REPORT_MAX_ROWS` are read from `.env` at startup — no code changes needed to adjust the analysis window or report detail level.
- The agent's system prompt is built dynamically at runtime, so it always reflects the current configuration.

### Richer Reporting
- A price-chart image is generated via [QuickChart.io](https://quickchart.io) (free, no API key required) and embedded in the HTML email.
- The email is sent as `multipart/alternative`: HTML clients display the chart inline; plain-text clients receive the full report without the image.

### Agent Self-Correction
- **Symbol resolution**: if `get_top_nasdaq_gainer` returns an unexpected result, the agent calls `search_stock_by_keyword` to resolve a valid ticker before proceeding.
- **Code retry**: if `execute_analysis_code` fails, the agent reads the error, patches the code, and retries once. If the retry also fails, the failure is documented in the email report.

---

## Notes

- **Market hours**: If the market is closed, yfinance returns the most recent completed trading session's data.
- **Code execution security**: Analysis code runs in a child subprocess. For a production deployment, replace the subprocess executor with a sandboxed environment (e.g., Docker, AWS Lambda).
- **QuickChart**: Chart images are rendered by the public QuickChart.io service. For a fully private deployment, self-host QuickChart or replace `generate_chart_url` with a local charting library.

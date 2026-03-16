import os
from dotenv import load_dotenv

load_dotenv()

# Standard OpenAI
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")

# Azure OpenAI
AZURE_OPENAI_API_KEY: str = os.getenv("AZURE_OPENAI_API_KEY", "")
AZURE_OPENAI_ENDPOINT: str = os.getenv("AZURE_OPENAI_ENDPOINT", "")
AZURE_OPENAI_DEPLOYMENT: str = os.getenv("AZURE_OPENAI_DEPLOYMENT", "")
AZURE_OPENAI_API_VERSION: str = os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview")

# Resolved flag — True when Azure credentials are present
USE_AZURE: bool = bool(AZURE_OPENAI_API_KEY and AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_DEPLOYMENT)

# Email
EMAIL_SENDER: str = os.getenv("EMAIL_SENDER", "")
EMAIL_PASSWORD: str = os.getenv("EMAIL_PASSWORD", "")
EMAIL_RECIPIENT: str = os.getenv("EMAIL_RECIPIENT", "")
SMTP_HOST: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))

# LLM
LLM_MODEL: str = os.getenv("LLM_MODEL", "gpt-4o")
LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0"))

# Analysis
# Number of trading days to include in the stock performance analysis.
# Override via ANALYSIS_DAYS env var (e.g. ANALYSIS_DAYS=10).
ANALYSIS_DAYS: int = int(os.getenv("ANALYSIS_DAYS", "5"))

# Maximum number of data rows to display in the report table.
# Override via REPORT_MAX_ROWS env var (e.g. REPORT_MAX_ROWS=20).
REPORT_MAX_ROWS: int = int(os.getenv("REPORT_MAX_ROWS", "10"))

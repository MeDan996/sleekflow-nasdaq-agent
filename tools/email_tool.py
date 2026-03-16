"""
tools/email_tool.py
-------------------
Tool that sends the final stock analysis report by email via SMTP.
Recipient and SMTP credentials are read from environment variables.
"""

import logging
import os
import smtplib
import socket
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from dotenv import load_dotenv
from langchain_core.tools import tool

load_dotenv()

logger = logging.getLogger(__name__)


def _get_email_config() -> dict[str, str | int]:
    return {
        "sender": os.getenv("EMAIL_SENDER", ""),
        "password": os.getenv("EMAIL_PASSWORD", ""),
        "recipient": os.getenv("EMAIL_RECIPIENT", ""),
        "host": os.getenv("SMTP_HOST", "smtp.gmail.com"),
        "port": int(os.getenv("SMTP_PORT", "587")),
    }


@tool
def send_email_report(subject: str, body: str, chart_url: str = "") -> str:
    """
    Sends a stock analysis report to the pre-configured email recipient via SMTP.

    The email is sent as multipart/alternative with a plain-text fallback and an
    HTML part. When chart_url is provided it is embedded as an <img> tag in the
    HTML part so email clients that render HTML will display the chart inline.

    The recipient address is controlled by the EMAIL_RECIPIENT environment variable
    and is not exposed to the agent for security reasons.

    Args:
        subject:   A concise, descriptive subject line for the email.
        body:      The full plain-text body of the report.
        chart_url: Optional QuickChart.io URL returned by generate_chart_url.
                   When supplied, the chart image is embedded in the HTML email.

    Returns:
        A success confirmation string, or a detailed error message if sending fails.
    """
    cfg = _get_email_config()

    if not all([cfg["sender"], cfg["password"], cfg["recipient"]]):
        return (
            "Error: Email configuration is incomplete. "
            "Please set EMAIL_SENDER, EMAIL_PASSWORD, and EMAIL_RECIPIENT in your .env file."
        )

    # Build HTML body — wrap plain text in <pre> for monospace alignment and
    # optionally append the chart image.
    escaped_body = (
        body.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
    )
    chart_section = ""
    if chart_url and chart_url.startswith("https://"):
        chart_section = (
            f'<p><img src="{chart_url}" alt="Price chart" '
            f'style="max-width:600px;height:auto;border:1px solid #ddd;"/></p>'
        )
    html_body = (
        "<html><body>"
        f"{chart_section}"
        f"<pre style='font-family:monospace;font-size:13px;'>{escaped_body}</pre>"
        "</body></html>"
    )

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = str(cfg["sender"])
        msg["To"] = str(cfg["recipient"])
        msg.attach(MIMEText(body, "plain"))
        msg.attach(MIMEText(html_body, "html"))

        with smtplib.SMTP(str(cfg["host"]), int(cfg["port"]), timeout=15) as smtp:
            smtp.ehlo()
            smtp.starttls()
            smtp.ehlo()
            smtp.login(str(cfg["sender"]), str(cfg["password"]))
            smtp.send_message(msg)

        logger.info("Email sent to %s", cfg["recipient"])
        return f"Report successfully sent to {cfg['recipient']} with subject: \"{subject}\""

    except smtplib.SMTPAuthenticationError:
        return (
            "Error: SMTP authentication failed. "
            "For Gmail: enable 2-Factor Authentication and generate an App Password at "
            "https://myaccount.google.com/apppasswords, then set it as EMAIL_PASSWORD."
        )
    except smtplib.SMTPConnectError:
        host, port = cfg["host"], cfg["port"]
        return f"Error: Could not connect to SMTP server {host}:{port}. Check SMTP_HOST and SMTP_PORT."
    except socket.timeout:
        host, port = cfg["host"], cfg["port"]
        return f"Error: Connection to SMTP server {host}:{port} timed out after 15 seconds."
    except smtplib.SMTPException as exc:
        return f"SMTP error while sending email: {exc}"
    except Exception as exc:
        logger.error("Unexpected error in send_email_report: %s", exc, exc_info=True)
        return f"Unexpected error sending email: {exc}"

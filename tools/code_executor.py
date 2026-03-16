"""
tools/code_executor.py
----------------------
Tool that executes dynamically generated Python code in an isolated subprocess.
The LLM uses this to run custom stock analysis code it has written.
"""

import logging
import os
import subprocess
import sys
import tempfile

from langchain_core.tools import tool

logger = logging.getLogger(__name__)

_EXECUTION_TIMEOUT_SECONDS = 60


@tool
def execute_analysis_code(code: str) -> str:
    """
    Executes a Python code string for stock analysis and returns the captured output.

    Use this tool to run data analysis scripts. The code should import yfinance,
    fetch historical stock data, compute analysis metrics, and print results to
    stdout. Imports like 'import yfinance as yf' and 'import pandas as pd' are
    available in the execution environment.

    Args:
        code: Valid Python source code. Must print all results to stdout so they
              can be captured and returned.

    Returns:
        The stdout from the executed code, or a descriptive error message if
        execution fails, times out, or raises an exception.
    """
    temp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8"
        ) as fh:
            fh.write(code)
            temp_path = fh.name

        logger.info("Executing analysis code (%d chars) at %s", len(code), temp_path)

        result = subprocess.run(
            [sys.executable, temp_path],
            capture_output=True,
            text=True,
            timeout=_EXECUTION_TIMEOUT_SECONDS,
            env={**os.environ},
        )

        stdout = result.stdout.strip()
        stderr = result.stderr.strip()

        if result.returncode != 0:
            msg = f"Code execution failed (exit code {result.returncode}).\nSTDERR:\n{stderr}"
            if stdout:
                msg += f"\nSTDOUT (partial):\n{stdout}"
            return msg

        if not stdout:
            return "Code executed successfully but produced no printed output."

        return stdout

    except subprocess.TimeoutExpired:
        return f"Error: Code execution timed out after {_EXECUTION_TIMEOUT_SECONDS} seconds."
    except Exception as exc:
        logger.error("Unexpected error in execute_analysis_code: %s", exc, exc_info=True)
        return f"Error executing analysis code: {exc}"
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)

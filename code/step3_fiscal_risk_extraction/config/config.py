from pathlib import Path


# ============================================================
# Project directory
# ============================================================

# This file is expected to be:
# Q:\DATA\FP\Staff Working Files\ASolovyeva\SFA\Salma\pilot\config\config.py
PROJECT_DIR = Path(__file__).resolve().parents[1]

API_DIR = PROJECT_DIR / "api"
CONFIG_DIR = PROJECT_DIR / "config"
PROCESSING_DIR = PROJECT_DIR / "processing"


# ============================================================
# Input data
# ============================================================

# TXT staff reports for all years.
REPORT_FOLDER = Path(
    r"C:\Users\asolovyeva\Desktop\PDF SFA all\text staff reports 1999-2026"
)


# ============================================================
# Output
# ============================================================

# Individual run folders will be created underneath STEP 3.
OUTPUT_FOLDER = Path(
    r"C:\Users\asolovyeva\Desktop\PDF SFA all\STEP 3"
)


# ============================================================
# Prompt
# ============================================================

PROMPT_FILE = PROJECT_DIR / "fiscal_risk_prompt6_1_revised.txt"


# ============================================================
# Authentication
# ============================================================

ENV_FILE = PROJECT_DIR / ".env"


# ============================================================
# API settings
# ============================================================

# Same model as prior fiscal-risk runs so the 2023 comparison
# isolates the prompt change.
MODEL = "gpt-6-luna"

MAX_API_ATTEMPTS = 6
INITIAL_RETRY_DELAY_SECONDS = 2.0
MAX_RETRY_DELAY_SECONDS = 60.0
API_TIMEOUT_SECONDS = 600

MAX_WORKERS = 1

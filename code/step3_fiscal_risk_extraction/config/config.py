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

# The SFA project folder (this package sits in <SFA>/code/step3_fiscal_risk_extraction/).
# The prompt, the .env file, the TXT staff reports and the output follow the project's own layout.
# code/0_run_step3_fiscal_risk.py sets these same values when it runs the package.
BASE_DIR = PROJECT_DIR.parents[1]


# ============================================================
# Input data
# ============================================================

# TXT staff reports for all years.
# (package original: C:\Users\asolovyeva\Desktop\PDF SFA all\text staff reports 1999-2026)
REPORT_FOLDER = BASE_DIR / "staff_reports" / "text staff reports 1999-2026_new"


# ============================================================
# Output
# ============================================================

# Individual run folders will be created underneath STEP 3.
# (package original: C:\Users\asolovyeva\Desktop\PDF SFA all\STEP 3)
OUTPUT_FOLDER = BASE_DIR / "output" / "step3_fiscal_risk"


# ============================================================
# Prompt
# ============================================================

# (package original: PROJECT_DIR / "fiscal_risk_prompt6_1_revised.txt"; same file, moved to prompt/)
PROMPT_FILE = BASE_DIR / "prompt" / "step3_fiscal_risk_prompt6_1_revised.txt"


# ============================================================
# Authentication
# ============================================================

# (package original: PROJECT_DIR / ".env") the project's one .env file; Step 3 reads BASE_URL from it, like Step 1
ENV_FILE = BASE_DIR / ".env"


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

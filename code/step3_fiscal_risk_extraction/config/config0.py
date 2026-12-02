from pathlib import Path


# ============================================================
# Project directories
# ============================================================

PROJECT_DIR = Path(
    r"Q:\DATA\FP\Staff Working Files\ASolovyeva\SFA\Salma\fiscalrisk"
)

MAIN_DIR = PROJECT_DIR / "main"
API_DIR = PROJECT_DIR / "api"
CONFIG_DIR = PROJECT_DIR / "config"
PROCESSING_DIR = PROJECT_DIR / "processing"
PROMPTS_DIR = PROJECT_DIR / "prompts"
DATA_DIR = PROJECT_DIR / "data"
LOGS_DIR = PROJECT_DIR / "logs"
TESTS_DIR = PROJECT_DIR / "tests"
ARCHIVE_DIR = PROJECT_DIR / "archive"


# ============================================================
# Input data
# ============================================================

# Staff reports are maintained outside this project.
REPORT_FOLDER = Path(
    r"Q:\DATA\FP\Staff Working Files\ASolovyeva\SFA"
    r"\staff_reports\text staff reports 1999-2026"
)


# ============================================================
# Project outputs
# ============================================================

OUTPUT_FOLDER = DATA_DIR / "output"


# ============================================================
# Prompt
# ============================================================

PROMPT_FILE = PROMPTS_DIR / "fiscal_risk_prompt5.txt"


# ============================================================
# Authentication
# ============================================================

ENV_FILE = PROJECT_DIR / ".env"


# ============================================================
# API settings
# ============================================================

MODEL = "gpt-6-luna"

MAX_API_ATTEMPTS = 6

INITIAL_RETRY_DELAY_SECONDS = 2.0

MAX_RETRY_DELAY_SECONDS = 60.0

API_TIMEOUT_SECONDS = 600

MAX_WORKERS = 1
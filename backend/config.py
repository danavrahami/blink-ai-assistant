"""Settings and paths. Values come from backend/.env; non-secret ones have defaults."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = BASE_DIR / "data"
SNAPSHOT_DIR = DATA_DIR / "snapshot"
SYNTHETIC_FILE = DATA_DIR / "synthetic_market_data.json"
DB_PATH = DATA_DIR / "monitoring.db"
HELP_FILE = BASE_DIR / "knowledge" / "blink_help.md"
# Evaluation cases added from the admin dashboard (Findings tab); loaded by eval/cases.py.
ADDED_CASES = BASE_DIR / "eval" / "added_cases.json"


@dataclass(frozen=True)
class Settings:
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    model: str = os.getenv("OPENAI_MODEL", "gpt-5.4-mini").strip()
    judge_model: str = os.getenv("JUDGE_MODEL", "gpt-5.4").strip()
    admin_code: str = os.getenv("ADMIN_CODE", "").strip()
    assistant_name: str = os.getenv("ASSISTANT_NAME", "Blinky").strip()
    # "live" tries Yahoo first; "snapshot" serves only recorded data (offline demo).
    market_data_mode: str = os.getenv("MARKET_DATA_MODE", "live").strip().lower()
    # Cost estimate for the admin dashboard (USD). Set to your OpenAI price list; these are placeholders.
    budget_usd: float = float(os.getenv("BUDGET_USD", "15"))
    price_input_per_m: float = float(os.getenv("PRICE_INPUT_PER_M", "0.75"))
    price_output_per_m: float = float(os.getenv("PRICE_OUTPUT_PER_M", "4.5"))
    price_per_search: float = float(os.getenv("PRICE_PER_SEARCH", "0.01"))
    prompt_version: str = "v12"
    max_tool_rounds: int = 5
    max_history_messages: int = 12

    def __post_init__(self) -> None:
        if self.market_data_mode not in ("live", "snapshot"):  # anything else would silently act as snapshot
            raise ValueError(f"MARKET_DATA_MODE must be 'live' or 'snapshot', not {self.market_data_mode!r}")


settings = Settings()

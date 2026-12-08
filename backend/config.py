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


@dataclass(frozen=True)
class Settings:
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "").strip()
    model: str = os.getenv("OPENAI_MODEL", "gpt-5.4-mini").strip()
    judge_model: str = os.getenv("JUDGE_MODEL", "gpt-5.4").strip()
    admin_code: str = os.getenv("ADMIN_CODE", "").strip()
    assistant_name: str = os.getenv("ASSISTANT_NAME", "Blinky").strip()
    # "live" tries Yahoo first; "snapshot" serves only recorded data (offline demo).
    market_data_mode: str = os.getenv("MARKET_DATA_MODE", "live").strip()
    # Cost estimate for the admin dashboard (USD). Set to your OpenAI price list; these are placeholders.
    budget_usd: float = float(os.getenv("BUDGET_USD", "15"))
    price_input_per_m: float = float(os.getenv("PRICE_INPUT_PER_M", "0.75"))
    price_output_per_m: float = float(os.getenv("PRICE_OUTPUT_PER_M", "4.5"))
    price_per_search: float = float(os.getenv("PRICE_PER_SEARCH", "0.01"))
    prompt_version: str = "v10"
    max_tool_rounds: int = 5
    max_history_messages: int = 12


settings = Settings()

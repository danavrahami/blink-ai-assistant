"""Blink help content: the summary file and the source URLs it cites."""
import re

from config import HELP_FILE

HELP_TEXT = HELP_FILE.read_text(encoding="utf-8")

_URL = re.compile(r"https?://[^\s)\]>\"']+")


def normalize_url(url: str) -> str:
    """Compare URLs without tracking params, trailing punctuation or trailing slash."""
    url = url.rstrip(".,;:")
    url = re.sub(r"[?&]utm_[^&#]*", "", url).rstrip("?&")
    return url.rstrip("/").lower()


def find_urls(text: str) -> list[str]:
    return [u.rstrip(".,;:") for u in _URL.findall(text)]


HELP_URLS = {normalize_url(u) for u in find_urls(HELP_TEXT)}

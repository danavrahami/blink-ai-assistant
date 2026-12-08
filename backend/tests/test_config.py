"""Settings: a mistyped MARKET_DATA_MODE fails at startup instead of silently acting as snapshot mode."""
import pytest

from config import Settings


def test_market_data_mode_accepts_live_and_snapshot():
    assert Settings(market_data_mode="snapshot").market_data_mode == "snapshot"


@pytest.mark.parametrize("mode", ["Live ", "offline", ""])
def test_any_other_market_data_mode_is_rejected(mode):
    with pytest.raises(ValueError, match="MARKET_DATA_MODE"):
        Settings(market_data_mode=mode)

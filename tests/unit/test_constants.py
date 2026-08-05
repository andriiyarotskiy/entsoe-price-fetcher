from src.adapters.entsoe.constants import EIC_CODES
from src.domain.markets import MARKETS


def test_every_registered_market_has_an_eic_code():
    # MARKETS (domain) and EIC_CODES (ENTSO-E adapter) are two separate
    # registries keyed by the same country code, with nothing enforcing
    # they stay in sync - this is the one place that's checked.
    assert set(MARKETS) <= set(EIC_CODES)

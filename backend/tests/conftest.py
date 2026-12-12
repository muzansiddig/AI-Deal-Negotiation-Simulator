import sys

import pytest


@pytest.fixture(autouse=True)
def _reset_rate_limiter_between_tests():
    """Keep production rate-limiting active while preventing cross-test window exhaustion."""
    yield
    main_mod = sys.modules.get("app.main")
    if main_mod is not None and hasattr(main_mod, "rate_limiter"):
        main_mod.rate_limiter.reset()

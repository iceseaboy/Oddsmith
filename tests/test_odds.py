import pytest
from oddsmith.odds import implied_prob, devig, clv, clv_pct, pnl


def test_implied_prob():
    assert implied_prob(2.0) == pytest.approx(0.5)
    assert implied_prob(4.0) == pytest.approx(0.25)


def test_devig_normalizes_to_one():
    p = devig({"H": 2.0, "D": 3.5, "A": 4.0})
    assert sum(p.values()) == pytest.approx(1.0)
    # raw H=.5, sum raw=.5+.2857+.25=1.03571 -> H=.4828
    assert p["H"] == pytest.approx(0.4828, abs=1e-3)


def test_clv_positive_when_beating_close():
    # advised 2.00 (implied .5), closing 1.90 (implied .5263) -> +
    assert clv(2.00, 1.90) == pytest.approx(0.5263 - 0.5, abs=1e-3)
    assert clv_pct(2.00, 1.90) == pytest.approx(2.00 / 1.90 - 1, abs=1e-6)


def test_pnl_flat_stake():
    assert pnl(True, 2.0, stake=1.0) == pytest.approx(1.0)
    assert pnl(False, 2.0, stake=1.0) == pytest.approx(-1.0)

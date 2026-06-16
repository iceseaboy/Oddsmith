from datetime import datetime
import pytest
from oddsmith.contracts import Recommendation, MatchResult
from oddsmith.backtest import settle, aggregate


def _rec(mid, pick, odds):
    return Recommendation(match_id=mid, created_at=datetime(2024, 1, 1),
                          pick=pick, model_prob=0.5, implied_prob=0.5, edge=0.0,
                          advised_odds=odds, stake=1.0)


def test_settle_computes_won_pnl_clv():
    rec = _rec("m1", "H", 2.0)
    res = MatchResult(match_id="m1", result="H",
                      closing_odds={"H": 1.9, "D": 3.6, "A": 4.2})
    [sb] = settle([rec], [res])
    assert sb.won is True
    assert sb.pnl == pytest.approx(1.0)
    assert sb.closing_odds == 1.9
    assert sb.clv == pytest.approx(1 / 1.9 - 1 / 2.0, abs=1e-6)
    assert sb.clv_pct == pytest.approx(2.0 / 1.9 - 1, abs=1e-6)


def test_settle_lost_bet():
    rec = _rec("m2", "H", 2.0)
    res = MatchResult(match_id="m2", result="A",
                      closing_odds={"H": 1.9, "D": 3.6, "A": 4.2})
    [sb] = settle([rec], [res])
    assert sb.won is False and sb.pnl == pytest.approx(-1.0)


def test_aggregate_metrics():
    recs = [_rec("m1", "H", 2.0), _rec("m2", "H", 2.0)]
    results = [
        MatchResult(match_id="m1", result="H",
                    closing_odds={"H": 1.9, "D": 3.6, "A": 4.2}),
        MatchResult(match_id="m2", result="A",
                    closing_odds={"H": 2.1, "D": 3.6, "A": 3.4}),
    ]
    agg = aggregate(settle(recs, results))
    assert agg["n_bets"] == 2
    assert agg["n_won"] == 1
    assert agg["hit_rate"] == pytest.approx(0.5)
    assert agg["total_pnl"] == pytest.approx(0.0)   # +1 与 -1
    assert agg["roi"] == pytest.approx(0.0)

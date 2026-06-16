from datetime import datetime
from oddsmith.contracts import Fixture, Recommendation
from oddsmith.report import render_advice, render_performance


def test_render_advice_contains_match_and_pick():
    fx = Fixture(match_id="m1", league="E0", home="Arsenal", away="Chelsea",
                 kickoff=datetime(2024, 1, 1, 12, 30), status="scheduled")
    rec = Recommendation(match_id="m1", created_at=datetime(2024, 1, 1, 9),
                         pick="H", model_prob=0.48, implied_prob=0.48, edge=0.0,
                         advised_odds=2.0, stake=1.0)
    md = render_advice([(fx, rec)])
    assert "Arsenal" in md and "Chelsea" in md
    assert "H" in md and "2.0" in md
    assert "EV" in md


def test_render_performance_shows_metrics():
    agg = {"n_bets": 10, "n_won": 5, "hit_rate": 0.5, "total_pnl": -0.3,
           "roi": -0.03, "mean_clv": 0.001, "mean_clv_pct": 0.002}
    md = render_performance(agg)
    assert "ROI" in md
    assert "10" in md          # n_bets
    assert "CLV" in md

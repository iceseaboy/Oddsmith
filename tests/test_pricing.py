from datetime import datetime
import pytest
from oddsmith.contracts import Fixture, MatchContext, MatchProb
from oddsmith.pricing import make_recommendations


def test_picks_favorite_with_zero_edge_placeholder():
    fx = Fixture(match_id="m1", league="E0", home="A", away="B",
                 kickoff=datetime(2024, 1, 1), status="scheduled")
    ctx = MatchContext(fixture=fx, odds={"H": 2.0, "D": 3.5, "A": 4.0})
    prob = MatchProb(match_id="m1", probs={"H": 0.4828, "D": 0.2759, "A": 0.2413})
    recs = make_recommendations([ctx], [prob], now=datetime(2024, 1, 1, 9))
    assert len(recs) == 1
    r = recs[0]
    assert r.pick == "H"                      # 最高概率
    assert r.advised_odds == 2.0
    assert r.edge == pytest.approx(0.0, abs=1e-3)  # 占位模型 edge≈0
    assert r.stake == 1.0
    assert r.status == "open"
    assert r.created_at == datetime(2024, 1, 1, 9)

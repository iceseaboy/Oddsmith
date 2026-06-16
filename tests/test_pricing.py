from datetime import datetime
import pytest
from oddsmith.contracts import Fixture, MatchContext, MatchProb
from oddsmith.pricing import make_recommendations


def _ctx(odds):
    fx = Fixture(match_id="m1", league="L", home="A", away="B",
                 kickoff=datetime(2024, 1, 1), status="scheduled")
    return MatchContext(fixture=fx, odds=odds)


def test_bets_positive_ev_outcome():
    # 模型给 H 0.6，赔率 2.0 → EV=0.6*2-1=0.2 > 0.05 → 下注 H
    ctx = _ctx({"H": 2.0, "D": 4.0, "A": 4.0})
    prob = MatchProb(match_id="m1", probs={"H": 0.6, "D": 0.2, "A": 0.2})
    [r] = make_recommendations([ctx], [prob], min_ev=0.05,
                               now=datetime(2024, 1, 1, 9))
    assert r.pick == "H"
    assert r.ev == pytest.approx(0.2)
    assert r.advised_odds == 2.0


def test_no_bet_when_no_value():
    # 各结果 EV 都 <= 阈值 → 不下注
    ctx = _ctx({"H": 1.5, "D": 4.0, "A": 6.0})
    prob = MatchProb(match_id="m1", probs={"H": 0.6, "D": 0.25, "A": 0.15})
    # EV_H=-0.1, EV_D=0.0, EV_A=-0.1 → 都 <= 0.05
    assert make_recommendations([ctx], [prob], min_ev=0.05) == []


def test_picks_highest_ev_among_outcomes():
    ctx = _ctx({"H": 2.0, "D": 3.0, "A": 5.0})
    # EV_H=0.5*2-1=0; EV_D=0.2*3-1=-0.4; EV_A=0.3*5-1=0.5 → 选 A
    prob = MatchProb(match_id="m1", probs={"H": 0.5, "D": 0.2, "A": 0.3})
    [r] = make_recommendations([ctx], [prob], min_ev=0.05)
    assert r.pick == "A"
    assert r.ev == pytest.approx(0.5)

from datetime import datetime
import pytest
from oddsmith.contracts import Fixture, MatchContext, FinishedMatch
from oddsmith.model import estimate


def _ctx(mid, home, away, kickoff):
    fx = Fixture(match_id=mid, league="L", home=home, away=away,
                 kickoff=kickoff, status="scheduled")
    return MatchContext(fixture=fx, odds={"H": 2.0, "D": 3.5, "A": 4.0})


def _fm(home, away, hg, ag, day):
    return FinishedMatch(date=datetime(2024, 1, day), home=home, away=away,
                         home_goals=hg, away_goals=ag)


def test_cold_start_skipped():
    ctx = _ctx("m", "A", "B", datetime(2024, 2, 1))
    hist = [_fm("A", "B", 1, 0, 1)]
    assert estimate([ctx], hist, min_history=4) == []


def test_walk_forward_no_lookahead():
    target = _ctx("m", "A", "B", datetime(2024, 1, 10))
    hist = [
        _fm("A", "B", 3, 0, 1), _fm("B", "A", 0, 2, 3),
        _fm("A", "B", 2, 1, 5), _fm("B", "A", 1, 1, 7),
        _fm("A", "B", 9, 0, 20),  # 未来场：若被用到会显著抬高 A 进攻
    ]
    [mp] = estimate([target], hist, min_history=3)
    probs_excl_future = mp.probs
    assert sum(probs_excl_future.values()) == pytest.approx(1.0)
    from oddsmith.model.poisson import fit, predict
    leaked = predict(fit(hist), "A", "B")  # 含未来场
    assert leaked["H"] > probs_excl_future["H"]


def test_returns_prob_when_enough_history():
    ctx = _ctx("m", "A", "B", datetime(2024, 1, 30))
    hist = [_fm("A", "B", 2, 1, d) for d in range(1, 6)] + \
           [_fm("B", "A", 1, 1, d) for d in range(6, 11)]
    [mp] = estimate([ctx], hist, min_history=4)
    assert mp.match_id == "m"
    assert sum(mp.probs.values()) == pytest.approx(1.0)

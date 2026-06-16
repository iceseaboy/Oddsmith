import pytest
from datetime import datetime
from pydantic import ValidationError
from oddsmith.contracts import Fixture, MatchContext, MatchProb


def test_fixture_minimal():
    f = Fixture(match_id="E0-x", league="E0", home="A", away="B",
                kickoff=datetime(2024, 1, 1), status="scheduled")
    assert f.season is None
    assert f.status == "scheduled"


def test_matchprob_must_sum_to_one():
    MatchProb(match_id="x", probs={"H": 0.5, "D": 0.3, "A": 0.2})  # ok
    with pytest.raises(ValidationError):
        MatchProb(match_id="x", probs={"H": 0.5, "D": 0.3, "A": 0.4})


def test_context_requires_three_outcomes():
    f = Fixture(match_id="x", league="E0", home="A", away="B",
                kickoff=None, status="scheduled")
    with pytest.raises(ValidationError):
        MatchContext(fixture=f, odds={"H": 2.0, "D": 3.0})  # 缺 A


def test_finished_match():
    from oddsmith.contracts import FinishedMatch
    fm = FinishedMatch(date=datetime(2024, 1, 1), home="A", away="B",
                       home_goals=2, away_goals=1)
    assert fm.home_goals == 2


def test_recommendation_ev_defaults_zero():
    from oddsmith.contracts import Recommendation
    r = Recommendation(match_id="m", created_at=datetime(2024, 1, 1), pick="H",
                       model_prob=0.5, implied_prob=0.5, edge=0.0,
                       advised_odds=2.0, stake=1.0)
    assert r.ev == 0.0

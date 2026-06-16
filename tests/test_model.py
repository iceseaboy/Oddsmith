from datetime import datetime
import pytest
from oddsmith.contracts import Fixture, MatchContext
from oddsmith.model import estimate


def test_estimate_equals_devig_of_odds():
    fx = Fixture(match_id="m1", league="E0", home="A", away="B",
                 kickoff=datetime(2024, 1, 1), status="scheduled")
    ctx = MatchContext(fixture=fx, odds={"H": 2.0, "D": 3.5, "A": 4.0})
    probs = estimate([ctx])
    assert len(probs) == 1
    p = probs[0]
    assert p.match_id == "m1"
    assert sum(p.probs.values()) == pytest.approx(1.0)
    assert p.probs["H"] == pytest.approx(0.4828, abs=1e-3)

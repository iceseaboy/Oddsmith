from datetime import datetime
from oddsmith.contracts import Fixture, MatchContext
from oddsmith.news import enrich_news


def test_enrich_news_passthrough():
    fx = Fixture(match_id="m1", league="E0", home="A", away="B",
                 kickoff=datetime(2024, 1, 1), status="scheduled")
    ctx = MatchContext(fixture=fx, odds={"H": 2.0, "D": 3.0, "A": 4.0})
    out = enrich_news([ctx])
    assert len(out) == 1
    assert out[0].odds == ctx.odds
    assert out[0].features == {}

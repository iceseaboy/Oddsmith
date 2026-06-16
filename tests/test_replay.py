from pathlib import Path
from oddsmith.sources.replay import ReplaySource

CSV = Path(__file__).parent / "fixtures" / "mini_E0.csv"


def _src():
    return ReplaySource(csv_path=CSV, league="E0", season="2324")


def test_fixtures_loaded():
    fxs = _src().fixtures()
    assert len(fxs) == 3
    f = fxs[0]
    assert f.home == "Arsenal" and f.away == "Chelsea"
    assert f.status == "finished"
    assert f.match_id == "E0-20230812-Arsenal-Chelsea"


def test_contexts_have_opening_odds_no_leak():
    ctxs = _src().contexts()
    c = next(c for c in ctxs if c.fixture.home == "Arsenal")
    assert c.odds == {"H": 2.00, "D": 3.50, "A": 4.00}  # 开盘价
    # 信息防火墙：MatchContext 不含 result/closing 字段
    assert not hasattr(c, "result")
    assert "closing" not in c.model_dump()


def test_results_have_outcome_and_closing():
    res = _src().results()
    r = next(r for r in res if r.match_id == "E0-20230812-Arsenal-Chelsea")
    assert r.result == "H"
    assert r.closing_odds == {"H": 1.90, "D": 3.60, "A": 4.20}  # 收盘价


def test_filter_by_match_ids():
    ids = ["E0-20230812-Arsenal-Chelsea"]
    assert len(_src().contexts(ids)) == 1
    assert len(_src().results(ids)) == 1


def test_finished_matches_have_goals():
    fms = _src().finished_matches()
    assert len(fms) == 3
    fm = next(f for f in fms if f.home == "Arsenal")
    assert fm.home_goals == 2 and fm.away_goals == 1
    assert fm.date.year == 2023

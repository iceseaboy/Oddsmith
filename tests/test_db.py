from datetime import datetime
from oddsmith.contracts import Fixture, Recommendation, SettledBet
from oddsmith import db


def _engine():
    e = db.make_engine("sqlite:///:memory:")
    db.init_db(e)
    return e


def test_upsert_fixtures_is_idempotent():
    e = _engine()
    f = Fixture(match_id="m1", league="E0", season="2324", home="A", away="B",
                kickoff=datetime(2024, 1, 1), status="scheduled")
    db.upsert_fixtures(e, [f])
    db.upsert_fixtures(e, [f.model_copy(update={"status": "finished"})])
    rows = db.list_fixtures(e)
    assert len(rows) == 1
    assert rows[0].status == "finished"


def test_insert_and_latest_open_rec():
    e = _engine()
    r1 = Recommendation(match_id="m1", created_at=datetime(2024, 1, 1, 10),
                        pick="H", model_prob=0.5, implied_prob=0.5, edge=0.0,
                        advised_odds=2.0, stake=1.0)
    r2 = r1.model_copy(update={"created_at": datetime(2024, 1, 1, 12),
                              "advised_odds": 2.1})
    db.insert_recommendation(e, r1)
    db.insert_recommendation(e, r2)
    latest = db.latest_open_recs(e)
    assert len(latest) == 1
    assert latest[0].advised_odds == 2.1  # 取最新快照


def test_mark_settled_updates_latest_open():
    e = _engine()
    r = Recommendation(match_id="m1", created_at=datetime(2024, 1, 1, 10),
                       pick="H", model_prob=0.5, implied_prob=0.5, edge=0.0,
                       advised_odds=2.0, stake=1.0)
    db.insert_recommendation(e, r)
    sb = SettledBet(match_id="m1", pick="H", advised_odds=2.0, closing_odds=1.9,
                    result="H", won=True, pnl=1.0, clv=0.026, clv_pct=0.052)
    db.mark_settled(e, sb)
    assert db.latest_open_recs(e) == []          # 不再有 open
    settled = db.settled_bets(e)
    assert len(settled) == 1 and settled[0].won is True


def test_recommendation_ev_roundtrip():
    e = _engine()
    r = Recommendation(match_id="m1", created_at=datetime(2024, 1, 1, 10),
                       pick="H", model_prob=0.6, implied_prob=0.5, edge=0.1,
                       ev=0.3, advised_odds=2.2, stake=1.0)
    db.insert_recommendation(e, r)
    [back] = db.latest_open_recs(e)
    assert back.ev == 0.3

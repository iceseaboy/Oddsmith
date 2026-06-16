from pathlib import Path
from oddsmith import db
from oddsmith.ingest import sync_fixtures
from oddsmith.sources.replay import ReplaySource

CSV = Path(__file__).parent / "fixtures" / "mini_E0.csv"


def test_sync_fixtures_upserts_and_is_idempotent():
    e = db.make_engine("sqlite:///:memory:"); db.init_db(e)
    src = ReplaySource(CSV, "E0", "2324")
    n1 = sync_fixtures(src, e)
    n2 = sync_fixtures(src, e)
    assert n1 == 3 and n2 == 3
    assert len(db.list_fixtures(e, season="2324")) == 3

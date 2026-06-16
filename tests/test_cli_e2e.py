from pathlib import Path
from typer.testing import CliRunner
from oddsmith.cli import app
from oddsmith import db

CSV = Path(__file__).parent / "fixtures" / "mini_E0.csv"
runner = CliRunner()


def _common(tmp_path):
    dburl = f"sqlite:///{tmp_path/'t.db'}"
    return ["--db", dburl, "--source", "replay", "--csv", str(CSV),
            "--league", "E0", "--season", "2324"]


def test_end_to_end(tmp_path):
    base = _common(tmp_path)
    out = tmp_path / "out"
    r1 = runner.invoke(app, ["fixtures", "sync", *base])
    assert r1.exit_code == 0, r1.output
    assert "3" in r1.output

    r2 = runner.invoke(app, ["advise", *base, "--out", str(out)])
    assert r2.exit_code == 0, r2.output
    assert (out / "advice.md").exists()

    r3 = runner.invoke(app, ["settle", *base])
    assert r3.exit_code == 0, r3.output

    r4 = runner.invoke(app, ["report", *base, "--out", str(out)])
    assert r4.exit_code == 0, r4.output
    perf = (out / "performance.md").read_text()
    assert "下注数: 3" in perf


def test_advise_single_match_appends_snapshot(tmp_path):
    base = _common(tmp_path)
    runner.invoke(app, ["fixtures", "sync", *base])
    mid = "E0-20230812-Arsenal-Chelsea"
    runner.invoke(app, ["advise", *base, "--match", mid, "--out", str(tmp_path)])
    r = runner.invoke(app, ["advise", *base, "--match", mid,
                            "--refresh-news", "--out", str(tmp_path)])
    assert r.exit_code == 0, r.output
    # 两次 advise 对同一场 append 两条快照
    eng = db.make_engine(f"sqlite:///{tmp_path/'t.db'}")
    recs = db.latest_open_recs(eng, [mid])
    assert len(recs) == 1   # latest 仍只返回最新一条

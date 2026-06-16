from pathlib import Path
from typer.testing import CliRunner
from oddsmith.cli import app

CSV = Path(__file__).parent / "fixtures" / "mini_E0.csv"
runner = CliRunner()


def _common(tmp_path):
    dburl = f"sqlite:///{tmp_path/'t.db'}"
    return ["--db", dburl, "--source", "replay", "--csv", str(CSV),
            "--league", "E0", "--season", "2324"]


def test_end_to_end_cold_start(tmp_path):
    base = _common(tmp_path)
    out = tmp_path / "out"
    assert runner.invoke(app, ["fixtures", "sync", *base]).exit_code == 0
    r2 = runner.invoke(app, ["advise", *base, "--out", str(out)])
    assert r2.exit_code == 0, r2.output
    assert "advised 0 matches" in r2.output      # 迷你 CSV 全冷启动
    r3 = runner.invoke(app, ["settle", *base])
    assert r3.exit_code == 0, r3.output
    r4 = runner.invoke(app, ["report", *base, "--out", str(out)])
    assert r4.exit_code == 0, r4.output
    assert "下注数: 0" in (out / "performance.md").read_text()

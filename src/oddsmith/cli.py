"""Oddsmith 薄 CLI（形态 A）。"""
from __future__ import annotations
from pathlib import Path
from typing import Optional
import typer
from oddsmith import db
from oddsmith.ingest import sync_fixtures
from oddsmith.news import enrich_news
from oddsmith.model import estimate
from oddsmith.pricing import make_recommendations
from oddsmith.backtest import settle as settle_fn, aggregate
from oddsmith.report import render_advice, render_performance
from oddsmith.sources.replay import ReplaySource

app = typer.Typer(help="Oddsmith 足球概率研究 Agent")
fixtures_app = typer.Typer(help="赛程发现/查看")
app.add_typer(fixtures_app, name="fixtures")


def _source(source: str, csv: Optional[str], league: str, season: Optional[str]):
    if source == "replay":
        if not csv:
            raise typer.BadParameter("replay 源需要 --csv")
        return ReplaySource(csv, league, season)
    raise typer.BadParameter(f"未知源: {source}（本期仅 replay）")


@fixtures_app.command("sync")
def fixtures_sync(
    db_url: str = typer.Option("sqlite:///data/oddsmith.db", "--db"),
    source: str = typer.Option("replay", "--source"),
    csv: Optional[str] = typer.Option(None, "--csv", help="replay 源 CSV 路径"),
    league: str = typer.Option(..., "--league"),
    season: Optional[str] = typer.Option(None, "--season"),
):
    eng = db.make_engine(db_url); db.init_db(eng)
    n = sync_fixtures(_source(source, csv, league, season), eng)
    typer.echo(f"synced {n} fixtures")


@fixtures_app.command("list")
def fixtures_list(
    db_url: str = typer.Option("sqlite:///data/oddsmith.db", "--db"),
    season: Optional[str] = typer.Option(None, "--season"),
):
    eng = db.make_engine(db_url); db.init_db(eng)
    for f in db.list_fixtures(eng, season):
        typer.echo(f"{f.match_id}  {f.home} vs {f.away}  [{f.status}]")


@app.command()
def advise(
    db_url: str = typer.Option("sqlite:///data/oddsmith.db", "--db"),
    source: str = typer.Option("replay", "--source"),
    csv: Optional[str] = typer.Option(None, "--csv"),
    league: str = typer.Option(..., "--league"),
    season: Optional[str] = typer.Option(None, "--season"),
    match: Optional[str] = typer.Option(None, "--match"),
    refresh_news: bool = typer.Option(False, "--refresh-news"),
    min_ev: float = typer.Option(0.05, "--min-ev"),
    min_history: int = typer.Option(4, "--min-history"),
    out: Path = typer.Option(Path("reports"), "--out"),
):
    if refresh_news:
        typer.echo("[news] 占位：真 LLM 资讯抽取尚未实现(M5)，流程照走")
    eng = db.make_engine(db_url); db.init_db(eng)
    src = _source(source, csv, league, season)
    ids = [match] if match else None
    contexts = enrich_news(src.contexts(ids))
    history = src.finished_matches()
    probs = estimate(contexts, history, min_history=min_history)
    recs = make_recommendations(contexts, probs, min_ev=min_ev)
    for rec in recs:
        db.insert_recommendation(eng, rec)
    fx_by_id = {c.fixture.match_id: c.fixture for c in contexts}
    md = render_advice([(fx_by_id[r.match_id], r) for r in recs])
    out.mkdir(parents=True, exist_ok=True)
    (out / "advice.md").write_text(md)
    typer.echo(f"advised {len(recs)} matches -> {out/'advice.md'}")


@app.command()
def settle(
    db_url: str = typer.Option("sqlite:///data/oddsmith.db", "--db"),
    source: str = typer.Option("replay", "--source"),
    csv: Optional[str] = typer.Option(None, "--csv"),
    league: str = typer.Option(..., "--league"),
    season: Optional[str] = typer.Option(None, "--season"),
    match: Optional[str] = typer.Option(None, "--match"),
):
    eng = db.make_engine(db_url); db.init_db(eng)
    src = _source(source, csv, league, season)
    ids = [match] if match else None
    open_recs = db.latest_open_recs(eng, ids)
    results = src.results([r.match_id for r in open_recs])
    settled = settle_fn(open_recs, results)
    for sb in settled:
        db.mark_settled(eng, sb)
    typer.echo(f"settled {len(settled)} bets")


@app.command()
def report(
    db_url: str = typer.Option("sqlite:///data/oddsmith.db", "--db"),
    source: str = typer.Option("replay", "--source"),
    csv: Optional[str] = typer.Option(None, "--csv"),
    league: str = typer.Option(..., "--league"),
    season: Optional[str] = typer.Option(None, "--season"),
    out: Path = typer.Option(Path("reports"), "--out"),
):
    eng = db.make_engine(db_url); db.init_db(eng)
    agg = aggregate(db.settled_bets(eng, season))
    md = render_performance(agg)
    out.mkdir(parents=True, exist_ok=True)
    (out / "performance.md").write_text(md)
    typer.echo(f"report -> {out/'performance.md'}")

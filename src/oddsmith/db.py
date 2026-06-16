from __future__ import annotations
from datetime import datetime, timezone
from sqlalchemy import (Column, DateTime, Float, Integer, MetaData, String,
                        Table, create_engine, insert, select, update)
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine
from oddsmith.contracts import Fixture, Recommendation, SettledBet

metadata = MetaData()

fixtures = Table(
    "fixtures", metadata,
    Column("match_id", String, primary_key=True),
    Column("league", String, nullable=False),
    Column("season", String),
    Column("home", String),
    Column("away", String),
    Column("kickoff", DateTime),
    Column("status", String, nullable=False),
)

recommendations = Table(
    "recommendations", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("match_id", String, nullable=False),
    Column("created_at", DateTime, nullable=False),
    Column("pick", String, nullable=False),
    Column("model_prob", Float, nullable=False),
    Column("implied_prob", Float, nullable=False),
    Column("edge", Float, nullable=False),
    Column("advised_odds", Float, nullable=False),
    Column("stake", Float, nullable=False),
    Column("status", String, nullable=False),
    Column("ev", Float),
    Column("closing_odds", Float),
    Column("result", String),
    Column("won", Integer),
    Column("pnl", Float),
    Column("clv", Float),
    Column("clv_pct", Float),
    Column("settled_at", DateTime),
)


def make_engine(url: str = "sqlite:///data/oddsmith.db") -> Engine:
    return create_engine(url, future=True)


def init_db(engine: Engine) -> None:
    metadata.create_all(engine)


def upsert_fixtures(engine: Engine, fxs: list[Fixture]) -> None:
    if not fxs:
        return
    rows = [f.model_dump() for f in fxs]
    stmt = sqlite_insert(fixtures).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["match_id"],
        set_={c: stmt.excluded[c]
              for c in ("league", "season", "home", "away", "kickoff", "status")},
    )
    with engine.begin() as conn:
        conn.execute(stmt)


def list_fixtures(engine: Engine, season: str | None = None) -> list[Fixture]:
    q = select(fixtures)
    if season is not None:
        q = q.where(fixtures.c.season == season)
    with engine.begin() as conn:
        return [Fixture(**dict(r._mapping)) for r in conn.execute(q)]


def insert_recommendation(engine: Engine, rec: Recommendation) -> None:
    with engine.begin() as conn:
        conn.execute(insert(recommendations).values(
            match_id=rec.match_id, created_at=rec.created_at, pick=rec.pick,
            model_prob=rec.model_prob, implied_prob=rec.implied_prob,
            edge=rec.edge, advised_odds=rec.advised_odds, stake=rec.stake,
            status=rec.status, ev=rec.ev))


def latest_open_recs(engine: Engine,
                     match_ids: list[str] | None = None) -> list[Recommendation]:
    q = select(recommendations).where(recommendations.c.status == "open")
    if match_ids is not None:
        q = q.where(recommendations.c.match_id.in_(match_ids))
    q = q.order_by(recommendations.c.created_at.asc())
    latest: dict[str, Recommendation] = {}
    with engine.begin() as conn:
        for r in conn.execute(q):
            m = r._mapping
            latest[m["match_id"]] = Recommendation(
                match_id=m["match_id"], created_at=m["created_at"], pick=m["pick"],
                model_prob=m["model_prob"], implied_prob=m["implied_prob"],
                edge=m["edge"], ev=m["ev"] if m["ev"] is not None else 0.0,
                advised_odds=m["advised_odds"], stake=m["stake"],
                status=m["status"])
    return list(latest.values())


def mark_settled(engine: Engine, sb: SettledBet) -> None:
    sub = (select(recommendations.c.id)
           .where(recommendations.c.match_id == sb.match_id,
                  recommendations.c.status == "open")
           .order_by(recommendations.c.created_at.desc()).limit(1))
    with engine.begin() as conn:
        rid = conn.execute(sub).scalar_one_or_none()
        if rid is None:
            return
        conn.execute(update(recommendations).where(recommendations.c.id == rid)
                     .values(status="settled", closing_odds=sb.closing_odds,
                             result=sb.result, won=int(sb.won), pnl=sb.pnl,
                             clv=sb.clv, clv_pct=sb.clv_pct,
                             settled_at=datetime.now(timezone.utc)))


def settled_bets(engine: Engine, season: str | None = None) -> list[SettledBet]:
    q = select(recommendations).where(recommendations.c.status == "settled")
    if season is not None:
        q = (q.join(fixtures, fixtures.c.match_id == recommendations.c.match_id)
             .where(fixtures.c.season == season))
    with engine.begin() as conn:
        out = []
        for r in conn.execute(q):
            m = r._mapping
            out.append(SettledBet(
                match_id=m["match_id"], pick=m["pick"],
                advised_odds=m["advised_odds"], closing_odds=m["closing_odds"],
                result=m["result"], won=bool(m["won"]), pnl=m["pnl"],
                clv=m["clv"], clv_pct=m["clv_pct"]))
        return out

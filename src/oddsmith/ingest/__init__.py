"""数据源接入：把 Source 发现的赛程 upsert 入库。"""
from __future__ import annotations
from sqlalchemy.engine import Engine
from oddsmith import db
from oddsmith.sources.base import Source


def sync_fixtures(source: Source, engine: Engine) -> int:
    """发现/刷新赛程并 upsert，返回处理的场次数。"""
    fxs = source.fixtures()
    db.upsert_fixtures(engine, fxs)
    return len(fxs)

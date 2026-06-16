# Oddsmith Walking Skeleton Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 端到端打通 Oddsmith 研究 Agent 的第一个纵向切片：从历史 CSV（回放）发现赛程 → 赛前出每场建议 → 赛后结算出 CLV/ROI。

**Architecture:** 确定性纯函数流水线 + 薄 CLI。两阶段（advise/settle）跨时间，建议落库。源适配器隔离数据来源（本期仅 replay，含信息防火墙防 lookahead）。占位模型复读市场以验证 CLV 机制本身。

**Tech Stack:** Python 3.11+，Pydantic v2（数据契约），SQLAlchemy 2.0 + SQLite（存储），pandas（CSV），httpx（下载），Typer（CLI），pytest（测试）。

参考 spec：`docs/superpowers/specs/2026-06-16-oddsmith-walking-skeleton-design.md`

---

## 文件结构

| 文件 | 职责 |
|---|---|
| `pyproject.toml`（改） | 依赖、dev 依赖、console script、pytest 配置 |
| `src/oddsmith/contracts.py`（建） | Pydantic 数据契约（第 4 节模型，外加 `Fixture.season`） |
| `src/oddsmith/odds.py`（建） | 纯赔率数学：implied/ devig / clv / clv_pct / pnl |
| `src/oddsmith/db.py`（建） | SQLAlchemy engine、表、init、upsert/insert/query 帮助函数 |
| `src/oddsmith/sources/base.py`（建） | `Source` 协议 |
| `src/oddsmith/sources/replay.py`（建） | `ReplaySource`（football-data CSV，信息防火墙） |
| `src/oddsmith/ingest/__init__.py`（改） | `sync_fixtures(source, engine)` |
| `src/oddsmith/news/__init__.py`（改） | `enrich_news(contexts)` 占位透传 |
| `src/oddsmith/model/__init__.py`（改） | `estimate(contexts)` 去 vig 占位模型 |
| `src/oddsmith/pricing/__init__.py`（改） | `make_recommendations(contexts, probs)` 选热门 |
| `src/oddsmith/backtest/__init__.py`（改） | `settle(recs, results)` + `aggregate(settled)` |
| `src/oddsmith/report/__init__.py`（改） | `render_advice(...)` + `render_performance(...)` Markdown |
| `src/oddsmith/cli.py`（建） | Typer：fixtures/advise/settle/report |
| `tests/fixtures/mini_E0.csv`（建） | 3 行迷你 CSV |
| `tests/test_*.py`（建） | 各模块单测 + 端到端 |

> **对 spec 的小补充**：`Fixture` 增加可选 `season: str | None`，并在 `fixtures` 表存 `season`，以支持 `--season` 过滤（spec 第 7/8 节命令依赖此过滤）。

---

## Task 1: 项目搭建与依赖

**Files:**
- Modify: `pyproject.toml`
- Create: `tests/__init__.py`（空）

- [ ] **Step 1: 改写 pyproject.toml 加入依赖与配置**

```toml
[project]
name = "oddsmith"
version = "0.1.0"
description = "AI 足球概率研究 Agent —— 从数据到带 CLV 的研究型投注建议"
readme = "README.md"
requires-python = ">=3.11"
dependencies = [
    "pydantic>=2.6",
    "sqlalchemy>=2.0",
    "pandas>=2.2",
    "httpx>=0.27",
    "typer>=0.12",
]

[project.optional-dependencies]
dev = ["pytest>=8.0"]

[project.scripts]
oddsmith = "oddsmith.cli:app"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/oddsmith"]

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
```

- [ ] **Step 2: 创建虚拟环境并安装**

Run:
```bash
cd /Users/mm/code/AI/betAgent/oddsmith
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```
Expected: 安装成功，无报错。

- [ ] **Step 3: 创建空 tests 包并验证 pytest 可运行**

Create `tests/__init__.py`（空文件）。

Run: `.venv/bin/pytest -q`
Expected: `no tests ran`（退出码 5，正常，说明 pytest 能跑）。

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml tests/__init__.py
git commit -m "chore(setup): 配置依赖、console script、pytest"
```

---

## Task 2: 数据契约 contracts.py

**Files:**
- Create: `src/oddsmith/contracts.py`
- Test: `tests/test_contracts.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_contracts.py
import pytest
from datetime import datetime
from pydantic import ValidationError
from oddsmith.contracts import Fixture, MatchContext, MatchProb

def test_fixture_minimal():
    f = Fixture(match_id="E0-x", league="E0", home="A", away="B",
                kickoff=datetime(2024, 1, 1), status="scheduled")
    assert f.season is None
    assert f.status == "scheduled"

def test_matchprob_must_sum_to_one():
    MatchProb(match_id="x", probs={"H": 0.5, "D": 0.3, "A": 0.2})  # ok
    with pytest.raises(ValidationError):
        MatchProb(match_id="x", probs={"H": 0.5, "D": 0.3, "A": 0.4})

def test_context_requires_three_outcomes():
    f = Fixture(match_id="x", league="E0", home="A", away="B",
                kickoff=None, status="scheduled")
    with pytest.raises(ValidationError):
        MatchContext(fixture=f, odds={"H": 2.0, "D": 3.0})  # 缺 A
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_contracts.py -q`
Expected: FAIL（`ModuleNotFoundError: oddsmith.contracts`）。

- [ ] **Step 3: 实现 contracts.py**

```python
# src/oddsmith/contracts.py
from __future__ import annotations
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, field_validator

Outcome = Literal["H", "D", "A"]
_OUTCOMES = ("H", "D", "A")


class Fixture(BaseModel):
    match_id: str
    league: str
    season: str | None = None
    home: str | None = None
    away: str | None = None
    kickoff: datetime | None = None
    status: Literal["scheduled", "finished"]


class MatchContext(BaseModel):
    fixture: Fixture
    odds: dict[Outcome, float]
    features: dict = {}

    @field_validator("odds")
    @classmethod
    def _all_outcomes(cls, v: dict) -> dict:
        if set(v) != set(_OUTCOMES):
            raise ValueError(f"odds must have exactly {_OUTCOMES}, got {set(v)}")
        return v


class MatchProb(BaseModel):
    match_id: str
    probs: dict[Outcome, float]

    @field_validator("probs")
    @classmethod
    def _sums_to_one(cls, v: dict) -> dict:
        if set(v) != set(_OUTCOMES):
            raise ValueError(f"probs must have exactly {_OUTCOMES}, got {set(v)}")
        if abs(sum(v.values()) - 1.0) > 1e-6:
            raise ValueError(f"probs must sum to 1, got {sum(v.values())}")
        return v


class Recommendation(BaseModel):
    match_id: str
    created_at: datetime
    pick: Outcome
    model_prob: float
    implied_prob: float
    edge: float
    advised_odds: float
    stake: float
    status: Literal["open", "settled"] = "open"


class MatchResult(BaseModel):
    match_id: str
    result: Outcome
    closing_odds: dict[Outcome, float]


class SettledBet(BaseModel):
    match_id: str
    pick: Outcome
    advised_odds: float
    closing_odds: float
    result: Outcome
    won: bool
    pnl: float
    clv: float
    clv_pct: float
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_contracts.py -q`
Expected: PASS（3 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/contracts.py tests/test_contracts.py
git commit -m "feat(contracts): 定义 Pydantic 数据契约"
```

---

## Task 3: 赔率数学 odds.py

**Files:**
- Create: `src/oddsmith/odds.py`
- Test: `tests/test_odds.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_odds.py
import pytest
from oddsmith.odds import implied_prob, devig, clv, clv_pct, pnl

def test_implied_prob():
    assert implied_prob(2.0) == pytest.approx(0.5)
    assert implied_prob(4.0) == pytest.approx(0.25)

def test_devig_normalizes_to_one():
    p = devig({"H": 2.0, "D": 3.5, "A": 4.0})
    assert sum(p.values()) == pytest.approx(1.0)
    # raw H=.5, sum raw=.5+.2857+.25=1.03571 -> H=.4828
    assert p["H"] == pytest.approx(0.4828, abs=1e-3)

def test_clv_positive_when_beating_close():
    # advised 2.00 (implied .5), closing 1.90 (implied .5263) -> +
    assert clv(2.00, 1.90) == pytest.approx(0.5263 - 0.5, abs=1e-3)
    assert clv_pct(2.00, 1.90) == pytest.approx(2.00 / 1.90 - 1, abs=1e-6)

def test_pnl_flat_stake():
    assert pnl(True, 2.0, stake=1.0) == pytest.approx(1.0)
    assert pnl(False, 2.0, stake=1.0) == pytest.approx(-1.0)
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_odds.py -q`
Expected: FAIL（`ModuleNotFoundError: oddsmith.odds`）。

- [ ] **Step 3: 实现 odds.py**

```python
# src/oddsmith/odds.py
"""纯赔率数学。不依赖项目其它模块，供 model/pricing/backtest 复用。"""
from __future__ import annotations
from oddsmith.contracts import Outcome


def implied_prob(decimal_odds: float) -> float:
    return 1.0 / decimal_odds


def devig(odds: dict[Outcome, float]) -> dict[Outcome, float]:
    """proportional 去 vig：raw=1/odds，归一到和=1。"""
    raw = {k: 1.0 / v for k, v in odds.items()}
    overround = sum(raw.values())
    return {k: v / overround for k, v in raw.items()}


def clv(advised_odds: float, closing_odds: float) -> float:
    """概率点：closing_implied - advised_implied，>0 即击败收盘线。"""
    return implied_prob(closing_odds) - implied_prob(advised_odds)


def clv_pct(advised_odds: float, closing_odds: float) -> float:
    """赔率比：advised/closing - 1。"""
    return advised_odds / closing_odds - 1.0


def pnl(won: bool, advised_odds: float, stake: float = 1.0) -> float:
    return stake * (advised_odds - 1.0) if won else -stake
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_odds.py -q`
Expected: PASS（4 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/odds.py tests/test_odds.py
git commit -m "feat(odds): 实现去 vig / CLV / pnl 纯数学"
```

---

## Task 4: 存储 db.py

**Files:**
- Create: `src/oddsmith/db.py`
- Test: `tests/test_db.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_db.py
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
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_db.py -q`
Expected: FAIL（`ModuleNotFoundError` 或属性缺失）。

- [ ] **Step 3: 实现 db.py**

```python
# src/oddsmith/db.py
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
            status=rec.status))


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
                edge=m["edge"], advised_odds=m["advised_odds"], stake=m["stake"],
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
    q = (select(recommendations)
         .where(recommendations.c.status == "settled"))
    if season is not None:
        q = q.join(fixtures, fixtures.c.match_id == recommendations.c.match_id)\
             .where(fixtures.c.season == season)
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
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_db.py -q`
Expected: PASS（3 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/db.py tests/test_db.py
git commit -m "feat(db): SQLite 表与 upsert/查询帮助函数"
```

---

## Task 5: 源适配器 base + replay

**Files:**
- Create: `src/oddsmith/sources/base.py`, `src/oddsmith/sources/replay.py`
- Create: `tests/fixtures/mini_E0.csv`
- Test: `tests/test_replay.py`

- [ ] **Step 1: 创建迷你 CSV fixture**

```csv
# tests/fixtures/mini_E0.csv
Div,Date,Time,HomeTeam,AwayTeam,FTHG,FTAG,FTR,B365H,B365D,B365A,B365CH,B365CD,B365CA
E0,12/08/2023,12:30,Arsenal,Chelsea,2,1,H,2.00,3.50,4.00,1.90,3.60,4.20
E0,12/08/2023,15:00,Liverpool,Everton,1,1,D,1.50,4.20,7.00,1.45,4.50,7.50
E0,13/08/2023,16:30,Spurs,Wolves,0,2,A,1.80,3.80,4.50,2.10,3.70,3.60
```

> 注意：写文件时去掉首行 `# tests/...` 注释，仅保留从 `Div,` 开始的内容。

- [ ] **Step 2: 写失败测试**

```python
# tests/test_replay.py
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
```

- [ ] **Step 3: 运行确认失败**

Run: `.venv/bin/pytest tests/test_replay.py -q`
Expected: FAIL（`ModuleNotFoundError: oddsmith.sources`）。

- [ ] **Step 4: 实现 base.py 与 replay.py**

```python
# src/oddsmith/sources/base.py
from __future__ import annotations
from typing import Protocol
from oddsmith.contracts import Fixture, MatchContext, MatchResult


class Source(Protocol):
    def fixtures(self) -> list[Fixture]: ...
    def contexts(self, match_ids: list[str] | None = None) -> list[MatchContext]: ...
    def results(self, match_ids: list[str] | None = None) -> list[MatchResult]: ...
```

```python
# src/oddsmith/sources/replay.py
"""回放源：读 football-data.co.uk 单季 CSV，劈成 建议时刻 / 结算时刻 两视图。

信息防火墙：contexts() 只读开盘赔率列，绝不读取 FTR / 收盘赔率列。
"""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
import pandas as pd
from oddsmith.contracts import Fixture, MatchContext, MatchResult

_OPEN = {"H": "B365H", "D": "B365D", "A": "B365A"}
_CLOSE = {"H": "B365CH", "D": "B365CD", "A": "B365CA"}
_REQUIRED = ["Date", "HomeTeam", "AwayTeam", "FTR",
             *_OPEN.values(), *_CLOSE.values()]


class ReplaySource:
    def __init__(self, csv_path: str | Path, league: str, season: str | None = None):
        self.league = league
        self.season = season
        self.df = pd.read_csv(csv_path)
        missing = [c for c in _REQUIRED if c not in self.df.columns]
        if missing:
            raise ValueError(
                f"CSV 缺少必需列 {missing}；请换用含收盘赔率(B365C*)的赛季")
        self.df = self.df.dropna(subset=_REQUIRED)

    def _match_id(self, row) -> str:
        d = pd.to_datetime(row["Date"], dayfirst=True).strftime("%Y%m%d")
        return f"{self.league}-{d}-{row['HomeTeam']}-{row['AwayTeam']}"

    def _kickoff(self, row) -> datetime:
        date = pd.to_datetime(row["Date"], dayfirst=True)
        if "Time" in self.df.columns and pd.notna(row.get("Time")):
            t = str(row["Time"])
            return pd.to_datetime(f"{date.date()} {t}").to_pydatetime()
        return date.to_pydatetime()

    def fixtures(self) -> list[Fixture]:
        out = []
        for _, row in self.df.iterrows():
            out.append(Fixture(
                match_id=self._match_id(row), league=self.league,
                season=self.season, home=row["HomeTeam"], away=row["AwayTeam"],
                kickoff=self._kickoff(row), status="finished"))
        return out

    def contexts(self, match_ids: list[str] | None = None) -> list[MatchContext]:
        out = []
        for _, row in self.df.iterrows():
            mid = self._match_id(row)
            if match_ids is not None and mid not in match_ids:
                continue
            fx = Fixture(match_id=mid, league=self.league, season=self.season,
                         home=row["HomeTeam"], away=row["AwayTeam"],
                         kickoff=self._kickoff(row), status="finished")
            odds = {k: float(row[col]) for k, col in _OPEN.items()}
            out.append(MatchContext(fixture=fx, odds=odds))
        return out

    def results(self, match_ids: list[str] | None = None) -> list[MatchResult]:
        out = []
        for _, row in self.df.iterrows():
            mid = self._match_id(row)
            if match_ids is not None and mid not in match_ids:
                continue
            out.append(MatchResult(
                match_id=mid, result=row["FTR"],
                closing_odds={k: float(row[col]) for k, col in _CLOSE.items()}))
        return out
```

Create `src/oddsmith/sources/__init__.py`（空）。

- [ ] **Step 5: 运行确认通过**

Run: `.venv/bin/pytest tests/test_replay.py -q`
Expected: PASS（4 passed）。

- [ ] **Step 6: Commit**

```bash
git add src/oddsmith/sources tests/test_replay.py tests/fixtures/mini_E0.csv
git commit -m "feat(sources): Source 协议与 ReplaySource(含信息防火墙)"
```

---

## Task 6: ingest.sync_fixtures

**Files:**
- Modify: `src/oddsmith/ingest/__init__.py`
- Test: `tests/test_ingest.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_ingest.py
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
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_ingest.py -q`
Expected: FAIL（`ImportError: cannot import name 'sync_fixtures'`）。

- [ ] **Step 3: 实现 sync_fixtures**

替换 `src/oddsmith/ingest/__init__.py` 内容（保留首行 docstring 再追加）：

```python
# src/oddsmith/ingest/__init__.py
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
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_ingest.py -q`
Expected: PASS（1 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/ingest/__init__.py tests/test_ingest.py
git commit -m "feat(ingest): sync_fixtures 赛程入库(幂等)"
```

---

## Task 7: news.enrich_news（占位）

**Files:**
- Modify: `src/oddsmith/news/__init__.py`
- Test: `tests/test_news.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_news.py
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
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_news.py -q`
Expected: FAIL（`ImportError: cannot import name 'enrich_news'`）。

- [ ] **Step 3: 实现 enrich_news**

```python
# src/oddsmith/news/__init__.py
"""新闻与伤停解析（占位）。本期原样透传，真 LLM 抽取留待 M5。"""
from __future__ import annotations
from oddsmith.contracts import MatchContext


def enrich_news(contexts: list[MatchContext]) -> list[MatchContext]:
    return contexts
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_news.py -q`
Expected: PASS（1 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/news/__init__.py tests/test_news.py
git commit -m "feat(news): enrich_news 占位透传"
```

---

## Task 8: model.estimate（占位）

**Files:**
- Modify: `src/oddsmith/model/__init__.py`
- Test: `tests/test_model.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_model.py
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
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_model.py -q`
Expected: FAIL（`ImportError`）。

- [ ] **Step 3: 实现 estimate**

```python
# src/oddsmith/model/__init__.py
"""概率模型（占位）：对建议时刻赔率去 vig 当作真实概率。

故 model_prob == implied_prob、edge == 0；真模型阶段替换本函数即可，管道不变。
"""
from __future__ import annotations
from oddsmith.contracts import MatchContext, MatchProb
from oddsmith.odds import devig


def estimate(contexts: list[MatchContext]) -> list[MatchProb]:
    return [MatchProb(match_id=c.fixture.match_id, probs=devig(c.odds))
            for c in contexts]
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_model.py -q`
Expected: PASS（1 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/model/__init__.py tests/test_model.py
git commit -m "feat(model): estimate 去 vig 占位模型"
```

---

## Task 9: pricing.make_recommendations

**Files:**
- Modify: `src/oddsmith/pricing/__init__.py`
- Test: `tests/test_pricing.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_pricing.py
from datetime import datetime
import pytest
from oddsmith.contracts import Fixture, MatchContext, MatchProb
from oddsmith.pricing import make_recommendations

def test_picks_favorite_with_zero_edge_placeholder():
    fx = Fixture(match_id="m1", league="E0", home="A", away="B",
                 kickoff=datetime(2024, 1, 1), status="scheduled")
    ctx = MatchContext(fixture=fx, odds={"H": 2.0, "D": 3.5, "A": 4.0})
    prob = MatchProb(match_id="m1", probs={"H": 0.4828, "D": 0.2759, "A": 0.2414})
    recs = make_recommendations([ctx], [prob], now=datetime(2024, 1, 1, 9))
    assert len(recs) == 1
    r = recs[0]
    assert r.pick == "H"                      # 最高概率
    assert r.advised_odds == 2.0
    assert r.edge == pytest.approx(0.0, abs=1e-3)  # 占位模型 edge≈0
    assert r.stake == 1.0
    assert r.status == "open"
    assert r.created_at == datetime(2024, 1, 1, 9)
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_pricing.py -q`
Expected: FAIL（`ImportError`）。

- [ ] **Step 3: 实现 make_recommendations**

```python
# src/oddsmith/pricing/__init__.py
"""赔率隐含概率对比 + 选注。

本期占位策略：选 model_prob 最高者(热门)下注，平注 1u。
真实版改为 edge > 阈值才下注。
"""
from __future__ import annotations
from datetime import datetime, timezone
from oddsmith.contracts import MatchContext, MatchProb, Recommendation
from oddsmith.odds import devig


def make_recommendations(contexts: list[MatchContext], probs: list[MatchProb],
                         now: datetime | None = None) -> list[Recommendation]:
    now = now or datetime.now(timezone.utc)
    ctx_by_id = {c.fixture.match_id: c for c in contexts}
    out = []
    for mp in probs:
        ctx = ctx_by_id[mp.match_id]
        pick = max(mp.probs, key=mp.probs.get)
        implied = devig(ctx.odds)[pick]
        out.append(Recommendation(
            match_id=mp.match_id, created_at=now, pick=pick,
            model_prob=mp.probs[pick], implied_prob=implied,
            edge=mp.probs[pick] - implied, advised_odds=ctx.odds[pick],
            stake=1.0, status="open"))
    return out
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_pricing.py -q`
Expected: PASS（1 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/pricing/__init__.py tests/test_pricing.py
git commit -m "feat(pricing): make_recommendations 选热门下注"
```

---

## Task 10: backtest.settle + aggregate

**Files:**
- Modify: `src/oddsmith/backtest/__init__.py`
- Test: `tests/test_backtest.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_backtest.py
from datetime import datetime
import pytest
from oddsmith.contracts import Recommendation, MatchResult
from oddsmith.backtest import settle, aggregate

def _rec(mid, pick, odds):
    return Recommendation(match_id=mid, created_at=datetime(2024, 1, 1),
                          pick=pick, model_prob=0.5, implied_prob=0.5, edge=0.0,
                          advised_odds=odds, stake=1.0)

def test_settle_computes_won_pnl_clv():
    rec = _rec("m1", "H", 2.0)
    res = MatchResult(match_id="m1", result="H",
                      closing_odds={"H": 1.9, "D": 3.6, "A": 4.2})
    [sb] = settle([rec], [res])
    assert sb.won is True
    assert sb.pnl == pytest.approx(1.0)
    assert sb.closing_odds == 1.9
    assert sb.clv == pytest.approx(1/1.9 - 1/2.0, abs=1e-6)
    assert sb.clv_pct == pytest.approx(2.0/1.9 - 1, abs=1e-6)

def test_settle_lost_bet():
    rec = _rec("m2", "H", 2.0)
    res = MatchResult(match_id="m2", result="A",
                      closing_odds={"H": 1.9, "D": 3.6, "A": 4.2})
    [sb] = settle([rec], [res])
    assert sb.won is False and sb.pnl == pytest.approx(-1.0)

def test_aggregate_metrics():
    recs = [_rec("m1", "H", 2.0), _rec("m2", "H", 2.0)]
    results = [
        MatchResult(match_id="m1", result="H",
                    closing_odds={"H": 1.9, "D": 3.6, "A": 4.2}),
        MatchResult(match_id="m2", result="A",
                    closing_odds={"H": 2.1, "D": 3.6, "A": 3.4}),
    ]
    agg = aggregate(settle(recs, results))
    assert agg["n_bets"] == 2
    assert agg["n_won"] == 1
    assert agg["hit_rate"] == pytest.approx(0.5)
    assert agg["total_pnl"] == pytest.approx(0.0)   # +1 与 -1
    assert agg["roi"] == pytest.approx(0.0)
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_backtest.py -q`
Expected: FAIL（`ImportError`）。

- [ ] **Step 3: 实现 settle + aggregate**

```python
# src/oddsmith/backtest/__init__.py
"""结算（settle）与聚合（aggregate）。

settle 为实盘/回放共用；对一整季历史聚合即回测。
"""
from __future__ import annotations
from oddsmith.contracts import Recommendation, MatchResult, SettledBet
from oddsmith.odds import clv, clv_pct, pnl


def settle(recs: list[Recommendation],
           results: list[MatchResult]) -> list[SettledBet]:
    res_by_id = {r.match_id: r for r in results}
    out = []
    for rec in recs:
        res = res_by_id.get(rec.match_id)
        if res is None:
            continue
        closing = res.closing_odds[rec.pick]
        won = res.result == rec.pick
        out.append(SettledBet(
            match_id=rec.match_id, pick=rec.pick, advised_odds=rec.advised_odds,
            closing_odds=closing, result=res.result, won=won,
            pnl=pnl(won, rec.advised_odds, rec.stake),
            clv=clv(rec.advised_odds, closing),
            clv_pct=clv_pct(rec.advised_odds, closing)))
    return out


def aggregate(settled: list[SettledBet]) -> dict:
    n = len(settled)
    if n == 0:
        return {"n_bets": 0, "n_won": 0, "hit_rate": 0.0, "total_pnl": 0.0,
                "roi": 0.0, "mean_clv": 0.0, "mean_clv_pct": 0.0}
    staked = sum(1.0 for _ in settled)  # 平注 1u
    total_pnl = sum(s.pnl for s in settled)
    n_won = sum(1 for s in settled if s.won)
    return {
        "n_bets": n,
        "n_won": n_won,
        "hit_rate": n_won / n,
        "total_pnl": total_pnl,
        "roi": total_pnl / staked,
        "mean_clv": sum(s.clv for s in settled) / n,
        "mean_clv_pct": sum(s.clv_pct for s in settled) / n,
    }
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_backtest.py -q`
Expected: PASS（3 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/backtest/__init__.py tests/test_backtest.py
git commit -m "feat(backtest): settle 与 aggregate(CLV/ROI/命中率)"
```

---

## Task 11: report 渲染

**Files:**
- Modify: `src/oddsmith/report/__init__.py`
- Test: `tests/test_report.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_report.py
from datetime import datetime
from oddsmith.contracts import Fixture, Recommendation
from oddsmith.report import render_advice, render_performance

def test_render_advice_contains_match_and_pick():
    fx = Fixture(match_id="m1", league="E0", home="Arsenal", away="Chelsea",
                 kickoff=datetime(2024, 1, 1, 12, 30), status="scheduled")
    rec = Recommendation(match_id="m1", created_at=datetime(2024, 1, 1, 9),
                         pick="H", model_prob=0.48, implied_prob=0.48, edge=0.0,
                         advised_odds=2.0, stake=1.0)
    md = render_advice([(fx, rec)])
    assert "Arsenal" in md and "Chelsea" in md
    assert "H" in md and "2.0" in md

def test_render_performance_shows_metrics():
    agg = {"n_bets": 10, "n_won": 5, "hit_rate": 0.5, "total_pnl": -0.3,
           "roi": -0.03, "mean_clv": 0.001, "mean_clv_pct": 0.002}
    md = render_performance(agg)
    assert "ROI" in md
    assert "10" in md          # n_bets
    assert "CLV" in md
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_report.py -q`
Expected: FAIL（`ImportError`）。

- [ ] **Step 3: 实现 render_advice + render_performance**

```python
# src/oddsmith/report/__init__.py
"""风险报告与研究型建议（Markdown）。不执行下注，仅供人工参考。"""
from __future__ import annotations
from oddsmith.contracts import Fixture, Recommendation

_PICK_LABEL = {"H": "主胜", "D": "平局", "A": "客胜"}


def render_advice(items: list[tuple[Fixture, Recommendation]]) -> str:
    lines = ["# Oddsmith 赛前建议", ""]
    for fx, rec in items:
        ko = fx.kickoff.strftime("%Y-%m-%d %H:%M") if fx.kickoff else "TBD"
        lines += [
            f"## {fx.home} vs {fx.away}",
            f"- 开球: {ko}",
            f"- 建议: **{_PICK_LABEL[rec.pick]}({rec.pick})** @ {rec.advised_odds}",
            f"- 模型概率: {rec.model_prob:.3f} | 市场隐含: {rec.implied_prob:.3f} "
            f"| edge: {rec.edge:+.3f}",
            f"- 注码: {rec.stake}u",
            "",
            "> 仅供研究参考，不构成投注建议。请遵守当地法律、理性投注。",
            "",
        ]
    return "\n".join(lines)


def render_performance(agg: dict) -> str:
    return "\n".join([
        "# Oddsmith 绩效报告",
        "",
        f"- 下注数: {agg['n_bets']}",
        f"- 命中: {agg['n_won']} (hit_rate {agg['hit_rate']:.1%})",
        f"- 总盈亏: {agg['total_pnl']:+.2f}u | ROI: {agg['roi']:+.2%}",
        f"- 平均 CLV: {agg['mean_clv']:+.4f} | 平均 CLV%: {agg['mean_clv_pct']:+.2%}",
        "",
        "> CLV 是验证模型 edge 的第一性指标；占位模型下应≈0。",
    ])
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_report.py -q`
Expected: PASS（2 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/report/__init__.py tests/test_report.py
git commit -m "feat(report): 建议卡与绩效报告 Markdown 渲染"
```

---

## Task 12: CLI 与端到端

**Files:**
- Create: `src/oddsmith/cli.py`
- Test: `tests/test_cli_e2e.py`

- [ ] **Step 1: 写失败的端到端测试**

```python
# tests/test_cli_e2e.py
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
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_cli_e2e.py -q`
Expected: FAIL（`ModuleNotFoundError: oddsmith.cli`）。

- [ ] **Step 3: 实现 cli.py**

```python
# src/oddsmith/cli.py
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

# —— 公共选项 ——
Db = typer.Option("sqlite:///data/oddsmith.db", "--db")
SourceOpt = typer.Option("replay", "--source")
Csv = typer.Option(None, "--csv", help="replay 源 CSV 路径")
League = typer.Option(..., "--league")
Season = typer.Option(None, "--season")


def _source(source: str, csv: Optional[str], league: str, season: Optional[str]):
    if source == "replay":
        if not csv:
            raise typer.BadParameter("replay 源需要 --csv")
        return ReplaySource(csv, league, season)
    raise typer.BadParameter(f"未知源: {source}（本期仅 replay）")


@fixtures_app.command("sync")
def fixtures_sync(db_url: str = Db, source: str = SourceOpt, csv: str = Csv,
                  league: str = League, season: str = Season):
    eng = db.make_engine(db_url); db.init_db(eng)
    n = sync_fixtures(_source(source, csv, league, season), eng)
    typer.echo(f"synced {n} fixtures")


@fixtures_app.command("list")
def fixtures_list(db_url: str = Db, season: str = Season):
    eng = db.make_engine(db_url); db.init_db(eng)
    for f in db.list_fixtures(eng, season):
        typer.echo(f"{f.match_id}  {f.home} vs {f.away}  [{f.status}]")


@app.command()
def advise(db_url: str = Db, source: str = SourceOpt, csv: str = Csv,
           league: str = League, season: str = Season,
           match: Optional[str] = typer.Option(None, "--match"),
           refresh_news: bool = typer.Option(False, "--refresh-news"),
           out: Path = typer.Option(Path("reports"), "--out")):
    if refresh_news:
        typer.echo("[news] 占位：真 LLM 资讯抽取尚未实现(M5)，流程照走")
    eng = db.make_engine(db_url); db.init_db(eng)
    src = _source(source, csv, league, season)
    ids = [match] if match else None
    contexts = enrich_news(src.contexts(ids))
    probs = estimate(contexts)
    recs = make_recommendations(contexts, probs)
    for rec in recs:
        db.insert_recommendation(eng, rec)
    fx_by_id = {c.fixture.match_id: c.fixture for c in contexts}
    md = render_advice([(fx_by_id[r.match_id], r) for r in recs])
    out.mkdir(parents=True, exist_ok=True)
    (out / "advice.md").write_text(md)
    typer.echo(f"advised {len(recs)} matches -> {out/'advice.md'}")


@app.command()
def settle(db_url: str = Db, source: str = SourceOpt, csv: str = Csv,
           league: str = League, season: str = Season,
           match: Optional[str] = typer.Option(None, "--match")):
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
def report(db_url: str = Db, source: str = SourceOpt, csv: str = Csv,
           league: str = League, season: str = Season,
           out: Path = typer.Option(Path("reports"), "--out")):
    eng = db.make_engine(db_url); db.init_db(eng)
    agg = aggregate(db.settled_bets(eng, season))
    md = render_performance(agg)
    out.mkdir(parents=True, exist_ok=True)
    (out / "performance.md").write_text(md)
    typer.echo(f"report -> {out/'performance.md'}")
```

> 注：`report`/`settle` 接受 `--source/--csv/--league` 仅为与其它命令保持统一参数（`report` 实际不用 source）；保持签名一致便于脚本复用。

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_cli_e2e.py -q`
Expected: PASS（2 passed）。

- [ ] **Step 5: 全量测试**

Run: `.venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: Commit**

```bash
git add src/oddsmith/cli.py tests/test_cli_e2e.py
git commit -m "feat(cli): fixtures/advise/settle/report 命令与端到端测试"
```

---

## Task 13: 真实数据冒烟（手动验证）

**Files:** 无（手动验证）

- [ ] **Step 1: 下载真实赛季 CSV 并跑全流程**

Run:
```bash
cd /Users/mm/code/AI/betAgent/oddsmith
mkdir -p data
curl -fsSL https://www.football-data.co.uk/mmz4281/2324/E0.csv -o data/E0_2324.csv
B="--db sqlite:///data/oddsmith.db --source replay --csv data/E0_2324.csv --league E0 --season 2324"
.venv/bin/oddsmith fixtures sync $B
.venv/bin/oddsmith advise $B --out reports
.venv/bin/oddsmith settle $B
.venv/bin/oddsmith report $B --out reports
```
Expected: 各步无报错；`reports/advice.md` 含全季每场建议；`reports/performance.md` 显示 `下注数: 380` 量级、`mean_clv` 量级很小（健全性检查：占位模型无系统性正 CLV）。

- [ ] **Step 2: 人工核对报告**

打开 `reports/performance.md`，确认 ROI 在 −vig 附近、mean_clv 接近 0（绝对值很小）。若 mean_clv 出现明显大的正值，说明流水线有 lookahead/计算错误，需排查。

- [ ] **Step 3: Commit（仅报告样例，data/ 已被 gitignore）**

```bash
git add reports/
git commit -m "chore(smoke): 真实 E0 2324 全流程冒烟报告样例"
```

---

## Self-Review

**Spec coverage（逐条核对）：**
- 两阶段 advise/settle → Task 9/10/12 ✓
- 回放 + 信息防火墙 → Task 5（`test_contexts_have_opening_odds_no_leak`）✓
- 动态赛程 Fixture + sync → Task 2/6 ✓
- 数据契约（含 `Fixture.season` 补充）→ Task 2 ✓
- 源适配器协议 → Task 5 ✓
- 占位 news/model/选热门 → Task 7/8/9 ✓
- 去 vig / CLV / pnl 数学 → Task 3 ✓
- CLI 七条命令（fixtures sync/list、advise[--match/--refresh-news]、settle、report）→ Task 12 ✓
- SQLite schema（fixtures、recommendations，append 快照、settle 回填）→ Task 4 ✓
- 错误处理（缺列 fail-fast、upsert 幂等、防火墙）→ Task 5/4/6 ✓
- 测试（单测 + 端到端）→ 各 Task + Task 12 ✓
- 成功标准 1–6 → Task 6/9/12/10/全量测试/Task 13 ✓

**Placeholder scan：** 无 TBD/TODO；占位实现均为有意为之且有完整代码与测试。

**Type consistency：** `match_id`/`Outcome`/`Recommendation`/`SettledBet`/`MatchContext.fixture` 字段在各 Task 间一致；`make_engine(url)` 全程用 URL 字符串；`settle`/`aggregate`/`render_*` 签名与调用方一致。

---

## Execution Handoff

见会话中执行选择。

# M2 真 Poisson 模型 + Value 押注 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 用独立 Poisson 概率模型（walk-forward 无泄漏）替换占位模型，并把选注从"押热门"改为"押 +EV value"。

**Architecture:** 比率法 Poisson（历史进球→球队攻防比率→比分矩阵→1X2）；每场只用其 kickoff 之前的赛果拟合；pricing 仅在 `model_prob×赔率−1 > 阈值` 时下注。

**Tech Stack:** 纯 Python（math stdlib），复用既有 Pydantic / SQLAlchemy / Typer / pandas。**零新依赖。**

参考 spec：`docs/superpowers/specs/2026-06-16-real-poisson-model-design.md`

---

## 文件结构

| 文件 | 改动 |
|---|---|
| `src/oddsmith/contracts.py` | +`FinishedMatch`；`Recommendation` +`ev: float = 0.0` |
| `src/oddsmith/db.py` | `recommendations` +`ev` 列；insert/latest 带 ev |
| `src/oddsmith/sources/base.py` | `Source` +`finished_matches()` |
| `src/oddsmith/sources/replay.py` | +`finished_matches()`（读 FTHG/FTAG）|
| `src/oddsmith/model/poisson.py`（建） | `poisson_pmf` / `fit` / `predict` / `PoissonParams` |
| `src/oddsmith/model/__init__.py` | `estimate` 升级为 walk-forward + 冷启动 |
| `src/oddsmith/pricing/__init__.py` | EV 选注 |
| `src/oddsmith/report/__init__.py` | 建议卡显示 EV |
| `src/oddsmith/cli.py` | `advise` 传 history + `--min-ev`/`--min-history` |
| `tests/test_model.py` | **重写**（旧断言 estimate==devig 已失效）|
| `tests/test_pricing.py` | **重写**（旧断言押热门已失效）|
| `tests/test_poisson.py`（建） | fit/predict/pmf |
| `tests/test_replay.py` | +finished_matches 测试 |
| `tests/test_db.py` | +ev 往返断言 |
| `tests/test_cli_e2e.py` | 适配 M2（迷你 CSV 全冷启动→0 注，确定性）|

---

## Task 1: contracts 增 FinishedMatch + Recommendation.ev

**Files:**
- Modify: `src/oddsmith/contracts.py`
- Test: `tests/test_contracts.py`

- [ ] **Step 1: 追加失败测试**

在 `tests/test_contracts.py` 末尾追加：

```python
def test_finished_match():
    from datetime import datetime
    from oddsmith.contracts import FinishedMatch
    fm = FinishedMatch(date=datetime(2024, 1, 1), home="A", away="B",
                       home_goals=2, away_goals=1)
    assert fm.home_goals == 2


def test_recommendation_ev_defaults_zero():
    from datetime import datetime
    from oddsmith.contracts import Recommendation
    r = Recommendation(match_id="m", created_at=datetime(2024, 1, 1), pick="H",
                       model_prob=0.5, implied_prob=0.5, edge=0.0,
                       advised_odds=2.0, stake=1.0)
    assert r.ev == 0.0
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_contracts.py -q`
Expected: FAIL（`ImportError: cannot import name 'FinishedMatch'`）。

- [ ] **Step 3: 实现**

在 `src/oddsmith/contracts.py`，给 `Recommendation` 增加 `ev` 字段（放在 `edge` 后）：

```python
    edge: float
    ev: float = 0.0
```

并在文件末尾追加新模型：

```python
class FinishedMatch(BaseModel):
    date: datetime
    home: str
    away: str
    home_goals: int
    away_goals: int
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_contracts.py -q`
Expected: PASS（5 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/contracts.py tests/test_contracts.py
git commit -m "feat(contracts): 增 FinishedMatch 与 Recommendation.ev"
```

---

## Task 2: db 增 ev 列

**Files:**
- Modify: `src/oddsmith/db.py`
- Test: `tests/test_db.py`

- [ ] **Step 1: 追加失败测试**

在 `tests/test_db.py` 末尾追加：

```python
def test_recommendation_ev_roundtrip():
    e = _engine()
    r = Recommendation(match_id="m1", created_at=datetime(2024, 1, 1, 10),
                       pick="H", model_prob=0.6, implied_prob=0.5, edge=0.1,
                       ev=0.3, advised_odds=2.2, stake=1.0)
    db.insert_recommendation(e, r)
    [back] = db.latest_open_recs(e)
    assert back.ev == 0.3
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_db.py::test_recommendation_ev_roundtrip -q`
Expected: FAIL（`back.ev` 为 0.0，不等于 0.3）。

- [ ] **Step 3: 实现**

3a. 在 `recommendations` 表定义里，`status` 列之后、`closing_odds` 之前加一列：

```python
    Column("status", String, nullable=False),
    Column("ev", Float),
    Column("closing_odds", Float),
```

3b. `insert_recommendation` 的 `.values(...)` 增加 `ev=rec.ev`：

```python
            advised_odds=rec.advised_odds, stake=rec.stake,
            status=rec.status, ev=rec.ev))
```

3c. `latest_open_recs` 重建 Recommendation 时带上 ev：

```python
            latest[m["match_id"]] = Recommendation(
                match_id=m["match_id"], created_at=m["created_at"], pick=m["pick"],
                model_prob=m["model_prob"], implied_prob=m["implied_prob"],
                edge=m["edge"], ev=m["ev"] if m["ev"] is not None else 0.0,
                advised_odds=m["advised_odds"], stake=m["stake"],
                status=m["status"])
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_db.py -q`
Expected: PASS（4 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/db.py tests/test_db.py
git commit -m "feat(db): recommendations 增 ev 列与往返"
```

---

## Task 3: ReplaySource.finished_matches

**Files:**
- Modify: `src/oddsmith/sources/base.py`, `src/oddsmith/sources/replay.py`
- Test: `tests/test_replay.py`

- [ ] **Step 1: 追加失败测试**

在 `tests/test_replay.py` 末尾追加：

```python
def test_finished_matches_have_goals():
    fms = _src().finished_matches()
    assert len(fms) == 3
    fm = next(f for f in fms if f.home == "Arsenal")
    assert fm.home_goals == 2 and fm.away_goals == 1
    assert fm.date.year == 2023
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_replay.py::test_finished_matches_have_goals -q`
Expected: FAIL（`AttributeError: 'ReplaySource' object has no attribute 'finished_matches'`）。

- [ ] **Step 3: 实现**

3a. `src/oddsmith/sources/base.py` 增加协议方法与 import：

```python
from oddsmith.contracts import Fixture, MatchContext, MatchResult, FinishedMatch


class Source(Protocol):
    def fixtures(self) -> list[Fixture]: ...
    def contexts(self, match_ids: list[str] | None = None) -> list[MatchContext]: ...
    def results(self, match_ids: list[str] | None = None) -> list[MatchResult]: ...
    def finished_matches(self) -> list[FinishedMatch]: ...
```

3b. `src/oddsmith/sources/replay.py` 顶部 import 增加 `FinishedMatch`，并在 `_REQUIRED` 末尾追加进球列，再加方法。

import 行改为：
```python
from oddsmith.contracts import Fixture, MatchContext, MatchResult, FinishedMatch
```

`_REQUIRED` 改为（加入 FTHG/FTAG）：
```python
_REQUIRED = ["Date", "HomeTeam", "AwayTeam", "FTR", "FTHG", "FTAG",
             *_OPEN.values(), *_CLOSE.values()]
```

在类末尾追加方法：
```python
    def finished_matches(self) -> list[FinishedMatch]:
        out = []
        for _, row in self.df.iterrows():
            out.append(FinishedMatch(
                date=self._kickoff(row), home=row["HomeTeam"], away=row["AwayTeam"],
                home_goals=int(row["FTHG"]), away_goals=int(row["FTAG"])))
        return out
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_replay.py -q`
Expected: PASS（5 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/sources tests/test_replay.py
git commit -m "feat(sources): finished_matches 暴露历史进球(训练用)"
```

---

## Task 4: model/poisson.py

**Files:**
- Create: `src/oddsmith/model/poisson.py`
- Test: `tests/test_poisson.py`

- [ ] **Step 1: 写失败测试**

```python
# tests/test_poisson.py
from datetime import datetime
import math
import pytest
from oddsmith.contracts import FinishedMatch
from oddsmith.model.poisson import poisson_pmf, fit, predict


def _fm(home, away, hg, ag, day=1):
    return FinishedMatch(date=datetime(2024, 1, day), home=home, away=away,
                         home_goals=hg, away_goals=ag)


def test_poisson_pmf():
    assert poisson_pmf(0, 1.0) == pytest.approx(math.exp(-1.0))
    assert poisson_pmf(2, 2.0) == pytest.approx(math.exp(-2.0) * 4 / 2)


def test_fit_ranks_strong_attack_higher():
    # Strong 进球多、失球少；Weak 反之
    hist = [
        _fm("Strong", "Weak", 3, 0, 1),
        _fm("Weak", "Strong", 0, 3, 2),
        _fm("Strong", "Mid", 2, 1, 3),
        _fm("Mid", "Weak", 2, 0, 4),
    ]
    p = fit(hist)
    assert p.att["Strong"] > p.att["Weak"]
    assert p.deff["Weak"] > p.deff["Strong"]  # 失球多→def 值高


def test_predict_strong_beats_weak_and_sums_one():
    hist = [
        _fm("Strong", "Weak", 3, 0, 1),
        _fm("Weak", "Strong", 0, 3, 2),
        _fm("Strong", "Weak", 4, 1, 3),
        _fm("Weak", "Strong", 1, 2, 4),
    ]
    p = fit(hist)
    probs = predict(p, "Strong", "Weak")
    assert sum(probs.values()) == pytest.approx(1.0)
    assert probs["H"] > probs["A"]
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_poisson.py -q`
Expected: FAIL（`ModuleNotFoundError: oddsmith.model.poisson`）。

- [ ] **Step 3: 实现**

```python
# src/oddsmith/model/poisson.py
"""比率法 Poisson 进球模型：历史进球 → 攻防比率 → 比分矩阵 → 1X2。"""
from __future__ import annotations
import math
from dataclasses import dataclass
from oddsmith.contracts import Outcome, FinishedMatch


def poisson_pmf(k: int, lam: float) -> float:
    return math.exp(-lam) * lam ** k / math.factorial(k)


@dataclass
class PoissonParams:
    lg_home: float
    lg_away: float
    lg_avg: float
    att: dict[str, float]
    deff: dict[str, float]


def fit(history: list[FinishedMatch]) -> PoissonParams:
    n = len(history)
    total_home = sum(h.home_goals for h in history)
    total_away = sum(h.away_goals for h in history)
    lg_home = total_home / n
    lg_away = total_away / n
    lg_avg = (total_home + total_away) / (2 * n)
    scored: dict[str, list[int]] = {}
    conceded: dict[str, list[int]] = {}
    for h in history:
        scored.setdefault(h.home, []).append(h.home_goals)
        conceded.setdefault(h.home, []).append(h.away_goals)
        scored.setdefault(h.away, []).append(h.away_goals)
        conceded.setdefault(h.away, []).append(h.home_goals)
    att = {t: (sum(v) / len(v)) / lg_avg for t, v in scored.items()}
    deff = {t: (sum(v) / len(v)) / lg_avg for t, v in conceded.items()}
    return PoissonParams(lg_home, lg_away, lg_avg, att, deff)


def predict(params: PoissonParams, home: str, away: str,
            max_goals: int = 10) -> dict[Outcome, float]:
    lam_home = params.att[home] * params.deff[away] * params.lg_home
    lam_away = params.att[away] * params.deff[home] * params.lg_away
    ph = [poisson_pmf(i, lam_home) for i in range(max_goals + 1)]
    pa = [poisson_pmf(j, lam_away) for j in range(max_goals + 1)]
    h = d = a = 0.0
    for i in range(max_goals + 1):
        for j in range(max_goals + 1):
            p = ph[i] * pa[j]
            if i > j:
                h += p
            elif i == j:
                d += p
            else:
                a += p
    total = h + d + a
    return {"H": h / total, "D": d / total, "A": a / total}
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_poisson.py -q`
Expected: PASS（3 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/model/poisson.py tests/test_poisson.py
git commit -m "feat(model): 比率法 Poisson 拟合与预测"
```

---

## Task 5: estimate 升级为 walk-forward + 冷启动

**Files:**
- Modify: `src/oddsmith/model/__init__.py`
- Test: `tests/test_model.py`（整文件重写）

- [ ] **Step 1: 重写 test_model.py**

```python
# tests/test_model.py
from datetime import datetime
import pytest
from oddsmith.contracts import Fixture, MatchContext, FinishedMatch
from oddsmith.model import estimate


def _ctx(mid, home, away, kickoff):
    fx = Fixture(match_id=mid, league="L", home=home, away=away,
                 kickoff=kickoff, status="scheduled")
    return MatchContext(fixture=fx, odds={"H": 2.0, "D": 3.5, "A": 4.0})


def _fm(home, away, hg, ag, day):
    return FinishedMatch(date=datetime(2024, 1, day), home=home, away=away,
                         home_goals=hg, away_goals=ag)


def test_cold_start_skipped():
    # 历史不足 min_history → 跳过
    ctx = _ctx("m", "A", "B", datetime(2024, 2, 1))
    hist = [_fm("A", "B", 1, 0, 1)]
    assert estimate([ctx], hist, min_history=4) == []


def test_walk_forward_no_lookahead():
    # 目标场 kickoff = 1/10；只有 1/1..1/9 的历史可用，1/20 的不能泄漏
    target = _ctx("m", "A", "B", datetime(2024, 1, 10))
    hist = [
        _fm("A", "B", 3, 0, 1), _fm("B", "A", 0, 2, 3),
        _fm("A", "B", 2, 1, 5), _fm("B", "A", 1, 1, 7),
        _fm("A", "B", 9, 0, 20),  # 未来场：若被用到会显著抬高 A 的进攻
    ]
    [mp] = estimate([target], hist, min_history=3)
    # 用未来 9-0 场拟合会让 H 概率异常高；排除后应温和
    probs_excl_future = mp.probs
    hist_with_only_future = hist  # same list; estimate must filter by date
    assert sum(probs_excl_future.values()) == pytest.approx(1.0)
    # 断言：把未来场也算进去时 H 概率更高 → 证明 estimate 没用未来场
    from oddsmith.model.poisson import fit, predict
    leaked = predict(fit(hist), "A", "B")  # 含未来场
    assert leaked["H"] > probs_excl_future["H"]


def test_returns_prob_when_enough_history():
    ctx = _ctx("m", "A", "B", datetime(2024, 1, 30))
    hist = [_fm("A", "B", 2, 1, d) for d in range(1, 6)] + \
           [_fm("B", "A", 1, 1, d) for d in range(6, 11)]
    [mp] = estimate([ctx], hist, min_history=4)
    assert mp.match_id == "m"
    assert sum(mp.probs.values()) == pytest.approx(1.0)
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_model.py -q`
Expected: FAIL（旧 `estimate(contexts)` 单参签名，新测试传 history 报 TypeError）。

- [ ] **Step 3: 实现**

整体替换 `src/oddsmith/model/__init__.py`：

```python
# src/oddsmith/model/__init__.py
"""概率模型：比率法 Poisson + walk-forward（每场只用其 kickoff 之前的赛果拟合）。"""
from __future__ import annotations
from oddsmith.contracts import MatchContext, MatchProb, FinishedMatch
from oddsmith.model.poisson import fit, predict


def estimate(contexts: list[MatchContext], history: list[FinishedMatch],
             min_history: int = 4, max_goals: int = 10) -> list[MatchProb]:
    out = []
    for c in contexts:
        ko = c.fixture.kickoff
        train = [h for h in history if h.date < ko]   # 严格 <：防 lookahead
        home, away = c.fixture.home, c.fixture.away
        n_home = sum(1 for h in train if h.home == home or h.away == home)
        n_away = sum(1 for h in train if h.home == away or h.away == away)
        if n_home < min_history or n_away < min_history:
            continue                                   # 冷启动跳过
        params = fit(train)
        out.append(MatchProb(match_id=c.fixture.match_id,
                             probs=predict(params, home, away, max_goals)))
    return out
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_model.py -q`
Expected: PASS（3 passed）。

- [ ] **Step 5: Commit**

```bash
git add src/oddsmith/model/__init__.py tests/test_model.py
git commit -m "feat(model): estimate 升级 walk-forward + 冷启动跳过"
```

---

## Task 6: pricing 改 EV 选注 + 报告显示 EV

**Files:**
- Modify: `src/oddsmith/pricing/__init__.py`, `src/oddsmith/report/__init__.py`
- Test: `tests/test_pricing.py`（重写）, `tests/test_report.py`（追加断言）

- [ ] **Step 1: 重写 test_pricing.py**

```python
# tests/test_pricing.py
from datetime import datetime
import pytest
from oddsmith.contracts import Fixture, MatchContext, MatchProb
from oddsmith.pricing import make_recommendations


def _ctx(odds):
    fx = Fixture(match_id="m1", league="L", home="A", away="B",
                 kickoff=datetime(2024, 1, 1), status="scheduled")
    return MatchContext(fixture=fx, odds=odds)


def test_bets_positive_ev_outcome():
    # 模型给 H 0.6，赔率 2.0 → EV=0.6*2-1=0.2 > 0.05 → 下注 H
    ctx = _ctx({"H": 2.0, "D": 4.0, "A": 4.0})
    prob = MatchProb(match_id="m1", probs={"H": 0.6, "D": 0.2, "A": 0.2})
    [r] = make_recommendations([ctx], [prob], min_ev=0.05,
                               now=datetime(2024, 1, 1, 9))
    assert r.pick == "H"
    assert r.ev == pytest.approx(0.2)
    assert r.advised_odds == 2.0


def test_no_bet_when_no_value():
    # 各结果 EV 都 <= 阈值 → 不下注
    ctx = _ctx({"H": 1.5, "D": 4.0, "A": 6.0})
    prob = MatchProb(match_id="m1", probs={"H": 0.6, "D": 0.25, "A": 0.15})
    # EV_H=0.6*1.5-1=-0.1, EV_D=0, EV_A=-0.1 → 都 <=0.05
    assert make_recommendations([ctx], [prob], min_ev=0.05) == []


def test_picks_highest_ev_among_outcomes():
    ctx = _ctx({"H": 2.0, "D": 4.0, "A": 10.0})
    # EV_H=0.5*2-1=0; EV_A=0.12*10-1=0.2 → 选 A
    prob = MatchProb(match_id="m1", probs={"H": 0.5, "D": 0.38, "A": 0.12})
    [r] = make_recommendations([ctx], [prob], min_ev=0.05)
    assert r.pick == "A"
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_pricing.py -q`
Expected: FAIL（旧实现押 argmax 概率、无 `min_ev` 参数）。

- [ ] **Step 3: 实现 pricing**

整体替换 `src/oddsmith/pricing/__init__.py`：

```python
# src/oddsmith/pricing/__init__.py
"""赔率隐含概率对比 + Value 选注：仅在 model_prob×赔率−1 > 阈值时下注。"""
from __future__ import annotations
from datetime import datetime, timezone
from oddsmith.contracts import MatchContext, MatchProb, Recommendation
from oddsmith.odds import devig


def make_recommendations(contexts: list[MatchContext], probs: list[MatchProb],
                         min_ev: float = 0.05,
                         now: datetime | None = None) -> list[Recommendation]:
    now = now or datetime.now(timezone.utc)
    ctx_by_id = {c.fixture.match_id: c for c in contexts}
    out = []
    for mp in probs:
        ctx = ctx_by_id[mp.match_id]
        implied = devig(ctx.odds)
        evs = {o: mp.probs[o] * ctx.odds[o] - 1.0 for o in ctx.odds}
        pick = max(evs, key=evs.get)
        if evs[pick] <= min_ev:
            continue
        out.append(Recommendation(
            match_id=mp.match_id, created_at=now, pick=pick,
            model_prob=mp.probs[pick], implied_prob=implied[pick],
            edge=mp.probs[pick] - implied[pick], ev=evs[pick],
            advised_odds=ctx.odds[pick], stake=1.0, status="open"))
    return out
```

- [ ] **Step 4: 运行确认通过（pricing）**

Run: `.venv/bin/pytest tests/test_pricing.py -q`
Expected: PASS（3 passed）。

- [ ] **Step 5: 报告显示 EV — 追加 test_report 断言**

在 `tests/test_report.py::test_render_advice_contains_match_and_pick` 末尾追加一行：

```python
    assert "EV" in md
```

- [ ] **Step 6: 实现 report 改动**

在 `src/oddsmith/report/__init__.py` 的 `render_advice` 里，建议行下方插入 EV 行。把这段：

```python
            f"- 建议: **{_PICK_LABEL[rec.pick]}({rec.pick})** @ {rec.advised_odds}",
            f"- 模型概率: {rec.model_prob:.3f} | 市场隐含: {rec.implied_prob:.3f} "
            f"| edge: {rec.edge:+.3f}",
```

改为：

```python
            f"- 建议: **{_PICK_LABEL[rec.pick]}({rec.pick})** @ {rec.advised_odds}",
            f"- 模型概率: {rec.model_prob:.3f} | 市场隐含: {rec.implied_prob:.3f} "
            f"| edge: {rec.edge:+.3f} | EV: {rec.ev:+.3f}",
```

- [ ] **Step 7: 运行确认通过（报告）**

Run: `.venv/bin/pytest tests/test_report.py -q`
Expected: PASS（2 passed）。

- [ ] **Step 8: Commit**

```bash
git add src/oddsmith/pricing/__init__.py src/oddsmith/report/__init__.py tests/test_pricing.py tests/test_report.py
git commit -m "feat(pricing): 改为 +EV value 选注，报告显示 EV"
```

---

## Task 7: CLI 接线 + e2e 适配

**Files:**
- Modify: `src/oddsmith/cli.py`, `tests/test_cli_e2e.py`

- [ ] **Step 1: 改 e2e 测试以适配 M2 行为**

整体替换 `tests/test_cli_e2e.py`（迷你 CSV 三队各出场一次 → 全冷启动 → 0 注，确定性）：

```python
# tests/test_cli_e2e.py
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
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/bin/pytest tests/test_cli_e2e.py -q`
Expected: FAIL（当前 cli `advise` 调 `estimate(contexts)` 单参，TypeError）。

- [ ] **Step 3: 实现 cli 改动**

在 `src/oddsmith/cli.py` 的 `advise` 函数：

3a. 函数签名增加两个选项（放在 `out` 之前）：

```python
    refresh_news: bool = typer.Option(False, "--refresh-news"),
    min_ev: float = typer.Option(0.05, "--min-ev"),
    min_history: int = typer.Option(4, "--min-history"),
    out: Path = typer.Option(Path("reports"), "--out"),
```

3b. 函数体内，把：

```python
    contexts = enrich_news(src.contexts(ids))
    probs = estimate(contexts)
    recs = make_recommendations(contexts, probs)
```

改为：

```python
    contexts = enrich_news(src.contexts(ids))
    history = src.finished_matches()
    probs = estimate(contexts, history, min_history=min_history)
    recs = make_recommendations(contexts, probs, min_ev=min_ev)
```

- [ ] **Step 4: 运行确认通过**

Run: `.venv/bin/pytest tests/test_cli_e2e.py -q`
Expected: PASS（1 passed）。

- [ ] **Step 5: 全量测试**

Run: `.venv/bin/pytest -q`
Expected: 全部 PASS。

- [ ] **Step 6: Commit**

```bash
git add src/oddsmith/cli.py tests/test_cli_e2e.py
git commit -m "feat(cli): advise 接入 Poisson 模型与 EV 选注参数"
```

---

## Task 8: 真实数据冒烟（手动验证 M2）

**Files:** 无

- [ ] **Step 1: 用真实赛季跑 M2 全流程**

Run（data/E0_2324.csv 已在 Task13 下载；若无则先 curl）：

```bash
cd /Users/mm/code/AI/betAgent/oddsmith
[ -f data/E0_2324.csv ] || curl -fsSL https://www.football-data.co.uk/mmz4281/2324/E0.csv -o data/E0_2324.csv
rm -f data/oddsmith.db
.venv/bin/oddsmith fixtures sync --db sqlite:///data/oddsmith.db --source replay --csv data/E0_2324.csv --league E0 --season 2324
.venv/bin/oddsmith advise --db sqlite:///data/oddsmith.db --source replay --csv data/E0_2324.csv --league E0 --season 2324 --out reports
.venv/bin/oddsmith settle --db sqlite:///data/oddsmith.db --source replay --csv data/E0_2324.csv --league E0 --season 2324
.venv/bin/oddsmith report --db sqlite:///data/oddsmith.db --source replay --csv data/E0_2324.csv --league E0 --season 2324 --out reports
cat reports/performance.md
```

Expected: 各步无报错；`advise` 报告下注数 **>0 且 <380**（只押有 +EV 且历史充足的场，赛季初冷启动跳过）；`performance.md` 显示这些 value 注的注数 / mean CLV / ROI。

- [ ] **Step 2: 诚实记录结果**

记下 value 注的 **mean CLV**。解读（不调参凑数）：
- mean CLV 系统性为正 → 模型可能真有 edge，值得继续（MLE/Dixon-Coles 增量）。
- mean CLV ≈ 0 或负 → 比率法模型未跑赢市场，如实记录，作为后续改进基线。

- [ ] **Step 3: Commit 报告样例**

```bash
git add reports/
git commit -m "chore(smoke): M2 Poisson 模型真实数据 value 注报告"
```

---

## Self-Review

**Spec coverage：**
- Poisson 比率法（fit/predict/pmf）→ Task 4 ✓
- walk-forward 无泄漏 + 冷启动 → Task 5（`test_walk_forward_no_lookahead`/`test_cold_start_skipped`）✓
- FinishedMatch 契约 + 防火墙保持（contexts 无进球）→ Task 1/3 ✓
- EV value 选注 + min_ev → Task 6 ✓
- Recommendation.ev 持久化 → Task 1/2/6 ✓
- CLI 传 history + --min-ev/--min-history → Task 7 ✓
- 报告显示 EV → Task 6 ✓
- 真实数据诚实验证 CLV → Task 8 ✓
- 零新依赖（math stdlib）→ Task 4 ✓

**Placeholder scan：** 无 TBD/TODO；冷启动"跳过"是明确行为非占位。

**Type consistency：** `estimate(contexts, history, min_history, max_goals)`、`make_recommendations(contexts, probs, min_ev, now)`、`PoissonParams(att/deff)`、`Recommendation.ev`、`FinishedMatch.date(datetime)` 在各 Task 与现有代码间一致；`predict` 用 `att`/`deff` 与 `fit` 输出一致。

**回归影响：** 改 `Recommendation`(+ev 默认值) 不破坏 test_db/test_backtest/test_report 的旧 Recommendation 构造；改 `estimate`/`make_recommendations` 签名的调用方仅 `cli.py`（Task 7 同步改）。

---

## Execution Handoff

见会话中执行选择。

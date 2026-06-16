# Oddsmith Walking Skeleton — 设计 Spec

- 日期: 2026-06-16
- 状态: 已批准（设计阶段），准备进入实现
- 范围: 第一个端到端纵向切片（Walking Skeleton）

## 1. 背景与产品定位

Oddsmith 是**足球概率研究 Agent**，不下注、不碰资金、不做执行中介。它产出"赛前预测 + 下注建议"，由人自行在外部平台手动操作。

本 spec 只覆盖**第一个纵向切片**：用最简实现让数据一路流过全部环节，产出**每场建议**并能在赛后**结算出 CLV**，以此验证整条链路与验证机制可信。模型质量不是本阶段目标。

### 关键架构决策（已确认）

| 项 | 决策 |
|---|---|
| 系统形态 | 形态 C（确定性流水线内核 + 将来套对话层），本期只做内核 |
| LLM 边界 | LLM 永不参与数值计算，只做"自然语言↔结构化数据"转换 |
| 切片策略 | 纵向 Walking Skeleton（端到端打通，每环节先糙后精） |
| 数据源（本期） | football-data.co.uk 历史联赛 CSV，**回放（replay）模式** |
| 存储 | SQLite（经 SQLAlchemy 抽象，便于将来迁 Postgres） |
| 编排 | 纯函数 + 薄 CLI（先跑通；将来需调度再包 Prefect 等） |
| 交互入口 | CLI 子命令 + 参数（形态 A） |
| 建议版本 | append 快照、带时间戳，最新一条为当前建议 |

## 2. 核心模型：两阶段 + 回放

一场未来的比赛在**建议时刻（T0）**没有结果、没有收盘赔率——它们在**结算时刻（T1）**才出现。系统因此分两个跨时间的动作：

```
T0 赛前（建议）                         T1 赛后（结算）
当前赔率 + 资讯 → 模型概率              结果 + 收盘赔率
  → 对比赔率 → 每场建议卡                 → 回填建议: 赢否 / pnl / CLV
  → 存库 (status=open)                    → 更新 (status=settled)
```

因此 `Recommendation` **必须持久化、跨时间存活**。

**回放（replay）技巧**：用历史比赛把数据劈两半——"赛前可见"(开盘赔率, 无结果/收盘) 喂建议流程；"赛后才知"(结果, 收盘赔率) 喂结算流程。用免费历史数据跑**与实盘一致的代码路径**。将来把数据源从 `replay` 换成 `live`，模型/定价/结算不变。

**信息防火墙（防 lookahead）**：回放时，建议流程绝对不可见到结果与收盘赔率，由源适配器在接口层强制隔离。违反即视为未来函数，验证失效。

**统一性**：对一整季历史做 `advise → settle → report` 即等于回测。一套代码同时是实盘产品（每场建议）和验证工具（整季回测）。

## 3. 动态赛程发现

赛程**不是开局一次性确定的**，而是随官方/资讯逐步揭示（尤其世界杯淘汰赛对阵要等小组赛打完）。因此独立出 `Fixture` 实体，由 `fixtures sync` 增量刷新：新增场次、改动开球时间、`scheduled→finished` 状态翻转，均按 `match_id` upsert。

`match_id` 是**不透明稳定字符串**，由源适配器决定生成方式：
- 实盘源：用数据源提供的稳定赛事 ID（队伍/时间可后续回填）。
- 回放源（CSV，队伍已知）：用 `f"{league}-{date}-{home}-{away}"`。

淘汰赛"对阵晚定"由 upsert 天然吸收，非本期特例。本期回放源一次性载入整季赛程（CSV 已含全部已结束场次）。

## 4. 数据契约（Pydantic）

```python
Outcome = Literal["H", "D", "A"]

# ── 赛程（动态发现，持久化）──
class Fixture(BaseModel):
    match_id: str
    league: str
    home: str | None            # 对阵未定时为 None，后续 sync 回填
    away: str | None
    kickoff: datetime | None
    status: Literal["scheduled", "finished"]

# ── 建议时刻组装（喂模型，无 result/closing）──
class MatchContext(BaseModel):
    fixture: Fixture
    odds: dict[Outcome, float]  # 建议时刻赔率（replay=开盘, live=实时）
    features: dict = {}         # news 特征，本期空

# ── 模型输出 ──
class MatchProb(BaseModel):
    match_id: str
    probs: dict[Outcome, float] # 和 = 1

# ── 产品产出，持久化，跨时间，append 快照 ──
class Recommendation(BaseModel):
    match_id: str
    created_at: datetime
    pick: Outcome
    model_prob: float
    implied_prob: float         # 建议时去 vig 的市场概率
    edge: float                 # model_prob - implied_prob
    advised_odds: float
    stake: float                # 平注 1.0u
    status: Literal["open", "settled"] = "open"

# ── 结算时刻（喂结算流程）──
class MatchResult(BaseModel):
    match_id: str
    result: Outcome
    closing_odds: dict[Outcome, float]

# ── 结算回填后的最终记录 ──
class SettledBet(BaseModel):
    match_id: str
    pick: Outcome
    advised_odds: float
    closing_odds: float
    result: Outcome
    won: bool
    pnl: float
    clv: float                  # 概率点：closing_implied - advised_implied
    clv_pct: float              # 赔率比：advised_odds / closing_odds - 1
```

## 5. 流水线与源适配器

```
建议 (T0): source.contexts() → enrich_news → estimate → make_recommendations
                              → 存库(open) + 渲染【每场建议卡】
结算 (T1): source.results()  → settle(open_recs) → 更新(settled) + 渲染【绩效报告】
```

函数签名（纯函数，除标注外无副作用）：

```python
# sources/base.py — 源适配器协议
class Source(Protocol):
    def fixtures(self) -> list[Fixture]: ...
    def contexts(self, match_ids: list[str] | None = None) -> list[MatchContext]: ...  # 防火墙：不含 result/closing
    def results(self, match_ids: list[str] | None = None) -> list[MatchResult]: ...

# 各阶段
enrich_news(contexts: list[MatchContext]) -> list[MatchContext]      # 本期：原样返回
estimate(contexts: list[MatchContext]) -> list[MatchProb]
make_recommendations(contexts, probs) -> list[Recommendation]
settle(open_recs: list[Recommendation], results: list[MatchResult]) -> list[SettledBet]
aggregate(settled: list[SettledBet]) -> dict                          # n_bets/hit_rate/roi/mean_clv...
```

源适配器（本期仅 `ReplaySource`）：基于 football-data.co.uk 单季 CSV，`contexts()` 剥离结果与收盘赔率，`results()` 仅暴露结果与收盘赔率。

文件落位（挂到现有骨架）：

```
src/oddsmith/
  contracts.py      # 第 4 节模型
  db.py             # SQLAlchemy engine + 表定义 + session
  cli.py            # typer CLI（第 7 节）
  sources/base.py   # Source 协议
  sources/replay.py # ReplaySource（含信息防火墙）
  ingest/           # fixtures sync：调 source.fixtures() upsert 入库
  news/             # enrich_news 占位
  model/            # estimate（去 vig 占位模型）
  pricing/          # 去 vig + make_recommendations
  backtest/         # settle + aggregate
  report/           # 建议卡 + 绩效报告（Markdown）
```

## 6. 占位实现与领域计算（本期固定）

- **news**：`enrich_news` 原样透传，`features` 留空。真 LLM 抽取留待 M5。
- **去 vig**（proportional 法）：`raw_i = 1/odds_i`；`overround = Σ raw_i`；`implied_i = raw_i / overround`（归一到和=1）。
- **model（占位）**：对建议时刻赔率去 vig 得到的概率即"真实概率"。故 `model_prob == implied_prob`、`edge == 0`——本期预期如此。
- **pricing 选注（占位）**：每场选 `model_prob` 最大者（热门）作为下注；平注 `stake=1.0`。真实版将改为 `edge > 阈值` 才下注。
- **CLV**（对所选 outcome，本期用含 vig 原始赔率）：
  - `advised_implied = 1/advised_odds`；`closing_implied = 1/closing_odds`
  - `clv = closing_implied - advised_implied`（>0 = 击败收盘线）
  - `clv_pct = advised_odds/closing_odds - 1`
- **pnl**（平注 1u）：`won = (result == pick)`；赢 `pnl = advised_odds - 1`，输 `pnl = -1`。
- **aggregate**：`n_bets, n_won, hit_rate, total_pnl, roi(=total_pnl/total_staked), mean_clv, mean_clv_pct`。

> 预期结果：占位模型复读市场、不含 edge，故 **CLV 量级很小、无系统性正值**，ROI 大致在 −vig 附近波动。这**证明 CLV 流水线计算正确**，为真模型立基线（真模型应出现系统性正 CLV）。

## 7. CLI 交互入口（形态 A）

| 命令 | 作用 |
|---|---|
| `oddsmith fixtures sync --source replay --league E0 --season 2324` | 发现/刷新赛程，upsert 入库 |
| `oddsmith fixtures list [--season 2324]` | 列出当前已知场次 |
| `oddsmith advise --season 2324` | 重新分析整季 |
| `oddsmith advise --match <id>` | 重新分析某场 |
| `oddsmith advise --match <id> --refresh-news` | 先刷资讯再分析（本期 news 为占位，打印"未实现"提示但流程照走） |
| `oddsmith settle [--season 2324 \| --match <id>]` | 结算已结束场次的 open 建议 |
| `oddsmith report [--season 2324]` | 对 settled 记录聚合 CLV/ROI/命中率 |

`advise` 每次对目标重跑，**append 一条带新 `created_at` 的建议快照**（不覆盖历史），最新一条为当前建议。

## 8. 存储 Schema（SQLite，经 SQLAlchemy）

- `fixtures`：`match_id`(PK), league, home, away, kickoff, status。`fixtures sync` 按 PK upsert。
- `recommendations`：自增 id, match_id, created_at, pick, model_prob, implied_prob, edge, advised_odds, stake, status, 及结算回填字段(closing_odds, result, won, pnl, clv, clv_pct, settled_at 可空)。append 快照；`settle` 更新对应行 status 与回填字段。

> 本期"结算"更新的是**每场最新一条 open 快照**（结算人类实际会参考的最终建议）。多快照如何分别结算属后续课题。

## 9. 错误处理

- **fail-fast**：CSV 下载失败、必需列缺失（含收盘赔率列）、概率和≠1（容差 1e-6）→ 抛清晰异常。选用**含收盘赔率列的近季**（如 2324/2425）；缺列直接报错并提示换赛季。
- **幂等**：`fixtures sync` 按 `match_id` upsert，重复跑不产生脏数据。
- **信息防火墙**：`ReplaySource.contexts()` 在类型层不返回结果/收盘，杜绝 lookahead。
- CSV 本地缓存到 `data/`（git 忽略），避免重复下载。

## 10. 测试

- 每个纯函数单测，喂 3–4 行迷你 fixture CSV。
- 必测：去 vig 数学、CLV/clv_pct 数学、pnl 数学、`fixtures sync` upsert 幂等、`ReplaySource.contexts()` 不泄漏结果/收盘。
- 1 个端到端测试：迷你 CSV 跑完 `fixtures sync → advise → settle → report`，断言报告生成且聚合指标取值合理（如 mean_clv 在合理范围、n_bets 正确）。

## 11. 非目标 / 本期不做（保留架构余地）

- 实时赔率源（`LiveOddsSource`，The Odds API 等）——接口已留，本期仅 replay。
- 真 LLM 资讯/伤停抽取（M5）——`enrich_news` 现为占位。
- 有 edge 的真实概率模型——本期占位。
- TUI / Web / 对话层——CLI 之上将来再包。
- walk-forward 防训练泄漏——占位模型无训练，暂不需要；真模型阶段引入。
- 建议多快照分别结算、Postgres 迁移、Prefect 编排——后续。

## 12. 成功标准

1. `fixtures sync` 从一季真实 CSV 载入赛程入库（幂等可复跑）。
2. `advise --season` 产出每场建议卡（Markdown）并落库 open 快照。
3. `advise --match <id>` 与 `--refresh-news` 可针对单场重跑、append 新快照。
4. `settle` 回填并算出每注 CLV/pnl；`report` 给出整季聚合（mean_clv、ROI、hit_rate）。
5. 全部单测 + 端到端测试通过。
6. 健全性检查：占位模型（无 edge）下 CLV 量级很小、无系统性正值（验证流水线计算正确，而非验证盈利）。

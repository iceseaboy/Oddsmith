# M2: 真·概率模型（Poisson）+ Value 押注 — 设计 Spec

- 日期: 2026-06-16
- 状态: 已批准（设计阶段），准备进入实现
- 前置: Walking Skeleton（PR #1）

## 1. 背景与目标

把占位 `model/estimate()`（复读市场赔率、edge≈0）替换为**独立的 Poisson 概率模型**，并把 `pricing` 从"押热门"改为"**押 value（正期望）**"。用现有 replay 回测的 **CLV** 验证模型是否真有 edge。

**不承诺盈利。** 成功 = 管道正确 + walk-forward 严格无泄漏 + value 注上的 CLV 被正确计算。若 CLV 系统性为正，才说明模型可能有 edge。

### 决策（已确认）

| 项 | 决策 |
|---|---|
| 模型 | Poisson 进球模型，**比率法**估强弱（非 MLE）|
| 训练/预测 | **walk-forward**：每场只用其 kickoff 之前的赛果拟合（防 lookahead）|
| 选注 | **value/EV**：`value = model_prob × 赔率 − 1`，选每场最高且 `> 阈值` 者；否则不下 |
| 冷启动 | 任一队历史 < `min_history`(默认4) 场 → 该场不建模、不下注 |
| 依赖 | **零新增**（math/stdlib + 已有 numpy/pandas）|
| 注码 | 平注 1u 不变（Kelly 留后续）|

## 2. 模型：比率法 Poisson

在训练集（某时刻之前的赛果）上：
- 联赛基准：
  - `lg_home = mean(home_goals)`、`lg_away = mean(away_goals)`（每场主/客平均进球，主场优势隐含其中）。
  - `lg_avg = 全部进球数 / (2 × 场数)`（每队每场平均进球，用作强弱归一基准）。
- 每队进攻/防守比率（M2 主客合并估计，简单稳健；分主客留后续）：
  - `att_i = mean(team i 每场进球) / lg_avg`（>1 进攻强）
  - `def_i = mean(team i 每场失球) / lg_avg`（>1 防守弱）
- 预测一场 `home vs away`：
  - `λ_home = att_home × def_away × lg_home`
  - `λ_away = att_away × def_home × lg_away`
- 比分矩阵：`P(i,j) = Poisson(i; λ_home) × Poisson(j; λ_away)`，`i,j ∈ 0..max_goals(默认10)`，截断后归一化到和=1。
- 1X2：`H = Σ_{i>j} P`，`D = Σ_{i=j} P`，`A = Σ_{i<j} P`。

Poisson pmf 用 stdlib `math` 手算：`exp(-λ)·λ^k/k!`。

> 比率法是"第一个真模型"的合格起点；MLE、Dixon-Coles 低分校正、时间衰减、分主客强弱、跨赛季历史均为**非目标**（后续增量）。

## 3. 数据流与接口（walk-forward 无泄漏）

新增训练数据契约：
```python
class FinishedMatch(BaseModel):
    date: datetime          # = kickoff，用于按时间过滤
    home: str
    away: str
    home_goals: int
    away_goals: int
```

`Source` 协议新增：
```python
def finished_matches(self) -> list[FinishedMatch]: ...
```
`ReplaySource.finished_matches()` 从 `FTHG/FTAG` + kickoff 读出。**信息防火墙不破**：进球只在此方法与 `results()` 暴露，`contexts()` 仍只给赛前赔率。

模型阶段升级：
```python
# model/poisson.py
def fit(history: list[FinishedMatch]) -> PoissonParams: ...
def predict(params: PoissonParams, home: str, away: str,
            max_goals: int = 10) -> dict[Outcome, float]: ...

# model/__init__.py
def estimate(contexts: list[MatchContext], history: list[FinishedMatch],
             min_history: int = 4, max_goals: int = 10) -> list[MatchProb]:
    # 对每个 context：
    #   train = [h for h in history if h.date < ctx.fixture.kickoff]   # 严格 <，无泄漏
    #   若两队在 train 中各自出场 >= min_history → fit(train)+predict → MatchProb
    #   否则跳过（冷启动不下注）
```

`PoissonParams` 内部结构（dataclass/BaseModel）：`lg_home, lg_away, lg_avg, att: dict[str,float], deff: dict[str,float]`。未知球队（不在 train）→ 视为该场跳过。

> 性能：M2 对每场过滤+拟合（O(场数²)，但比率法是 group-by 均值，380 场单机秒级）。按"as-of 日期"缓存拟合结果属后续优化，非 M2 必需。

## 4. 选注改为 Value/EV

`pricing.make_recommendations(contexts, probs, min_ev=0.05, now=None)`：
- 对每个有概率的 match，对三个结果算 `ev_o = probs[o] × odds[o] − 1`。
- 选 `ev` 最大且 `> min_ev` 的结果下注；若都 `≤ min_ev` → 该场不下注。
- `Recommendation` 新增字段 `ev: float`（持久化，便于报告/分析）；`edge` 仍保留（= model_prob − implied_prob）。平注 `stake=1.0`。

`recommendations` 表新增列 `ev`（dev 库重建即可，data/ 已 gitignore，无生产数据）。

## 5. CLI 改动

`advise` 现在需把训练史传给模型：
```python
history = src.finished_matches()
probs = estimate(enrich_news(src.contexts(ids)), history)
```
新增可选项：`--min-ev`(默认0.05)、`--min-history`(默认4)。其余命令不变。

## 6. 错误处理

- 训练集为空或两队历史不足 → 跳过该场（不是报错）。
- `predict` 遇 train 中未出现的队 → 跳过该场。
- 比分矩阵归一化处理 max_goals 截断。
- 概率仍受 `MatchProb` 校验（和=1，容差 1e-6）。

## 7. 测试

- `fit`：在构造的小赛果集上，进球多的队 `att` 更高、失球少的队 `def` 更低（方向性断言）。
- `predict`：强队 vs 弱队，主胜概率 > 客胜；三者和=1。
- Poisson pmf：对已知 λ 的数值断言。
- **walk-forward 无泄漏**：构造 history，断言对某场的训练集**不含**该场及其之后的比赛（防 lookahead 的核心测试）。
- 冷启动：历史不足的场被跳过（estimate 不返回其 MatchProb）。
- value 选注：构造 model_prob 与 odds，断言只在 ev>阈值时下注、且选 ev 最大者。
- 端到端：replay 迷你 CSV 跑通 advise→settle→report（注意迷你 CSV 仅 3 场、冷启动会跳过，端到端断言"无崩溃 + 可能 0 注"亦合法）。

## 8. 非目标（后续增量）

MLE 拟合、Dixon-Coles 低分校正、时间衰减、分主客强弱、跨赛季/滚动窗口历史、Kelly 注码、按 as-of 日期缓存拟合、多结果同场下注。

## 9. 成功标准

1. `estimate` 用独立 Poisson 概率（不读赔率）产出 1X2，walk-forward 严格无泄漏（有测试佐证）。
2. `pricing` 仅在 `ev > min_ev` 时下注，选 ev 最大结果。
3. 冷启动场被正确跳过。
4. 全部单测 + 端到端通过。
5. replay E0 23/24 全流程跑通，报告显示 value 注的注数/CLV/ROI；**诚实呈现 CLV**（无论正负），不调参凑结果。

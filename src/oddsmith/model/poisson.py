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

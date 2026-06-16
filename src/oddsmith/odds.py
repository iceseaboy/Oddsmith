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

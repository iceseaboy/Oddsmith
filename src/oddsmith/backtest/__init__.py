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

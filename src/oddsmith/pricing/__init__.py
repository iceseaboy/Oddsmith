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

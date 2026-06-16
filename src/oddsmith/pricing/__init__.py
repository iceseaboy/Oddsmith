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

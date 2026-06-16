"""概率模型（占位）：对建议时刻赔率去 vig 当作真实概率。

故 model_prob == implied_prob、edge == 0；真模型阶段替换本函数即可，管道不变。
"""
from __future__ import annotations
from oddsmith.contracts import MatchContext, MatchProb
from oddsmith.odds import devig


def estimate(contexts: list[MatchContext]) -> list[MatchProb]:
    return [MatchProb(match_id=c.fixture.match_id, probs=devig(c.odds))
            for c in contexts]

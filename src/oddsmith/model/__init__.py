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

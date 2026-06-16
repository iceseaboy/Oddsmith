"""风险报告与研究型建议（Markdown）。不执行下注，仅供人工参考。"""
from __future__ import annotations
from oddsmith.contracts import Fixture, Recommendation

_PICK_LABEL = {"H": "主胜", "D": "平局", "A": "客胜"}


def render_advice(items: list[tuple[Fixture, Recommendation]]) -> str:
    lines = ["# Oddsmith 赛前建议", ""]
    for fx, rec in items:
        ko = fx.kickoff.strftime("%Y-%m-%d %H:%M") if fx.kickoff else "TBD"
        lines += [
            f"## {fx.home} vs {fx.away}",
            f"- 开球: {ko}",
            f"- 建议: **{_PICK_LABEL[rec.pick]}({rec.pick})** @ {rec.advised_odds}",
            f"- 模型概率: {rec.model_prob:.3f} | 市场隐含: {rec.implied_prob:.3f} "
            f"| edge: {rec.edge:+.3f} | EV: {rec.ev:+.3f}",
            f"- 注码: {rec.stake}u",
            "",
            "> 仅供研究参考，不构成投注建议。请遵守当地法律、理性投注。",
            "",
        ]
    return "\n".join(lines)


def render_performance(agg: dict) -> str:
    return "\n".join([
        "# Oddsmith 绩效报告",
        "",
        f"- 下注数: {agg['n_bets']}",
        f"- 命中: {agg['n_won']} (hit_rate {agg['hit_rate']:.1%})",
        f"- 总盈亏: {agg['total_pnl']:+.2f}u | ROI: {agg['roi']:+.2%}",
        f"- 平均 CLV: {agg['mean_clv']:+.4f} | 平均 CLV%: {agg['mean_clv_pct']:+.2%}",
        "",
        "> CLV 是验证模型 edge 的第一性指标：系统性为正才说明模型跑赢收盘线。",
    ])

"""回放源：读 football-data.co.uk 单季 CSV，劈成 建议时刻 / 结算时刻 两视图。

信息防火墙：contexts() 只读开盘赔率列，绝不读取 FTR / 收盘赔率列。
"""
from __future__ import annotations
from datetime import datetime
from pathlib import Path
import pandas as pd
from oddsmith.contracts import Fixture, MatchContext, MatchResult, FinishedMatch

_OPEN = {"H": "B365H", "D": "B365D", "A": "B365A"}
_CLOSE = {"H": "B365CH", "D": "B365CD", "A": "B365CA"}
_REQUIRED = ["Date", "HomeTeam", "AwayTeam", "FTR", "FTHG", "FTAG",
             *_OPEN.values(), *_CLOSE.values()]


class ReplaySource:
    def __init__(self, csv_path: str | Path, league: str, season: str | None = None):
        self.league = league
        self.season = season
        self.df = pd.read_csv(csv_path)
        missing = [c for c in _REQUIRED if c not in self.df.columns]
        if missing:
            raise ValueError(
                f"CSV 缺少必需列 {missing}；请换用含收盘赔率(B365C*)的赛季")
        self.df = self.df.dropna(subset=_REQUIRED)

    def _match_id(self, row) -> str:
        d = pd.to_datetime(row["Date"], dayfirst=True).strftime("%Y%m%d")
        return f"{self.league}-{d}-{row['HomeTeam']}-{row['AwayTeam']}"

    def _kickoff(self, row) -> datetime:
        date = pd.to_datetime(row["Date"], dayfirst=True)
        if "Time" in self.df.columns and pd.notna(row.get("Time")):
            t = str(row["Time"])
            return pd.to_datetime(f"{date.date()} {t}").to_pydatetime()
        return date.to_pydatetime()

    def fixtures(self) -> list[Fixture]:
        out = []
        for _, row in self.df.iterrows():
            out.append(Fixture(
                match_id=self._match_id(row), league=self.league,
                season=self.season, home=row["HomeTeam"], away=row["AwayTeam"],
                kickoff=self._kickoff(row), status="finished"))
        return out

    def contexts(self, match_ids: list[str] | None = None) -> list[MatchContext]:
        out = []
        for _, row in self.df.iterrows():
            mid = self._match_id(row)
            if match_ids is not None and mid not in match_ids:
                continue
            fx = Fixture(match_id=mid, league=self.league, season=self.season,
                         home=row["HomeTeam"], away=row["AwayTeam"],
                         kickoff=self._kickoff(row), status="finished")
            odds = {k: float(row[col]) for k, col in _OPEN.items()}
            out.append(MatchContext(fixture=fx, odds=odds))
        return out

    def results(self, match_ids: list[str] | None = None) -> list[MatchResult]:
        out = []
        for _, row in self.df.iterrows():
            mid = self._match_id(row)
            if match_ids is not None and mid not in match_ids:
                continue
            out.append(MatchResult(
                match_id=mid, result=row["FTR"],
                closing_odds={k: float(row[col]) for k, col in _CLOSE.items()}))
        return out

    def finished_matches(self) -> list[FinishedMatch]:
        out = []
        for _, row in self.df.iterrows():
            out.append(FinishedMatch(
                date=self._kickoff(row), home=row["HomeTeam"], away=row["AwayTeam"],
                home_goals=int(row["FTHG"]), away_goals=int(row["FTAG"])))
        return out

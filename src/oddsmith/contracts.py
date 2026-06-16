from __future__ import annotations
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, field_validator

Outcome = Literal["H", "D", "A"]
_OUTCOMES = ("H", "D", "A")


class Fixture(BaseModel):
    match_id: str
    league: str
    season: str | None = None
    home: str | None = None
    away: str | None = None
    kickoff: datetime | None = None
    status: Literal["scheduled", "finished"]


class MatchContext(BaseModel):
    fixture: Fixture
    odds: dict[Outcome, float]
    features: dict = {}

    @field_validator("odds")
    @classmethod
    def _all_outcomes(cls, v: dict) -> dict:
        if set(v) != set(_OUTCOMES):
            raise ValueError(f"odds must have exactly {_OUTCOMES}, got {set(v)}")
        return v


class MatchProb(BaseModel):
    match_id: str
    probs: dict[Outcome, float]

    @field_validator("probs")
    @classmethod
    def _sums_to_one(cls, v: dict) -> dict:
        if set(v) != set(_OUTCOMES):
            raise ValueError(f"probs must have exactly {_OUTCOMES}, got {set(v)}")
        if abs(sum(v.values()) - 1.0) > 1e-6:
            raise ValueError(f"probs must sum to 1, got {sum(v.values())}")
        return v


class Recommendation(BaseModel):
    match_id: str
    created_at: datetime
    pick: Outcome
    model_prob: float
    implied_prob: float
    edge: float
    ev: float = 0.0
    advised_odds: float
    stake: float
    status: Literal["open", "settled"] = "open"


class MatchResult(BaseModel):
    match_id: str
    result: Outcome
    closing_odds: dict[Outcome, float]


class SettledBet(BaseModel):
    match_id: str
    pick: Outcome
    advised_odds: float
    closing_odds: float
    result: Outcome
    won: bool
    pnl: float
    clv: float
    clv_pct: float


class FinishedMatch(BaseModel):
    date: datetime
    home: str
    away: str
    home_goals: int
    away_goals: int

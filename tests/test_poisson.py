from datetime import datetime
import math
import pytest
from oddsmith.contracts import FinishedMatch
from oddsmith.model.poisson import poisson_pmf, fit, predict


def _fm(home, away, hg, ag, day=1):
    return FinishedMatch(date=datetime(2024, 1, day), home=home, away=away,
                         home_goals=hg, away_goals=ag)


def test_poisson_pmf():
    assert poisson_pmf(0, 1.0) == pytest.approx(math.exp(-1.0))
    assert poisson_pmf(2, 2.0) == pytest.approx(math.exp(-2.0) * 4 / 2)


def test_fit_ranks_strong_attack_higher():
    hist = [
        _fm("Strong", "Weak", 3, 0, 1),
        _fm("Weak", "Strong", 0, 3, 2),
        _fm("Strong", "Mid", 2, 1, 3),
        _fm("Mid", "Weak", 2, 0, 4),
    ]
    p = fit(hist)
    assert p.att["Strong"] > p.att["Weak"]
    assert p.deff["Weak"] > p.deff["Strong"]  # 失球多→def 值高


def test_predict_strong_beats_weak_and_sums_one():
    hist = [
        _fm("Strong", "Weak", 3, 0, 1),
        _fm("Weak", "Strong", 0, 3, 2),
        _fm("Strong", "Weak", 4, 1, 3),
        _fm("Weak", "Strong", 1, 2, 4),
    ]
    p = fit(hist)
    probs = predict(p, "Strong", "Weak")
    assert sum(probs.values()) == pytest.approx(1.0)
    assert probs["H"] > probs["A"]

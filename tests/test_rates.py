from datetime import date

import numpy as np
import pytest

from globalintel import impact, rates

ROWS = {2026: [("December 10", "4.00-4.25"), ("September 17", "3.75-4.00")],
        2025: [("December 11", "3.50-3.75"), ("October 30", "3.75-4.00"), ("September 18", "4.00-4.25")],
        2024: [("December 19", "4.25-4.50")], 2020: [("March 16", "0-0.25"), ("March 4 *", "1.00-1.25")],
        2008: [("October 29", "1.00"), ("October 8", "1.50"), ("April 30", "2.00")]}
PAGE = "".join(f"<h4>{year}</h4><table><tr><th>Date</th></tr>" + "".join(
    f'<tr><td class="stub">{day}</td><td>25</td><td>0</td><td>{level}</td></tr>' for day, level in rows)
    + "</table>" for year, rows in ROWS.items())


def test_the_change_over_a_year():
    steps = rates.moves(PAGE)
    assert steps[-1] == (date(2026, 12, 10), 4.125) and steps[0] == (date(2008, 4, 30), 2.0)
    found = rates.event(steps, date(2026, 12, 28))
    assert found["channels"] == [{"type": "interest_rate", "change": 0.005}]
    assert found["first_public"] == "2026-09-17" and "higher" in found["title"]
    lower = rates.event(steps, date(2026, 9, 1))
    assert lower["channels"][0]["change"] == pytest.approx(-0.0075) and "lower" in lower["title"]
    assert rates.event(steps, date(2028, 3, 1)) is None


def test_a_page_that_changed_is_an_error():
    with pytest.raises(ValueError):
        rates.moves("<h4>2026</h4><p>moved</p>")


def cost(**debt):
    firm = impact.Company.__new__(impact.Company)
    object.__setattr__(firm, "debt", {"bank": False, **debt})
    return impact.interest_cost(firm, {"change": 0.01})


def test_cash_earns_what_debt_costs():
    assert cost(total=100.0, due_1y=100.0) == pytest.approx([0.5, 1, 1])
    assert cost(total=100.0, due_1y=100.0, cash=100.0) == pytest.approx([-0.5, 0.25, 0.5])
    assert np.all(cost(total=0.0, due_1y=0.0, cash=100.0) < 0)
    assert cost(total=float("nan"), cash=5.0) is None

from globalintel import debt


def test_debt_adds_the_part_due_soon():
    held = {"LongTermDebtCurrent": {1: (10.0, "2026-09-30")}, "CommercialPaper": {1: (5.0, "x")},
            "LongTermDebtNoncurrent": {1: (85.0, "2026-09-30"), 2: (40.0, "2026-09-30")},
            "LongTermDebt": {2: (50.0, "2026-09-30"), 3: (70.0, "2026-09-30")}}
    one = debt.balance(held, 1)
    assert (one["total_debt"], one["debt_due_1y"]) == (100.0, 15.0)
    two = debt.balance(held, 2)  # the full figure shows the part due soon
    assert (two["total_debt"], two["debt_due_1y"]) == (50.0, 10.0)
    assert debt.balance(held, 3)["debt_due_1y"] == ""  # not reported stays empty
    assert debt.balance(held, 4) is None

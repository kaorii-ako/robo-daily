from bisect import bisect_right
from decimal import ROUND_HALF_UP, Decimal


def percent_move(value, previous):
    return (Decimal(value) / Decimal(previous) - 1) * 100


def hedge_cost(fed_low, fed_high, thai_rate):
    return (Decimal(fed_low) + Decimal(fed_high)) / 2 - Decimal(thai_rate)


def hedged_yield(bond_yield, cost):
    return Decimal(bond_yield) - Decimal(cost)


def round_trip(baht, rate_in, yield_pct, rate_out):
    dollars = Decimal(baht) / Decimal(rate_in)
    grown = dollars * (1 + Decimal(yield_pct) / 100)
    back = grown * Decimal(rate_out)
    return {"dollars": dollars, "grown": grown, "back": back, "gain": (back / Decimal(baht) - 1) * 100}


def streak(values):
    count = 0
    for newer, older in zip(reversed(values), list(reversed(values))[1:]):
        if newer <= older:
            break
        count += 1
    return count


def value_on(points, day):
    days = [d for d, _ in points]
    spot = bisect_right(days, day) - 1
    return points[spot][1] if spot >= 0 else None


def tidy(value, places=2):
    return str(Decimal(value).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP))

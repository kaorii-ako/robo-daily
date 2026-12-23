from dataclasses import dataclass, field
from math import sqrt

LEVELS = ("low", "medium", "high")
WARNINGS = ("none", "watch", "caution", "elevated")


@dataclass(frozen=True)
class Evidence:
    primary: bool = False
    independent_secondary: int = 0
    exposure_measured: bool = False
    analog_cases: int = 0
    analog_same_direction: float = 0.0
    credible_contrary: bool = False
    stale_key_data: bool = False


@dataclass(frozen=True)
class Link:
    kind: str
    evidence: Evidence = field(default_factory=Evidence)


@dataclass(frozen=True)
class Event:
    material_score: float
    persistence_months: int
    in_force: bool
    independent_sources: int


def link_confidence(link):
    if link.kind not in ("fact", "supported", "inference"):
        raise ValueError("unknown link kind")
    e = link.evidence
    if not e.primary and e.independent_secondary == 0:
        return None
    score = 2 * e.primary + min(e.independent_secondary, 2) + e.exposure_measured
    score += e.analog_cases >= 5 and e.analog_same_direction >= 0.7
    score -= e.credible_contrary + e.stale_key_data
    level = "high" if score >= 4 else "medium" if score >= 2 else "low"
    if link.kind == "inference" and level == "high":
        return "medium"
    return level


def chain_confidence(links):
    result = []
    current = 2
    inferred = 0
    for link in links:
        level = link_confidence(link)
        if level is None:
            break
        inferred += link.kind == "inference"
        current = min(current, LEVELS.index(level), max(0, 2 - inferred))
        result.append(LEVELS[current])
    return result


def direct_index_effect(weight, group_move):
    if not 0 <= weight <= 1:
        raise ValueError("weight must be between 0 and 1")
    return weight * group_move


def warning_level(event, direction, confidence, exposure_measured, extra_support):
    if direction != "negative" or confidence is None or event.material_score < 50:
        return "none"
    rank = LEVELS.index(confidence)
    lasting = event.persistence_months >= 3
    sourced = event.independent_sources >= 2
    if rank == 2 and lasting and sourced and event.in_force and exposure_measured and extra_support:
        return "elevated"
    if rank >= 1 and lasting and sourced:
        return "caution"
    return "watch"


def neutral_band(weekly_relative_sd, weeks):
    return 0.5 * weekly_relative_sd * sqrt(weeks)


def resolve(direction, relative_return, band):
    if direction not in ("negative", "positive"):
        raise ValueError("direction must be negative or positive")
    signed = relative_return if direction == "positive" else -relative_return
    if signed >= band:
        return "right"
    if signed <= -band:
        return "wrong"
    return "unclear"


def base_rate(direction, past_relative_returns, band):
    if not past_relative_returns:
        return None
    hits = [resolve(direction, r, band) == "right" for r in past_relative_returns]
    return sum(hits) / len(hits)


def is_due(published, horizon_days, today):
    return (today - published).days >= horizon_days

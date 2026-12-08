"""Descriptive temperature, distribution, and co-occurrence analytics."""
from collections import Counter
from itertools import combinations
from math import sqrt
from typing import Any

from .historical import get_definition, get_draws
from .lottery_catalog import number_range_for_draw, has_known_number_range_for_draw


def _load(lottery_key: str, last_n: int) -> tuple[Any, list[dict[str, Any]]]:
    if last_n < 1 or last_n > 5000:
        raise ValueError("last_n must be between 1 and 5000")
    definition = get_definition(lottery_key)
    draws = get_draws(definition.key, limit=last_n, offset=0)["draws"]
    return definition, draws


def _valid_numbers(draws: list[dict[str, Any]], definition: Any) -> list[dict[str, Any]]:
    valid = []
    for draw in draws:
        nums = draw.get("numbers") or []
        if not has_known_number_range_for_draw(definition, draw.get("draw_date")):
            continue
        number_min, number_max = number_range_for_draw(definition, draw.get("draw_date"))
        if len(nums) != len(definition.main_columns):
            continue
        if any(not isinstance(n, int) or n < number_min or n > number_max for n in nums):
            continue
        if len(set(nums)) != len(nums):
            continue
        valid.append(draw)
    return valid


def _base(definition: Any, draws: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "lottery": definition.key,
        "lottery_name": definition.name,
        "source": "SQL Server",
        "draws_analyzed": len(draws),
        "requested_last_n": None,
        "draw_range": {
            "latest": draws[0] if draws else None,
            "oldest": draws[-1] if draws else None,
        },
        "number_range": {"min": definition.number_min, "max": definition.number_max},
        "number_range_rule": "Date-aware historical number pool" if definition.number_range_history else "Fixed configured number pool",
        "bonus_numbers_excluded": True,
    }


def get_temperature(lottery_key: str, last_n: int = 100) -> dict[str, Any]:
    definition, raw_draws = _load(lottery_key, last_n)
    draws = _valid_numbers(raw_draws, definition)
    counts: Counter[int] = Counter(n for d in draws for n in d["numbers"])
    eligibility: Counter[int] = Counter()
    expected: dict[int, float] = Counter()
    variance: dict[int, float] = Counter()
    for draw in draws:
        minimum, maximum = number_range_for_draw(definition, draw.get("draw_date"))
        pool_size = maximum - minimum + 1
        probability = len(definition.main_columns) / pool_size
        for number in range(minimum, maximum + 1):
            eligibility[number] += 1
            expected[number] += probability
            variance[number] += probability * (1 - probability)
    domain = sorted(eligibility)
    rows = []
    for number in domain:
        exp = expected[number]
        sd = sqrt(variance[number])
        z_score = (counts[number] - exp) / sd if sd else 0.0
        if counts[number] == 0:
            category = "cold"
        elif z_score >= 1.0:
            category = "hot"
        elif counts[number] > exp:
            category = "warm"
        else:
            category = "neutral"
        rows.append({
            "number": number,
            "appearances": counts[number],
            "eligible_draws": eligibility[number],
            "expected_appearances": round(exp, 4),
            "standardized_deviation": round(z_score, 4),
            "temperature": category,
        })
    rows.sort(key=lambda x: (-x["appearances"], x["number"]))
    result = _base(definition, draws)
    result.update({
        "requested_last_n": last_n,
        "main_number_observations": len(draws) * len(definition.main_columns),
        "unique_main_numbers_seen": len(counts),
        "temperature_method": "Observed appearances compared with each number's expected appearances based on the pool size and eligibility of each draw. Hot = standardized deviation >= 1; warm = above expected but below 1; neutral = observed at/below expected; cold = zero appearances.",
        "temperature_counts": dict(Counter(x["temperature"] for x in rows)),
        "numbers": rows,
        "note": "Temperature labels describe frequency relative to the number's historical eligibility in this selected window. They do not predict future draws or change the odds.",
    })
    return result


def get_distribution(lottery_key: str, last_n: int = 100) -> dict[str, Any]:
    definition, raw_draws = _load(lottery_key, last_n)
    draws = _valid_numbers(raw_draws, definition)
    odd = even = low = high = 0
    consecutive_pair_counts: Counter[str] = Counter()
    range_width = 10
    bands = []
    for start in range(definition.number_min, definition.number_max + 1, range_width):
        end = min(start + range_width - 1, definition.number_max)
        bands.append({"range": f"{start}-{end}", "min": start, "max": end, "count": 0})
    band_lookup = {n: i for i, b in enumerate(bands) for n in range(b["min"], b["max"] + 1)}
    per_draw = []
    for draw in draws:
        nums = sorted(draw["numbers"])
        draw_min, draw_max = number_range_for_draw(definition, draw.get("draw_date"))
        midpoint = (draw_min + draw_max) / 2
        draw_odd = sum(n % 2 for n in nums)
        draw_even = len(nums) - draw_odd
        draw_low = sum(n <= midpoint for n in nums)
        draw_high = len(nums) - draw_low
        odd += draw_odd; even += draw_even; low += draw_low; high += draw_high
        for n in nums:
            bands[band_lookup[n]]["count"] += 1
        consecutive = [f"{a}-{b}" for a, b in zip(nums, nums[1:]) if b == a + 1]
        consecutive_pair_counts.update(consecutive)
        per_draw.append({
            "draw_number": draw.get("draw_number"),
            "odd": draw_odd, "even": draw_even,
            "low": draw_low, "high": draw_high,
            "consecutive_pairs": consecutive,
        })
    total = len(draws) * len(definition.main_columns)
    result = _base(definition, draws)
    result.update({
        "requested_last_n": last_n,
        "main_number_observations": total,
        "split_rules": {
            "odd_even": "Odd if number modulo 2 equals 1; otherwise even",
            "low_high": "Each draw is split at the midpoint of the number pool that applied on that draw date",
            "number_bands": "Fixed consecutive bands of 10 numbers; final band may be shorter",
        },
        "totals": {"odd": odd, "even": even, "low": low, "high": high},
        "averages_per_draw": {
            "odd": round(odd / len(draws), 2) if draws else None,
            "even": round(even / len(draws), 2) if draws else None,
            "low": round(low / len(draws), 2) if draws else None,
            "high": round(high / len(draws), 2) if draws else None,
        },
        "number_band_counts": bands,
        "consecutive_pair_occurrences": [
            {"pair": pair, "count": count}
            for pair, count in sorted(consecutive_pair_counts.items(), key=lambda x: (-x[1], x[0]))
        ],
        "draws_with_consecutive_pairs": sum(bool(x["consecutive_pairs"]) for x in per_draw),
        "per_draw": per_draw,
        "note": "Distribution summaries describe the selected historical window and do not predict future draws.",
    })
    return result


def get_relationships(lottery_key: str, last_n: int = 100, top_k: int = 20) -> dict[str, Any]:
    definition, raw_draws = _load(lottery_key, last_n)
    draws = _valid_numbers(raw_draws, definition)
    pair_counts: Counter[tuple[int, int]] = Counter()
    triple_counts: Counter[tuple[int, int, int]] = Counter()
    for draw in draws:
        nums = sorted(draw["numbers"])
        pair_counts.update(combinations(nums, 2))
        triple_counts.update(combinations(nums, 3))
    pairs = [
        {"numbers": list(pair), "count": count, "draw_rate": round(count / len(draws), 4) if draws else None}
        for pair, count in sorted(pair_counts.items(), key=lambda x: (-x[1], x[0]))[:top_k]
    ]
    triples = [
        {"numbers": list(triple), "count": count, "draw_rate": round(count / len(draws), 4) if draws else None}
        for triple, count in sorted(triple_counts.items(), key=lambda x: (-x[1], x[0]))[:top_k]
    ]
    result = _base(definition, draws)
    result.update({
        "requested_last_n": last_n,
        "main_number_observations": len(draws) * len(definition.main_columns),
        "pair_combinations_observed": sum(pair_counts.values()),
        "triple_combinations_observed": sum(triple_counts.values()),
        "top_pairs": pairs,
        "top_triples": triples,
        "top_k": top_k,
        "note": "Co-occurrence counts describe how often combinations appeared in the same historical draw. They do not indicate predictive relationships or improve future odds.",
    })
    return result

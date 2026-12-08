"""Independent consistency checks for historical lottery analytics.

This service reads historical draws and analytics from the SQL Server-backed
services, then independently recalculates main-number frequencies in Python.
Bonus numbers are deliberately excluded from the main-number calculation.
"""
from collections import Counter
from typing import Any

from .historical import get_analytics, get_draws, get_definition


def verify_analysis(lottery_key: str, last_n: int = 100) -> dict[str, Any]:
    definition = get_definition(lottery_key)

    # Fetch the same requested window through the historical-draw and analytics
    # paths. Frequencies below are recalculated independently from raw draws.
    draw_result = get_draws(definition.key, limit=last_n, offset=0)
    analytics_result = get_analytics(definition.key, last_n=last_n)

    draws = draw_result["draws"]
    counter: Counter[int] = Counter()
    incomplete_draws = []

    for draw in draws:
        numbers = draw.get("numbers") or []
        if len(numbers) != len(definition.main_columns):
            incomplete_draws.append({
                "draw_number": draw.get("draw_number"),
                "expected_main_numbers": len(definition.main_columns),
                "actual_main_numbers": len(numbers),
            })
        counter.update(int(number) for number in numbers)

    independently_calculated = [
        {"number": number, "count": count}
        for number, count in sorted(counter.items(), key=lambda item: (-item[1], item[0]))
    ]
    analytics_frequency = analytics_result.get("frequency", [])

    latest = draws[0] if draws else None
    oldest = draws[-1] if draws else None
    expected_observations = len(draws) * len(definition.main_columns)
    actual_observations = sum(len(draw.get("numbers") or []) for draw in draws)

    checks = [
        {
            "name": "draw_window",
            "passed": 0 < len(draws) <= last_n,
            "expected": f"1 to {last_n} draws",
            "actual": len(draws),
        },
        {
            "name": "main_numbers_per_draw",
            "passed": not incomplete_draws,
            "expected": f"{len(definition.main_columns)} main numbers per draw",
            "actual": "all draws complete" if not incomplete_draws else incomplete_draws,
        },
        {
            "name": "main_number_observations",
            "passed": actual_observations == expected_observations,
            "expected": expected_observations,
            "actual": actual_observations,
        },
        {
            "name": "frequency_recalculation",
            "passed": independently_calculated == analytics_frequency,
            "expected": analytics_frequency,
            "actual": independently_calculated,
        },
        {
            "name": "draw_date_range",
            "passed": (
                (analytics_result.get("latest_draw") or {}).get("draw_number")
                == (latest or {}).get("draw_number")
                and (analytics_result.get("oldest_draw") or {}).get("draw_number")
                == (oldest or {}).get("draw_number")
            ),
            "expected": {
                "latest_draw": (latest or {}).get("draw_number"),
                "oldest_draw": (oldest or {}).get("draw_number"),
            },
            "actual": {
                "latest_draw": (analytics_result.get("latest_draw") or {}).get("draw_number"),
                "oldest_draw": (analytics_result.get("oldest_draw") or {}).get("draw_number"),
            },
        },
    ]

    passed = all(check["passed"] for check in checks)
    return {
        "lottery": definition.key,
        "lottery_name": definition.name,
        "source": "SQL Server",
        "status": "PASS" if passed else "FAIL",
        "verified": passed,
        "requested_last_n": last_n,
        "draws_analyzed": len(draws),
        "draw_range": {
            "latest": latest,
            "oldest": oldest,
        },
        "main_number_count_per_draw": len(definition.main_columns),
        "main_number_observations": actual_observations,
        "unique_main_numbers_seen": len(counter),
        "frequency": independently_calculated,
        "bonus_numbers_excluded": True,
        "checks": checks,
        "note": (
            "PASS confirms internal consistency between retrieved draw records and "
            "the analytics frequency result. It does not guarantee that source data "
            "is complete or predict future lottery outcomes."
        ),
    }

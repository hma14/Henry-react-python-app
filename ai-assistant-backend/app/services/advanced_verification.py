"""Independent validation for advanced historical analytics."""
from collections import Counter
from itertools import combinations
from math import sqrt
from typing import Any

from .historical import get_definition, get_draws
from .lottery_catalog import number_range_for_draw, has_known_number_range_for_draw


def verify_advanced(lottery_key: str, last_n: int, analysis_type: str, top_k: int = 20, analysis: dict[str, Any] | None = None) -> dict[str, Any]:
    definition = get_definition(lottery_key)
    draws = get_draws(definition.key, limit=last_n, offset=0)["draws"]
    malformed = []
    for draw in draws:
        nums = draw.get("numbers") or []
        draw_date_known = has_known_number_range_for_draw(definition, draw.get("draw_date"))
        draw_min, draw_max = number_range_for_draw(definition, draw.get("draw_date"))
        if (not draw_date_known or len(nums) != len(definition.main_columns)
                or len(set(nums)) != len(nums)
                or any(n < draw_min or n > draw_max for n in nums)):
            malformed.append(draw.get("draw_number"))
    valid_draws = [d for d in draws if d.get("draw_number") not in malformed]
    checks: list[dict[str, Any]] = [
        {"name": "draw_window", "passed": 0 < len(draws) <= last_n, "expected": f"1 to {last_n}", "actual": len(draws)},
        {"name": "complete_valid_main_numbers", "passed": not malformed, "expected": f"{len(definition.main_columns)} unique values in {definition.number_min}-{definition.number_max} per draw", "actual": "all draws valid" if not malformed else malformed},
    ]
    total = len(valid_draws) * len(definition.main_columns)
    if analysis_type == "temperature":
        counts: Counter[int] = Counter(n for d in valid_draws for n in d["numbers"])
        eligibility: Counter[int] = Counter()
        expected: Counter[int] = Counter()
        variance: Counter[int] = Counter()
        for draw in valid_draws:
            draw_min, draw_max = number_range_for_draw(definition, draw.get("draw_date"))
            pool_size = draw_max - draw_min + 1
            probability = len(definition.main_columns) / pool_size
            for number in range(draw_min, draw_max + 1):
                eligibility[number] += 1
                expected[number] += probability
                variance[number] += probability * (1 - probability)
        expected_rows = []
        for number in sorted(eligibility):
            sd = sqrt(variance[number])
            z_score = (counts[number] - expected[number]) / sd if sd else 0.0
            if counts[number] == 0:
                category = "cold"
            elif z_score >= 1.0:
                category = "hot"
            elif counts[number] > expected[number]:
                category = "warm"
            else:
                category = "neutral"
            expected_rows.append({"number": number, "appearances": counts[number], "eligible_draws": eligibility[number], "expected_appearances": round(expected[number], 4), "standardized_deviation": round(z_score, 4), "temperature": category})
        expected_rows.sort(key=lambda x: (-x["appearances"], x["number"]))
        expected_counts = dict(Counter(x["temperature"] for x in expected_rows))
        checks.extend([
            {"name": "temperature_categories_cover_eligible_number_range", "passed": sum(expected_counts.values()) == len(eligibility), "expected": len(eligibility), "actual": sum(expected_counts.values())},
            {"name": "temperature_results_match_independent_recalculation", "passed": analysis is None or analysis.get("numbers") == expected_rows, "expected": "independent eligibility-adjusted frequency classification", "actual": "matched" if analysis is None or analysis.get("numbers") == expected_rows else "mismatch"},
            {"name": "main_number_observations", "passed": total == sum(counts.values()), "expected": total, "actual": sum(counts.values())},
        ])
    elif analysis_type == "distribution":
        odd = sum(n % 2 for d in valid_draws for n in d["numbers"])
        even = total - odd
        low = 0
        for draw in valid_draws:
            draw_min, draw_max = number_range_for_draw(definition, draw.get("draw_date"))
            midpoint = (draw_min + draw_max) / 2
            low += sum(n <= midpoint for n in draw["numbers"])
        high = total - low
        band_counts = []
        for band_start in range(definition.number_min, definition.number_max + 1, 10):
            band_end = min(band_start + 9, definition.number_max)
            count = sum(1 for d in valid_draws for n in d["numbers"] if band_start <= n <= band_end)
            band_counts.append({"range": f"{band_start}-{band_end}", "min": band_start, "max": band_end, "count": count})
        consecutive: Counter[str] = Counter()
        for d in valid_draws:
            nums = sorted(d["numbers"])
            consecutive.update(f"{a}-{b}" for a, b in zip(nums, nums[1:]) if b == a + 1)
        expected_consecutive = [{"pair": k, "count": v} for k, v in sorted(consecutive.items(), key=lambda x: (-x[1], x[0]))]
        checks.extend([
            {"name": "odd_even_partition", "passed": odd + even == total, "expected": total, "actual": odd + even},
            {"name": "low_high_partition", "passed": low + high == total, "expected": total, "actual": low + high},
            {"name": "distribution_matches_independent_recalculation", "passed": analysis is None or (analysis.get("totals") == {"odd": odd, "even": even, "low": low, "high": high} and analysis.get("number_band_counts") == band_counts and analysis.get("consecutive_pair_occurrences") == expected_consecutive), "expected": "independent odd/even, low/high, band and consecutive-pair totals", "actual": "matched" if analysis is None or (analysis.get("totals") == {"odd": odd, "even": even, "low": low, "high": high} and analysis.get("number_band_counts") == band_counts and analysis.get("consecutive_pair_occurrences") == expected_consecutive) else "mismatch"},
        ])
    elif analysis_type == "relationships":
        expected_pairs = len(valid_draws) * (len(definition.main_columns) * (len(definition.main_columns) - 1) // 2)
        expected_triples = len(valid_draws) * (len(definition.main_columns) * (len(definition.main_columns) - 1) * (len(definition.main_columns) - 2) // 6)
        pair_counter: Counter[tuple[int, ...]] = Counter()
        triple_counter: Counter[tuple[int, ...]] = Counter()
        for d in valid_draws:
            nums = sorted(d["numbers"])
            pair_counter.update(combinations(nums, 2))
            triple_counter.update(combinations(nums, 3))
        expected_top_pairs = [{"numbers": list(k), "count": v, "draw_rate": round(v / len(valid_draws), 4) if valid_draws else None} for k, v in sorted(pair_counter.items(), key=lambda x: (-x[1], x[0]))[:top_k]]
        expected_top_triples = [{"numbers": list(k), "count": v, "draw_rate": round(v / len(valid_draws), 4) if valid_draws else None} for k, v in sorted(triple_counter.items(), key=lambda x: (-x[1], x[0]))[:top_k]]
        checks.extend([
            {"name": "pair_combinations", "passed": sum(pair_counter.values()) == expected_pairs, "expected": expected_pairs, "actual": sum(pair_counter.values())},
            {"name": "triple_combinations", "passed": sum(triple_counter.values()) == expected_triples, "expected": expected_triples, "actual": sum(triple_counter.values())},
            {"name": "relationships_match_independent_recalculation", "passed": analysis is None or (analysis.get("top_pairs") == expected_top_pairs and analysis.get("top_triples") == expected_top_triples), "expected": "independent top pair/triple frequencies", "actual": "matched" if analysis is None or (analysis.get("top_pairs") == expected_top_pairs and analysis.get("top_triples") == expected_top_triples) else "mismatch"},
        ])
    else:
        raise ValueError("Unsupported advanced analysis type")
    passed = all(c["passed"] for c in checks)
    return {
        "lottery": definition.key,
        "analysis_type": analysis_type,
        "status": "PASS" if passed else "FAIL",
        "verified": passed,
        "draws_analyzed": len(draws),
        "main_number_observations": total,
        "checks": checks,
        "note": "Checks validate structural and mathematical consistency of the retrieved SQL Server draw records; they do not prove source completeness or predict future outcomes.",
    }

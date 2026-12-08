from collections import Counter
from datetime import date, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..config import settings
from ..database import engine
from .lottery_catalog import LOTTERIES, LotteryDefinition


def _qualified(table: str) -> str:
    # Table names are selected exclusively from LOTTERIES allow-list.
    return f"[{settings.db_schema}].[{table}]"


def get_definition(lottery_key: str) -> LotteryDefinition:
    definition = LOTTERIES.get(lottery_key.lower())
    if definition is None:
        raise HTTPException(
            status_code=404,
            detail={
                "message": f"Unsupported lottery key: {lottery_key}",
                "available_keys": list(LOTTERIES.keys()),
            },
        )
    return definition


def _draw_select(definition: LotteryDefinition, include_bonus: bool = True) -> str:
    cols = [
        f"d.[{definition.draw_column}] AS draw_number",
        f"d.[{definition.date_column}] AS draw_date",
    ]
    cols.extend(f"d.[{column}] AS [{column}]" for column in definition.main_columns)

    bonus_expr = "CAST(NULL AS INT)"
    if include_bonus and definition.bonus_column:
        bonus_expr = f"d.[{definition.bonus_column}]"
    elif include_bonus and definition.bonus_table and definition.bonus_value_column:
        bonus_expr = (
            f"b.[{definition.bonus_value_column}]"
        )
    cols.append(f"{bonus_expr} AS bonus_number")

    sql = f"SELECT {', '.join(cols)} FROM {_qualified(definition.table)} AS d"
    if include_bonus and definition.bonus_table:
        sql += (
            f" LEFT JOIN {_qualified(definition.bonus_table)} AS b"
            f" ON b.[{definition.bonus_join_column}] = d.[{definition.draw_column}]"
        )
    return sql


def _row_to_draw(row: Any, definition: LotteryDefinition) -> dict[str, Any]:
    mapping = dict(row._mapping)
    main = []
    for column in definition.main_columns:
        value = mapping.get(column)
        if value is not None:
            main.append(int(value))
    draw_date = mapping.get("draw_date")
    if isinstance(draw_date, (datetime, date)):
        draw_date = draw_date.isoformat()
    return {
        "draw_number": int(mapping["draw_number"]) if mapping.get("draw_number") is not None else None,
        "draw_date": draw_date,
        "numbers": main,
        "bonus_number": int(mapping["bonus_number"]) if mapping.get("bonus_number") is not None else None,
    }


def get_draws(lottery_key: str, limit: int = 100, offset: int = 0) -> dict[str, Any]:
    definition = get_definition(lottery_key)
    sql = _draw_select(definition) + (
        f" ORDER BY d.[{definition.draw_column}] DESC"
        " OFFSET :offset ROWS FETCH NEXT :limit ROWS ONLY"
    )
    try:
        with engine.connect() as connection:
            rows = connection.execute(text(sql), {"offset": offset, "limit": limit}).fetchall()
        draws = [_row_to_draw(row, definition) for row in rows]
        return {
            "lottery": definition.key,
            "lottery_name": definition.name,
            "count": len(draws),
            "limit": limit,
            "offset": offset,
            "draws": draws,
        }
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Could not retrieve historical draws from {definition.table}: {type(exc).__name__}",
        ) from exc


def get_analytics(lottery_key: str, last_n: int = 100) -> dict[str, Any]:
    definition = get_definition(lottery_key)
    # SQL Server applies TOP to the newest N draws; aggregate in Python so the
    # calculation is explicit and the same for every mapped game.
    sql = _draw_select(definition) + (
        f" ORDER BY d.[{definition.draw_column}] DESC"
        " OFFSET 0 ROWS FETCH NEXT :limit ROWS ONLY"
    )
    try:
        with engine.connect() as connection:
            rows = connection.execute(text(sql), {"limit": last_n}).fetchall()
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Could not analyze historical draws from {definition.table}: {type(exc).__name__}",
        ) from exc

    draws = [_row_to_draw(row, definition) for row in rows]
    main_counter: Counter[int] = Counter()
    bonus_counter: Counter[int] = Counter()
    all_draw_numbers = []
    odd_counts = []
    low_counts = []
    consecutive_draws = 0

    for draw in draws:
        nums = sorted(draw["numbers"])
        main_counter.update(nums)
        if draw["bonus_number"] is not None:
            bonus_counter.update([draw["bonus_number"]])
        if draw["draw_number"] is not None:
            all_draw_numbers.append(draw["draw_number"])
        odd_counts.append(sum(n % 2 for n in nums))
        # Low/high split is descriptive only: <= median of observed values
        # is not assumed here; use conventional <= midpoint of observed range.
        if nums:
            midpoint = (min(nums) + max(nums)) / 2
            low_counts.append(sum(n <= midpoint for n in nums))
        if any(b - a == 1 for a, b in zip(nums, nums[1:])):
            consecutive_draws += 1

    frequency = [
        {"number": number, "count": count}
        for number, count in sorted(main_counter.items(), key=lambda item: (-item[1], item[0]))
    ]
    bonus_frequency = [
        {"number": number, "count": count}
        for number, count in sorted(bonus_counter.items(), key=lambda item: (-item[1], item[0]))
    ]

    latest = draws[0] if draws else None
    oldest = draws[-1] if draws else None
    total_main = sum(main_counter.values())
    return {
        "lottery": definition.key,
        "lottery_name": definition.name,
        "draws_analyzed": len(draws),
        "requested_last_n": last_n,
        "latest_draw": latest,
        "oldest_draw": oldest,
        "main_number_observations": total_main,
        "unique_main_numbers_seen": len(main_counter),
        "frequency": frequency,
        "bonus_frequency": bonus_frequency,
        "average_odd_numbers_per_draw": round(sum(odd_counts) / len(odd_counts), 2) if odd_counts else None,
        "average_low_numbers_per_draw": round(sum(low_counts) / len(low_counts), 2) if low_counts else None,
        "draws_with_at_least_one_consecutive_pair": consecutive_draws,
        "consecutive_pair_draw_rate": round(consecutive_draws / len(draws), 4) if draws else None,
        "note": (
            "Historical frequencies describe past draws and do not predict or improve "
            "the odds of a future independent lottery draw."
        ),
    }


def get_catalog() -> list[dict[str, Any]]:
    return [
        {
            "key": item.key,
            "name": item.name,
            "table": item.table,
            "main_number_count": len(item.main_columns),
            "has_bonus": bool(item.bonus_column or item.bonus_table),
            "bonus_table": item.bonus_table,
            "number_min": item.number_min,
            "number_max": item.number_max,
            "number_range_history": [list(rule) for rule in item.number_range_history],
        }
        for item in LOTTERIES.values()
    ]

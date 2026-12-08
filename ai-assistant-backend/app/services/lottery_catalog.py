"""Allow-listed mapping of historical draw tables discovered in LottoTry dbo schema.

Only identifiers defined here are interpolated into SQL. User input is never treated
as a SQL identifier.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class LotteryDefinition:
    key: str
    name: str
    table: str
    main_columns: tuple[str, ...]
    date_column: str = "DrawDate"
    draw_column: str = "DrawNumber"
    bonus_column: str | None = None
    bonus_table: str | None = None
    bonus_value_column: str | None = None
    bonus_join_column: str = "DrawNumber"
    number_min: int = 1
    number_max: int = 49
    # (first_draw_date, last_draw_date, minimum, maximum), inclusive.
    number_range_history: tuple[tuple[str, str, int, int], ...] = ()


LOTTERIES: dict[str, LotteryDefinition] = {
    "bc49": LotteryDefinition(
        key="bc49", name="BC49", table="BC49",
        main_columns=("Number1", "Number2", "Number3", "Number4", "Number5", "Number6"),
        bonus_column="Bonus",
    ),
    "lotto649": LotteryDefinition(
        key="lotto649", name="Lotto 6/49", table="Lotto649",
        main_columns=("Number1", "Number2", "Number3", "Number4", "Number5", "Number6"),
        bonus_column="Bonus",
    ),
    "lottomax": LotteryDefinition(
        key="lottomax", name="Lotto Max", table="LottoMax",
        main_columns=("Number1", "Number2", "Number3", "Number4", "Number5", "Number6", "Number7"),
        bonus_column="Bonus", number_max=52,
        number_range_history=(
            ("2009-09-25", "2019-05-10", 1, 49),
            ("2019-05-14", "2026-04-10", 1, 50),
            ("2026-04-14", "9999-12-31", 1, 52),
        ),
    ),
    "dailygrand": LotteryDefinition(
        key="dailygrand", name="Daily Grand", table="DailyGrand",
        main_columns=("Number1", "Number2", "Number3", "Number4", "Number5"),
        bonus_table="DailyGrand_GrandNumber", bonus_value_column="GrandNumber",
    ),
    "cash4life": LotteryDefinition(
        key="cash4life", name="Cash4Life", table="Cash4Life",
        main_columns=("Number1", "Number2", "Number3", "Number4", "Number5"),
        bonus_table="Cash4Life_CashBall", bonus_value_column="CashBall", number_max=60,
    ),
    "newyorktake5": LotteryDefinition(
        key="newyorktake5", name="New York Take 5", table="NewYorkTake5",
        main_columns=("Number1", "Number2", "Number3", "Number4", "Number5"), number_max=39,
    ),
    "texascashfive": LotteryDefinition(
        key="texascashfive", name="Texas Cash Five", table="TexasCashFive",
        main_columns=("Number1", "Number2", "Number3", "Number4", "Number5"), number_max=35,
    ),
}


def number_range_for_draw(definition: LotteryDefinition, draw_date: object) -> tuple[int, int]:
    """Return the main-number pool that applied on a draw date.

    Dates are ISO strings from historical.py. Unknown or unparsable dates fall
    back to the current configured range, so callers should surface the rule
    metadata and verification checks when historical dates are missing.
    """
    if not definition.number_range_history:
        return definition.number_min, definition.number_max
    value = str(draw_date or "")[:10]
    for first_date, last_date, minimum, maximum in definition.number_range_history:
        if first_date <= value <= last_date:
            return minimum, maximum
    return definition.number_min, definition.number_max


def has_known_number_range_for_draw(definition: LotteryDefinition, draw_date: object) -> bool:
    if not definition.number_range_history:
        return True
    value = str(draw_date or "")[:10]
    return any(first_date <= value <= last_date for first_date, last_date, _, _ in definition.number_range_history)

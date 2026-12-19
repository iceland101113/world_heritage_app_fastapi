"""Helpers that reproduce Rails/Ruby behaviour the API contract depends on."""

import re
from datetime import datetime
from decimal import Decimal
from typing import Any

import orjson

INT4_MIN, INT4_MAX = -(2**31), 2**31 - 1
INT8_MIN, INT8_MAX = -(2**63), 2**63 - 1

_TO_I = re.compile(r"\A\s*([+-]?\d+(?:_\d+)*)")
_NUMERIC = re.compile(r"\A\s*[+-]?\d")


def ruby_to_i(value: str | None) -> int:
    """Ruby's String#to_i: leading digits (underscores allowed), else 0."""
    if value is None:
        return 0
    m = _TO_I.match(value)
    return int(m.group(1).replace("_", "")) if m else 0


def is_numeric_string(value: str) -> bool:
    """ActiveModel's NUMERIC_REGEX (/\\A\\s*[+-]?\\d/)."""
    return bool(_NUMERIC.match(value))


def cast_integer_param(value: str, lo: int = INT4_MIN, hi: int = INT4_MAX) -> int | None:
    """How ActiveRecord casts a string for `where(int_column: value)` / `find`.

    Returns None when Rails' query can never match (non-numeric string or
    out of the column's range).
    """
    if not is_numeric_string(value):
        return None
    n = ruby_to_i(value)
    return n if lo <= n <= hi else None


def decimal_json(value: Decimal | None) -> str | None:
    """BigDecimal#as_json: plain notation, no trailing zeros, at least one decimal."""
    if value is None:
        return None
    s = format(value.normalize(), "f")
    if "." not in s:
        s += ".0"
    return s


def time_json(value: datetime | None) -> str | None:
    """ActiveSupport::TimeWithZone#as_json in UTC: ISO8601 with milliseconds (truncated)."""
    if value is None:
        return None
    return value.strftime("%Y-%m-%dT%H:%M:%S.") + f"{value.microsecond // 1000:03d}Z"


def _default(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return decimal_json(obj)
    if isinstance(obj, datetime):
        return time_json(obj)
    raise TypeError


def dumps(data: Any) -> bytes:
    # Naive datetimes are stored in UTC (Rails default); let _default format them.
    return orjson.dumps(data, default=_default, option=orjson.OPT_PASSTHROUGH_DATETIME)

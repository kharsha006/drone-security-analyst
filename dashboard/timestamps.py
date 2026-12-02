"""Robust timestamp parsing helpers for the Streamlit dashboard."""
from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime

import pandas as pd

DEFAULT_TIMEZONE = "Asia/Kolkata"


def _clean_value(val: object) -> object:
    if isinstance(val, str):
        stripped = val.strip()
        return stripped or None
    if isinstance(val, (datetime, date, pd.Timestamp)):
        return val
    return None


def _parse_single(val: object, tz: str) -> pd.Timestamp:
    cleaned = _clean_value(val)
    if cleaned is None:
        return pd.NaT
    ts = (
        pd.to_datetime(cleaned, format="mixed", errors="coerce")
        if isinstance(cleaned, str)
        else pd.to_datetime(cleaned, errors="coerce")
    )
    if pd.isna(ts):
        return pd.NaT
    if ts.tzinfo is None:
        return ts.tz_localize(tz, ambiguous="NaT", nonexistent="shift_forward")
    return ts.tz_convert(tz)


def parse_timestamps(values: pd.Series | Iterable[object], tz: str = DEFAULT_TIMEZONE) -> pd.Series:
    """Parse mixed-format, missing, invalid, or tz-aware timestamps into ``tz``.

    Naive timestamps are treated as local site time (``Asia/Kolkata`` by default) so existing
    wall-clock times are preserved; timezone-aware timestamps are converted to ``tz``.
    Missing or invalid values become ``NaT``.
    """
    series = values if isinstance(values, pd.Series) else pd.Series(list(values), dtype=object)
    if series.empty:
        return pd.Series(pd.DatetimeIndex([], tz=tz), index=series.index)

    if pd.api.types.is_datetime64_any_dtype(series):
        if series.dt.tz is None:
            return series.dt.tz_localize(tz, ambiguous="NaT", nonexistent="shift_forward")
        return series.dt.tz_convert(tz)

    cleaned = series.map(_clean_value)
    has_py_dt = any(isinstance(v, (datetime, date, pd.Timestamp)) for v in cleaned if v is not None)
    if not has_py_dt:
        try:
            parsed = pd.to_datetime(cleaned, format="mixed", errors="coerce")
            if parsed.dt.tz is None:
                return parsed.dt.tz_localize(tz, ambiguous="NaT", nonexistent="shift_forward")
            return parsed.dt.tz_convert(tz)
        except (ValueError, TypeError):
            pass

    normalized = [_parse_single(v, tz) for v in cleaned]
    return pd.Series(pd.DatetimeIndex(normalized), index=series.index)


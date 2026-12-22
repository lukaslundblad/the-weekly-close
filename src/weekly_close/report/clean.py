"""Make sure the report's data has the types the model promises.

Yahoo and the other sources now and then answer with something else than
usual: "Infinity" as text, NaN, a list where a number was. One such value
could stop a page from rendering, or leave NaN in the page's JSON, which a
browser can't read. ``clean`` walks a report (or one stock) in place before it
is scored, saved and rendered: a value that can be read as its type is
converted, one that can't becomes "missing" (``None``, or the field's
default), and a list item that is missing something required is left out.
"""
from __future__ import annotations

import logging
import math
from dataclasses import MISSING, fields, is_dataclass
from functools import cache
from typing import Any, get_args, get_origin, get_type_hints

log = logging.getLogger(__name__)

_hints = cache(get_type_hints)


class _Unusable(Exception):
    """The value can't be read as its type."""


def _number(value: Any) -> float:
    if isinstance(value, (bool, list, dict, tuple)):
        raise _Unusable
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:  # a pandas Series or a text ends up here too
        raise _Unusable from exc
    if not math.isfinite(number):
        raise _Unusable
    return number


def _fit(hint: Any, value: Any, path: str, dropped: list[str]) -> Any:
    """``value`` as ``hint``, or raise `_Unusable`."""
    options = get_args(hint)
    if get_origin(hint) is list:
        if not isinstance(value, (list, tuple)):
            raise _Unusable
        kept = []
        for index, item in enumerate(value):
            try:
                kept.append(_fit(options[0], item, f"{path}[{index}]", dropped))
            except _Unusable:
                dropped.append(f"{path}[{index}]")
        return kept
    if type(None) in options:
        if value is None:
            return None
        hint = next(option for option in options if option is not type(None))
        return _fit(hint, value, path, dropped)
    if is_dataclass(hint):
        if not isinstance(value, hint):
            raise _Unusable
        _clean_fields(value, path, dropped)
        return value
    if hint is float:
        return _number(value)
    if hint is int:
        return int(_number(value))
    if hint is str:
        if value is None or isinstance(value, (list, dict, tuple)):
            raise _Unusable
        return str(value)
    if hint is bool:
        # Not bool(value): "no" and NaN would both come out as True.
        if isinstance(value, bool) or type(value).__name__ == "bool":
            return bool(value)
        raise _Unusable
    return value


def _clean_fields(item: Any, path: str, dropped: list[str]) -> None:
    hints = _hints(type(item))
    for spec in fields(item):
        where = f"{path}.{spec.name}" if path else spec.name
        try:
            fitted = _fit(hints[spec.name], getattr(item, spec.name), where, dropped)
        except _Unusable:
            if type(None) in get_args(hints[spec.name]):
                fitted = None
            elif spec.default is not MISSING:
                fitted = spec.default
            elif spec.default_factory is not MISSING:
                fitted = spec.default_factory()
            else:
                raise  # required: whoever holds this item leaves it out
            dropped.append(where)
        setattr(item, spec.name, fitted)


def clean(item: Any, label: str = "") -> list[str]:
    """Clean a report or stock in place; returns (and logs) the places where a value was dropped."""
    dropped: list[str] = []
    _clean_fields(item, label, dropped)
    if dropped:
        log.warning("unusable values treated as missing: %s", ", ".join(dropped[:20]))
    return dropped

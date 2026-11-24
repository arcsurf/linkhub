"""Helpers para escribir input_schema (JSON Schema) sin tanto ruido."""

from __future__ import annotations

from typing import Any


def string(description: str = "", *, enum: list[str] | None = None, fmt: str | None = None) -> dict[str, Any]:
    s: dict[str, Any] = {"type": "string"}
    if description:
        s["description"] = description
    if enum:
        s["enum"] = enum
    if fmt:
        s["format"] = fmt
    return s


def integer(description: str = "", *, minimum: int | None = None, maximum: int | None = None) -> dict[str, Any]:
    s: dict[str, Any] = {"type": "integer"}
    if description:
        s["description"] = description
    if minimum is not None:
        s["minimum"] = minimum
    if maximum is not None:
        s["maximum"] = maximum
    return s


def number(description: str = "") -> dict[str, Any]:
    return {"type": "number", **({"description": description} if description else {})}


def boolean(description: str = "") -> dict[str, Any]:
    return {"type": "boolean", **({"description": description} if description else {})}


def array(items: dict[str, Any], description: str = "") -> dict[str, Any]:
    return {"type": "array", "items": items, **({"description": description} if description else {})}


def obj(properties: dict[str, Any] | None = None, required: list[str] | None = None,
        description: str = "") -> dict[str, Any]:
    s: dict[str, Any] = {"type": "object", "properties": properties or {}, "required": required or []}
    if description:
        s["description"] = description
    return s


EMPTY = obj()


def clamp(value: Any, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(int(value), hi))
    except (TypeError, ValueError):
        return default

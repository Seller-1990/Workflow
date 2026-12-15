# -*- coding: utf-8 -*-
"""Shared step field contracts for imports, ORM records and execution snapshots."""

from __future__ import annotations

import json

from database_field_guards import STEP_UPDATE_FIELDS, validate_update_fields
from exceptions import ConfigurationError


def parse_step_args(raw: str | None, uid: str, logger, *, saved: bool = False) -> list:
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        label = "步骤已保存运行参数" if saved else "步骤参数"
        logger.warning(f"{label} JSON 解析失败: step=%s", uid)
        return []
    if isinstance(value, list) and (not saved or all(isinstance(arg, str) for arg in value)):
        return value
    message = "步骤已保存运行参数不是字符串数组" if saved else "步骤参数不是 JSON 数组"
    logger.warning(f"{message}: step=%s", uid)
    return []


def parse_step_dependencies(raw: str | None, uid: str) -> list[str]:
    """损坏的依赖必须阻止调度。"""
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"步骤依赖 JSON 损坏: step={uid}") from exc
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigurationError(f"步骤依赖格式无效: step={uid}")
    return value


def _integer_error(value, *, allow_none: bool = False) -> str | None:
    if allow_none and value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        return "必须是整数"
    return None


def _non_negative_int_error(value) -> str | None:
    type_error = _integer_error(value, allow_none=True)
    if type_error:
        return type_error
    if value is not None and value < 0:
        return "必须是非负整数"
    return None


def expect_int_if_present(parent: dict, key: str, path: str, *, allow_none: bool = False) -> None:
    if key in parent:
        error = _integer_error(parent.get(key), allow_none=allow_none)
        if error:
            raise ValueError(f"{path}.{key}: {error}")


def validate_step_update_fields(
    values: dict, *, validate_fields=validate_update_fields, allowed_fields=STEP_UPDATE_FIELDS,
) -> None:
    """Reject unknown fields and invalid execution limits before opening a session."""
    validate_fields("Step", values, allowed_fields)
    for field in ("retry_count", "timeout_seconds"):
        if _non_negative_int_error(values.get(field)):
            raise ValueError(f"{field} 必须是非负整数或 None")


def expect_non_negative_int_if_present(parent: dict, key: str, path: str) -> None:
    """Keep import diagnostics field-qualified and distinguish type/range errors."""
    error = _non_negative_int_error(parent.get(key))
    if error:
        raise ValueError(f"{path}.{key}: {error}")

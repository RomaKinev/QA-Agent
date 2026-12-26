#!/usr/bin/env python3
"""Минимальный валидатор JSON Schema без зависимостей — общий для баг-репортов evals и контрактов артефактов.

Используют: `evals/bug_reports.py` (schemas/bug-report.schema.json) и `scripts/validate-artifacts.py`
(schemas/tasks-payload, cases-payload, handoff). Поддерживается только подмножество, которым описаны эти схемы:
type (в том числе список типов), required, properties, additionalProperties: false, items, enum, pattern,
minItems, minLength, minimum, maximum. `$ref`, `oneOf` / `anyOf`, `format` и остальное не проверяются — в схемах
репозитория их нет (тест `scripts/test_validate_artifacts.py` следит, чтобы не появились незаметно).
"""
import re

_TYPES = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool, "null": type(None)}

def validate(obj, schema, path="$"):
    """Подмножество JSON Schema, которым описан баг-репорт: type, required, properties, additionalProperties: false,
    items, enum, pattern, minItems, minLength, minimum, maximum. → список ошибок (пустой — объект соответствует)."""
    errs = []
    t = schema.get("type")
    if t:
        ok = any(isinstance(obj, _TYPES[x]) and not (x in ("integer", "number") and isinstance(obj, bool)) for x in ([t] if isinstance(t, str) else t))
        if not ok:
            return [f"{path}: ожидается {t}, получено {type(obj).__name__}"]
    if "enum" in schema and obj not in schema["enum"]:
        errs.append(f"{path}: {obj!r} не из {schema['enum']}")
    if isinstance(obj, str):
        if "pattern" in schema and not re.search(schema["pattern"], obj):
            errs.append(f"{path}: {obj!r} не соответствует {schema['pattern']}")
        if len(obj) < schema.get("minLength", 0):
            errs.append(f"{path}: строка короче {schema['minLength']}")
    if isinstance(obj, (int, float)) and not isinstance(obj, bool):
        if "minimum" in schema and obj < schema["minimum"]:
            errs.append(f"{path}: {obj} < {schema['minimum']}")
        if "maximum" in schema and obj > schema["maximum"]:
            errs.append(f"{path}: {obj} > {schema['maximum']}")
    if isinstance(obj, list):
        if len(obj) < schema.get("minItems", 0):
            errs.append(f"{path}: элементов меньше {schema['minItems']}")
        for n, item in enumerate(obj):
            errs += validate(item, schema.get("items", {}), f"{path}[{n}]")
    if isinstance(obj, dict):
        props = schema.get("properties", {})
        errs += [f"{path}: нет обязательного поля {k}" for k in schema.get("required", []) if k not in obj]
        if schema.get("additionalProperties") is False:
            errs += [f"{path}: лишнее поле {k}" for k in obj if k not in props]
        for k, v in obj.items():
            if k in props:
                errs += validate(v, props[k], f"{path}.{k}")
    return errs

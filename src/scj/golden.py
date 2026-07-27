"""Golden-set schema validation. The schema (evals/golden/schema.json) is the contract
every eval artifact validates against — in tests, in CI, and before HF publication."""

import json
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

# Anchored to the repo (editable install), not the caller's cwd, so `scj eval
# validate-golden` works from anywhere; falls back to cwd for non-editable installs.
_REPO_SCHEMA = Path(__file__).resolve().parents[2] / "evals" / "golden" / "schema.json"
DEFAULT_SCHEMA_PATH = _REPO_SCHEMA if _REPO_SCHEMA.exists() else Path("evals/golden/schema.json")


class SchemaNotFoundError(FileNotFoundError):
    def __init__(self, path: Path):
        super().__init__(f"Golden schema not found at {path} (pass --schema or run from repo root)")


@lru_cache(maxsize=4)
def _validator(schema_path: Path) -> Draft202012Validator:
    if not schema_path.exists():
        raise SchemaNotFoundError(schema_path)
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def validate_item(item: dict, *, schema_path: Path = DEFAULT_SCHEMA_PATH) -> list[str]:
    """Validate one golden item. Returns human-readable error messages (empty = valid)."""
    validator = _validator(schema_path.resolve())
    errors = sorted(validator.iter_errors(item), key=lambda e: list(e.absolute_path))
    messages = []
    for err in errors:
        where = "/".join(str(p) for p in err.absolute_path) or "<item>"
        messages.append(f"{where}: {err.message}")
    return messages


def validate_golden_file(
    path: Path, *, schema_path: Path = DEFAULT_SCHEMA_PATH
) -> list[tuple[int, str]]:
    """Validate a JSONL golden file. Returns (line_number, message) pairs (empty = valid).

    Also enforces file-level invariants the per-item schema cannot express:
    unique ids across the file.
    """
    failures: list[tuple[int, str]] = []
    seen_ids: dict[str, int] = {}

    with path.open(encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                failures.append((line_no, f"invalid JSON: {exc}"))
                continue
            if not isinstance(item, dict):
                failures.append((line_no, "item must be a JSON object"))
                continue
            failures.extend((line_no, msg) for msg in validate_item(item, schema_path=schema_path))
            item_id = item.get("id")
            if isinstance(item_id, str):
                if item_id in seen_ids:
                    failures.append(
                        (line_no, f"duplicate id {item_id!r} (first seen line {seen_ids[item_id]})")
                    )
                else:
                    seen_ids[item_id] = line_no
    return failures

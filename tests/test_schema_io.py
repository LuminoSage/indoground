"""Schema and JSONL round-trip tests."""

from __future__ import annotations

import copy
import datetime as dt
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from indoground.io import (
    JsonlError,
    dumps_line,
    item_to_dict,
    iter_jsonl,
    read_items,
    sha256_file,
    write_items,
)
from indoground.paths import SEED_FILE
from indoground.schema import AbstainOrCiteGold, Item, NumberGold

FIELD_ORDER = [
    "id",
    "category",
    "status",
    "question",
    "channel",
    "now_utc",
    "context_docs",
    "gold",
    "checks",
    "modes",
    "as_of",
    "tags",
    "difficulty",
    "provenance",
    "todo",
]


def _seed_lines() -> list[str]:
    return SEED_FILE.read_text(encoding="utf-8").splitlines()


def _seed(item_id: str) -> dict:
    for line in _seed_lines():
        data = json.loads(line)
        if data["id"] == item_id:
            return data
    raise KeyError(item_id)


@pytest.mark.parametrize("line", _seed_lines(), ids=lambda line: json.loads(line)["id"])
def test_seed_line_round_trips_byte_for_byte(line: str) -> None:
    item = Item.model_validate_json(line)
    assert dumps_line(item_to_dict(item)) == line


def test_dump_uses_schema_field_order() -> None:
    item = Item.model_validate(_seed("waktu-0001"))
    assert list(item_to_dict(item)) == FIELD_ORDER


def test_now_utc_must_be_utc() -> None:
    naive = _seed("waktu-0001") | {"now_utc": "2026-12-16T08:30:00"}
    with pytest.raises(ValidationError, match="time zone"):
        Item.model_validate(naive)
    jakarta = _seed("waktu-0001") | {"now_utc": "2026-12-16T15:30:00+07:00"}
    with pytest.raises(ValidationError, match="must be UTC"):
        Item.model_validate(jakarta)


def test_time_must_be_hh_mm() -> None:
    data = copy.deepcopy(_seed("waktu-0001"))
    data["gold"]["time"] = "17.30"
    with pytest.raises(ValidationError):
        Item.model_validate(data)


def test_number_gold_tolerance_rules() -> None:
    base = {"type": "number", "value": 1.0, "unit": "IDR", "period": None, "distractors": []}
    assert NumberGold.model_validate(base).rel_tol == 0.005
    with pytest.raises(ValidationError, match="not both"):
        NumberGold.model_validate(base | {"rel_tol": 0.01, "abs_tol": 1.0})
    dumped = NumberGold.model_validate(base | {"abs_tol": 0.1}).model_dump(mode="json")
    assert "rel_tol" not in dumped and dumped["abs_tol"] == 0.1


def test_nested_number_block_keeps_seed_shape() -> None:
    gold = AbstainOrCiteGold.model_validate(_seed("terkini-0001")["gold"])
    assert gold.number is not None and gold.number.value is None
    assert "type" not in gold.model_dump(mode="json")["number"]


def test_period_code_pattern() -> None:
    data = copy.deepcopy(_seed("periode-0001"))
    for good in ("Q3-2026", "1H-2026", "9M-2026", "FY-2025", "Q3-2026-YoY", "9M-2026-YoY"):
        data["gold"]["period"] = good
        Item.model_validate(data)
    for bad in ("Q5-2026", "2026-Q3", "9M2026", "Q3-26"):
        data["gold"]["period"] = bad
        with pytest.raises(ValidationError):
            Item.model_validate(data)


def test_context_doc_length_limit() -> None:
    data = copy.deepcopy(_seed("periode-0001"))
    data["context_docs"][0]["text"] = "x" * 1201
    with pytest.raises(ValidationError):
        Item.model_validate(data)


def test_unknown_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Item.model_validate(_seed("waktu-0001") | {"gold_answer": "typo"})


def test_created_on_is_written_only_when_set() -> None:
    item = Item.model_validate(_seed("terkini-0001"))
    assert "created_on" not in item_to_dict(item)
    dated = item.model_copy(update={"created_on": dt.date(2026, 12, 16)})
    assert item_to_dict(dated)["created_on"] == "2026-12-16"
    assert list(item_to_dict(dated))[-1] == "created_on"


def test_write_items_sorts_by_id_and_uses_lf(tmp_path: Path) -> None:
    items = read_items(SEED_FILE)
    path = tmp_path / "out.jsonl"
    write_items(path, reversed(items))
    raw = path.read_bytes()
    assert b"\r\n" not in raw
    ids = [record.data["id"] for record in iter_jsonl(path)]
    assert ids == sorted(ids)
    first_hash = sha256_file(path)
    write_items(path, read_items(path))
    assert sha256_file(path) == first_hash


def test_invalid_json_reports_line(tmp_path: Path) -> None:
    path = tmp_path / "bad.jsonl"
    path.write_text('{"id": "waktu-0001"}\n\n{not json}\n', encoding="utf-8")
    with pytest.raises(JsonlError) as excinfo:
        list(iter_jsonl(path))
    assert excinfo.value.line == 3

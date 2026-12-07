"""세션 1초 요약 CSV 내보내기.

열 이름은 IEC 61672-1 표기법을 따른다: L{가중}eq, L{가중}{응답}max/min, LZpeak.
예) A·Fast → LAeq_dB, LAFmax_dB, LAFmin_dB, LZpeak_dB
"""

from __future__ import annotations

import csv
import math
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

from dbmeter.core.types import Response
from dbmeter.storage.models import SecondSummary, SessionRecord

_RESPONSE_LETTER = {Response.FAST: "F", Response.SLOW: "S", Response.IMPULSE: "I"}


def column_names(record: SessionRecord) -> list[str]:
    w = record.meta.weighting.value
    r = _RESPONSE_LETTER[record.meta.response]
    return ["elapsed_s", "timestamp", f"L{w}eq_dB", f"L{w}{r}max_dB", f"L{w}{r}min_dB", "LZpeak_dB"]


def _fmt(v: float) -> str:
    return "" if math.isnan(v) else f"{v:.2f}"


def export_csv(record: SessionRecord, rows: Sequence[SecondSummary], path: Path) -> None:
    """1초 요약을 CSV로 쓴다. timestamp는 각 초의 끝 시각(로컬 시간대, ISO 8601)."""
    start_local = record.meta.started_at.astimezone()
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(column_names(record))
        for r in rows:
            end = r.second + 1
            ts = (start_local + timedelta(seconds=end)).isoformat(timespec="seconds")
            writer.writerow([end, ts, _fmt(r.leq), _fmt(r.lmax), _fmt(r.lmin), _fmt(r.peak)])


def default_filename(record: SessionRecord) -> str:
    local = record.meta.started_at.astimezone()
    return f"dbmeter_{local:%Y%m%d_%H%M%S}_{record.meta.weighting.value}.csv"

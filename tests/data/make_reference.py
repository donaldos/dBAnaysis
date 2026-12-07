"""기준 WAV와 기대값(expected.json)을 생성한다.

    uv run python -m tests.data.make_reference            # WAV가 없으면 생성, 기대값 생성
    uv run python -m tests.data.make_reference --update   # 기대값만 현재 구현으로 다시 기록

기대값을 갱신하는 것은 측정 결과가 바뀐다는 뜻이다. 갱신 사유(표준 조항·근거)를
PR 설명에 남길 것 (CLAUDE.md 11절).
"""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Callable
from pathlib import Path

import numpy as np
import numpy.typing as npt
import soundfile as sf

from dbmeter.capture.file_source import FileSource
from dbmeter.capture.synthetic_source import pink_noise, sine, tone_burst
from dbmeter.core.types import Response, Weighting
from dbmeter.dsp.metrics import LevelMeter

DATA_DIR = Path(__file__).parent
EXPECTED_PATH = DATA_DIR / "expected.json"
OFFSET_DB = 120.0  # 기준 WAV 해석용 고정 오프셋
DURATION_S = 3.0
RESPONSES = (Response.FAST, Response.SLOW)
FIELDS = ("spl", "leq", "lmax", "lmin", "peak")

Signal = npt.NDArray[np.float32]


def _multitone(fs: int) -> Signal:
    parts = [sine(f, -40.0, DURATION_S, fs) for f in (100.0, 1000.0, 8000.0)]
    return np.sum(parts, axis=0, dtype=np.float32)


# 파일명 → (샘플레이트, 생성 함수)
REFERENCES: dict[str, tuple[int, Callable[[int], Signal]]] = {
    "sine_1k_94db_48k.wav": (48_000, lambda fs: sine(1000.0, 94 - OFFSET_DB, DURATION_S, fs)),
    "sine_1k_94db_44k1.wav": (44_100, lambda fs: sine(1000.0, 94 - OFFSET_DB, DURATION_S, fs)),
    "pink_noise_65db_48k.wav": (48_000, lambda fs: pink_noise(65 - OFFSET_DB, DURATION_S, fs)),
    "tone_burst_1k_48k.wav": (
        48_000,
        lambda fs: tone_burst(
            1000.0, 80 - OFFSET_DB, on_s=1.0, off_s=1.5, sample_rate=fs, lead_s=0.5
        ),
    ),
    "multitone_48k.wav": (48_000, _multitone),
}


def measure(path: Path) -> dict[str, dict[str, float | None]]:
    """파일을 A/C/Z × Fast/Slow로 측정해 마지막 판독값을 반환한다."""
    result: dict[str, dict[str, float | None]] = {}
    for w in Weighting:
        for r in RESPONSES:
            meter = LevelMeter(w, r, FileSource(path).sample_rate, offset_db=OFFSET_DB)
            last = None
            for block in FileSource(path, block_size=1024).blocks():
                for reading in meter.process(block):
                    last = reading
            assert last is not None
            result[f"{w.value}-{r.value}"] = {
                f: (None if math.isnan(v := getattr(last, f)) else round(v, 4)) for f in FIELDS
            }
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--update", action="store_true", help="기대값을 현재 구현으로 덮어씀")
    args = parser.parse_args()

    for name, (fs, gen) in REFERENCES.items():
        path = DATA_DIR / name
        if not path.exists():
            sf.write(path, gen(fs), fs, subtype="PCM_24")
            print(f"생성: {name}")

    if EXPECTED_PATH.exists() and not args.update:
        print("expected.json이 이미 있다. 갱신하려면 --update")
        return
    expected = {name: measure(DATA_DIR / name) for name in REFERENCES}
    EXPECTED_PATH.write_text(
        json.dumps(expected, indent=2, ensure_ascii=False) + "\n", "utf-8", newline="\n"
    )
    print(f"기록: {EXPECTED_PATH.name}")


if __name__ == "__main__":
    main()

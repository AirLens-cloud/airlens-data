#!/usr/bin/env python3
"""타임라인 프레임을 파일 하나로 묶는다 — 시각을 넘겨 가며 보는 지도가 받는다.

프레임을 하나씩 받으면 압축해도 17장에 4.8MB다. 앞 장과의 차이만 적으면 약 0.8MB가 된다.
줄마다 JSON 하나인 글 파일(NDJSON)이라, 받는 쪽은 파일이 다 오기 전에 앞줄부터 그릴 수 있다.

  1번째 줄      머리: 격자·단위·출처와 `frames`(시각 순서의 validTime·leadHours·cycle)
  2번째 줄부터  장마다 하나: {"frame": 몇 번째 장, "base": 견줄 장 또는 null, "steps": [정수, …]}

`steps` 는 칸마다 하나다(남쪽 줄부터, 한 줄 안에서는 서쪽부터). `base` 장의 같은 칸에 더하면,
`base` 가 null 이면 바로 앞 칸에 차례로 더하면 그 칸의 값(0.1 µg/m³ 단위)이 된다. -1 은 값 없음.
장의 순서는 가장 새 분석, 그 뒤의 시각들, 그 앞의 시각들이다.

지금 값만 필요한 화면을 위해 앞의 두 줄(머리와 가장 새 분석, 압축 50KB)은 따로도 쓴다.

사용법: python3 scripts/etl/pack_timeline.py <collect_gefs_timeline.py 가 쓴 폴더>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

PACK = "pm25-pack.v1.ndjson"
LATEST = "pm25-latest.v1.ndjson"
LAT_MIN, LAT_MAX = -60, 84          # 지도가 그리는 곳. 극지방은 뺀다
# 등급이 끝나는 값(0.1 µg/m³). airlens-web `tierFromPm25` 의 15·35·55·75·150
LEVEL_ENDS = {150, 350, 550, 750, 1500}


def tenths(value: float | None) -> int:
    """0.1 단위의 정수. 화면이 다시 정수로 줄이거나 등급을 매겨도 원래 값과 같게 나온다."""
    if value is None:
        return -1
    hundredths = round(value * 100)
    if hundredths < 1000:
        return (hundredths + 5) // 10
    tenth, rest = divmod(hundredths, 10)
    return tenth + 1 if rest and tenth in LEVEL_ENDS else tenth


def pack(manifest: dict, frames: list[dict]) -> list[str]:
    """manifest 와 그 순서대로의 프레임들 → 파일의 줄들."""
    first = frames[0]
    grid = {key: first[key] for key in ("latMin", "lonMin", "dLat", "dLon", "nLat", "nLon")}
    south = round((LAT_MIN - grid["latMin"]) / grid["dLat"])
    rows = round((LAT_MAX - LAT_MIN) // grid["dLat"]) + 1
    cut = slice(south * grid["nLon"], (south + rows) * grid["nLon"])

    codes = []
    for frame in frames:
        if any(frame[key] != value for key, value in grid.items()):
            raise ValueError("프레임마다 격자가 다르다")
        if len(frame["points"]) != grid["nLat"] * grid["nLon"]:
            raise ValueError(f"프레임의 칸 수가 격자와 다르다: {len(frame['points'])}")
        codes.append([tenths(point["value"]) for point in frame["points"][cut]])

    leads = [meta["leadHours"] for meta in manifest["frames"]]
    newest = max(i for i, lead in enumerate(leads) if lead == min(leads))
    order = [(newest, None)]
    order += [(i, i - 1) for i in range(newest + 1, len(frames))]
    order += [(i, i + 1) for i in range(newest - 1, -1, -1)]

    head = {
        "schemaVersion": "1.0",
        **{key: manifest[key] for key in ("variable", "source", "refTime", "generatedAt")},
        "unit": "ug/m3",
        "scale": 0.1,
        **grid,
        "latMin": LAT_MIN,
        "nLat": rows,
        "frames": [{key: meta[key] for key in ("validTime", "leadHours", "cycle")}
                   for meta in manifest["frames"]],
    }
    lines = [head]
    for i, base in order:
        before = [0, *codes[i]] if base is None else codes[base]
        steps = [code - was for code, was in zip(codes[i], before)]
        lines.append({"frame": i, "base": base, "steps": steps})
    return [json.dumps(line, separators=(",", ":")) for line in lines]


def main(argv: list[str]) -> None:
    folder = Path(argv[0])
    manifest = json.loads((folder / "manifest.json").read_text())
    frames = [json.loads((folder / meta["file"]).read_text()) for meta in manifest["frames"]]
    lines = pack(manifest, frames)
    for name, kept in ((PACK, lines), (LATEST, lines[:2])):
        text = "\n".join(kept) + "\n"
        (folder / name).write_text(text)
        print(f"{name}: {len(kept) - 1}장, {len(text) / 1e6:.2f}MB")


if __name__ == "__main__":
    main(sys.argv[1:])

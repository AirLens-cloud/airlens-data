#!/usr/bin/env python3
"""타임라인 프레임을 파일 하나로 묶는다 — 시각을 넘겨 가며 보는 지도가 받는다.

프레임을 하나씩 받으면 압축해도 17장에 4.8MB다. 앞 장과의 차이만 적으면 약 0.8MB가 된다.
줄마다 JSON 하나인 글 파일(NDJSON)이라, 받는 쪽은 파일이 다 오기 전에 앞줄부터 그릴 수 있다.

  1번째 줄      머리: 격자·단위·출처와 `frames`(시각 순서의 validTime·leadHours·cycle)
  2번째 줄부터  장마다 하나: {"frame": 몇 번째 장, "base": 견줄 장 또는 null, "steps": [정수, …]}

`steps` 는 칸마다 하나다(남쪽 줄부터, 한 줄 안에서는 서쪽부터). `base` 장의 같은 칸에 더하면,
`base` 가 null 이면 바로 앞 칸에 차례로 더하면 그 칸의 값(0.1 µg/m³ 단위)이 된다. -1 은 값 없음.
장의 순서는 가장 새 분석(분석이 하나도 없으면 가장 짧은 예보), 그 뒤의 시각들, 그 앞의 시각들이다.

지금 값만 필요한 화면을 위해 앞의 두 줄(머리와 가장 새 분석, 압축 50KB)은 따로도 쓴다.

사용법: python3 scripts/etl/pack_timeline.py <collect_gefs_timeline.py 가 쓴 폴더> <새 파일을 쓸 폴더>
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
    """0.1 단위의 정수. 등급은 원래 값과 같고, 10 부터는 화면이 정수로 줄여도 같은 수가 나온다."""
    if value is None:
        return -1
    hundredths = round(value * 100)
    if hundredths < 1000:
        return (hundredths + 5) // 10
    tenth, rest = divmod(hundredths, 10)
    return tenth + 1 if rest and tenth in LEVEL_ENDS else tenth


def pack(manifest: dict, frames: list[dict]) -> list[str]:
    """manifest 와 그 순서대로의 프레임들 → 파일의 줄들."""
    step = manifest["resolution"]
    n_lat, n_lon = round((LAT_MAX - LAT_MIN) // step) + 1, round(360 / step)
    codes = []
    for frame in frames:
        # 해독기는 값이 없는 칸을 빼 버린다. 순서대로 세지 않고 좌표로 자리를 찾는다.
        cells = [-1] * (n_lat * n_lon)
        for point in frame["points"]:
            row, col = round((point["lat"] - LAT_MIN) / step), round((point["lon"] + 180) / step)
            if 0 <= row < n_lat:
                cells[row * n_lon + col] = tenths(point["value"])
        codes.append(cells)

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
        "latMin": LAT_MIN,
        "lonMin": -180,
        "dLat": step,
        "dLon": step,
        "nLat": n_lat,
        "nLon": n_lon,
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
    folder, out = map(Path, argv)
    manifest = json.loads((folder / "manifest.json").read_text())
    frames = [json.loads((folder / meta["file"]).read_text()) for meta in manifest["frames"]]
    lines = pack(manifest, frames)
    out.mkdir(exist_ok=True)
    for name, kept in ((PACK, lines), (LATEST, lines[:2])):
        text = "\n".join(kept) + "\n"
        (out / name).write_text(text)
        print(f"{name}: {len(kept) - 1}장, {len(text) / 1e6:.2f}MB")


if __name__ == "__main__":
    main(sys.argv[1:])

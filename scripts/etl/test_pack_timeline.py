"""pack_timeline.py 시험 — 묶은 파일을 풀면 프레임의 값이 그대로 나오는가."""
import json
import random

import pytest

import pack_timeline as m

HOURS = [f"2026-12-{day:02d}T{hour:02d}:00:00Z" for day in (22, 23) for hour in range(0, 24, 3)]


def _frame(values, lat_min=-90, res=30.0, n_lon=2):
    """남쪽 줄부터 값을 채운 프레임. res 30도면 줄은 -90·-60·…·90 일곱 개."""
    n_lat = len(values) // n_lon
    points = [{"lat": lat_min + res * (i // n_lon), "lon": -180 + res * (i % n_lon), "value": v}
              for i, v in enumerate(values)]
    return {"nLat": n_lat, "nLon": n_lon, "latMin": float(lat_min), "lonMin": -180.0,
            "dLat": res, "dLon": res, "points": points}


def _manifest(leads):
    return {
        "variable": "pm2_5", "source": "NOAA GEFS-Aerosols", "refTime": "2026-12-23T12:00:00Z",
        "generatedAt": "2026-12-23T19:16:37.173000Z", "stepHours": 3, "windowHours": 24,
        "resolution": 30.0,
        "frames": [{"validTime": HOURS[i], "leadHours": lead, "cycle": "2026-12-23T12:00:00Z",
                    "file": f"pm25-{i}.json"} for i, lead in enumerate(leads)],
    }


def _unpack(lines):
    """받는 쪽이 하는 일 — 형식 설명(모듈 머리말)만 보고 따로 쓴 풀이."""
    head, *rest = [json.loads(line) for line in lines]
    grids = {}
    for line in rest:
        total, codes = 0, []
        for i, step in enumerate(line["steps"]):
            total = (total if line["base"] is None else grids[line["base"]][i]) + step
            codes.append(total)
        grids[line["frame"]] = codes
    return head, grids


@pytest.mark.parametrize("value, tenth", [
    (0, 0), (0.04, 0), (3.45, 35), (9.94, 99), (9.95, 100),
    # 10 부터는 내린다: 24.46 을 24.5 로 올리면 화면의 정수가 24 에서 25 로 바뀐다.
    (24.46, 244), (24.5, 245), (24.57, 245), (863.89, 8638),
    # 등급의 끝을 막 넘은 값은 등급 안으로 내려오지 않는다.
    (15, 150), (15.01, 151), (35.04, 351), (55.09, 551), (75.01, 751), (150.02, 1501),
    (15.16, 151), (None, -1),
])
def test_tenths(value, tenth):
    assert m.tenths(value) == tenth


def test_tenths_keep_the_whole_number_and_the_level_of_every_value():
    def half_up(x):  # 자바스크립트 Math.round
        return int(x + 0.5)

    def level(x):
        return sum(x > end for end in (15, 35, 55, 75, 150))

    for hundredths in range(0, 100_001):
        value, code = hundredths / 100, m.tenths(hundredths / 100)
        assert abs(code / 10 - value) < 0.1
        assert level(code / 10) == level(value), value
        if value >= 10:
            assert half_up(code / 10) == half_up(value), value


def test_unpacks_to_the_values_of_the_frames():
    random.seed(7)
    leads = [0, 3, 0, 3, 6]
    frames = [_frame([None if random.random() < 0.1 else round(random.uniform(0, 400), 2)
                      for _ in range(14)]) for _ in leads]
    head, grids = _unpack(m.pack(_manifest(leads), frames))
    # -60 도부터 84 도까지의 줄만 담는다: 30도 칸이면 -60·-30·0·30·60
    assert (head["latMin"], head["nLat"], head["dLat"]) == (-60, 5, 30)
    assert (head["lonMin"], head["nLon"], head["dLon"]) == (-180, 2, 30)
    assert sorted(grids) == [0, 1, 2, 3, 4]
    for i, frame in enumerate(frames):
        assert grids[i] == [m.tenths(p["value"]) for p in frame["points"][2:12]]


def test_starts_with_the_newest_analysis_then_the_hours_ahead():
    leads = [0, 3, 0, 3, 6]
    lines = m.pack(_manifest(leads), [_frame([1.0] * 14) for _ in leads])
    order = [(line["frame"], line["base"]) for line in map(json.loads, lines[1:])]
    assert order == [(2, None), (3, 2), (4, 3), (1, 2), (0, 1)]


def test_without_an_analysis_starts_with_the_shortest_forecast():
    leads = [9, 6, 6, 9]
    lines = m.pack(_manifest(leads), [_frame([1.0] * 14) for _ in leads])
    assert json.loads(lines[1])["frame"] == 2


def test_head_says_what_when_and_from_whom():
    head = json.loads(m.pack(_manifest([0, 3]), [_frame([1.0] * 14)] * 2)[0])
    assert head["schemaVersion"] == "1.0"
    assert (head["variable"], head["unit"], head["scale"]) == ("pm2_5", "ug/m3", 0.1)
    assert head["source"] == "NOAA GEFS-Aerosols"
    assert head["refTime"] == "2026-12-23T12:00:00Z"
    assert head["generatedAt"] == "2026-12-23T19:16:37.173000Z"
    assert head["frames"][1] == {"validTime": HOURS[1], "leadHours": 3, "cycle": "2026-12-23T12:00:00Z"}


def test_refuses_frames_that_do_not_fit_together():
    holes = _frame([1.0] * 14)
    del holes["points"][3]
    with pytest.raises(ValueError, match="칸 수"):
        m.pack(_manifest([0]), [holes])
    with pytest.raises(ValueError, match="격자"):
        m.pack(_manifest([0, 3]), [_frame([1.0] * 14), _frame([1.0] * 26, res=15.0)])


def test_writes_the_files_next_to_the_frames(tmp_path):
    manifest = _manifest([0, 3])
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))
    for meta in manifest["frames"]:
        (tmp_path / meta["file"]).write_text(json.dumps(_frame([2.5] * 14)))
    m.main([str(tmp_path)])
    text = (tmp_path / "pm25-pack.v1.ndjson").read_text()
    assert text.endswith("\n") and " " not in text.replace("NOAA GEFS", "")
    _, grids = _unpack(text.splitlines())
    assert grids == {0: [25] * 10, 1: [25] * 10}
    # 지금 값 하나만 필요한 화면은 앞의 두 줄만 받는다.
    latest = (tmp_path / "pm25-latest.v1.ndjson").read_text()
    assert text.startswith(latest) and latest.count("\n") == 2 and latest.endswith("\n")

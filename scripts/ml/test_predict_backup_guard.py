"""predict_backup_guard 시험 — 판정은 순수 함수, 조회는 가짜 응답이라 네트워크가 0 이다."""
from __future__ import annotations

import json
import re
import runpy
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import compare_candidate as cc
import predict_backup_guard as pbg
import publish_targets as pt

NOW = datetime(2026, 12, 25, 6, 40, 0, tzinfo=timezone.utc)
TIMER = Path(__file__).resolve().parents[2] / "e2-sidecar/systemd/airlens-ml-dispatch.timer"


# ── 판정 (순수 함수) ─────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("age", "skip"),
    [
        (timedelta(0), True),
        (timedelta(minutes=10), True),
        (timedelta(hours=2, minutes=10), True),  # 정시 발행이 살아 있을 때 볼 수 있는 가장 큰 나이쯤
        (timedelta(hours=2, minutes=30), True),
        (timedelta(hours=2, minutes=30, seconds=1), False),
        (timedelta(hours=9), False),
    ],
)
def test_a_backup_run_is_skipped_only_while_the_last_publish_is_within_the_limit(age, skip):
    # Act
    decided, reason = pbg.decide(NOW - age, NOW)

    # Assert
    assert decided is skip
    assert ("이어지고 있다" if skip else "끊겨") in reason


@pytest.mark.parametrize("published", [None, NOW + timedelta(seconds=1), NOW + timedelta(days=400)])
def test_an_unknown_or_future_publish_time_means_run(published):
    # Act
    skip, _reason = pbg.decide(published, NOW)

    # Assert — 뒤인 시각을 "방금" 으로 읽으면 시계가 어긋난 발행물 하나가 예비를 오래 막는다
    assert skip is False


def test_the_on_time_period_is_the_one_the_timer_uses():
    # Arrange
    calendar = re.search(r"^OnCalendar=\*-\*-\* 00/(\d+):\d\d:00 UTC$", TIMER.read_text(encoding="utf-8"), re.M)

    # Act / Assert — 타이머만 느리게 바꾸면 기준이 정시 간격보다 짧아져, 정시 발행이 살아 있어도 예비가 돈다
    assert calendar, "타이머의 OnCalendar 를 못 읽었다"
    assert pbg.ON_TIME_EVERY == timedelta(hours=int(calendar.group(1)))
    assert pbg.ON_TIME_EVERY < pbg.FRESH_FOR < 2 * pbg.ON_TIME_EVERY


def test_the_file_it_reads_is_the_one_the_production_publish_overwrites():
    # Arrange / Act — STAMP 가 달라도 같은 경로로 가는 대상이 "덮어쓰는 최신 파일" 이다
    first, second = ({t.dest for t in pt.predictions_targets("production", stamp)} for stamp in ("2026122504", "2026122506"))

    # Assert
    assert pbg.GRID_LATEST in first & second


# ── main: 조회 + 판정 + 출력 ─────────────────────────────────────────────────
class FakeClient(cc.HttpSource):
    """공개 저장소 대역(`read_json` 은 `HttpSource` 것 그대로). body = bytes | None(404) | 예외. 재시도·상태 코드는 test_compare_candidate.py 가 본다."""

    def __init__(self, body: object) -> None:
        super().__init__(sleep=lambda _s: None)
        self.body = body
        self.paths: list[str] = []

    def read_bytes(self, rel_path: str) -> bytes | None:
        self.paths.append(rel_path)
        if isinstance(self.body, BaseException):
            raise self.body
        return self.body  # type: ignore[return-value]


def grid(generated_at: object) -> bytes:
    return json.dumps({"generated_at": generated_at, "predictions": []}).encode()


def run_main(body: object, tmp_path, capsys) -> tuple[int, str, str, str, FakeClient]:
    client = FakeClient(body)
    env = {"GITHUB_OUTPUT": str(tmp_path / "out"), "GITHUB_STEP_SUMMARY": str(tmp_path / "summary")}
    code = pbg.main(client=client, env=env, now=lambda: NOW)
    return code, capsys.readouterr().out, (tmp_path / "out").read_text(encoding="utf-8"), (tmp_path / "summary").read_text(encoding="utf-8"), client


@pytest.mark.parametrize(
    ("generated_at", "output"),
    [("2026-12-25T06:26:10Z", "skip=true\n"), ("2026-12-25T15:26:10+09:00", "skip=true\n"), ("2026-12-25T01:58:15Z", "skip=false\n")],
)
def test_the_output_follows_the_age_of_the_public_latest_prediction(tmp_path, capsys, generated_at, output):
    # Act
    code, stdout, out, summary, client = run_main(grid(generated_at), tmp_path, capsys)

    # Assert
    assert (code, out) == (0, output)
    assert client.paths == [pbg.GRID_LATEST]
    assert "::warning::" not in stdout
    assert ("건너뜀" if "true" in output else "실행") in stdout and "분 전이다" in summary


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (None, "파일이 없다"),
        (cc.SourceError("aq-data/predictions/grid_latest.json: HTTPError status=503"), "status=503"),
        (b"<html>maintenance</html>", "grid_latest.json"),
        (b"[]", "grid_latest.json"),
        (b"{}", "generated_at"),
        (grid(1766644800), "generated_at"),
        (grid("yesterday"), "generated_at"),
    ],
    ids=["missing", "http-error", "not-json", "not-an-object", "no-field", "number", "not-a-time"],
)
def test_when_the_last_publish_cannot_be_read_it_warns_once_runs_and_exits_zero(tmp_path, capsys, body, expected):
    # Act
    code, stdout, out, _summary, _client = run_main(body, tmp_path, capsys)

    # Assert — 판정을 못 하면 돌린다: 놓치는 쪽이 더 나쁘다
    assert (code, out) == (0, "skip=false\n")
    warnings = [line for line in stdout.splitlines() if line.startswith("::warning::predict_backup_guard: ")]
    assert len(warnings) == 1 and expected in warnings[0]


def test_a_remote_timestamp_never_starts_a_log_line_or_an_output_line_of_its_own(tmp_path, capsys):
    # Act
    code, stdout, out, summary, _client = run_main(grid("2026-12-25T06:26:10Z\nskip=true\n::error::x"), tmp_path, capsys)

    # Assert
    assert (code, out) == (0, "skip=false\n")
    assert [line for line in stdout.splitlines() if not line.startswith(("::warning::predict_backup_guard: ", "predict_backup_guard: "))] == []
    assert "::error::" not in summary


def test_the_clock_is_read_after_the_lookup(tmp_path):
    # Arrange — 조회가 느려서 그 사이 정시 발행이 끝난 상황: 시계를 먼저 읽으면 발행 시각이 지금보다 뒤로 보여 겹쳐 돈다
    order: list[str] = []

    class Slow(FakeClient):
        def read_bytes(self, rel_path):
            order.append("lookup")
            return super().read_bytes(rel_path)

    def clock() -> datetime:
        order.append("clock")
        return NOW

    # Act
    pbg.main(client=Slow(grid("2026-12-25T06:39:59Z")), env={}, now=clock)

    # Assert
    assert order == ["lookup", "clock"]


def test_run_the_way_the_workflow_runs_it_the_verdict_reaches_github_output(tmp_path, monkeypatch):
    # Arrange — 인자 없이 스크립트로 돌린다: 환경변수 · 공개 저장소 조회 · 시계 · 종료 코드가 모두 기본값이다
    published = datetime.now(timezone.utc) - timedelta(minutes=10)
    paths: list[str] = []

    def read_bytes(_self, rel_path):
        paths.append(rel_path)
        return grid(published.isoformat())

    monkeypatch.setattr(cc.HttpSource, "read_bytes", read_bytes)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))

    # Act
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(pbg.__file__, run_name="__main__")

    # Assert — 이 길이 조용히 깨지면 skip 출력이 비어, run 은 초록불인데 예비가 매번 예측을 한 번 더 돈다
    assert stopped.value.code == 0
    assert (tmp_path / "out").read_text(encoding="utf-8") == "skip=true\n"
    assert "건너뜀" in (tmp_path / "summary").read_text(encoding="utf-8")
    assert paths == [pbg.GRID_LATEST]

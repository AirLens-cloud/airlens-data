#!/usr/bin/env python3
"""ml-predict 의 예비 run 을 "정시 발행이 이어지고 있으면 건너뛴다" 고 정하는 판정 (stdlib 전용, 토큰 없음).

예측은 두 길로 시작한다. 수집 서버의 타이머가 2시간마다 `workflow_dispatch` 로 정시에 시작시키고(`e2-sidecar/`), GitHub `schedule` 은 타이머가
멈췄을 때를 위한 예비로 남아 있다. 예비는 몇 시간씩 늦게 아무 때나 도착한다. 그때 정시 발행이 살아 있으면 같은 일을 한 번 더 하면서
Open-Meteo 무료 조회(하루 10,000번)를 약 360번 더 쓸 뿐이다. 워크플로는 이 판정을 `schedule` 로 시작한 run 에서만 부른다.

판정 기준은 공개 `grid_latest.json` 의 `generated_at` 하나다. 그 나이가 `FRESH_FOR` 안이면 건너뛴다.
시간 칸이 아니라 나이로 정한 이유: 칸으로 보면 그 칸의 정시 발행보다 먼저 온 예비가 "이 칸에는 아직 없다" 며 돌고, 몇 분 뒤 정시 run 이 또 돈다.

건너뛰기는 **최적화일 뿐이라** 판정을 못 하면(조회 실패, 파일 없음, 읽을 수 없는 시각, 지금보다 뒤인 시각) 경고만 남기고 돌린다.
공개 저장소 조회와 시각 읽기는 `band_guard.py` 와 같은 함수를 쓴다(`compare_candidate.HttpSource`, `publish_targets.parse_utc`).

CLI (워크플로가 쓴다):
    predict_backup_guard.py   → $GITHUB_OUTPUT 에 `skip=true|false`, $GITHUB_STEP_SUMMARY 에 요약. 종료 코드는 늘 0 이다.
"""
from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, timezone

import compare_candidate as cc
import publish_targets as pt

GRID_LATEST = "aq-data/predictions/grid_latest.json"  # 운영 발행이 덮어쓰는 최신 예측
ON_TIME_EVERY = timedelta(hours=2)  # 정시 타이머의 주기 — e2-sidecar/systemd/airlens-ml-dispatch.timer 와 같다(시험이 지킨다)
FRESH_FOR = ON_TIME_EVERY + timedelta(minutes=30)  # 러너 대기나 재시도로 정시 발행이 조금 늦어도 이어지는 것으로 본다


def decide(published: datetime | None, now: datetime) -> tuple[bool, str]:
    """(건너뛸지, 이유). 순수 함수 — 두 시각은 tz 가 있고, 모르면 None 이다."""
    if published is None:
        return False, "마지막 발행 시각을 알 수 없어 판정 없이 돌린다"
    if published > now:
        return False, f"마지막 발행 {published.isoformat()} 이 지금보다 뒤라 믿지 않고 돌린다"
    age_min = int((now - published).total_seconds() // 60)
    limit_min = int(FRESH_FOR.total_seconds() // 60)
    if now - published <= FRESH_FOR:
        return True, f"마지막 발행이 {age_min}분 전이다(기준 {limit_min}분) — 정시 발행이 이어지고 있다"
    return False, f"마지막 발행이 {age_min}분 전이다(기준 {limit_min}분) — 정시 발행이 끊겨 예비로 돌린다"


def read_published(client: cc.HttpSource, warnings: list[str]) -> datetime | None:
    """공개 최신 예측의 `generated_at`. 못 읽으면 경고를 모으고 None."""
    try:
        doc = client.read_json(GRID_LATEST)
        if doc is None:
            warnings.append(f"{GRID_LATEST}: 파일이 없다")
            return None
        return pt.parse_utc(doc.get("generated_at"))
    except cc.SourceError as exc:
        warnings.append(str(exc))
    except ValueError as exc:
        warnings.append(f"{GRID_LATEST}: generated_at 을 읽을 수 없다 ({exc})")
    return None


def _append(env: Mapping[str, str], key: str, text: str) -> None:
    """GitHub Actions 가 알려 준 파일(`$GITHUB_OUTPUT`·`$GITHUB_STEP_SUMMARY`)에 덧붙인다. 환경변수가 없으면 건너뛴다."""
    path = env.get(key)
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text)


def main(*, client: cc.HttpSource | None = None, env: Mapping[str, str] | None = None, now: Callable[[], datetime] | None = None) -> int:
    env = os.environ if env is None else env
    warnings: list[str] = []
    published = read_published(client or cc.HttpSource(), warnings)
    # 시계는 조회가 끝난 뒤에 읽는다 — 조회가 느려도 발행 시각이 지금보다 뒤로 보이지 않게
    skip, reason = decide(published, now() if now else datetime.now(timezone.utc))
    verdict = "건너뜀" if skip else "실행"
    for warning in warnings:
        print(f"::warning::predict_backup_guard: {warning}")
    print(f"predict_backup_guard: {verdict} — {reason}")
    _append(env, "GITHUB_OUTPUT", f"skip={'true' if skip else 'false'}\n")
    _append(env, "GITHUB_STEP_SUMMARY", f"### 예비 실행 판정\n\n- 판정: **{verdict}** — {reason}\n\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

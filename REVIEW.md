# 리뷰 규칙

이 레포를 검토할 때 지킬 규칙입니다. 기준 브랜치(main)에서 읽으므로 PR이 자기 심사 기준을 바꿀 수 없습니다. 규칙마다 근거가 있습니다.

## 규칙

- **R-01** · scripts/etl/collect_openaq_bulk.py · 발행 CSV 파일명은 `openaq_<대문자 2자리 국가코드>_(full|multi)_<YYYYMMDD>.csv` 형태를 유지하고, 그 밖의 국가코드 행(예: `-99`)은 그룹핑 전에 제외하며 manifest 항목의 `name`은 폴더 없는 파일명 그대로 둔다 · 확인 방법: `grep -n "ISO2_RE" scripts/etl/collect_openaq_bulk.py` 와 `python3 -m pytest scripts/etl/test_collect_openaq_bulk.py -q` · 근거: e87504bc (collect_openaq_bulk.py에 국가코드 제외 15줄 추가), 50d2aacf (같은 파일에서 `name`은 그대로 두고 `path` 추가)
- **R-02** · scripts/etl/collect_openaq_bulk.py, .github/workflows/openaq-bulk-collect.yml · 매일 파일이 쌓이는 발행 경로는 Hugging Face 폴더당 1만 개 상한을 넘지 않도록 하위 폴더로 나누고, 경로를 바꾸면 PR 본문에 소비자 쪽 변경이 먼저 합쳐졌는지 적는다 · 확인 방법: `grep -n "YYYY-MM\|path" scripts/etl/collect_openaq_bulk.py` 로 폴더 구조를 보고 PR 본문의 소비자 PR 언급을 확인 · 근거: 50d2aacf (collect_openaq_bulk.py·openaq-bulk-collect.yml을 월별 폴더 발행으로 바꿈)
- **R-03** · scripts/etl/collect_cams_global.py · CAMS 회차 선택의 발행 지연 `PUBLISH_LATENCY_HOURS`는 10 아래로 내리지 않는다(00z는 10:00Z, 12z는 22:00Z 이후에만 요청) · 확인 방법: `grep -n "PUBLISH_LATENCY_HOURS" scripts/etl/collect_cams_global.py` 가 10 이상인지 보고 `python3 -m pytest scripts/etl/test_collect_cams_global.py -q` · 근거: eac491b3 (collect_cams_global.py의 지연 7h를 10h로 바꾼 수정, 아직 없는 회차 요청 400 실패 9건)
- **R-04** · scripts/etl/collect_policies/*.py · 정책 수집 결과가 0건이거나 캐시가 비었으면 기존 산출 파일(`cpr.json` 등)을 덮어쓰지 않고 비정상 종료한다 · 확인 방법: `grep -n "sys.exit(1)" scripts/etl/collect_policies/collect_cpr.py` 로 두 경로(빈 캐시·0건)가 남았는지 보고 `python3 -m pytest scripts/etl/test_collect_cpr.py -q` · 근거: 8c556af7 (collect_cpr.py에 0건 실패 9줄 추가)
- **R-05** · scripts/ml/constraints-*.txt, scripts/ml/requirements-*.lock.txt, scripts/etl/requirements-publish.lock.txt · 패키지 버전 핀을 올릴 때는 제약 파일과 해시 고정본을 같은 PR에서 각 고정본 머리 주석의 재생성 명령으로 함께 고친다(손으로 해시를 적지 않는다) · 확인 방법: `git diff --stat origin/main -- scripts/ml scripts/etl/requirements-publish.lock.txt` 로 같은 패키지가 제약·고정본 양쪽에 바뀌었는지 보고 `python3 -m pip check` · 근거: b69c07aa (certifi를 제약 2개와 고정본 3개에서 한 번에 올림), 90a5b1a3 (requirements-publish.lock.txt 사용처 정리와 고정본 설치 통일)
- **R-06** · .github/workflows/*.yml, README.md · 새 Hugging Face 토큰·모델 읽기 토큰을 받는 잡은 레포 secret 직접 참조 대신 main 전용 environment(`hf-write`·`hf-read`)를 선언하고, 새 environment나 secret이 생기면 README 「Secrets」 절을 같은 PR에서 고친다 · 확인 방법: `grep -n "environment:" -A1 .github/workflows/<바뀐 파일>` 과 `git diff origin/main -- README.md` · 근거: 03a8c7ed (band-forecast.yml·ml-predict.yml에 environment `hf-read` 선언, README.md에 11줄 추가)
- **R-07** · contracts/*.schema.json · 이미 발행된 파일(history 포함)이 계속 통과해야 하므로 기존 계약에 새 필드를 추가할 때 `required`에 넣지 않고, 필수로 만들어야 하면 v2 스키마를 새로 만든다 · 확인 방법: `git diff origin/main -- contracts/` 에서 `required` 배열이 늘었는지 보고 `python3 -m pytest scripts -q` · 근거: 43943463 (grid_latest.v1.schema.json에 선택 필드 `met_source`·`met_provenance` 추가, required는 건드리지 않음)
- **R-08** · e2-sidecar/bin/*, e2-sidecar/systemd/* · GitHub 호출용 토큰은 `curl -q -K -` 표준입력 설정으로만 넘기고 명령 인자·환경변수·로그에 싣지 않으며, 토큰 파일은 systemd `LoadCredential`로만 받는다 · 확인 방법: `grep -n "Bearer\|TOKEN" e2-sidecar/bin/*.sh` 가 표준입력 printf 한 곳 외에 없는지, `grep -n "LoadCredential" e2-sidecar/systemd/*.service` · 근거: 176c3368 (dispatch-forecast-collect.sh와 airlens-forecast-dispatch.service 신설)
- **R-09** · README.md, .github/workflows/*.yml · 워크플로의 트리거·발행 주체·시크릿 구성을 바꾸면 README의 해당 표(문서 표·Secrets)를 같은 PR에서 맞춘다 · 확인 방법: `git diff --stat origin/main` 에 바뀐 워크플로와 README.md가 함께 있는지 · 근거: ee5c673b (ml-predict.yml 컷오버와 README.md 3줄), 176c3368 (forecast-collect.yml 정시 dispatch와 README.md), 50d2aacf (openaq-bulk-collect.yml과 README.md)

## 검사

- `python3 -m pip install -r requirements.txt` (Python 3.11, 저장소 밖 가상환경) — 근거: .github/workflows/pr-check.yml
- `python3 -m pytest scripts -q` — ETL 시험과 계약 시험 전체, pr-check.yml이 PR과 main 푸시에서 돌린다
- `gitleaks protect --staged --config=gitleaks.toml --no-banner` — scripts/git-hooks/pre-commit, AGENTS.md

## 보고하지 않음

- scripts/etl/requirements-publish.lock.txt, scripts/ml/requirements-*.lock.txt 의 해시 줄 자체: 머리 주석의 재생성 명령이 만든 출력이므로 줄 단위 문체·정렬은 지적하지 않는다.
- seed/cams_forecast.json: 시험·초기값용 데이터 파일이라 내용 값은 지적하지 않는다.
- review-history.md: 생성기가 다시 만드는 파일이므로 손으로 고치라는 지적을 하지 않는다.
- 한국어 주석·커밋 문구의 길이와 어투: 이 레포의 워크플로·스크립트는 긴 한국어 설명 주석이 관례다.
- .worktrees/, .agent/, .claude/: .gitignore 대상이다.

@review-history.md

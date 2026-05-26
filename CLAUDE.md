# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 프로젝트 개요

에브리타임 동아리·학회 게시판에 정해진 글과 사진을 자동으로 게시하는 GitHub Actions 기반 매크로.

- **대상 게시판**: https://everytime.kr/418760
- **게시 스케줄**: 매주 목요일, 일요일 오전 10:00 KST
- **실행 환경**: GitHub Actions (PC 전원 무관, 무료)
- **게시 내용**: `contents/` 폴더의 제목, 본문, 사진 파일 사용

## 기술 스택

- **Python 3.11**
- **Playwright** — 브라우저 자동화 (로그인, 글 작성, 사진 첨부), headless Chromium
- **python-dotenv** — 로컬 테스트용 계정 정보 관리 (`.env`)
- **GitHub Actions** — 스케줄 실행 (APScheduler 불필요)

## 로컬 개발 환경 설정

```bash
pip install playwright python-dotenv
playwright install chromium
```

`.env` 파일 (로컬 테스트용, git 제외):
```
EVERYTIME_ID=your_id
EVERYTIME_PW=your_password
```

## 실행

```bash
# 즉시 1회 게시 (로컬 테스트)
python post.py

# 디버그 모드 (브라우저 창 표시)
python post.py --debug
```

GitHub Actions에서는 push 또는 스케줄에 따라 자동 실행. 수동 트리거: Actions 탭 → `post` workflow → "Run workflow".

## GitHub 설정

**Repository Secrets** (Settings → Secrets → Actions):
- `EVERYTIME_ID` — 에브리타임 아이디
- `EVERYTIME_PW` — 에브리타임 비밀번호

**스케줄 (UTC 기준)**: KST 10:00 = UTC 01:00
- 목요일: `0 1 * * 4`
- 일요일: `0 1 * * 0`

## 콘텐츠 구조

```
contents/
├── 제목.txt          # 게시글 제목 (단일 라인)
├── 본문.txt          # 게시글 본문 — {DEADLINE} placeholder 포함
└── pictures/
    ├── pic (1).jpg   # 첨부 이미지 (총 9장, 순서대로 첨부)
    └── ...
```

### 지원기간 자동 치환

`본문.txt` 안의 `{DEADLINE}` placeholder는 실행 시 동적으로 날짜 교체.

**계산 규칙**: 게시일이 속한 주(월~일)의 **다음 주 일요일**

| 게시일 예시 | 계산 결과 |
|------------|-----------|
| 목요일 5/29 (5/26~6/1 주) | 다음 주 일요일 = **6/8(일)** |
| 일요일 6/1  (5/26~6/1 주) | 다음 주 일요일 = **6/8(일)** |

출력 포맷: `M/D(일)` — 예: `6/8(일)` (월 앞 0 없음)

```python
from datetime import date, timedelta

def get_deadline(post_date: date) -> str:
    # 이번 주 일요일 (weekday: Mon=0, Sun=6)
    days_until_sunday = (6 - post_date.weekday()) % 7
    this_sunday = post_date + timedelta(days=days_until_sunday)
    next_sunday = this_sunday + timedelta(weeks=1)
    return f"{next_sunday.month}/{next_sunday.day}(일)"
```

## 아키텍처

```
post.py                          # 메인 실행 파일 — 로그인 → 게시판 접속 → 글 작성 → 제출
.github/workflows/post.yml       # 스케줄 정의 + GitHub Actions 실행 설정
contents/                        # 게시 콘텐츠 (코드와 분리)
.env                             # 로컬 전용 계정 정보 (git 제외)
```

로그인 세션은 매 실행마다 새로 시작 (stateless). GitHub Actions에서는 항상 headless 모드. 로컬에서 `--debug` 플래그 시 `headless=False`.

import argparse
import os
import sys
from datetime import date, timedelta
from pathlib import Path

# Windows 콘솔 cp949 → UTF-8 (이모지 포함 텍스트 출력 대응)
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")
if sys.stderr.encoding and sys.stderr.encoding.lower() != "utf-8":
    sys.stderr.reconfigure(encoding="utf-8")

from dotenv import load_dotenv
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
from playwright_stealth import Stealth

load_dotenv()

BOARD_URL = "https://everytime.kr/418760"
LOGIN_URL = "https://account.everytime.kr/login"
CONTENTS_DIR = Path(__file__).parent / "contents"
PICTURES_DIR = CONTENTS_DIR / "pictures"
COOKIES_FILE = Path(__file__).parent / ".cookies.json"


# ── 날짜 계산 ────────────────────────────────────────────────────────────────

def get_deadline(post_date: date) -> str:
    """게시일이 속한 주의 다음 주 일요일. 포맷: M/D(일)"""
    days_until_sunday = (6 - post_date.weekday()) % 7
    this_sunday = post_date + timedelta(days=days_until_sunday)
    next_sunday = this_sunday + timedelta(weeks=1)
    return f"{next_sunday.month}/{next_sunday.day}(일)"


# ── 콘텐츠 로드 ──────────────────────────────────────────────────────────────

def load_contents() -> tuple[str, str]:
    title = (CONTENTS_DIR / "제목.txt").read_text(encoding="utf-8").strip()
    body_raw = (CONTENTS_DIR / "본문.txt").read_text(encoding="utf-8")
    body = body_raw.replace("{DEADLINE}", get_deadline(date.today()))
    return title, body


def get_image_paths() -> list[Path]:
    paths = sorted(
        PICTURES_DIR.glob("pic (*).jpg"),
        key=lambda p: int(p.stem.split("(")[1].rstrip(")")),
    )
    return paths


# ── 브라우저 헬퍼 ─────────────────────────────────────────────────────────────

def _make_stealth() -> Stealth:
    return Stealth(navigator_languages_override=("ko-KR", "ko"))


def _new_context(browser, storage_state=None):
    kwargs = dict(
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        viewport={"width": 1280, "height": 720},
        locale="ko-KR",
        timezone_id="Asia/Seoul",
    )
    if storage_state:
        kwargs["storage_state"] = storage_state
    return browser.new_context(**kwargs)


# ── 쿠키 저장 (--save-cookies) ───────────────────────────────────────────────

def save_cookies() -> None:
    """Headed 브라우저로 로그인 후 세션 쿠키를 .cookies.json에 저장.

    reCAPTCHA v3는 headless 브라우저를 bot으로 판정하므로,
    최초 1회 이 명령으로 쿠키를 저장해두면 이후 headless 실행에서
    로그인 단계를 건너뛸 수 있다.
    """
    everytime_id = os.environ.get("EVERYTIME_ID")
    everytime_pw = os.environ.get("EVERYTIME_PW")
    if not everytime_id or not everytime_pw:
        sys.exit("[!] 오류: EVERYTIME_ID / EVERYTIME_PW 환경변수가 설정되지 않았습니다.")

    print("[+] Headed 브라우저로 로그인 중 (reCAPTCHA 통과용)...")
    with _make_stealth().use_sync(sync_playwright()) as p:
        browser = p.chromium.launch(headless=False)
        context = _new_context(browser)
        page = context.new_page()

        page.goto(LOGIN_URL, wait_until="networkidle")
        page.wait_for_selector('input[name="id"]', timeout=8000)
        page.fill('input[name="id"]', everytime_id)
        page.wait_for_timeout(400)
        page.fill('input[name="password"]', everytime_pw)
        page.wait_for_timeout(400)
        page.click('input[type="submit"]')

        try:
            page.wait_for_url(
                lambda url: "account.everytime.kr" not in url, timeout=15000
            )
        except PlaywrightTimeoutError:
            print("[!] 로그인 실패 — 브라우저 창에서 직접 확인해주세요")
            browser.close()
            sys.exit(1)

        print("[+] 로그인 성공")
        context.storage_state(path=str(COOKIES_FILE))
        print(f"[+] 쿠키 저장 완료: {COOKIES_FILE}")
        print()
        print("=" * 60)
        print("GitHub Actions 설정:")
        print("  Settings → Secrets → Actions → New repository secret")
        print("  Name:  EVERYTIME_COOKIES")
        print("  Value: (아래 JSON 전체 복사)")
        print("=" * 60)
        print(COOKIES_FILE.read_text(encoding="utf-8"))
        print("=" * 60)
        browser.close()


# ── 게시 ─────────────────────────────────────────────────────────────────────

def post(headless: bool = True) -> None:
    title, body = load_contents()
    images = get_image_paths()

    print(f"[+] 제목: {title}")
    print(f"[+] 지원기간: {get_deadline(date.today())}")
    print(f"[+] 이미지: {len(images)}장")

    # GitHub Actions: EVERYTIME_COOKIES secret → .cookies.json
    cookies_env = os.environ.get("EVERYTIME_COOKIES")
    if cookies_env:
        COOKIES_FILE.write_text(cookies_env, encoding="utf-8")
        print("[+] 환경변수에서 쿠키 로드")

    use_cookies = COOKIES_FILE.exists()
    if not use_cookies:
        everytime_id = os.environ.get("EVERYTIME_ID")
        everytime_pw = os.environ.get("EVERYTIME_PW")
        if not everytime_id or not everytime_pw:
            sys.exit("[!] 오류: EVERYTIME_ID / EVERYTIME_PW 환경변수가 설정되지 않았습니다.")

    with _make_stealth().use_sync(sync_playwright()) as p:
        browser = p.chromium.launch(headless=headless)

        if use_cookies:
            context = _new_context(browser, storage_state=str(COOKIES_FILE))
            page = context.new_page()
            print("[+] 저장된 쿠키로 로그인 건너뜀")

            # 세션 유효성 확인
            page.goto("https://everytime.kr", wait_until="networkidle")
            if "account.everytime.kr" in page.url:
                print("[!] 쿠키 만료 — python post.py --save-cookies 재실행 필요")
                browser.close()
                sys.exit(1)
        else:
            context = _new_context(browser)
            page = context.new_page()

            # ── 1. 로그인 ────────────────────────────────────────────────────
            print("[+] 로그인 중...")
            page.goto(LOGIN_URL, wait_until="networkidle")
            try:
                page.wait_for_selector('input[name="id"]', timeout=8000)
                page.fill('input[name="id"]', os.environ["EVERYTIME_ID"])
                page.wait_for_timeout(300)
                page.fill('input[name="password"]', os.environ["EVERYTIME_PW"])
                page.wait_for_timeout(300)
                page.click('input[type="submit"]')
                page.wait_for_url(
                    lambda url: "account.everytime.kr" not in url, timeout=10000
                )
                print("[+] 로그인 성공")
            except PlaywrightTimeoutError:
                print("[!] 로그인 실패 (reCAPTCHA 차단)")
                print("[!] python post.py --save-cookies 로 쿠키를 먼저 저장하세요")
                browser.close()
                sys.exit(1)

        # ── 2. 게시판 이동 ───────────────────────────────────────────────────
        print("[+] 게시판 이동...")
        page.goto(BOARD_URL, wait_until="networkidle")

        # ── 3. '연합' 탭 클릭 ───────────────────────────────────────────────
        print("[+] '연합' 탭 선택...")
        page.wait_for_selector("div.wrap.categories", timeout=8000)
        page.locator("div.category").filter(has_text="연합").click()
        page.wait_for_load_state("networkidle")

        # ── 4. 글쓰기 버튼 클릭 ─────────────────────────────────────────────
        print("[+] 글쓰기 버튼 클릭...")
        page.wait_for_selector("#writeArticleButton", timeout=8000)
        page.click("#writeArticleButton")
        page.wait_for_selector('form.write', timeout=8000)

        # ── 5. 폼 내 '연합' 라디오버튼 선택 ────────────────────────────────
        page.check('#category_2')

        # ── 6. 제목 입력 ─────────────────────────────────────────────────────
        page.fill('input[name="title"]', title)

        # ── 7. 본문 입력 ─────────────────────────────────────────────────────
        page.fill('textarea[name="text"]', body)

        # ── 8. 이미지 첨부 ───────────────────────────────────────────────────
        if images:
            print(f"[+] 이미지 첨부 중 ({len(images)}장)...")
            page.set_input_files('form.write input[type="file"]', [str(img) for img in images])
            print("[+] 이미지 업로드 대기...")
            page.wait_for_function(
                "document.querySelectorAll('li.thumbnail.loading').length === 0",
                timeout=60000,
            )
            print("[+] 이미지 업로드 완료")

        # ── 9. 익명 체크 ─────────────────────────────────────────────────────
        # <li title="익명" class="anonym"></li>
        page.locator('ul.option li.anonym').click()
        page.wait_for_timeout(500)
        print("[+] 익명 설정 완료")

        # ── 10. 제출 ─────────────────────────────────────────────────────────
        # <li title="완료" class="submit"></li>  ← button/input이 아닌 li 요소
        # 클릭 시 커뮤니티 이용규칙 confirm 다이얼로그가 뜸 → accept() 필요
        post_blocked = []

        def _handle_dialog(d):
            msg = d.message
            if "너무 자주" in msg or "작성할 수 없" in msg:
                post_blocked.append(msg)
            d.accept()

        page.on("dialog", _handle_dialog)
        print("[+] 게시글 등록 중...")
        page.locator('ul.option li.submit').click()

        # form.write 가 사라지면 제출 성공 (AJAX 완료 후 폼 제거됨)
        try:
            page.wait_for_selector('form.write', state='detached', timeout=15000)
            print("[+] 게시 완료!")
        except PlaywrightTimeoutError:
            if post_blocked:
                print("[!] 게시 실패 — 너무 자주 글을 작성할 수 없습니다 (3일 제한)")
            else:
                print("[!] 게시 실패 — 폼이 사라지지 않음")
            browser.close()
            sys.exit(1)

        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="에브리타임 자동 게시 스크립트")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="브라우저 창 표시 (headless=False).",
    )
    parser.add_argument(
        "--save-cookies",
        action="store_true",
        help="Headed 브라우저로 로그인 후 쿠키 저장. GitHub Actions 초기 설정 시 1회 실행.",
    )
    args = parser.parse_args()

    if args.save_cookies:
        save_cookies()
    else:
        post(headless=not args.debug)

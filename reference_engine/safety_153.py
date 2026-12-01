import re
import json
from pathlib import Path

from playwright.sync_api import expect
from openpyxl import load_workbook

from main import (
    BASE, ROOT, PENDING, COMPLETED,
    TODO, ensure_login, validate_assets
)

from state_manager import (
    register, get, update, digest
)

WAITING = (
    "https://designhub.miricanvas.com"
    "/ko/element/waiting"
)

UPLOADED = ROOT / "02A_업로드완료"


def migrate_history():
    count = 0

    for root, status in [
        (COMPLETED, "SUBMITTED"),
        (ROOT / "04_승인완료", "APPROVED")
    ]:
        if not root.is_dir():
            continue

        for path in sorted(root.rglob("*.png")):
            asset_id = register(
                path.parent.name, path
            )

            old = get(asset_id)

            if old["status"] != status:
                update(
                    asset_id,
                    status,
                    "기존 로컬 완료 폴더 기록"
                )

            count += 1

    print("기존 완료 기록 통합:", count, "장")


def check_keywords(metadata):
    wb = load_workbook(
        metadata,
        read_only=True,
        data_only=True
    )

    try:
        rows = list(wb.active.values)
    finally:
        wb.close()

    for row in rows[1:]:
        if not any(v is not None for v in row):
            continue

        keywords = [
            word.strip()
            for word in str(row[2]).split(",")
            if word.strip()
        ]

        if len(keywords) != 8:
            raise RuntimeError(
                "키워드 8개 기준 불일치: "
                + str(row[0])
            )

        if len(set(keywords)) != 8:
            raise RuntimeError(
                "키워드 중복: " + str(row[0])
            )


def discover_new_files(engine):
    count = 0

    for folder in sorted(PENDING.iterdir()):
        if not folder.is_dir():
            continue

        images = sorted(folder.glob("*.png"))

        if not images:
            continue

        metadata = engine.check_metadata(
            folder, images
        )

        check_keywords(metadata)

        fresh = [
            path for path in images
            if get(digest(path)) is None
        ]

        if not fresh:
            continue

        validate_assets(fresh)

        for path in fresh:
            asset_id = register(
                folder.name, path
            )

            print(
                "신규 검증 대상:",
                path.name
            )

            count += 1

    print("신규 파일 DB 등록:", count, "장")


def inventory(page, url):
    page.goto(
        url,
        wait_until="domcontentloaded"
    )

    if "/login" in page.url:
        raise RuntimeError(
            "로그인 세션 확인 필요"
        )

    total = page.get_by_text(
        re.compile(
            r"^총\s*[\d,]+개의 콘텐츠$"
        )
    ).filter(visible=True)

    expect(total).to_have_count(
        1, timeout=20000
    )

    previous = None

    for attempt in range(20):
        label = total.inner_text()

        number = int(
            re.search(
                r"[\d,]+", label
            ).group().replace(",", "")
        )

        names = page.locator(
            "article:visible"
        ).evaluate_all("""
            cards => cards.map(card => {
                const titles = Array.from(
                    card.querySelectorAll('span[title]')
                ).map(el => el.getAttribute('title'));

                const images = Array.from(
                    card.querySelectorAll('img[alt]')
                ).map(el => el.getAttribute('alt'));

                return titles.find(
                    name => images.includes(name)
                ) || null;
            })
        """)

        if (
            len(names) == number
            and all(names)
            and len(set(names)) == number
        ):
            current = tuple(sorted(names))

            if current == previous:
                print(
                    "플랫폼 목록 검증:",
                    number, "장"
                )
                return set(names)

            previous = current
        else:
            previous = None

        page.wait_for_timeout(1000)

    raise RuntimeError(
        "전체 목록 확인 불가. "
        "중복 방지를 위해 등록 중단."
    )


def classify_safely(page, folder, images, assets):
    draft = inventory(page, TODO)
    waiting = inventory(page, WAITING)

    for path in images:
        asset_id = assets[path.name]
        old = get(asset_id)
        name = path.name

        if name in draft and name in waiting:
            update(
                asset_id,
                "UNKNOWN",
                error="양쪽 목록에 동일 파일 존재"
            )
            raise RuntimeError(
                "중복 상태 발견: " + name
            )

        if old["status"] in (
            "SUBMITTED", "APPROVED"
        ):
            if name in draft:
                raise RuntimeError(
                    "기존 제출 파일이 제출 예정에 존재: "
                    + name
                )

            print("기존 제출 보호:", name)
            continue

        if name in waiting:
            update(
                asset_id,
                "SUBMITTED",
                "심사 대기 실제 목록 확인"
            )
            continue

        if name in draft:
            if old["status"] in (
                "SUBMITTING", "UNKNOWN"
            ):
                raise RuntimeError(
                    "이전 제출 결과 확인 필요: "
                    + name
                )

            update(
                asset_id,
                "UPLOADED",
                "제출 예정 실제 목록 확인"
            )
            continue

        if old["status"] != "READY":
            update(
                asset_id,
                "UNKNOWN",
                error="이전 실행 파일의 상태 불명확"
            )

            raise RuntimeError(
                "자동 재등록 금지: " + name
            )

        update(
            asset_id,
            "READY",
            "로컬 중복 검사 및 현재 목록 대조"
        )

        print("신규 등록대기 확인:", name)


def remaining_capacity(page):
    page.goto(TODO)
    ensure_login(page)

    pattern = re.compile(
        r"최대\s*(\d+)\s*개의 요소를 제출"
    )

    banner = page.get_by_text(pattern).filter(
        visible=True
    )

    expect(banner).to_have_count(
        1, timeout=15000
    )

    text = banner.inner_text()
    match = pattern.search(text)

    if not match:
        raise RuntimeError(
            "제출 가능 수량 확인 실패"
        )

    capacity = int(match.group(1))

    print(
        "현재 추가 제출 가능:",
        capacity, "장"
    )

    return capacity


def install(engine):
    original_run = engine.run
    original_submit = engine.submit_one
    original_metadata = engine.check_metadata

    def checked_metadata(folder, images):
        metadata = original_metadata(
            folder, images
        )

        check_keywords(metadata)

        return metadata

    def guarded_submit(page, path, asset_id):
        if get(asset_id)["status"] in (
            "SUBMITTED", "APPROVED"
        ):
            print("기존 제출 제외:", path.name)
            return

        if remaining_capacity(page) <= 0:
            raise RuntimeError(
                "제출 가능 수량 소진. "
                "업로드완료 폴더에서 대기."
            )

        original_submit(
            page, path, asset_id
        )

    def guarded_run(mode):
        engine.setup()

        migrate_history()

        if mode in ("all", "upload"):
            discover_new_files(engine)

        original_run(mode)

    engine.classify = classify_safely
    engine.check_metadata = checked_metadata
    engine.submit_one = guarded_submit
    engine.run = guarded_run


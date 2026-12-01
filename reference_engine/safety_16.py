import json
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

import main as legacy
import safety_153 as safety
import submit_engine

from state_manager import (
    register, get, update, digest, all_assets
)

BASE = legacy.BASE
TODO = legacy.TODO
UPLOAD = legacy.UPLOAD
WAITING = safety.WAITING

RECOVERY = BASE / "V16_UPLOAD_RECOVERY.json"


def same_route(page, url):
    a = urlsplit(page.url)
    b = urlsplit(url)

    return (
        a.netloc == b.netloc
        and a.path.rstrip("/") == b.path.rstrip("/")
    )


def go_list(page, url):
    page.goto(
        url,
        wait_until="domcontentloaded"
    )

    page.wait_for_url(
        lambda u: (
            urlsplit(u).netloc == urlsplit(url).netloc
            and urlsplit(u).path.rstrip("/")
            == urlsplit(url).path.rstrip("/")
        ),
        timeout=20000
    )

    label = (
        "제출 예정"
        if url == TODO
        else "심사 대기"
    )

    heading = page.get_by_role(
        "heading", name=label, exact=True
    ).or_(
        page.locator("main").get_by_text(
            label, exact=True
        )
    ).filter(visible=True)

    expect(heading.first).to_be_visible(
        timeout=20000
    )

    total = page.get_by_text(
        re.compile(r"^총\s*[\d,]+개의 콘텐츠$")
    ).filter(visible=True)

    expect(total).to_have_count(
        1, timeout=20000
    )

    if not same_route(page, url):
        raise RuntimeError(
            "목록 페이지 이동 실패"
        )

    return total


def scroll_cards(page, reset=False):
    cards = page.locator("article:visible")

    if not cards.count():
        return False

    return cards.first.evaluate("""
        (el, reset) => {
            let node = el.parentElement;

            while (node) {
                const css = getComputedStyle(node);

                if (
                    /auto|scroll/.test(css.overflowY)
                    && node.scrollHeight >
                       node.clientHeight + 10
                ) break;

                node = node.parentElement;
            }

            node = node || document.scrollingElement;

            const before = node.scrollTop;

            if (reset) {
                node.scrollTop = 0;
            } else {
                node.scrollTop += Math.max(
                    200,
                    Math.floor(node.clientHeight * 0.7)
                );
            }

            return node.scrollTop !== before;
        }
    """, reset)


def inventory(page, url):
    total = go_list(page, url)

    page.wait_for_timeout(1000)

    number = int(
        re.search(
            r"[\d,]+",
            total.inner_text()
        ).group().replace(",", "")
    )

    names = set()

    if number == 0:
        page.wait_for_timeout(1000)

        if (
            same_route(page, url)
            and page.locator(
                "article:visible"
            ).count() == 0
        ):
            return names

        raise RuntimeError(
            "빈 목록 상태 검증 실패"
        )

    page.locator(
        "article:visible"
    ).first.wait_for(
        state="visible",
        timeout=20000
    )

    scroll_cards(page, True)

    for attempt in range(80):
        page.wait_for_timeout(500)

        current = page.locator(
            "article:visible"
        ).evaluate_all("""
            cards => cards.map(card => {
                const titles = Array.from(
                    card.querySelectorAll('span[title]')
                ).map(x => x.getAttribute('title'));

                const images = Array.from(
                    card.querySelectorAll('img[alt]')
                ).map(x => x.getAttribute('alt'));

                return titles.find(
                    x => images.includes(x)
                ) || null;
            })
        """)

        current = [x for x in current if x]

        if len(current) != len(set(current)):
            raise RuntimeError(
                "동일 파일명 중복 발견"
            )

        names.update(current)

        if len(names) == number:
            break

        if len(names) > number:
            raise RuntimeError(
                "목록 수량 불일치"
            )

        moved = scroll_cards(page)

        if not moved:
            page.wait_for_timeout(1000)

    if len(names) != number:
        raise RuntimeError(
            f"전체 목록 확인 실패: "
            f"{len(names)}/{number}장"
        )

    if not same_route(page, url):
        raise RuntimeError(
            "조회 중 페이지 변경 감지"
        )

    final_number = int(
        re.search(
            r"[\d,]+",
            total.inner_text()
        ).group().replace(",", "")
    )

    if final_number != number:
        raise RuntimeError(
            "조회 중 콘텐츠 수량 변경"
        )

    scroll_cards(page, True)

    print(
        "제출 예정" if url == TODO else "심사 대기",
        "목록 검증:", number, "장"
    )

    return names


def remaining_capacity(page):
    go_list(page, TODO)

    pattern = re.compile(
        r"최대\s*(\d+)\s*개의 요소를 제출"
    )

    banner = page.get_by_text(
        pattern
    ).filter(visible=True)

    expect(banner).to_have_count(
        1, timeout=15000
    )

    match = pattern.search(
        banner.inner_text()
    )

    if not match:
        raise RuntimeError(
            "제출 가능 수량 확인 실패"
        )

    capacity = int(match.group(1))

    print("추가 제출 가능:", capacity, "장")

    return capacity


def open_upload(page):
    go_list(page, TODO)

    buttons = page.get_by_role(
        "button",
        name="콘텐츠 업로드",
        exact=True
    ).filter(visible=True)

    expect(buttons.first).to_be_visible()

    candidates = []

    for i in range(buttons.count()):
        button = buttons.nth(i)
        box = button.bounding_box()

        if box:
            candidates.append((box["y"], i))

    if not candidates:
        raise RuntimeError(
            "콘텐츠 업로드 버튼 식별 실패"
        )

    candidates.sort()

    if (
        len(candidates) > 1
        and candidates[0][0] == candidates[1][0]
    ):
        raise RuntimeError(
            "업로드 버튼 중복 식별"
        )

    buttons.nth(
        candidates[0][1]
    ).click()

    page.wait_for_url(
        lambda u: (
            urlsplit(u).netloc
            == urlsplit(TODO).netloc
            and urlsplit(u).path.rstrip("/")
            not in (
                urlsplit(TODO).path.rstrip("/"),
                urlsplit(WAITING).path.rstrip("/"),
                "/ko/login"
            )
        ),
        timeout=20000
    )

    print("콘텐츠 업로드 화면:", page.url)


def click_button(page, name, timeout=60000):
    button = page.get_by_role(
        "button", name=name, exact=True
    ).filter(visible=True)

    expect(button).to_have_count(
        1, timeout=timeout
    )

    expect(button).to_be_enabled(
        timeout=timeout
    )

    button.click()

    print("버튼 실행:", name)


def upload_new(page, images, metadata):
    open_upload(page)

    main_area = page.get_by_role("main")

    expect(main_area).to_be_visible(
        timeout=20000
    )

    inputs = main_area.locator(
        'input[type="file"]'
    )

    if inputs.count() == 0:
        trigger = main_area.get_by_role(
            "button"
        ).filter(
            has_text=re.compile("^$")
        ).filter(visible=True)

        expect(trigger).to_have_count(
            1, timeout=15000
        )

        trigger.click()

    expect(inputs).to_have_count(
        1, timeout=20000
    )

    accept = (
        inputs.get_attribute("accept") or ""
    ).lower()

    if accept and not any(
        x in accept for x in ["image", "png", "*"]
    ):
        raise RuntimeError(
            "PNG 업로드 입력 요소 불일치"
        )

    inputs.set_input_files(
        [str(path) for path in images]
    )

    print("PNG 파일 전달:", len(images), "장")

    click_button(page, "다음", 90000)

    click_button(page, "CSV 업로드")
    click_button(page, "CSV 업로드")

    excel_input = page.locator(
        'input[type="file"]'
    )

    expect(excel_input).to_have_count(
        1, timeout=20000
    )

    excel_input.set_input_files(
        str(metadata)
    )

    click_button(page, "등록하기")
    click_button(page, "확인")

    print("이미지 및 Excel 전달 완료")


def recover_known_upload(folder, images, assets, draft, waiting):
    if not RECOVERY.exists():
        return

    token = json.loads(
        RECOVERY.read_text(
            encoding="utf-8-sig"
        )
    )

    if token["batch"] != folder.name:
        return

    if token["assets"] != assets:
        raise RuntimeError(
            "복구 대상 파일 해시 불일치"
        )

    names = set(assets)

    if names & (draft | waiting):
        raise RuntimeError(
            "기존 플랫폼 콘텐츠 발견. "
            "자동 초기화 금지."
        )

    if any(
        get(assets[p.name])["status"]
        not in ("UPLOADING", "UNKNOWN")
        for p in images
    ):
        raise RuntimeError(
            "기존 복구 상태 불일치"
        )

    legacy.validate_assets(images)

    RECOVERY.unlink()

    for path in images:
        update(
            assets[path.name],
            "READY",
            "이전 업로드 중단 복구 및 "
            "실제 플랫폼 목록 대조 완료"
        )

    print("이전 업로드 오류 복구 완료")


def classify(page, folder, images, assets):
    draft = inventory(page, TODO)
    waiting = inventory(page, WAITING)

    recover_known_upload(
        folder, images, assets, draft, waiting
    )

    for path in images:
        name = path.name
        asset_id = assets[name]
        old = get(asset_id)
        status = old["status"]

        if name in draft and name in waiting:
            raise RuntimeError(
                "양쪽 목록에 동일 파일 존재: "
                + name
            )

        if status in ("SUBMITTED", "APPROVED"):
            if name in draft:
                raise RuntimeError(
                    "기존 제출 파일 중복: " + name
                )

            print("기존 제출 보호:", name)
            continue

        if name in waiting:
            update(
                asset_id,
                "SUBMITTED",
                "실제 심사 대기 목록 확인"
            )
            continue

        if name in draft:
            if status not in (
                "UPLOADED", "AI_CHECKED"
            ):
                update(
                    asset_id,
                    "UNKNOWN",
                    error="기존 메타데이터 확인 필요"
                )

                raise RuntimeError(
                    "기존 업로드 검증 필요: " + name
                )

            update(
                asset_id,
                "UPLOADED",
                "실제 제출 예정 목록 확인"
            )

            continue

        if status != "READY":
            update(
                asset_id,
                "UNKNOWN",
                error="이전 작업 결과 확인 필요"
            )

            raise RuntimeError(
                "재업로드 안전 중단: " + name
            )

        print("신규 등록대기 확인:", name)


def upload_batch(page, images, metadata, assets):
    draft = inventory(page, TODO)
    waiting = inventory(page, WAITING)

    if set(assets) & (draft | waiting):
        raise RuntimeError(
            "신규 업로드 대상 중복 발견"
        )

    legacy.validate_assets(images)

    for path in images:
        update(
            assets[path.name],
            "UPLOADING"
        )

    upload_new(page, images, metadata)

    draft = inventory(page, TODO)
    waiting = inventory(page, WAITING)

    for path in images:
        asset_id = assets[path.name]

        if (
            path.name not in draft
            or path.name in waiting
        ):
            raise RuntimeError(
                "업로드 결과 확인 실패: "
                + path.name
            )

        update(
            asset_id,
            "UPLOADED",
            "제출 예정 목록에서 확인"
        )

        print("업로드 완료:", path.name)


def verify_file(page, path):
    result = inventory(page, WAITING)

    if path.name in result:
        print("심사 대기 확인:", path.name)
        return True

    return False


def install16(engine):
    safety.inventory = inventory
    safety.remaining_capacity = remaining_capacity

    engine.classify = classify
    engine.upload_batch = upload_batch
    engine.verify_file = verify_file

    submit_engine.verify_file = verify_file

    def run(mode):
        engine.setup()

        safety.migrate_history()

        if mode in ("all", "upload"):
            safety.discover_new_files(engine)

        folders = []

        if mode in ("all", "submit"):
            folders.extend(
                sorted(engine.UPLOADED.iterdir())
            )

        if mode in ("all", "upload"):
            folders.extend(
                sorted(engine.PENDING.iterdir())
            )

        folders = [
            folder for folder in folders
            if folder.is_dir()
        ]

        if not folders:
            print("처리할 콘텐츠 없음")
            return

        with sync_playwright() as p:
            context = legacy.open_profile(p)

            try:
                page = context.new_page()
                page.set_default_timeout(15000)

                page.goto(TODO)
                legacy.ensure_login(page)

                print("미리캔버스 로그인 확인")

                for folder in folders:
                    try:
                        engine.process_folder(
                            page, folder, mode
                        )

                    except Exception as error:
                        for row in all_assets():
                            if (
                                row["batch"] == folder.name
                                and row["status"] in (
                                    "UPLOADING",
                                    "SUBMITTING"
                                )
                            ):
                                update(
                                    row["asset_id"],
                                    "UNKNOWN",
                                    evidence=(
                                        row.get("evidence")
                                        or ""
                                    ),
                                    error=str(error)[:1000]
                                )

                        legacy.capture_error(
                            page, error
                        )

                        print("작업 오류:", error)
                        print(
                            "미확인 파일 재등록 금지"
                        )

                        raise

                print("v1.6 작업 종료")

            finally:
                context.close()

    engine.run = run


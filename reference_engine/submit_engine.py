import re
import time
from playwright.sync_api import expect

from main import (
    TODO,
    ensure_login,
    select_images,
    apply_ai,
    exact_count_button,
    item_locator
)

from state_manager import update

WAITING = (
    "https://designhub.miricanvas.com"
    "/ko/element/waiting"
)



def verify_file(page, path):
    from playwright.sync_api import expect

    page.goto(
        WAITING,
        wait_until="domcontentloaded"
    )

    if "/login" in page.url:
        raise RuntimeError(
            "로그인 인증 필요"
        )

    item = item_locator(
        page, path.name
    ).filter(
        has_text="심사 대기"
    )

    try:
        expect(item).to_have_count(
            1, timeout=10000
        )

        expect(item).to_be_visible()

        print("심사 대기 확인:", path.name)

        return True

    except AssertionError:
        if item.count() > 1:
            raise RuntimeError(
                "심사 대기 파일 중복 식별: "
                + path.name
            )
        return False



def wait_receipt(page, path):
    deadline = time.monotonic() + 120

    while time.monotonic() < deadline:
        if verify_file(page, path):
            return True

        page.wait_for_timeout(2000)

    return False


def submit_one(page, path, asset_id):
    if verify_file(page, path):
        update(
            asset_id,
            "SUBMITTED",
            "심사 대기에서 파일 확인"
        )
        print("이미 제출됨:", path.name)
        return

    page.goto(TODO)
    ensure_login(page)

    item = item_locator(page, path.name)

    expect(item).to_have_count(
        1, timeout=15000
    )

    select_images(page, [path])

    exact_count_button(
        page, 1, "개 승인 요청하기"
    )

    apply_ai(page)

    update(
        asset_id,
        "AI_CHECKED",
        "AI 체크 상태 확인"
    )

    exact_count_button(
        page, 1, "개 승인 요청하기"
    ).click()

    save = page.get_by_role(
        "button",
        name="저장하고 계속",
        exact=True
    )

    agreement = page.get_by_role(
        "checkbox",
        name="위 내용을 확인했어요"
    )

    expect(
        save.or_(agreement).first
    ).to_be_visible(timeout=30000)

    if save.is_visible():
        save.click()

    expect(agreement).to_be_visible(
        timeout=30000
    )

    agreement.check()

    button = exact_count_button(
        page, 1, "개 콘텐츠 제출하기"
    )

    expect(button).to_be_enabled()

    update(asset_id, "SUBMITTING")

    button.click()

    expect(button).to_be_hidden(
        timeout=120000
    )

    if not wait_receipt(page, path):
        update(
            asset_id,
            "UNKNOWN",
            error="심사 제출 결과 미확인"
        )
        raise RuntimeError(
            "제출 결과 불명확. 자동 재제출 금지: "
            + path.name
        )

    update(
        asset_id,
        "SUBMITTED",
        "심사 대기 파일명 검증"
    )

    print("심사 제출 완료:", path.name)

import re
from playwright.sync_api import expect
from main import (
    upload_new,
    item_locator,
    select_images,
    apply_ai,
    TODO,
    ensure_login
)

from state_manager import update



def find_draft(page, path):
    from playwright.sync_api import expect

    item = item_locator(page, path.name)

    try:
        expect(item).to_have_count(
            1, timeout=10000
        )
        expect(item).to_be_visible()
        return True

    except AssertionError:
        if item.count() > 1:
            raise RuntimeError(
                "제출 예정 파일 중복 식별: "
                + path.name
            )
        return False



def prepare_existing(page, path, asset_id):
    page.goto(TODO)
    ensure_login(page)

    if not find_draft(page, path):
        update(
            asset_id,
            "UNKNOWN",
            error="기존 업로드 확인 불가"
        )
        raise RuntimeError(
            "제출 예정 파일을 찾을 수 없습니다: "
            + path.name
        )

    update(
        asset_id,
        "UPLOADED",
        "제출 예정 목록에서 파일 확인"
    )

    print("기존 업로드 확인:", path.name)


def upload_batch(page, images, metadata, assets):
    page.goto(TODO)
    ensure_login(page)

    for path in images:
        if find_draft(page, path):
            raise RuntimeError(
                "이미 업로드된 파일 발견: "
                + path.name
            )

    for path in images:
        update(
            assets[path.name],
            "UPLOADING"
        )


    try:
        upload_new(page, images, metadata)

    except Exception as error:
        from pathlib import Path
        from datetime import datetime
        import json

        errors = Path("errors")
        errors.mkdir(exist_ok=True)

        stamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S"
        )

        screenshot = errors / (
            stamp + "_upload_error.png"
        )

        page.screenshot(
            path=str(screenshot),
            full_page=True
        )

        buttons = page.get_by_role(
            "button"
        ).all_inner_texts()

        diagnostic = {
            "url": page.url,
            "error": str(error),
            "buttons": buttons
        }

        output = errors / (
            stamp + "_upload_error.json"
        )

        output.write_text(
            json.dumps(
                diagnostic,
                ensure_ascii=False,
                indent=2
            ),
            encoding="utf-8"
        )

        print("업로드 오류 화면 저장:", screenshot)
        print("업로드 오류 진단 저장:", output)

        raise


    page.goto(TODO)
    ensure_login(page)

    for path in images:
        if not find_draft(page, path):
            update(
                assets[path.name],
                "UNKNOWN",
                error="업로드 결과 불명확"
            )
            raise RuntimeError(
                "업로드 결과 확인 실패: "
                + path.name
            )

        update(
            assets[path.name],
            "UPLOADED",
            "제출 예정 목록 확인"
        )

        print("업로드 완료:", path.name)

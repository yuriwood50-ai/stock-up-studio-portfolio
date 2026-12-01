# Public reference snapshot: execution disabled; use demo.py.
raise RuntimeError("Reference source only. Run demo.py instead.")

import json
import shutil
import sys
import msvcrt
from pathlib import Path
from datetime import datetime

from playwright.sync_api import sync_playwright

from main import (
    ROOT, PENDING, COMPLETED,
    RECORDS, BASE, TODO,
    open_profile, ensure_login,
    save_json, validate_assets
)

from openpyxl import load_workbook

import alerts

from state_manager import (
    register, get, update, all_assets
)

from upload_engine import (
    upload_batch, prepare_existing
)

from submit_engine import (
    verify_file, submit_one
)


UPLOADED = ROOT / "02A_업로드완료"


def setup():
    UPLOADED.mkdir(exist_ok=True)


def check_metadata(folder, images):
    metadata = folder / "metadata.xlsx"

    wb = load_workbook(
        metadata,
        read_only=True,
        data_only=True
    )

    try:
        rows = list(wb.active.values)
    finally:
        wb.close()

    expected = [
        "fileName", "elementName",
        "keywords", "tier", "contentType"
    ]

    if list(rows[0]) != expected:
        raise RuntimeError("Excel 양식 오류")

    data = [
        row for row in rows[1:]
        if any(v is not None for v in row)
    ]

    names = [str(row[0]) for row in data]

    if len(names) != len(set(names)):
        raise RuntimeError("Excel 파일명 중복")

    if set(names) != {p.stem for p in images}:
        raise RuntimeError("Excel 파일명 불일치")

    for row in data:
        if not row[1] or not row[2]:
            raise RuntimeError("제목 또는 키워드 누락")

        if row[3] != "Premium":
            raise RuntimeError("Premium 설정 불일치")

        if row[4] != "PNG element":
            raise RuntimeError("콘텐츠 유형 오류")

    return metadata


def classify(page, folder, images, assets):
    from upload_engine import find_draft

    for path in images:
        asset_id = assets[path.name]
        old = get(asset_id)

        # Previously confirmed submissions are protected.
        if old["status"] == "SUBMITTED":
            continue

        if verify_file(page, path):
            update(
                asset_id,
                "SUBMITTED",
                "심사 대기 목록 확인"
            )
            continue

        page.goto(TODO)
        ensure_login(page)

        if find_draft(page, path):
            if old["status"] in (
                "SUBMITTING", "UNKNOWN"
            ):
                update(
                    asset_id,
                    "UNKNOWN",
                    error="이전 제출 시도 결과 확인 필요"
                )
            else:
                update(asset_id, "UPLOADED")
            continue

        if old["status"] != "READY":
            update(
                asset_id,
                "UNKNOWN",
                error="플랫폼 상태 확인 불가"
            )


def process_folder(page, folder, mode):
    images = sorted(folder.glob("*.png"))

    if not images:
        return

    metadata = check_metadata(folder, images)

    assets = {
        path.name: register(
            folder.name, path
        )
        for path in images
    }

    classify(page, folder, images, assets)

    statuses = {
        path.name: get(
            assets[path.name]
        )["status"]
        for path in images
    }

    print("배치:", folder.name)

    for name, status in statuses.items():
        print(name, status)

    if "UNKNOWN" in statuses.values():
        print("상태 불명확 파일 발견. 배치 중단.")
        unclear = [
            name for name, status in statuses.items()
            if status == "UNKNOWN"
        ]
        alerts.notify_failure(
            "상태 불명확 파일 발견 (" + folder.name + "): "
            + ", ".join(unclear),
            step="classify",
            page=page
        )
        return False

    fresh = [
        path for path in images
        if statuses[path.name] == "READY"
    ]

    if mode in ("all", "upload") and fresh:
        # Existing Excel describes the complete batch.
        # Mixed uploads need a separate metadata file.
        if len(fresh) != len(images):
            raise RuntimeError(
                "일부만 신규인 배치는 자동 업로드 중단"
            )

        validate_assets(fresh)

        upload_batch(
            page, fresh, metadata, assets
        )

    states = [
        get(assets[path.name])["status"]
        for path in images
    ]

    if (
        folder.parent == PENDING
        and all(s in (
            "UPLOADED",
            "AI_CHECKED",
            "SUBMITTED"
        ) for s in states)
    ):
        target = UPLOADED / folder.name

        if target.exists():
            raise RuntimeError("업로드완료 폴더 중복")

        shutil.move(str(folder), str(target))

        folder = target
        images = sorted(folder.glob("*.png"))

        print("업로드완료 폴더 이동")

    if mode in ("all", "submit"):
        for path in images:
            asset_id = assets[path.name]
            status = get(asset_id)["status"]

            if status == "SUBMITTED":
                print("기존 제출 건 제외:", path.name)
                continue

            if status not in (
                "UPLOADED", "AI_CHECKED"
            ):
                continue

            submit_one(page, path, asset_id)

    states = [
        get(assets[path.name])["status"]
        for path in images
    ]

    if all(s == "SUBMITTED" for s in states):
        record = RECORDS / (
            folder.name + "_제출기록.json"
        )

        data = {
            "batch": folder.name,
            "status": "SUBMITTED",
            "approval": "PENDING",
            "files": [
                path.name for path in images
            ],
            "verified_files": [
                path.name for path in images
            ],
            "sha256": assets,
            "verified_at":
                datetime.now().isoformat(),
            "assets": [
                get(assets[path.name])
                for path in images
            ]
        }

        destination = COMPLETED / folder.name

        if destination.exists():
            raise RuntimeError("제출완료 폴더 중복")

        if record.exists():
            raise RuntimeError("제출 기록 중복")

        save_json(record, data)

        shutil.move(
            str(folder), str(destination)
        )

        print("전체 제출 및 폴더 이동 완료")


def run(mode):
    setup()

    with sync_playwright() as p:
        context = None
        page = None
        problems = 0

        try:
            context = open_profile(p)
            page = (
                context.pages[0]
                if context.pages
                else context.new_page()
            )

            page.goto(TODO)
            ensure_login(page)

            folders = []

            if mode in ("all", "submit"):
                folders.extend(
                    sorted(UPLOADED.iterdir())
                )

            if mode in ("all", "upload"):
                folders.extend(
                    sorted(PENDING.iterdir())
                )

            for folder in folders:
                if folder.is_dir():
                    result = process_folder(
                        page, folder, mode
                    )

                    if result is False:
                        problems += 1

            if problems == 0:
                alerts.record_success()

        except Exception as error:
            alerts.notify_failure(error, page=page)
            raise

        finally:
            if context is not None:
                context.close()


def locked_run(mode):
    with (BASE / "uploader.lock").open("a+b") as lock:
        lock.seek(0)
        lock.write(b"0")
        lock.flush()
        lock.seek(0)

        try:
            msvcrt.locking(
                lock.fileno(), msvcrt.LK_NBLCK, 1
            )
        except OSError:
            raise RuntimeError("다른 작업 실행 중")

        try:
            run(mode)
        finally:
            lock.seek(0)
            msvcrt.locking(
                lock.fileno(), msvcrt.LK_UNLCK, 1
            )



# STOCK_UP_V153
from safety_153 import install
install(sys.modules[__name__])

# STOCK_UP_V16
from safety_16 import install16
install16(sys.modules[__name__])


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"

    if mode not in ("all", "upload", "submit"):
        raise SystemExit("잘못된 실행 모드")

    print("stock-up! studio v1.6")
    print("실행 모드:", mode)

    if alerts.is_paused():
        print("자동 실행 일시 중지 상태입니다.")
        print("원인을 확인한 뒤 대시보드에서 재개하세요.")
        raise SystemExit(1)

    try:
        locked_run(mode)
    except Exception as error:
        print("작업 중단:", error)
        raise SystemExit(1)

# Public reference snapshot: execution disabled; use demo.py.
raise RuntimeError("Reference source only. Run demo.py instead.")

# STOCK_UPLOADER_V122
# STOCK_UP_V14
# STOCK_UP_V143
def submit_remaining_item(page, path):
    from playwright.sync_api import expect
    page.goto(TODO)
    ensure_login(page)
    select_images(page, [path])
    apply_ai(page)
    approve = exact_count_button(page, 1, '개 승인 요청하기')
    approve.click()
    save = page.get_by_role('button', name='저장하고 계속', exact=True)
    agreement = page.get_by_role('checkbox', name='위 내용을 확인했어요')
    expect(save.or_(agreement).first).to_be_visible(timeout=30000)
    if save.is_visible():
        save.click()
    expect(agreement).to_be_visible(timeout=30000)
    if not agreement.is_checked():
        agreement.check()
    submit = exact_count_button(page, 1, '개 콘텐츠 제출하기')
    expect(submit).to_be_enabled(timeout=15000)
    print('개별 콘텐츠 제출:', path.name)
    submit.click()
    wait_submission_finished(page)

def wait_submission_finished(page):
    from playwright.sync_api import expect
    print('서버 제출 처리 완료 대기 중')
    message = page.get_by_text('콘텐츠 제출', exact=True)
    expect(message).to_be_hidden(timeout=120000)
    print('제출 확인 창 종료 확인')

def wait_existing_items(page, images):
    import time
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        present = [path for path in images if item_locator(page, path.name).count() == 1]
        if len(present) == len(images):
            return present
        page.wait_for_timeout(500)
    return [path for path in images if item_locator(page, path.name).count() == 1]
from account_manager import open_profile, ensure_login
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from openpyxl import load_workbook
from playwright.sync_api import sync_playwright
BASE = Path(__file__).resolve().parent
CONFIG = json.loads((BASE / 'config.json').read_text(encoding='utf-8-sig'))
ROOT = Path(CONFIG['stock_root'])
PENDING = ROOT / '02_등록대기'
COMPLETED = ROOT / '03_제출완료'
RECORDS = ROOT / '06_등록기록'
LOGS = BASE / 'logs'
LOGS.mkdir(exist_ok=True)
UPLOAD = 'https://designhub.miricanvas.com/ko/element/upload'
TODO = 'https://designhub.miricanvas.com/ko/element/to-do'
HEADERS = ['fileName', 'elementName', 'keywords', 'tier', 'contentType']

def save_json(path, data):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.replace(path)
import hashlib
import logging
import msvcrt
import time
from PIL import Image
ERRORS = BASE / 'errors'
ERRORS.mkdir(exist_ok=True)
logging.basicConfig(filename=str(LOGS / 'runtime.log'), level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s', encoding='utf-8')

def image_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as file:
        for block in iter(lambda: file.read(1048576), b''):
            digest.update(block)
    return digest.hexdigest()

def validate_assets(images):
    hashes = {}
    for path in images:
        before = path.stat()
        with Image.open(path) as image:
            image.load()
            if image.format != 'PNG':
                raise RuntimeError('PNG 형식 오류: ' + path.name)
            if min(image.size) < 700:
                raise RuntimeError('해상도 부족: ' + path.name)
            alpha = image.convert('RGBA').getchannel('A')
            if alpha.getextrema()[0] != 0:
                raise RuntimeError('투명 배경 없음: ' + path.name)
            if alpha.getbbox() is None:
                raise RuntimeError('빈 이미지: ' + path.name)
        digest = image_hash(path)
        after = path.stat()
        if before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
            raise RuntimeError('동기화 진행 중: ' + path.name)
        if digest in hashes.values():
            raise RuntimeError('배치 내 중복 이미지: ' + path.name)
        hashes[path.name] = digest
    for folder in [COMPLETED, ROOT / '04_승인완료']:
        if folder.exists():
            for previous in folder.rglob('*.png'):
                if image_hash(previous) in hashes.values():
                    raise RuntimeError('기존 제출 이미지와 중복: ' + previous.name)
    for record in RECORDS.glob('*.json'):
        data = json.loads(record.read_text(encoding='utf-8-sig'))
        old_hashes = data.get('sha256', {})
        if not isinstance(old_hashes, dict):
            continue
        if set(old_hashes.values()) & set(hashes.values()):
            raise RuntimeError('기존 등록 해시와 중복')
    logging.info('Asset validation passed: %s', hashes)
    return hashes

def capture_error(page, error):
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    logging.error('%s', error, exc_info=True)
    try:
        page.screenshot(path=str(ERRORS / (stamp + '.png')), full_page=True)
    except Exception:
        logging.warning('Screenshot failed')

def run_locked():
    lock_path = BASE / 'uploader.lock'
    with lock_path.open('a+b') as lock:
        lock.seek(0)
        lock.write(b'0')
        lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            print('프로그램이 이미 실행 중입니다.')
            return
        try:
            logging.info('Uploader started')
            main()
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            logging.info('Uploader finished')

def find_batch():
    for folder in sorted(PENDING.iterdir()):
        if not folder.is_dir():
            continue
        images = sorted(folder.glob('*.png'))
        if not images:
            continue
        metadata = folder / 'metadata.xlsx'
        if not metadata.is_file():
            raise RuntimeError('metadata.xlsx 누락')
        if (COMPLETED / folder.name).exists():
            raise RuntimeError('이미 제출완료된 폴더입니다.')
        wb = load_workbook(metadata, read_only=True, data_only=True)
        try:
            rows = list(wb.active.values)
        finally:
            wb.close()
        if not rows or list(rows[0]) != HEADERS:
            raise RuntimeError('Excel 양식 불일치')
        records = [dict(zip(HEADERS, row)) for row in rows[1:] if any((v is not None for v in row))]
        names = [str(r['fileName']) for r in records]
        if len(names) != len(set(names)):
            raise RuntimeError('Excel 파일명 중복')
        if set(names) != {p.stem for p in images}:
            raise RuntimeError('이미지와 Excel 파일명 불일치')
        for r in records:
            if not r['elementName'] or not r['keywords']:
                raise RuntimeError('메타데이터 누락')
            if r['tier'] != 'Premium':
                raise RuntimeError('라이선스 확인 필요')
            if r['contentType'] != 'PNG element':
                raise RuntimeError('콘텐츠 유형 확인 필요')
        return (folder, images, metadata)
    return None

def check_history(folder, images):
    targets = {p.name for p in images}
    for log in RECORDS.glob('*.json'):
        try:
            content = log.read_text(encoding='utf-8-sig')
            data = json.loads(content)
        except Exception:
            raise RuntimeError(f'등록 기록 확인 필요: {log.name}')
        if folder.name in content:
            raise RuntimeError('기존 등록 기록이 있습니다.')
        if any((name in content for name in targets)):
            raise RuntimeError('기존 제출 파일명 발견')


def item_locator(page, name):
    import json

    filename = json.dumps(name, ensure_ascii=False)

    cards = page.locator("article:visible")

    image = page.locator(
        "img[alt=" + filename + "]:visible"
    )

    title = page.locator(
        "span[title=" + filename + "]:visible"
    )

    return cards.filter(
        has=image
    ).filter(
        has=title
    )


def select_images(page, images):
    for path in images:
        item = item_locator(page, path.name)
        item.wait_for(state='visible')
        if item.count() != 1:
            raise RuntimeError(f'파일 식별 오류: {path.name}')
        item.hover()
        checkbox = item.get_by_role('checkbox')
        if checkbox.count() != 1:
            raise RuntimeError(f'체크박스 오류: {path.name}')
        checkbox.check(timeout=5000)
        if not checkbox.is_checked():
            raise RuntimeError(f'선택 실패: {path.name}')
        print(f'선택 완료: {path.name}')

def apply_ai(page):
    import re
    from playwright.sync_api import expect
    print('AI 생성물 체크박스 확인 중')
    label = page.get_by_text('생성형 AI로 만든 콘텐츠라면 체크해주세요.', exact=True)
    expect(label).to_have_count(1, timeout=15000)
    expect(label).to_be_visible()
    container = label.locator('xpath=..')
    checkbox = container.locator('span[role="checkbox"][aria-checked]')
    expect(checkbox).to_have_count(1)
    expect(checkbox).to_be_visible()
    expect(checkbox).to_be_enabled()
    current = checkbox.get_attribute('aria-checked')
    if current != 'true':
        if current not in ('false', 'mixed'):
            raise RuntimeError('AI 체크 상태 확인 불가')
        checkbox.click(timeout=10000)
    expect(checkbox).to_have_attribute('aria-checked', 'true', timeout=10000)
    print('AI 생성물 자동 체크 성공')
    print('AI 체크 상태 검증 완료')

def verify_receipt(page, images):
    import time
    import re
    waiting = 'https://designhub.miricanvas.com/ko/element/waiting'
    deadline = time.monotonic() + 60
    verified = []
    while time.monotonic() < deadline:
        page.goto(waiting, wait_until='domcontentloaded')
        if '/login' in page.url:
            raise RuntimeError('로그인 세션 확인 필요')
        page.get_by_text(re.compile('^총\\s*\\d+개의 콘텐츠$')).first.wait_for(state='visible', timeout=15000)
        verified = []
        for path in images:
            locator = page.get_by_text(path.name, exact=True)
            if locator.count() == 1:
                if locator.is_visible():
                    verified.append(path.name)
        if len(verified) == len(images):
            for name in verified:
                print('제출 확인:', name)
            return verified
        page.wait_for_timeout(2000)
    return verified

def finalize_verified(folder, images, state, marker):
    verified = state.get('verified_files', [])
    if set(verified) != {p.name for p in images}:
        raise RuntimeError('제출 결과 불일치')
    destination = COMPLETED / folder.name
    record = RECORDS / (folder.name + '_제출기록.json')
    if destination.exists():
        raise RuntimeError('완료 폴더 중복')
    state['status'] = 'SUBMITTED'
    state['approval'] = 'PENDING'
    state['platform'] = 'MiriCanvas DesignHub'
    state['method'] = 'Playwright'
    state['verified_at'] = datetime.now().isoformat()
    if not record.exists():
        save_json(record, state)
    else:
        old = json.loads(record.read_text(encoding='utf-8-sig'))
        if set(old.get('verified_files', [])) != set(verified):
            raise RuntimeError('기존 제출 기록 불일치')
    save_json(marker, state)
    shutil.move(str(folder), str(destination))
    print('제출 결과 확인 완료')
    print('등록 기록 저장 완료')
    print('제출완료 폴더 이동 완료')

def recover_pending():
    from playwright.sync_api import sync_playwright
    for marker in LOGS.glob('*.json'):
        state = json.loads(marker.read_text(encoding='utf-8-sig'))
        if state.get('status') not in ['SUBMITTING', 'RECEIPT_UNVERIFIED', 'PARTIAL_SUBMITTED', 'SUBMITTED']:
            continue
        folder = PENDING / state['batch']
        if not folder.exists():
            continue
        images = sorted(folder.glob('*.png'))
        if not images:
            raise RuntimeError('복구 대상 이미지 없음')
        if set(state['files']) != {path.name for path in images}:
            raise RuntimeError('복구 파일명 불일치')
        with sync_playwright() as p:
            context = open_profile(p)
            page = context.pages[0] if context.pages else context.new_page()
            try:
                page.goto(TODO)
                ensure_login(page)
                verified = verify_receipt(page, images)
                state['verified_files'] = verified
                save_json(marker, state)
                print(f'기존 제출 확인: {len(verified)}/{len(images)}장')
                if len(verified) == len(images):
                    finalize_verified(folder, images, state, marker)
                    continue
                if not verified:
                    raise RuntimeError('기존 제출 결과 불명확. 자동 재제출 중단.')
                state['status'] = 'PARTIAL_SUBMITTED'
                save_json(marker, state)
                remaining = [path for path in images if path.name not in verified]
                page.goto(TODO)
                ensure_login(page)
                present = wait_existing_items(page, remaining)
                if len(present) != len(remaining):
                    raise RuntimeError('미제출 대상 식별 실패. 재업로드 금지.')
                print(f'미제출 콘텐츠 {len(remaining)}장 복구 시작')
                for path in remaining:
                    state['status'] = 'SUBMITTING'
                    state['current_file'] = path.name
                    save_json(marker, state)
                    submit_remaining_item(page, path)
                    state['status'] = 'RECEIPT_UNVERIFIED'
                    save_json(marker, state)
                    receipt = verify_receipt(page, [path])
                    if receipt != [path.name]:
                        raise RuntimeError('개별 제출 결과 확인 실패: ' + path.name)
                    verified.append(path.name)
                    state['verified_files'] = verified
                    state['status'] = 'PARTIAL_SUBMITTED'
                    save_json(marker, state)
                verified = verify_receipt(page, images)
                if set(verified) != {path.name for path in images}:
                    raise RuntimeError('최종 제출 결과 불일치')
                state['verified_files'] = verified
                state.pop('current_file', None)
                finalize_verified(folder, images, state, marker)
            except Exception as error:
                capture_error(page, error)
                raise
            finally:
                context.close()

def upload_new(page, images, metadata):
    page.goto(UPLOAD)
    page.get_by_role('main').get_by_role('button').filter(has_text=re.compile('^$')).click()
    file_input = page.locator('input[type="file"]')
    file_input.first.wait_for(state='attached')
    if file_input.count() != 1:
        raise RuntimeError('파일 입력 요소 확인 필요')
    file_input.set_input_files([str(path) for path in images])
    page.get_by_role('button', name='다음', exact=True).click()
    page.get_by_role('button', name='CSV 업로드', exact=True).click()
    page.get_by_role('button', name='CSV 업로드', exact=True).click()
    page.locator('input[type="file"]').set_input_files(str(metadata))
    page.get_by_role('button', name='등록하기', exact=True).click()
    page.get_by_role('button', name='확인', exact=True).click()
    print('이미지 및 Excel 전달 완료')


def exact_count_button(page, count, suffix):
    import re
    from playwright.sync_api import expect

    suffix = suffix.strip()

    if count == 1:
        label = re.sub(
            r"^개\s*", "", suffix
        )

        pattern = re.compile(
            r"^\s*(?:1\s*개\s*)?"
            + re.escape(label)
            + r"\s*$"
        )

    else:
        pattern = re.compile(
            r"^\s*" + str(count)
            + r"\s*"
            + re.escape(suffix)
            + r"\s*$"
        )

    button = page.get_by_role(
        "button", name=pattern
    ).filter(visible=True)

    try:
        expect(button).to_have_count(
            1, timeout=15000
        )

        expect(button).to_be_visible()
        expect(button).to_be_enabled(
            timeout=15000
        )

    except Exception:
        buttons = page.get_by_role(
            "button"
        ).filter(visible=True)

        print("현재 화면 버튼 목록:")

        for text in buttons.all_inner_texts():
            if text.strip():
                print(" -", text.strip())

        raise RuntimeError(
            f"제출 버튼 확인 실패: "
            f"{count}장 / {suffix}"
        )

    print(
        "제출 버튼 확인:",
        button.inner_text().strip()
    )

    return button


def main():
    print('=' * 50)
    print('STOCK UPLOADER v1.4.3 AUTO')
    print('=' * 50)
    recover_pending()
    batch = find_batch()
    if batch is None:
        print('등록대기 이미지가 없습니다.')
        return
    folder, images, metadata = batch
    check_history(folder, images)
    hashes = validate_assets(images)
    count = len(images)
    marker = LOGS / f'{folder.name}.json'
    state = {'batch': folder.name, 'files': [p.name for p in images], 'status': 'STARTED', 'sha256': hashes, 'updated': datetime.now().isoformat()}
    previous = None
    if marker.exists():
        previous = json.loads(marker.read_text(encoding='utf-8-sig'))
        if previous.get('status') in ['SUBMITTING', 'RECEIPT_UNVERIFIED', 'SUBMITTED']:
            raise RuntimeError('이전 제출 결과 확인 필요. 자동 재제출 금지.')
    print(f'등록 대상: {folder.name}')
    print(f'이미지: {count}장')
    for path in images:
        print(f' - {path.name}')
    with sync_playwright() as p:
        browser = open_profile(p)
        context = browser
        page = context.new_page()
        page.set_default_timeout(15000)
        try:
            page.goto(TODO)
            ensure_login(page)
            if '/login' in page.url:
                raise RuntimeError('로그인 세션 갱신 필요')
            page.get_by_role('button', name='CSV 업로드', exact=True).wait_for(state='visible')
            print('미리캔버스 연결 성공')
            present = wait_existing_items(page, images)
            if len(present) == count:
                print('기존 업로드 이미지에서 작업 재개')
            elif present:
                raise RuntimeError('일부 이미지만 발견. 중복 방지를 위해 중단.')
            else:
                if previous:
                    raise RuntimeError('이전 실행 기록 있음. 재업로드 금지.')
                print('신규 이미지 업로드 대상')
                if 'y'.strip().lower() != 'y':
                    return
                state['status'] = 'UPLOAD_STARTED'
                save_json(marker, state)
                upload_new(page, images, metadata)
                page.goto(TODO)
                ensure_login(page)
            state['status'] = 'UPLOADED'
            save_json(marker, state)
            select_images(page, images)
            apply_ai(page)
            state['status'] = 'PREVIEW_READY'
            save_json(marker, state)
            print(f'대상 이미지 {count}장 준비 완료')
            print('제목, 키워드, Premium, AI 체크를 확인하세요.')
            answer = 'y'
            if answer.strip().lower() != 'y':
                return
            button = exact_count_button(page, count, '개 승인 요청하기')
            state['status'] = 'SUBMITTING'
            save_json(marker, state)
            button.click()
            save = page.get_by_role('button', name='저장하고 계속', exact=True)
            if save.is_visible():
                save.click()
            agreement = page.get_by_role('checkbox', name='위 내용을 확인했어요')
            agreement.wait_for(state='visible')
            print('최종 제출 동의 내용을 확인하세요.')
            if 'y'.strip().lower() != 'y':
                state['status'] = 'PREVIEW_READY'
                save_json(marker, state)
                return
            agreement.check()
            exact_count_button(page, count, '개 콘텐츠 제출하기').click()
            wait_submission_finished(page)
            state['status'] = 'RECEIPT_UNVERIFIED'
            save_json(marker, state)
            verified = verify_receipt(page, images)
            if len(verified) != count:
                raise RuntimeError('제출 결과 확인 실패. 재제출 차단 상태 유지.')
            state['verified_files'] = verified
            finalize_verified(folder, images, state, marker)
            print(f'최종 제출 완료: {count}장')
        except Exception as error:
            capture_error(page, error)
            print(f'작업 중단: {error}')
            print('중복 방지를 위해 임의 재실행하지 않습니다.')
        finally:
            logging.info('Browser closing')
            context.close()
if __name__ == '__main__':
    try:
        run_locked()
    except Exception as error:
        print(f'오류: {error}')
"""stock-up! studio 실패 알림 시스템.

- 실패 시: 팝업 경고창 + 에러 보고서(errors/report_*.json) + 대시보드 배너용 LAST_FAILURE.json
- 같은 단계에서 연속 LIMIT회 실패하면 PAUSED.json 을 만들어 자동 실행을 멈춘다.
- 성공적으로 끝나면 실패 기록과 연속 실패 횟수를 지운다.
"""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
ERRORS = BASE / "errors"
LAST = BASE / "LAST_FAILURE.json"
STREAK = BASE / "failure_streak.json"
PAUSED = BASE / "PAUSED.json"
LIMIT = 3

_POPUP_CODE = (
    "import ctypes,sys;"
    "ctypes.windll.user32.MessageBoxW("
    "0,sys.argv[1],sys.argv[2],0x10|0x10000|0x40000)"
)


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def _write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    temp.replace(path)


def step_of(error):
    """예외가 발생한 가장 안쪽 함수 이름 (= 실패한 단계)."""
    tb = getattr(error, "__traceback__", None)
    name = "unknown"
    while tb is not None:
        name = tb.tb_frame.f_code.co_name
        tb = tb.tb_next
    return name


def popup(title, text):
    """엔진이 끝나도 남아 있는 별도 프로세스 팝업 (엔진을 막지 않는다)."""
    try:
        subprocess.Popen(
            [sys.executable, "-c", _POPUP_CODE, text, title],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=0x08000000 | 0x00000200
        )
    except Exception:
        pass


def notify_failure(error, step=None, page=None, show_popup=True):
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    ERRORS.mkdir(exist_ok=True)

    if step is None:
        step = step_of(error)

    screenshot = None

    if page is not None:
        try:
            path = ERRORS / ("report_" + stamp + ".png")
            page.screenshot(path=str(path), full_page=True)
            screenshot = path.name
        except Exception:
            screenshot = None

    streak = _read(STREAK) or {}

    if streak.get("step") == step:
        count = int(streak.get("count", 0)) + 1
    else:
        count = 1

    _write(STREAK, {"step": step, "count": count})

    report = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "step": step,
        "message": str(error),
        "screenshot": screenshot,
        "streak": count
    }

    _write(ERRORS / ("report_" + stamp + ".json"), report)
    _write(LAST, report)

    paused = count >= LIMIT

    if paused:
        _write(PAUSED, {
            "since": report["time"],
            "step": step,
            "reason": f"'{step}' 단계에서 {count}회 연속 실패"
        })

    if show_popup:
        text = (
            f"등록 작업이 중단되었습니다.\n\n"
            f"단계: {step}\n"
            f"원인: {error}\n"
        )

        if paused:
            text += (
                f"\n같은 단계에서 {count}회 연속 실패하여 "
                f"자동 실행을 일시 중지했습니다.\n"
                f"미리캔버스 화면이 바뀌었는지 확인하세요."
            )

        popup("stock-up! studio 알림", text)

    return report


def record_success():
    for path in (LAST, STREAK):
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def is_paused():
    return PAUSED.is_file()


def resume():
    for path in (PAUSED, STREAK):
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def status():
    return {
        "failure": _read(LAST),
        "paused": _read(PAUSED) if is_paused() else None
    }

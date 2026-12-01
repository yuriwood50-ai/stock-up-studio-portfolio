# Public reference snapshot: execution disabled; use demo.py.
raise RuntimeError("Reference source only. Run demo.py instead.")

# STOCK_UP_V14
from account_manager import save_account, get_account, delete_account
import alerts
import json
import sys
import os
import html
import secrets
import threading
import subprocess
import webbrowser
from pathlib import Path
from http.server import ThreadingHTTPServer
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, urlencode

BASE = Path(__file__).resolve().parent

CONFIG = json.loads(
    (BASE / "config.json").read_text(
        encoding="utf-8-sig"
    )
)

ROOT = Path(CONFIG["stock_root"])
LOG = BASE / "dashboard.log"

TOKEN = secrets.token_urlsafe(32)
LOCK = threading.Lock()
PROCESS = None

FOLDERS = {
    "pending": "02_등록대기",
    "uploaded": "02A_업로드완료",
    "submitted": "03_제출완료",
    "approved": "04_승인완료",
    "errors": "05_확인필요"
}


def scan():
    result = {}

    for key, name in FOLDERS.items():
        folder = ROOT / name
        result[key] = (
            len(list(folder.rglob("*.png")))
            if folder.is_dir() else None
        )

    return result


def is_running():
    return (
        PROCESS is not None
        and PROCESS.poll() is None
    )


def start_engine(mode="all"):
    global PROCESS

    with LOCK:
        if is_running():
            return False, "이미 실행 중입니다."

        if not ROOT.is_dir():
            return False, "드라이브 연결 오류"

        if mode not in ("all", "upload", "submit"):
            return False, "잘못된 실행 모드"

        if alerts.is_paused():
            return False, "연속 실패로 자동 실행이 중지되었습니다. 원인 확인 후 재개하세요."

        engine = BASE / "studio_engine.py"

        if not (BASE / "V15_ENGINE_READY").is_file():
            return False, "등록 엔진 안전 검증이 아직 완료되지 않았습니다."

        if not engine.is_file():
            return False, "등록 엔진이 없습니다."

        source = engine.read_text(
            encoding="utf-8-sig"
        )

        if "def locked_run" not in source:
            return False, "등록 엔진 확인 필요"

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"

        with LOG.open("w", encoding="utf-8") as log:
            PROCESS = subprocess.Popen(
                [sys.executable, "-u", str(engine), mode],
                cwd=str(BASE),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                env=env
            )

        return True, {
            "all": "전체 자동 실행 시작",
            "upload": "신규 업로드 시작",
            "submit": "심사 제출 시작"
        }[mode]



def queue():
    from state_manager import all_assets

    states = {
        (row["batch"], row["filename"]): row
        for row in all_assets()
    }

    items = []

    for key in ("pending", "uploaded"):
        folder = ROOT / FOLDERS[key]

        if not folder.is_dir():
            continue

        for path in sorted(folder.rglob("*.png")):
            relative = path.relative_to(folder)
            state = states.get(
                (path.parent.name, path.name), {}
            )

            items.append({
                "name": path.name,
                "batch": path.parent.name,
                "image": "/image?" + urlencode({
                    "key": key,
                    "path": relative.as_posix()
                }),
                "metadata": (
                    path.parent / "metadata.xlsx"
                ).is_file(),
                "status": state.get("status", "UNVERIFIED"),
                "last_error": state.get("last_error", "")
            })

    return items



def state():
    log = ""

    if LOG.exists():
        log = LOG.read_text(
            encoding="utf-8",
            errors="replace"
        )[-20000:]

    return {
        "connected": ROOT.is_dir(),
        "engine_ready": (
            BASE / "V15_ENGINE_READY"
        ).is_file(),
        "alert": alerts.status(),
        "counts": scan(),
        "items": queue(),
        "running": is_running(),
        "exit_code": (
            PROCESS.poll()
            if PROCESS is not None else None
        ),
        "log": log
    }


PAGE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport"
 content="width=device-width, initial-scale=1">
<title>stock-up! studio</title>
<style>
*{box-sizing:border-box}
:root{
 --ink:#0f172a;--muted:#64748b;--line:#e5e7eb;
 --bg:#f8fafc;--card:#ffffff;
 --accent:#0a505c;--accent-dark:#073b44;
 --danger:#dc2626;
}
body{
 margin:0;background:var(--bg);
 color:var(--ink);
 font-family:'Pretendard','Segoe UI','Malgun Gothic',sans-serif;
 -webkit-font-smoothing:antialiased;
}
header{
 background:var(--card);border-bottom:1px solid var(--line);
 padding:20px 5%;display:flex;
 align-items:center;gap:16px;
}
h1{font-size:26px;font-weight:700;letter-spacing:-1px;margin:0;color:var(--ink)}
h2{font-size:16px;font-weight:600;margin:0 0 16px;color:var(--ink)}
small,.muted{color:var(--muted)}
main{max-width:1200px;margin:auto;padding:28px 30px}
.brand{flex:1}
.status{
 font-size:12px;font-weight:600;color:var(--accent-dark);
}
header .status{
 background:#eef6f7;border:1px solid #c3dde1;
 padding:4px 10px;border-radius:999px;
}
.stats{
 display:grid;grid-template-columns:repeat(5,1fr);
 gap:14px;margin-bottom:24px;
}
.stat{
 padding:20px;background:var(--card);
 border:1px solid var(--line);border-radius:12px;
 font-size:13px;font-weight:500;color:var(--muted);
}
.number{
 font-size:34px;font-weight:700;letter-spacing:-1px;
 margin-top:10px;color:var(--ink);
}
section{
 background:var(--card);border:1px solid var(--line);
 padding:24px;border-radius:12px;margin-bottom:20px;
}
.toolbar{
 display:flex;gap:10px;flex-wrap:wrap;
 margin-bottom:24px;
}
button{
 border:1px solid var(--line);background:var(--card);
 padding:11px 18px;border-radius:8px;
 cursor:pointer;font:inherit;font-size:14px;font-weight:500;
 color:var(--ink);transition:background .15s,border-color .15s;
}
button:hover:not(:disabled){background:#f1f5f9;border-color:#cbd5e1}
button.primary{
 background:var(--accent);color:#fff;
 border-color:var(--accent);font-weight:600;
}
button.primary:hover:not(:disabled){
 background:var(--accent-dark);border-color:var(--accent-dark);
}
button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
button:disabled{opacity:.4;cursor:not-allowed}
.items{
 display:grid;
 grid-template-columns:repeat(auto-fill,minmax(180px,1fr));
 gap:18px;
}
.item{border:1px solid var(--line);border-radius:10px;padding:12px;background:var(--card)}
.preview{
 height:155px;display:flex;align-items:center;
 justify-content:center;background:#f1f5f9;border-radius:8px;
}
.preview img{
 max-width:100%;max-height:100%;object-fit:contain;
}
.filename{
 font-size:12px;margin:12px 0 6px;
 overflow-wrap:anywhere;
}
.batch{font-size:11px;color:var(--muted)}
pre{
 white-space:pre-wrap;overflow-wrap:anywhere;
 background:#0f172a;color:#e2e8f0;padding:16px;border-radius:8px;
 font-size:12px;max-height:320px;overflow:auto;
}
footer{font-size:12px;color:var(--muted);padding:12px 0}
@media(max-width:650px){
 .stats{grid-template-columns:repeat(2,1fr)}
 main{padding:16px}
 header{padding:18px}
 h1{font-size:24px}
}
.alert{
 display:none;margin:0 0 20px;padding:16px 18px;
 border:1px solid #fecaca;border-left:4px solid var(--danger);
 background:#fef2f2;border-radius:10px;
}
.alert.show{display:block}
.alert.paused{background:#fff7ed;border-color:#fed7aa;border-left-color:#ea580c}
.alert b{display:block;font-size:15px;margin-bottom:6px;color:var(--ink)}
.alert p{margin:2px 0;font-size:13px;color:#475569;overflow-wrap:anywhere}
.alert button{margin-top:10px}
</style>
</head>
<body>
<header>
<svg width="48" height="48" viewBox="0 0 64 64">
<rect x="5" y="23" width="35" height="35" rx="3" fill="#DCE8DF"/>
<rect x="13" y="15" width="35" height="35" rx="3" fill="#A9C6B0"/>
<rect x="21" y="7" width="35" height="35" rx="3" fill="#426B50"/>
<path d="M30 31L46 15M34 15H46V27" stroke="white"
stroke-width="4" stroke-linecap="round" fill="none"/>
</svg>
<div class="brand">
<h1>stock-up! studio</h1>
<small>스톡업 스튜디오 · 창작에 집중하고, 등록은 자동으로.</small>
</div>
<span class="status">v1.5</span>
</header>
<main>
<div id="alert" class="alert">
<b id="alertTitle"></b>
<p id="alertBody"></p>
<p id="alertMeta" class="muted"></p>
<button id="resumeBtn" class="primary" style="display:none"
 onclick="resumeEngine()">원인 확인 완료 · 자동 실행 재개</button>
</div>
<p id="connection" class="status"></p>
<div class="stats">
<div class="stat">등록대기<div class="number" id="pending">—</div></div>
<div class="stat">업로드완료<div class="number" id="uploaded">—</div></div>
<div class="stat">제출완료<div class="number" id="submitted">—</div></div>
<div class="stat">승인완료<div class="number" id="approved">—</div></div>
<div class="stat">확인필요<div class="number" id="errors">—</div></div>
</div>

<section>
<h2>미리캔버스 계정 관리</h2>
<p id="accountStatus" class="muted">
계정 저장 상태 확인 중
</p>

<form id="accountForm">
<label>이메일</label><br>
<input id="accountEmail" type="email"
 autocomplete="username" required><br>

<label>비밀번호</label><br>
<input id="accountPassword" type="password"
 autocomplete="new-password" required><br>

<button class="primary" type="submit">
계정 정보 저장
</button>
<button type="button" onclick="testAccount()">
로그인 연결 테스트
</button>
<button type="button" onclick="deleteAccount()">
저장 정보 삭제
</button>
</form>

<p class="muted" id="accountMessage"></p>
<small>
Windows 자격 증명 관리자에 저장됩니다.
비밀번호는 다시 화면에 표시하지 않습니다.
</small>
</section>
<style>
#accountForm input{
 width:100%;
 max-width:450px;
 padding:11px 12px;
 margin:6px 0 16px;
 border:1px solid var(--line);
 border-radius:8px;
 font:inherit;color:var(--ink);background:#fff;
}
#accountForm input:focus{
 outline:none;border-color:var(--accent);
 box-shadow:0 0 0 3px #d4e8eb;
}
#accountForm label{font-size:13px;font-weight:500;color:var(--muted)}
#accountForm button{
 margin:0 6px 8px 0;
}
</style>
<div class="toolbar">
<button class="primary" id="start" onclick="start('all')">전체 자동 실행</button>
<button id="uploadStart" onclick="start('upload')">신규 업로드</button>
<button id="submitStart" onclick="start('submit')">심사 제출</button>
<button onclick="refresh()">새로고침</button>
<button onclick="openFolder('pending')">등록대기 폴더</button>
<button onclick="openFolder('uploaded')">업로드완료 폴더</button>
<button onclick="openFolder('submitted')">제출완료 폴더</button>
<button onclick="openFolder('errors')">확인필요 폴더</button>
</div>
<section>
<h2>등록 예정 콘텐츠</h2>
<div id="items" class="items"></div>
</section>
<section>
<h2>실시간 작업 로그</h2>
<p id="message" class="muted">실행 대기</p>
<pre id="log">등록 엔진 실행 대기 중</pre>
</section>
<footer>
로컬 전용 관리 페이지 · Google Drive + Playwright
<br>수량은 실제 폴더에 저장된 PNG 파일 기준입니다.
</footer>
</main>
<script>
const token = "__TOKEN__";
const byId = id => document.getElementById(id);

async function refresh(){
 try{
 const response = await fetch('/api/state');
 if(!response.ok) throw Error('상태 조회 실패');
 const data = await response.json();

 byId('connection').textContent =
 data.connected ? '● Google Drive 폴더 연결됨' :
 'Google Drive 폴더 연결 실패';

 Object.entries(data.counts).forEach(([key,value])=>{
 byId(key).textContent = value ?? '—';
 });

 const alertBox = byId('alert');
 const info = data.alert || {};
 const failure = info.failure;
 const paused = info.paused;

 if(paused || failure){
 alertBox.classList.add('show');
 alertBox.classList.toggle('paused', !!paused);
 byId('alertTitle').textContent = paused ?
 '자동 실행 일시 중지 · ' + paused.reason :
 '마지막 실행이 실패했습니다';
 byId('alertBody').textContent = failure ?
 '단계: ' + failure.step + ' / 원인: ' + failure.message : '';
 byId('alertMeta').textContent = failure ?
 failure.time.replace('T',' ') +
 (failure.screenshot ? ' · 화면 캡처: errors/' + failure.screenshot : '') +
 ' · 보고서: errors 폴더' : '';
 byId('resumeBtn').style.display = paused ? 'inline-block' : 'none';
 }else{
 alertBox.classList.remove('show');
 }

 const blocked =
 data.running || !data.connected || !!paused ||
 !data.engine_ready || !data.items.length;

 ['start','uploadStart','submitStart'].forEach(id=>{
 byId(id).disabled = blocked;
 });

 byId('start').textContent =
 data.running ? '등록 작업 실행 중' : '전체 자동 실행';

 if(data.running){
 byId('message').textContent = '작업 진행 중';
 }else if(!data.engine_ready){
 byId('message').textContent = '등록 엔진 안전 검증 필요';
 }else if(data.exit_code !== null){
 byId('message').textContent =
 data.exit_code === 0 ? '작업 종료 · 로그 확인' : '작업 중단 · 로그 확인';
 }

 const list = byId('items');
 list.replaceChildren();

 data.items.forEach(item=>{
 const card = document.createElement('div');
 card.className = 'item';

 const preview = document.createElement('div');
 preview.className = 'preview';

 const img = document.createElement('img');
 img.src = item.image;
 img.alt = item.name;
 img.loading = 'lazy';
 preview.append(img);

 const filename = document.createElement('div');
 filename.className = 'filename';
 filename.textContent = item.name;

 const batch = document.createElement('div');
 batch.className = 'batch';
 batch.textContent = item.batch;

 const meta = document.createElement('small');
 meta.textContent = item.metadata ?
 'PNG · Excel 파일 있음' : 'Excel 파일 누락';

 const status = document.createElement('p');
 status.className = 'status';

 const labels = {
 READY:'신규 등록대기',
 UPLOADING:'업로드 중',
 UPLOADED:'제출 예정',
 AI_CHECKED:'AI 체크 완료',
 SUBMITTING:'심사 제출 중',
 SUBMITTED:'심사 대기 확인',
 UNKNOWN:'결과 확인 필요',
 UNVERIFIED:'상태 미확인',
 APPROVED:'승인 완료'
 };

 status.textContent =
 labels[item.status] || item.status;

 if(item.last_error){
 status.title = item.last_error;
 }

 card.append(preview,filename,batch,meta,status);
 list.append(card);
 });

 if(!data.items.length){
 list.textContent = '등록대기 이미지가 없습니다.';
 }

 byId('log').textContent =
 data.log || '등록 엔진 실행 대기 중';

 }catch(error){
 byId('connection').textContent = error.message;
 byId('start').disabled = true;
 }
}

async function command(path){
 const response = await fetch(path,{
 method:'POST',
 headers:{'X-Studio-Token':token}
 });

 const result = await response.json();
 byId('message').textContent = result.message;
 await refresh();
}

async function start(mode="all"){
 byId('start').disabled = true;
 try{await command('/api/start?mode='+encodeURIComponent(mode))}
 catch(error){
 byId('message').textContent = error.message;
 }
}

async function resumeEngine(){
 await command('/api/resume');
}

async function openFolder(key){
 await command('/api/folder?key='+encodeURIComponent(key));
}


async function accountState(){
 const response=await fetch('/api/account',{
 headers:{'X-Studio-Token':token}
 });
 const result=await response.json();

 byId('accountStatus').textContent =
 result.saved ? '계정 정보 저장됨' : '저장된 계정 없음';
}

async function accountCommand(action,data={}){
 const response=await fetch('/api/account/'+action,{
 method:'POST',
 headers:{
 'X-Studio-Token':token,
 'Content-Type':'application/json'
 },
 body:JSON.stringify(data)
 });

 const result=await response.json();

 byId('accountMessage').textContent =
 result.message;

 await accountState();
}

byId('accountForm').addEventListener('submit',
 async function(event){
 event.preventDefault();

 try{
 await accountCommand('save',{
 email:byId('accountEmail').value,
 password:byId('accountPassword').value
 });
 }finally{
 byId('accountPassword').value='';
 }
});

async function testAccount(){
 await accountCommand('test');
}

async function deleteAccount(){
 if(confirm('저장된 로그인 정보를 삭제할까요?')){
 await accountCommand('delete');
 byId('accountEmail').value='';
 byId('accountPassword').value='';
 }
}

accountState();

refresh();
setInterval(refresh,3000);
</script>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):

    def valid_host(self):
        return self.headers.get("Host") == (
            "127.0.0.1:8765"
        )

    def respond(self, data, status=200):
        body = json.dumps(
            data, ensure_ascii=False
        ).encode("utf-8")

        self.send_response(status)
        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8"
        )
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.valid_host():
            self.send_error(403)
            return

        url = urlparse(self.path)

        if url.path == "/":
            body = PAGE.replace(
                "__TOKEN__", TOKEN
            ).encode("utf-8")

            self.send_response(200)
            self.send_header(
                "Content-Type",
                "text/html; charset=utf-8"
            )
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)


        elif url.path == "/api/account":
            if self.headers.get("X-Studio-Token") != TOKEN:
                self.send_error(403)
                return

            email, password = get_account()
            self.respond({
                "saved": bool(email and password)
            })

        elif url.path == "/api/state":
            try:
                self.respond(state())
            except Exception as error:
                self.respond(
                    {"message": "요청 처리 실패. 설정을 확인하세요."}, 500
                )

        elif url.path == "/image":
            key = parse_qs(url.query).get(
                "key", ["pending"]
            )[0]

            if key not in ("pending", "uploaded"):
                self.send_error(400)
                return

            pending = (
                ROOT / FOLDERS[key]
            ).resolve()

            relative = parse_qs(url.query).get(
                "path", [""]
            )[0]

            path = (pending / relative).resolve()

            if (
                not path.is_relative_to(pending)
                or path.suffix.lower() != ".png"
                or not path.is_file()
            ):
                self.send_error(404)
                return

            self.send_response(200)
            self.send_header(
                "Content-Type", "image/png"
            )
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(path.read_bytes())

        else:
            self.send_error(404)

    def do_POST(self):
        if (
            not self.valid_host()
            or self.headers.get("X-Studio-Token") != TOKEN
        ):
            self.send_error(403)
            return

        url = urlparse(self.path)

        try:

            if url.path.startswith("/api/account/"):
                origin = self.headers.get("Origin")

                if origin != "http://127.0.0.1:8765":
                    self.send_error(403)
                    return

                length = int(
                    self.headers.get("Content-Length", "0")
                )

                if length < 0 or length > 16384:
                    self.send_error(400)
                    return

                data = json.loads(
                    self.rfile.read(length) or b"{}"
                )

                global PROCESS

                with LOCK:
                    if is_running():
                        self.respond({
                            "message": "다른 작업이 실행 중입니다."
                        }, 409)
                        return

                    action = url.path.rsplit("/", 1)[-1]

                    if action == "save":
                        save_account(
                            data.get("email", ""),
                            data.get("password", "")
                        )

                        self.respond({
                            "message": "계정 정보 안전하게 저장 완료"
                        })

                    elif action == "delete":
                        delete_account()

                        self.respond({
                            "message": "저장된 계정 정보 삭제 완료"
                        })

                    elif action == "test":
                        env = os.environ.copy()
                        env["PYTHONIOENCODING"] = "utf-8"

                        with LOG.open(
                            "w", encoding="utf-8"
                        ) as log:
                            PROCESS = subprocess.Popen(
                                [
                                    sys.executable,
                                    "-u",
                                    str(BASE / "account_manager.py")
                                ],
                                cwd=str(BASE),
                                stdin=subprocess.DEVNULL,
                                stdout=log,
                                stderr=subprocess.STDOUT,
                                env=env
                            )

                        self.respond({
                            "message": "연결 테스트 시작. 하단 로그를 확인하세요."
                        })

                    else:
                        self.send_error(404)

            elif url.path == "/api/start":
                mode = parse_qs(url.query).get(
                    "mode", ["all"]
                )[0]

                ok, message = start_engine(mode)
                self.respond({
                    "ok": ok, "message": message
                })

            elif url.path == "/api/resume":
                alerts.resume()
                self.respond({
                    "message": "자동 실행 재개 준비 완료"
                })

            elif url.path == "/api/folder":
                key = parse_qs(url.query).get(
                    "key", [""]
                )[0]

                if key not in FOLDERS:
                    self.send_error(400)
                    return

                folder = ROOT / FOLDERS[key]

                if not folder.is_dir():
                    self.respond({
                        "message": "폴더가 없습니다."
                    }, 404)
                    return

                os.startfile(str(folder))
                self.respond({
                    "message": "폴더 열기 완료"
                })

            else:
                self.send_error(404)

        except Exception as error:
            self.respond({
                "message": "요청 처리 실패. 설정을 확인하세요."
            }, 500)

    def log_message(self, format, *args):
        pass


if __name__ == "__main__":
    address = "http://127.0.0.1:8765"

    try:
        server = ThreadingHTTPServer(
            ("127.0.0.1", 8765), Handler
        )
    except OSError:
        import urllib.request

        try:
            with urllib.request.urlopen(
                address, timeout=2
            ) as response:
                body = response.read().decode("utf-8")

            if "stock-up! studio" not in body:
                raise RuntimeError("다른 서비스가 포트를 사용 중")

            webbrowser.open(address)
            raise SystemExit(0)

        except Exception:
            print("8765 포트 확인 필요")
            raise SystemExit(1)

    print("stock-up! studio v1.5")
    print(address)

    threading.Timer(
        0.8, lambda: webbrowser.open(address)
    ).start()

    server.serve_forever()

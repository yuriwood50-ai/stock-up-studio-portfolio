"""Offline workflow demo using the production SQLite state manager.

No credentials, network, browser session, or production database is used.
"""
import argparse
import base64
import html
import shutil
import json
import tempfile
from pathlib import Path

from reference_engine import state_manager as state

ROOT = Path(__file__).resolve().parent


def simulate():
    previous = state.DB
    with tempfile.TemporaryDirectory(prefix='stockup-demo-') as folder:
        root = Path(folder)
        state.DB = root / 'demo.db'
        try:
            rows = []
            for index in range(1, 4):
                path = root / f'demo_asset_{index:03}.png'
                shutil.copyfile(ROOT / 'samples' / f'sample_{index:03}.png', path)
                asset_id = state.register('DEMO-BATCH', path)
                history = ['READY']
                for status in ('UPLOADING', 'UPLOADED', 'AI_CHECKED', 'SUBMITTING', 'SUBMITTED'):
                    state.update(asset_id, status, 'SIMULATED: local fixture only')
                    history.append(status)
                rows.append({'asset': f'ASSET-{index:03}', 'status': state.get(asset_id)['status'], 'history': history})
            return {'mode': 'OFFLINE SIMULATION', 'version': '1.6 reference',
                    'submitted': len(rows), 'approval': 'PENDING (simulated)', 'assets': rows,
                    'scenarios': safety_scenarios(root, rows)}
        finally:
            state.DB = previous


def safety_scenarios(root, rows):
    """Failure and recovery cases: what the state record refuses to repeat."""
    out = []
    first = root / 'demo_asset_001.png'

    # 1. Same content under another name/batch must be rejected.
    copy = root / 'renamed_copy.png'
    copy.write_bytes(first.read_bytes())
    try:
        state.register('OTHER-BATCH', copy)
        outcome = 'ACCEPTED (unexpected)'
    except RuntimeError:
        outcome = 'REJECTED'
    out.append({'case': '동일 이미지 중복 등록', 'result': outcome})

    # 2. Re-registering a confirmed file keeps SUBMITTED.
    asset_id = state.register('DEMO-BATCH', first)
    out.append({'case': '제출 완료 파일 재등록', 'result': state.get(asset_id)['status']})

    # 2b. A confirmed submission cannot be moved back to an earlier state.
    try:
        state.update(asset_id, 'READY')
        guard = 'ALLOWED (unexpected)'
    except RuntimeError:
        guard = 'BLOCKED'
    out.append({'case': '제출 완료 → 이전 상태 되돌리기', 'result': guard})

    # 3. A submit with no confirmed receipt becomes UNKNOWN and is not retried.
    lost = root / 'demo_asset_004.txt'
    lost.write_text('synthetic demo asset 4', encoding='utf-8')
    lost_id = state.register('DEMO-BATCH', lost)
    state.update(lost_id, 'SUBMITTING', 'SIMULATED: request sent')
    state.update(lost_id, 'UNKNOWN', 'SIMULATED', 'no receipt found')
    out.append({'case': '결과 불명확(영수증 없음)', 'result': state.get(lost_id)['status']})
    return out


def render(result):
    def thumb(n):
        data = base64.b64encode((ROOT / 'samples' / f'sample_{n:03}.png').read_bytes()).decode()
        return f'<img class="thumb" alt="" src="data:image/png;base64,{data}">'
    cards = ''.join(f'<tr><td>{thumb(i)}{r["asset"]}</td><td><span class="pill">{r["status"]}</span></td><td>심사 대기 · 데모</td></tr>' for i, r in enumerate(result['assets'], 1))
    safety = ''.join(f'<tr><td>{html.escape(c["case"])}</td><td><span class="pill">{html.escape(c["result"])}</span></td></tr>' for c in result['scenarios'])
    return '''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'">
<title>stock-up! studio · 공개용 데모</title><style>
*{box-sizing:border-box}body{margin:0;background:#f4f3ef;color:#25342e;font-family:'Malgun Gothic',sans-serif}main{max-width:1100px;margin:48px auto;padding:0 28px}header{display:flex;justify-content:space-between;gap:24px;align-items:center}.brand{font-size:32px;font-weight:800;letter-spacing:-1.5px}.label{font-size:13px;color:#52685a}.banner{background:#e5ebd9;padding:18px 24px;border-radius:12px;margin:28px 0;line-height:1.7}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:18px}.card,section{background:white;border:1px solid #e0e4dc;border-radius:16px;padding:24px}.value{font-size:42px;font-weight:800;margin-top:12px}.muted{color:#66716b;font-size:14px}h1{font-size:28px;margin:36px 0 10px}h2{font-size:18px;margin:0 0 18px}section{margin-top:24px}table{width:100%;border-collapse:collapse;text-align:left}td,th{padding:18px 8px;border-bottom:1px solid #edf0eb}.thumb{width:44px;height:44px;object-fit:cover;border-radius:8px;vertical-align:middle;margin-right:12px}.pill{background:#e8f1e5;padding:6px 12px;border-radius:20px;font-size:12px;color:#386044}.flow{line-height:2.2;font-size:14px}.privacy{background:#293d32;color:white;padding:3px 10px;border-radius:4px;letter-spacing:2px}.footer{font-size:12px;line-height:1.8;color:#66716b;margin-top:24px}@media(max-width:650px){.grid{grid-template-columns:1fr}header{display:block}table{font-size:12px}.value{font-size:30px}}
</style><main><header><div class="brand">stock-up! studio<span class="label"> / PORTFOLIO</span></div><div class="label">v1.6 기반 · 오프라인 재구성 화면</div></header>
<div class="banner"><strong>창작에 집중하고, 등록은 자동으로.</strong><br>이 화면은 합성 데이터로 실행한 공개용 데모예요. 실제 플랫폼에 제출하지 않아요.</div>
<h1>콘텐츠 등록 워크플로</h1><p class="muted">이미지와 메타데이터를 확인하고, 파일별 상태와 제출 결과를 추적해요.</p>
<div class="grid"><div class="card"><div class="muted">데모 처리 완료</div><div class="value">3 / 3</div></div><div class="card"><div class="muted">연결 모드</div><div class="value" style="font-size:28px">OFFLINE</div></div><div class="card"><div class="muted">계정 · 저장 경로</div><p><span class="privacy">비공개</span></p><span class="muted">실제 값은 포함하지 않아요</span></div></div>
<section><h2>파일별 처리 상태 · 합성 데이터</h2><table><thead><tr><th>익명 자산</th><th>상태</th><th>심사</th></tr></thead><tbody>''' + cards + '''</tbody></table></section>
<section><h2>안전 시나리오 · 합성 데이터</h2><table><thead><tr><th>상황</th><th>기록된 결과</th></tr></thead><tbody>''' + safety + '''</tbody></table><p class="muted">UNKNOWN 파일은 자동으로 다시 제출하지 않고 확인 대상으로 남겨요.</p></section>
<section><h2>상태 흐름</h2><div class="flow">READY → UPLOADING → UPLOADED → AI_CHECKED → SUBMITTING → SUBMITTED</div><p class="muted">운영 엔진은 결과가 불명확하면 UNKNOWN으로 전환하고 자동 재등록을 중단해요.</p></section>
<p class="footer">데모 상태는 실제 SQLite 상태 관리 모듈로 계산해요. 이미지 검수·브라우저 업로드·AI 체크·플랫폼 제출은 모의 처리해요.<br>실제 운영 3/3 제출 기록은 docs/evidence.json에 별도로 기록해요. 제출 성공은 심사 승인을 뜻하지 않아요.</p></main></html>'''


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export', action='store_true', help='Write synthetic JSON and HTML to demo_output/')
    args = parser.parse_args()
    result = simulate()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.export:
        out = ROOT / 'demo_output'
        out.mkdir(exist_ok=True)
        (out / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        (out / 'index.html').write_text(render(result), encoding='utf-8')

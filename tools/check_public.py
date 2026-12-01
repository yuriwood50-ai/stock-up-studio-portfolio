"""Conservative public-package scan; reports file/rule only, never matched values."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = {'.py', '.md', '.json', '.html', '.yml', '.yaml', '.png'}
PATTERNS = {
    'private absolute path': r'(?i)(?:(?<![a-z])[a-z]:[\\/]|/(?:Users|home)/|\\\\[a-z0-9_.-]+\\)',
    'email address': r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',
    'GitHub credential': r'(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})',
    'provider credential': r'(?:sk-[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{30,}|AKIA[A-Z0-9]{16})',
    'private key': r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
    'JWT': r'eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}',
    'Drive identifier': r'(?:drive\.google\.com/(?:drive/folders/|file/d/)|docs\.google\.com/[^\s]+/d/)[A-Za-z0-9_-]+',
    'assigned credential': r'''(?i)(?:password|api_key|access_token|refresh_token)\s*[:=]\s*["'][A-Za-z0-9_+/=-]{8,}["']''',
}
FORBIDDEN_DIRS = {'browser_profile', 'profiles', 'logs', 'errors', 'runtime', '.venv', 'node_modules'}
FORBIDDEN_FILES = {'config.json', 'auth.json', 'studio.db', 'LAST_FAILURE.json', 'PAUSED.json', 'failure_streak.json'}


def scan(root=ROOT):
    issues = []
    count = 0
    for path in sorted(root.rglob('*')):
        rel = path.relative_to(root)
        if '.git' in rel.parts or '__pycache__' in rel.parts:
            continue
        if any(p in FORBIDDEN_DIRS or p.startswith('backup') for p in rel.parts):
            issues.append((str(rel), 'private directory'))
            continue
        if not path.is_file():
            continue
        count += 1
        if path.name in FORBIDDEN_FILES or path.suffix.lower() not in ALLOWED and path.name not in {'.gitignore', 'LICENSE'}:
            issues.append((str(rel), 'file not allowed'))
            continue
        if path.suffix == '.png':
            if rel.parts[:2] != ('docs', 'images') and rel.parts[0] != 'samples':
                issues.append((str(rel), 'unexpected image'))
            continue
        text = path.read_text(encoding='utf-8-sig')
        for rule, pattern in PATTERNS.items():
            if re.search(pattern, text):
                issues.append((str(rel), rule))
        if path.suffix == '.py':
            try:
                ast.parse(text)
            except SyntaxError:
                issues.append((str(rel), 'Python syntax error'))
    return count, issues


if __name__ == '__main__':
    count, issues = scan()
    for file, rule in issues:
        print(f'FAIL: {file}: {rule}')
    print(f'Public scan: {count} files; {len(issues)} findings. Images require visual review.')
    raise SystemExit(bool(issues))

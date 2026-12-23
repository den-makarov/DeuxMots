"""Render the same standalone About page for development and immutable releases."""
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def app_version(root=ROOT):
    version = (root / 'VERSION').read_text().strip()
    if not re.fullmatch(r'\d+\.\d+(?:\.\d+)?(?:-dev)?', version):
        raise ValueError('Invalid application version')
    commit = (root / 'scripts/archive-commit.txt').read_text().strip()
    if (root / '.git').exists():
        commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    short = commit[:7] if re.fullmatch('[0-9a-f]{40,64}', commit) else 'local'
    return f'{version} - {short}'


def render_about(version):
    return (ROOT / 'scripts/about.template.html').read_text(encoding='utf-8').replace('{{version}}', version)


if __name__ == '__main__':
    (ROOT / 'about.html').write_text(render_about(app_version()), encoding='utf-8')

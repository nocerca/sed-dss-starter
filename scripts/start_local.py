"""Prepare and start the offline Qwen stack without changing provider secrets."""
import subprocess
from pathlib import Path

from setup_local import prepare_fonts, prepare_settings

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = ['docker', 'compose', '-f', 'compose.yaml']


def run(*arguments: str) -> None:
    subprocess.run([*COMPOSE, *arguments], cwd=ROOT, check=True)


if __name__ == '__main__':
    prepare_settings(ROOT)
    prepare_fonts(ROOT)
    run('config', '--quiet')
    run('build', 'api', 'local-model')
    # The downloader verifies the pinned Hub files and resumes interrupted downloads.
    run('--profile', 'prepare-model', 'run', '--rm', 'model-download')
    run('up', '-d', '--build', 'db', 'local-model', 'openclaw', 'languagetool', 'renderer', 'api')
    print('Локальный стек запущен: http://127.0.0.1:8000/. Ключ приложения — в .env.')

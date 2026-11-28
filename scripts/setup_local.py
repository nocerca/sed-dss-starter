"""Prepare local settings without displaying secrets or enabling model calls."""

import os
import secrets
import shutil
from pathlib import Path


def prepare_settings(root: Path) -> list[str]:
    target = root / ".env"
    content = target.read_text(encoding="utf-8-sig") if target.exists() else (root / ".env.example").read_text(encoding="utf-8")
    obsolete = ('YANDEX_', 'GIGACHAT_', 'ZAI_', 'MODEL_BRIDGE_')
    lines = [line for line in content.splitlines()
             if not line.startswith(obsolete)
             and not line.startswith(('ALLOW_EXTERNAL_LLM=', 'MODEL_BACKEND=', 'LANGUAGE_TOOL_ENABLED='))]
    added = []
    for name in ("OPENCLAW_GATEWAY_TOKEN", "IDEMPOTENCY_SECRET"):
        index = next((i for i, line in enumerate(lines) if line.startswith(name + "=")), None)
        if index is None:
            lines.append(f"{name}={secrets.token_urlsafe(36)}")
            added.append(name)
        elif not lines[index].split("=", 1)[1].strip().strip("\"'"):
            lines[index] = f"{name}={secrets.token_urlsafe(36)}"
            added.append(name)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return added


def prepare_fonts(root: Path) -> int:
    """Use locally installed fonts without publishing or downloading them."""
    target = root / 'fonts'
    target.mkdir(exist_ok=True)
    if os.name != 'nt':
        return 0
    source = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    count = 0
    for name in ('times.ttf', 'timesbd.ttf', 'timesi.ttf', 'timesbi.ttf',
                 'arial.ttf', 'arialbd.ttf', 'ariali.ttf', 'arialbi.ttf'):
        if (source / name).is_file() and not (target / name).exists():
            shutil.copyfile(source / name, target / name)
            count += 1
    return count


if __name__ == "__main__":
    added = prepare_settings(Path(__file__).resolve().parent.parent)
    print("Локальные настройки подготовлены. Создано ключей:", len(added))
    print("Значения сохранены только в .env. Внешние обращения не включались.")
    print('Подготовлено локальных шрифтов:', prepare_fonts(Path(__file__).resolve().parent.parent))

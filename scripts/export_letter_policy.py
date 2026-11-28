"""Validate and publish the letter-policy specification; never call a model."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

LEVELS = {
    "hard": "Однозначные требования к установленному реквизиту",
    "conditional": "Обязательные требования при подтверждённых условиях",
    "advisory": "Базовые языковые проверки и рекомендации",
    "unconfirmed": "Предложения, которые нельзя считать нарушениями инструкции",
}
OUTCOMES = {"pass", "violation", "not_applicable", "insufficient_data", "needs_review"}


def load_policy(path: Path) -> dict:
    """Reject incomplete or internally inconsistent specifications."""
    policy = json.loads(path.read_text(encoding="utf-8"))
    if policy.get("runtime_enabled") is not True or not policy.get("implemented_checks"):
        raise ValueError("The active subset must be explicitly declared")
    if policy.get("baseline_examples_are_gold") is not False:
        raise ValueError("Unreviewed examples must not be labelled gold")
    if set(policy.get("outcomes", [])) != OUTCOMES:
        raise ValueError("All five evidence outcomes are required")
    references = policy["references"]
    for reference in references.values():
        if not reference["label"] or not reference["paragraphs"]:
            raise ValueError("Empty source reference")
        if any(type(i) is not int or not 80 <= i < 700 for i in reference["paragraphs"]):
            raise ValueError("Source reference is outside chapter III")
    seen = set()
    for check in policy["checks"]:
        code = check["id"]
        if not re.fullmatch(r"[A-Z][A-Z0-9_]+", code) or code in seen:
            raise ValueError("Invalid or duplicate check identifier")
        seen.add(code)
        if check["level"] not in LEVELS:
            raise ValueError("Unknown check level")
        for key in ("requirement", "applies_when", "evidence", "exceptions", "method"):
            if not isinstance(check.get(key), str) or not check[key].strip():
                raise ValueError(f"Missing specification field: {key}")
        if not isinstance(check.get("expected"), dict):
            raise ValueError("Expected properties must be an object")
        sources = check["sources"]
        if any(source not in references for source in sources):
            raise ValueError("Unknown source reference")
        if check["level"] in {"hard", "conditional"} and not sources:
            raise ValueError("A mandatory check needs a source")
    if not seen:
        raise ValueError("No checks supplied")
    if not set(policy["implemented_checks"]) <= {c["id"] for c in policy["checks"] if c["level"] in {"hard", "conditional", "advisory"}}:
        raise ValueError("Only sourced requirements can be activated")
    return policy


def render_policy(policy: dict) -> str:
    lines = ['# Правила и границы проверки', '',
        'Основание профиля — предоставленная организационная инструкция, глава III. '
        'Это не сертификация ГОСТ. Подробная применимость, доказательства, исключения и ссылки '
        'зафиксированы в config/letter_policy.json и неизменяемых RuleVersion.', '',
        'Профиль office_instruction_letters и LanguageTool 6.6 включены по умолчанию. '
        'Неизвестные роли/свойства дают insufficient_data. Локальная раскладка LibreOffice '
        'применяется при однозначном сопоставлении блоков и без подмены шрифтов. '
        'Она может отличаться от Word. OCR, подтверждения полномочий и стадий СЭД нет.', '',
        '## Базовые эвристики', '',
        'Пустой извлечённый текст; известные фразы с расплывчатым сроком или предметом просьбы; '
        'абзац длиннее 650 символов; четыре и более явно заданных шрифта. Это эвристики, '
        'а не требования инструкции. LanguageTool даёт рекомендации по орфографии/грамматике, '
        'до 20 000 единиц UTF-16 и 100 совпадений; имена, термины и сокращения проверяет человек.', '',
        '## Покрытие инструкции', '',
        f"Каталог {policy['version']}: {len(policy['checks'])} позиций; "
        f"формальные проверки и локальные шаблоны: {len(policy['implemented_checks'])}. "
        'Pass относится только к известному проверенному свойству. '
        'ORG_SIGNATURE_GAP измеряет промежуток по раскладке с эталоном одинарной строки. Остальные подтверждённые '
        'и рекомендательные позиции входят в manual_review; спорные предложения не обязательны.', '',
        '| Код | Требование | Покрытие | Основание |', '|---|---|---|---|']
    for check in policy['checks']:
        status = ('автоматически, с ограничениями' if check['id'] in policy['implemented_checks']
                  else 'не подтверждено' if check['level'] == 'unconfirmed'
                  else 'LanguageTool, рекомендации' if check['method'] == 'language_tool' else 'ручная проверка')
        sources = '; '.join(policy['references'][ref]['label'] for ref in check['sources']) or 'рекомендация'
        requirement = check['requirement'].replace('|', '/')
        lines.append(f"| {check['id']} | {requirement} | {status} | {sources} |")
    lines += ['', '## Допустимые варианты и ограничения', '',
        'Словесная дата, кегль основного текста 10–14 пт, двойной интервал и специальные '
        'размеры реквизитов допускаются инструкцией. В таблицах есть исключения для Arial. '
        'Число пустых абзацев не определяет физический промежуток. Слово «Копия» без номера '
        'адресата не доказывает нарушение. Отсутствие реквизита в извлечённом тексте не доказывает '
        'его отсутствия на странице.', '',
        'Роли определяются консервативно. Рядом с ФИО исполнителя проверяются контактные строки '
        'того же контейнера, включая controls в одной ячейке. Образцы, пожелания о кавычках/Excel '
        'и предварительные результаты не заменяют нормативное основание. '
        'Синтетические дефекты проверяют реализацию, не экспертную точность.', '',
        'Pass по ORG_RECIPIENT_FONT подтверждает шрифт распознанного блока, а не его положение справа. '
        'ORG_EXECUTOR_CONTACT проверяет ФИО/телефон, а положение на последнем листе остаётся ручным. '
        'ORG_GREETING_CLOSING проверяет знаки и форму фраз; их положение нужно сверить. '
        'Ссылки на акты проверяются по ограниченному набору признаков: правильность органа, реквизитов '
        'и заголовка подтверждается только по исходному акту. Форма изложения, утверждённый бланк, '
        'срок ответа, копии, визы, печати, полномочия и регистрация требуют контекста человека/СЭД.', '',
        'Частная инструкция, source_binding.json, инвентаризация и исходные письма находятся '
        'только в tests/materials/private/. Корпус имеет статус unreviewed. '
        'Для исследования нужна независимая разметка (RESEARCH.md).']
    return '\n'.join(lines) + '\n'


def source_binding(policy: dict, source: Path) -> dict:
    from app.document_parser import parse_docx

    data = source.read_bytes()
    parsed = parse_docx(data)
    paragraphs = [p for p in parsed.paragraphs if re.fullmatch(r"body/p\[\d+\]", p.fragment_id)]
    references = {}
    for key, reference in policy["references"].items():
        anchors = []
        for index in reference["paragraphs"]:
            if index >= len(paragraphs):
                raise ValueError("Source does not contain a required paragraph")
            paragraph = paragraphs[index]
            anchors.append({
                "paragraph_index": index,
                "fragment_id": paragraph.fragment_id,
                "text_sha256": hashlib.sha256(paragraph.text.encode("utf-8")).hexdigest(),
            })
        references[key] = anchors
    return {
        "source_alias": policy["source_alias"], "source_path": str(source.resolve()),
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "policy_sha256": hashlib.sha256(
            json.dumps(policy, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "references": references,
        "paragraph_index_basis": "zero_based_top_level_body_paragraphs",
        "meaning": "Привязка к прочитанной копии; не автоматическая проверка смысла или редакции",
    }


def letters_inventory(directory: Path) -> dict:
    if not directory.is_dir():
        raise ValueError("Letters directory does not exist")
    records = []
    for path in sorted(directory.rglob("*")):
        if path.suffix.lower() != ".docx" or path.name.startswith("~$"):
            continue
        records.append({
            "doc_id": f"L{len(records) + 1:04d}", "source_path": str(path.resolve()),
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "label": "unreviewed", "allow_external_transfer": False,
            "split": None, "derived_from": None,
        })
    return {"schema_version": "1.0.0", "count": len(records), "documents": records}


def write_private(name: str, value: dict) -> None:
    directory = ROOT / "tests" / "materials" / "private" / "policy"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Локальная спецификация правил, без LLM")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--letters", type=Path)
    args = parser.parse_args()
    policy = load_policy(ROOT / "config" / "letter_policy.json")
    # Complete reads/validation before replacing any generated artifacts.
    binding = source_binding(policy, args.source) if args.source else None
    inventory = letters_inventory(args.letters) if args.letters else None
    (ROOT / "docs" / "RULES.md").write_text(render_policy(policy), encoding="utf-8")
    if binding is not None:
        write_private("source_binding.json", binding)
    if inventory is not None:
        write_private("letters_inventory.json", inventory)
    print(f"OK: {len(policy['checks'])} specification entries; {len(policy['implemented_checks'])} implemented checks")
    if inventory is not None:
        print(f"OK: {inventory['count']} local documents; unreviewed; no external transfer")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        # Never print document paths, text or identifiers on a failure.
        print(f"Policy export failed: {type(exc).__name__}", file=sys.stderr)
        sys.exit(1)

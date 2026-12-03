"""Conservative, local checks against an explicitly selected organizational profile."""

import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from app.diagnostics import CHECK_ROLES, policy_text
from app.document_parser import ParagraphInfo, ParsedDocument
from app.layout import LayoutResult
from app.policy_extended import EXTENDED, body_spacing, evaluate_extended
from app.policy_layout import gap_observation
from app.rule_registry import RuleSpec
from app.schemas import Finding

PROFILE_ID = "office_instruction_letters"
MAX_RESULTS = 2000
MAX_FINDINGS = 200
IMPLEMENTED = (
    "ORG_MARGINS", "ORG_BODY_FONT", "ORG_BODY_FONT_SIZE", "ORG_BODY_LINE_SPACING",
    "ORG_BODY_FIRST_LINE", "ORG_REFERENCE_DATA_FONT", "ORG_RECIPIENT_FONT",
    "ORG_SUBJECT_FONT", "ORG_ATTACHMENT_FONT", "ORG_SIGNATURE_FONT",
    "ORG_EXECUTOR_FONT", "ORG_EXECUTOR_SPACING", "ORG_DATE_FORMAT",
    "ORG_EXECUTOR_CONTACT", "ORG_SIGNATURE_FORBIDDEN_PREFIX", "ORG_RECIPIENT_COPY_LABEL",
    "ORG_SIGNATURE_GAP",
) + EXTENDED
FULL_NAME = r"[А-ЯЁ][а-яё-]+\s+[А-ЯЁ][а-яё-]+\s+[А-ЯЁ][а-яё-]+"
BODY_START = re.compile(r"^(?:Просим|Прошу|Сообщаем|Сообщаю|Направляем|Направляю|"
                        r"Уведомляем|Предлагаем|Благодарим|Рассмотрев|Настоящим|В связи|В целях|"
                        r"На основании|В дополнение|В с[оа][оа]тветствии|В ответ на)\b", re.I)
PHONE = re.compile(r"\+?\d[\d ()-]{4,}\d")
DATE_CANDIDATE = re.compile(r'^(?:Дата(?:\s+(?:документа|письма))?\s*:?\s*|от\s+)?'
    r'(?:\d{1,4}[./-]\d{1,2}[./-]\d{1,4}|\d{1,2}\s+[А-Яа-яЁё]+\s+\d{2,4})(?:\s|$|№)', re.I)
SIGNER = re.compile(r'^(?:За\s+|/\s*)?(?:Ректор(?:а)?|Проректор(?:а)?|Директор(?:а)?|Начальник(?:а)?|Руководител(?:ь|я)|Заведующ(?:ий|ая)|Заместител(?:ь|я))\b', re.I)
INITIALS_NAME = re.compile(r'(?<![А-Яа-яЁё])([А-ЯЁ]\.\s*[А-ЯЁ]\.\s*[А-ЯЁ][а-яё-]+)')
SURNAME_INITIALS = re.compile(r'[А-ЯЁ][а-яё-]+\s+[А-ЯЁ]\.\s*[А-ЯЁ]\.')


@dataclass(frozen=True)
class Roles:
    blocks: dict[str, tuple[ParagraphInfo, ...]]
    basis: dict[str, str]


def identify_roles(document: ParsedDocument, layout: LayoutResult | None = None) -> Roles:
    """Use visible layout/text anchors, never instructions or custom role tags in uploads."""
    body = [p for p in document.paragraphs if p.location == "body" and p.text.strip()]
    blocks: dict[str, list[ParagraphInfo]] = {key: [] for key in (
        "body", "recipient", "reference_data", "subject", "attachment", "signature", "executor", "date",
        "greeting", "closing", "signature_name", "document_kind", "incoming_reference",
        "recipient_anchor",
    )}
    basis = {}
    greetings = [i for i, p in enumerate(body) if re.match(r"^Уважаем\w*\b", p.text.strip(), re.I)]
    starts = [i for i, p in enumerate(body) if BODY_START.match(p.text.strip())]
    start = greetings[0] + 1 if len(greetings) == 1 else (starts[0] if starts else None)
    signature = [i for i, p in enumerate(body) if SIGNER.match(p.text.strip())
                 and i > (start if start is not None else len(body))]
    for i, p in enumerate(body):
        text = p.text.strip()
        if re.match(r"^Приложени[ея]\s*:", text, re.I):
            blocks["attachment"].append(p)
        if i in greetings:
            blocks['greeting'].append(p)
        if re.match(r'^С уважением\b', text, re.I):
            blocks['closing'].append(p)
        if re.match(r"^(?:О|Об)\s+\S", text) and (start is None or i < start):
            blocks["subject"].append(p)
        if start is not None and i < start:
            if DATE_CANDIDATE.match(text) or re.match(r'^№\s*\S+\s+от\s+\d', text, re.I):
                blocks["date"].append(p)
            if re.match(r'^(?:Ответ\s+на|На\s+№)', text, re.I):
                blocks['incoming_reference'].append(p)
            if re.fullmatch(r'ПИСЬМО[.!]?', text):
                blocks['document_kind'].append(p)
            if (re.match(r"^(?:Генеральному директору|Директору|Ректору|Проректору|Председателю|Руководителю|Начальнику|Копия\s*:?)\b", text, re.I)
                    and not text.startswith("На №")) or (
                    (p.left_indent_mm or 0) >= 60
                    and re.match(r'^(?:Министерств|ООО\b|АО\b|ПАО\b|ФГБУ\b)', text)):
                blocks["recipient"].append(p)
                blocks['recipient_anchor'].append(p)
            if re.search(r"\b(?:ИНН|КПП)\b", text):
                blocks["reference_data"].append(p)
    for role in ('recipient', 'reference_data'):
        for anchor in tuple(blocks[role]):
            for p in body[body.index(anchor) + 1:body.index(anchor) + 6]:
                text = p.text.strip()
                if p in blocks['recipient_anchor'] or p in blocks['date'] or p in blocks['subject'] or BODY_START.match(text):
                    break
                if role == 'recipient':
                    continuation = bool(INITIALS_NAME.fullmatch(text) or SURNAME_INITIALS.fullmatch(text)
                        or re.fullmatch(FULL_NAME, text)
                        or re.match(r'^(?:ООО\b|АО\b|ПАО\b|ФГБУ\b|\d{6}\b)', text))
                else:
                    continuation = bool(re.search(r'@|\b(?:ИНН|КПП)\b', text) or re.match(r'^(?:Тел\.?|Телефон)\s*:', text, re.I))
                if not continuation:
                    break
                if p not in blocks[role]:
                    blocks[role].append(p)
    for p in document.paragraphs:
        if 'header' in p.location and DATE_CANDIDATE.match(p.text.strip()):
            blocks['date'].append(p)
    if start is not None:
        stops = [i for i in range(start, len(body)) if (
            re.match(r"^(?:С уважением|Приложени[ея]\s*:|Исполнитель\s*:)", body[i].text.strip(), re.I)
            or i in signature
        )]
        end = min(stops, default=len(body))
        blocks["body"] = [p for p in body[start:end]
                          if not p.heading_level and not p.image_count and not p.fields]
        basis["body"] = "Уникальное приветствие либо распознанное начало делового текста; до подписи/приложений"
    for index in signature:
        anchor = body[index]
        blocks['signature'].append(anchor)
        if INITIALS_NAME.search(anchor.text):
            blocks['signature_name'].append(anchor)
        for neighbour in body[index + 1:index + 4]:
            if INITIALS_NAME.fullmatch(neighbour.text.strip()):
                blocks['signature_name'].append(neighbour)
                blocks['signature'].append(neighbour)
                break
            if SIGNER.match(neighbour.text.strip()) or not ('/table[' in anchor.fragment_id and '/table[' in neighbour.fragment_id):
                break
    # Executor can be in the body, a table, or a footer. Do not equate footer absence with absence.
    active_footer = None
    if len(document.sections) == 1 and layout is not None and len(layout.pages) == 1:
        active_footer = 'first_page_footer' if document.sections[0].different_first_page else 'footer'
    for p in document.paragraphs:
        if active_footer and 'footer' in p.location and p.location != active_footer:
            continue
        text = p.text.strip()
        if re.match(r"^Исполнитель\s*:", text, re.I) or (
            "footer" in p.location and re.match(FULL_NAME + r"(?:\s|$)", text)
        ):
            blocks["executor"].append(p)
    # A contact in a neighbouring paragraph/control belongs to the same block
    # only inside the same container and before another non-contact text.
    for anchor in tuple(blocks['executor']):
        area = anchor.fragment_id.split('/control[')[0].rsplit('/p[', 1)[0]
        for p in document.paragraphs[anchor.index + 1:anchor.index + 3]:
            if p.fragment_id.split('/control[')[0].rsplit('/p[', 1)[0] != area:
                break
            if not p.text.strip():
                continue
            if not (PHONE.fullmatch(re.sub(r'^(?:Тел\.?|Телефон)\s*:?\s*', '', p.text.strip(), flags=re.I))
                    or re.fullmatch(r'[^\s@]+@[^\s@]+', p.text.strip())):
                break
            if p not in blocks['executor']:
                blocks['executor'].append(p)
    for role in blocks:
        basis.setdefault(role, "Консервативный текстовый признак реквизита; не экспертное подтверждение роли")
    return Roles({key: tuple(value) for key, value in blocks.items()}, basis)


def _font(family: str | None) -> str | None:
    if family is None:
        return None
    return re.sub(r"\s*(?:\(cyr\)|cyr)\s*$", "", family.casefold()).strip()


def _uniform_body_font(roles: Roles) -> tuple[str, float] | None:
    fonts = {(run.effective_font_name, run.effective_font_size_pt)
             for p in roles.blocks["body"] if '/table[' not in p.fragment_id
             for run in p.runs if run.text.strip()}
    if len(fonts) != 1:
        return None
    family, size = next(iter(fonts))
    return (family, size) if family is not None and size is not None else None


def _date_text(text: str) -> str:
    text = re.sub(r'^Дата(?:\s+(?:документа|письма))?\s*:?\s*', '', text.strip(), flags=re.I)
    text = re.sub(r'^№\s*\S+\s+от\s+', '', text, flags=re.I)
    text = re.split(r"\s*№", re.sub(r"^от\s+", "", text, flags=re.I), maxsplit=1)[0].strip()
    return text


def _date_valid(text: str) -> bool:
    text = _date_text(text)
    numeric = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", text)
    months = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
              "сентября", "октября", "ноября", "декабря"]
    verbal = re.fullmatch(r"([1-9]|[12]\d|3[01])\s+(" + "|".join(months) + r")\s+(\d{4})\s+г\.", text, re.I)
    try:
        if numeric:
            day, month, year = map(int, numeric.groups())
        elif verbal:
            day, month, year = int(verbal[1]), months.index(verbal[2].casefold()) + 1, int(verbal[3])
        else:
            return False
        date(year, month, day)
        return True
    except ValueError:
        return False


def evaluate_policy(document: ParsedDocument, rules: list[RuleSpec],
                    layout: LayoutResult | None = None) -> tuple[list[Finding], dict]:
    roles = identify_roles(document, layout)
    findings = []
    outcomes = []
    body_font = _uniform_body_font(roles)
    truncated = False

    def record(rule: RuleSpec, fragment: str | None, expected: dict, observed: dict,
               valid: bool | None | str, reason: str, *, message: str | None = None,
               recommendation: str | None = None, evidence: str | None = None,
               emit_review: bool = False):
        nonlocal truncated
        if len(outcomes) >= MAX_RESULTS:
            truncated = True
            return
        reason += ". " + rule.policy_specification["implementation_scope"]
        status = valid if isinstance(valid, str) else "insufficient_data" if valid is None else ("pass" if valid else "violation")
        if message is None:
            message, default_recommendation = policy_text(rule.code, fragment, expected, observed, status)
            recommendation = recommendation or default_recommendation
        recommendation = recommendation or rule.recommendation
        outcomes.append({"code": rule.code, "rule_version": rule.version, "outcome": status,
                         "fragment_id": fragment, "expected": expected, "observed": observed,
                         "reason": (message + ' ' + reason) if valid is None else reason,
                         "message": message, "recommendation": recommendation,
                         "source_ref": rule.source.ref})
        if status == 'violation' or (status == 'needs_review' and emit_review):
            if len(findings) >= MAX_FINDINGS:
                truncated = True
                return
            findings.append(Finding(
                code=rule.code, category=rule.category, severity=rule.severity,
                message=message[:1000], recommendation=recommendation[:1000],
                evidence=(evidence or message)[:600],
                fragment_id=fragment, source_ref=rule.source.ref, rule_version=rule.version,
                verified=status == 'violation',
                expected=expected, observed=observed, applicability_reason=reason,
            ))

    for rule in rules:
        if rule.implementation != "letter_policy":
            continue
        if evaluate_extended(rule, document, roles.blocks, layout, record):
            continue
        spec = rule.policy_specification
        expected = spec["expected"]
        if rule.code == "ORG_MARGINS":
            if not document.sections:
                record(rule, None, expected, {}, None, "Не извлечены свойства разделов")
            for section in document.sections:
                observed = {key: getattr(section, key.replace("_mm", "_margin_mm")) for key in expected}
                known = all(value is not None for value in observed.values())
                valid = all(abs(observed[key] - value) <= 0.1 for key, value in expected.items()) if known else None
                if section.mirrored_margins or section.gutter_mm:
                    valid = None
                observed.update(mirrored_margins=section.mirrored_margins, gutter_mm=section.gutter_mm)
                record(rule, f"section[{section.index}]", expected, observed, valid,
                       "Выбран профиль организации; поля раздела в мм. Зеркальные поля/переплёт требуют раскладки")
            continue
        role = CHECK_ROLES[rule.code]
        paragraphs = roles.blocks[role]
        if not paragraphs:
            record(rule, None, expected, {}, None, f"Не установлена роль {role}; отсутствие реквизита не доказано")
            continue
        for paragraph in paragraphs:
            observed = {}
            valid = None
            if rule.code.endswith("_FONT") or rule.code == "ORG_BODY_FONT_SIZE":
                executor_formats = set()
                for run in paragraph.runs:
                    if not run.text.strip():
                        continue
                    observed = {"family": run.effective_font_name, "size_pt": run.effective_font_size_pt,
                                "bold": run.effective_bold}
                    if rule.code == 'ORG_EXECUTOR_FONT':
                        format_key = tuple(observed.values())
                        if format_key in executor_formats:
                            continue
                        executor_formats.add(format_key)
                    if rule.code == "ORG_BODY_FONT":
                        valid = None if observed["family"] is None else _font(observed["family"]) == "times new roman"
                    elif rule.code == "ORG_BODY_FONT_SIZE":
                        valid = None if observed["size_pt"] is None else 10 <= observed["size_pt"] <= 14
                    elif "match" in expected:
                        valid = None if body_font is None or None in (observed["family"], observed["size_pt"]) else (
                            _font(observed["family"]) == _font(body_font[0]) and observed["size_pt"] == body_font[1])
                    else:
                        properties = [
                            None if observed["family"] is None else _font(observed["family"]) == "times new roman",
                            None if observed["size_pt"] is None else observed["size_pt"] == expected["size_pt"],
                            None if observed["bold"] is None else observed["bold"] is False,
                        ]
                        valid = False if False in properties else (None if None in properties else True)
                    if role == 'body' and '/table[' in paragraph.fragment_id:
                        if rule.code in {'ORG_BODY_FONT', 'ORG_BODY_FONT_SIZE'} and _font(observed['family']) == 'arial':
                            valid = observed['size_pt'] > 0 if observed['size_pt'] is not None else None
                    actual_expected = {**expected, "family": body_font[0], "size_pt": body_font[1]} if "match" in expected and body_font else expected
                    record(rule, run.fragment_id, actual_expected, observed, valid, roles.basis[role])
                continue
            if rule.code == "ORG_BODY_FIRST_LINE":
                observed = {"first_line_mm": paragraph.first_line_indent_mm,
                            "left_indent_mm": paragraph.left_indent_mm}
                if paragraph.numbered:
                    observed['numbered'] = True
                    first, left = paragraph.first_line_indent_mm, paragraph.left_indent_mm
                    if first is not None and left is not None:
                        observed['marker_start_mm'] = round(first + left, 3)
                        record(rule, paragraph.fragment_id, expected, observed, 'not_applicable',
                               roles.basis[role],
                               message=f'Пункт списка: номер начинается на {first + left:.2f} мм, текст — на {left:.2f} мм от левого поля.',
                               recommendation='Для списка настройте положение номера и текста в параметрах нумерации Word. Инструкция разрешает арабскую нумерацию пунктов и не задаёт отдельный числовой отступ списка.')
                        continue
                if paragraph.first_line_indent_mm is not None and not paragraph.numbered and not paragraph.text.startswith("\t") and "/table[" not in paragraph.fragment_id:
                    valid = abs(paragraph.first_line_indent_mm + (paragraph.left_indent_mm or 0) - 12.5) <= 0.1
            elif rule.code in {"ORG_BODY_LINE_SPACING", "ORG_EXECUTOR_SPACING"}:
                value, mode = paragraph.line_spacing_value, paragraph.line_spacing_mode
                observed = {"mode": mode, "value": value}
                if value is not None:
                    if rule.code == "ORG_EXECUTOR_SPACING":
                        valid = mode == "exact" and abs(value - 12) < 0.01
                    elif mode == "exact" and value <= 12:
                        valid = value == 12
                    elif mode == "multiple" and value > 2:
                        valid = False
                    if rule.code == 'ORG_BODY_LINE_SPACING' and valid is None and layout is not None:
                        observed, valid = body_spacing(paragraph, layout)
            elif rule.code == "ORG_DATE_FORMAT":
                valid = _date_valid(paragraph.text)
                observed = {"date_text": _date_text(paragraph.text)[:90]}
            elif rule.code == "ORG_EXECUTOR_CONTACT":
                if not (re.match(r'^Исполнитель\s*:', paragraph.text.strip(), re.I)
                        or re.match(FULL_NAME, paragraph.text.strip())):
                    continue
                area = paragraph.fragment_id.split('/control[')[0].rsplit("/p[", 1)[0]
                nearby = [p for p in document.paragraphs if p.index >= paragraph.index and p.index <= paragraph.index + 2
                          and p.fragment_id.split('/control[')[0].rsplit("/p[", 1)[0] == area]
                text = " ".join(p.text for p in nearby)
                observed = {"full_name_found": bool(re.search(FULL_NAME, paragraph.text)),
                            "phone_found": bool(PHONE.search(text))}
                # Only check contact fields. Physical last-page placement is not inferred.
                valid = all(observed.values()) if not any(p.image_count for p in nearby) else None
                observed['image_references'] = sum(p.image_count for p in nearby)
            elif rule.code == "ORG_SIGNATURE_FORBIDDEN_PREFIX":
                observed = {"forbidden_prefix_found": bool(re.match(r"^(?:За\s+|/)", paragraph.text.strip(), re.I))}
                valid = not observed["forbidden_prefix_found"]
                if match := re.match(r'^(За\s+|/)', paragraph.text.strip(), re.I):
                    observed['forbidden_prefix'] = match[0].strip()
            elif rule.code == 'ORG_SIGNATURE_GAP':
                # Name-only cells belong to the signature, but do not start a second gap.
                if paragraph in roles.blocks['signature_name'] and not SIGNER.match(paragraph.text.strip()):
                    continue
                if paragraph != next((p for p in paragraphs if SIGNER.match(p.text.strip())), None):
                    continue  # Later signatories have their own one-to-two interval rule.
                previous = [p for p in document.paragraphs if p.location == 'body' and p.index < paragraph.index]
                blanks = []
                for item in reversed(previous):
                    if item.text.strip() or item.image_count or item.fields:
                        break
                    blanks.append(item)
                observed = {'empty_paragraphs_before': len(blanks),
                            'space_before_pt': paragraph.space_before_pt,
                            'previous_space_after_pt': next((p.space_after_pt for p in reversed(previous) if p.text.strip()), None),
                            'signature_in_table': '/table[' in paragraph.fragment_id,
                            'rendered': False}
                # Structural blank counts do not prove three physical line intervals.
                valid = None
                if previous and layout is not None:
                    before = next((p for p in reversed(previous) if p.text.strip()), None)
                    if before:
                        rendered, intervals = gap_observation(document, before, paragraph, layout)
                        observed.update(rendered)
                        if intervals is not None:
                            valid = abs(intervals - 3) <= .15
                            record(rule, paragraph.fragment_id, expected, observed, valid, roles.basis[role],
                                   message=f'Перед подписью в текущей раскладке — {intervals:.2f} одинарных интервала; требуется три (технический допуск 0,15 интервала).',
                                   recommendation='Проверьте расстояние перед подписью по раскладке; отступ можно задать интервалом перед абзацем, а не пробелами. Сверьте в Word.')
                            continue
            elif rule.code == "ORG_RECIPIENT_COPY_LABEL":
                observed = {"copy_label_found": bool(re.match(r"^Копия\b", paragraph.text.strip(), re.I))}
                # A label alone does not establish that this is recipient 2..4.
                valid = None if observed["copy_label_found"] else True
            record(rule, paragraph.fragment_id, expected, observed, valid, roles.basis[role])
    grouped = {}
    compact = []
    for finding in findings:
        if finding.code not in {'ORG_EXECUTOR_FONT', 'ORG_EXECUTOR_SPACING'}:
            compact.append(finding)
            continue
        key = (finding.code, json.dumps(finding.expected, sort_keys=True),
               json.dumps(finding.observed, sort_keys=True))
        if key in grouped:
            target = grouped[key]
            target.observed.setdefault('fragments', [target.fragment_id]).append(finding.fragment_id)
            target.recommendation = finding.recommendation + f" Примените ко всем {len(target.observed['fragments'])} отмеченным фрагментам блока исполнителя."
        else:
            grouped[key] = finding
            compact.append(finding)
    findings = compact
    counts = Counter(result["outcome"] for result in outcomes)
    # The complete source catalogue remains visible even where the machine
    # cannot establish applicability. These are review tasks, never violations.
    catalogue = json.loads((Path(__file__).resolve().parent.parent / 'config/letter_policy.json').read_text(encoding='utf-8'))
    review = [{'code': item['id'], 'outcome': 'needs_review',
               'requirement': item['requirement'], 'applies_when': item['applies_when'],
               'limitations': item['exceptions'], 'sources': item['sources'],
               'reason': ('Проверяется отдельно локальным LanguageTool; его рекомендации и полнота требуют оценки человеком.'
                          if item['method'] == 'language_tool' else
                          'Автоматическая проверка этого требования не реализована; требуется проверка человеком.')}
              for item in catalogue['checks'] if item['id'] not in IMPLEMENTED and item['level'] != 'unconfirmed']
    return findings, {
        "profile": PROFILE_ID, "results": outcomes, "counts": dict(counts), "truncated": truncated,
        "layout_available": layout is not None,
        "manual_review": review,
        "roles": {role: {"fragments": [p.fragment_id for p in paragraphs[:200]],
                         "total_fragments": len(paragraphs), "basis": roles.basis[role]}
                  for role, paragraphs in roles.blocks.items()},
        "limitations": ["Роли определены консервативными текстовыми признаками, требуют проверки человеком",
                        "Геометрия относится к локальному рендереру и может отличаться от Word" if layout else "Раскладка страниц недоступна",
                        "Полномочия и стадия подписания требуют данных СЭД"],
    }

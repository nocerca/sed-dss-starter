"""Additional sourced requisites and explicitly advisory language diagnostics."""
import re
from statistics import median
from typing import Callable

from app.document_parser import ParagraphInfo, ParsedDocument
from app.layout import LayoutResult
from app.policy_layout import exact_fonts, gap_observation, locate, single_height
from app.rule_registry import RuleSpec

EXTENDED = (
    'ORG_SIGNATURE_INITIALS', 'ORG_SIGNATURE_POSITION', 'ORG_SUBJECT_TEXT_GAP',
    'ORG_PAGE_NUMBERS', 'ORG_MULTIPLE_SIGNATURES', 'ORG_ATTACHMENT_POSITION',
    'ORG_ATTACHMENT_DETAILS', 'ORG_GREETING_CLOSING', 'ORG_NO_DOCUMENT_KIND_LABEL',
    'ORG_RECIPIENT_COUNT', 'ORG_LETTER_LANGUAGE', 'ORG_BODY_INITIALS_ORDER',
    'ORG_LEGAL_REFERENCE_DETAILS', 'ORG_RESPONSE_REFERENCE', 'CONTENT_ATTACHMENT_DELIVERY_WORDING',
    'LANG_DUPLICATES', 'LANG_BALANCED_MARKS', 'LANG_BUSINESS_CLARITY',
)
NAME = re.compile(r'(?<![А-Яа-яЁё])([А-ЯЁ]\.\s*[А-ЯЁ]\.\s*[А-ЯЁ][а-яё-]+)')


def unquoted(text: str) -> str:
    return re.sub(r'«[^»]*»|“[^”]*”|„[^“]*“|"[^"\n]*"', lambda m: ' ' * len(m[0]), text)


def mark_problems(paragraphs: list[ParagraphInfo]) -> dict[str, list[str]]:
    problems: dict[str, list[str]] = {}
    brackets, quotes = [], []
    closers = {')': '(', ']': '[', '}': '{'}
    quote_pairs = {'«': '»', '„': '“', '“': '”'}
    for p in paragraphs:
        for char in unquoted(p.text):
            if char in '([{':
                brackets.append((char, p))
            elif char in closers:
                if brackets and brackets[-1][0] == closers[char]:
                    brackets.pop()
                else:
                    problems.setdefault(p.fragment_id, []).append(char)
        for char in p.text:
            if quotes and char == quotes[-1][0]:
                quotes.pop()
            elif char in quote_pairs:
                quotes.append((quote_pairs[char], p))
            elif char in {'»', '”'}:
                problems.setdefault(p.fragment_id, []).append(char)
    for char, p in [*brackets, *quotes]:
        problems.setdefault(p.fragment_id, []).append(char)
    return problems


def evaluate_extended(rule: RuleSpec, document: ParsedDocument, blocks: dict,
                      layout: LayoutResult | None, record: Callable) -> bool:
    code = rule.code
    if code not in EXTENDED:
        return False
    expected = rule.policy_specification['expected']

    def emit(p: ParagraphInfo | None, observed: dict, valid, message: str,
             action: str = 'Сверьте указанное свойство с инструкцией; оригинал не меняется.',
             evidence: str | None = None, review: bool = False):
        record(rule, p.fragment_id if p else None, expected, observed, valid,
               rule.policy_specification['applies_when'], message=message,
               recommendation=action, evidence=evidence, emit_review=review)

    if code == 'ORG_SIGNATURE_INITIALS':
        for p in blocks['signature_name']:
            for match in NAME.finditer(p.text):
                valid = not bool(re.search(r'\.\s+', match[0]))
                emit(p, {'signature_name': match[0]}, valid,
                     'Расшифровка подписи: ' + ('пробелов между инициалами и фамилией нет.' if valid else 'есть пробелы между инициалами и фамилией.'),
                     'В распознанной расшифровке подписи оформите инициалы и фамилию без пробелов по предоставленной инструкции.', match[0])
        if not blocks['signature_name']:
            emit(None, {}, None, 'Расшифровка подписи не установлена; наличие изображения подписи не проверяется.')
    elif code == 'ORG_NO_DOCUMENT_KIND_LABEL':
        for p in blocks['document_kind']:
            emit(p, {'label': p.text}, False, 'В верхней части письма выделено отдельное наименование вида «ПИСЬМО».',
                 'Проверьте и удалите именно лишний реквизит вида документа; слово «письмо» в основном тексте допустимо.', p.text)
        if not blocks['document_kind']:
            emit(None, {'separate_label_found': False}, True, 'Отдельный текстовый реквизит «ПИСЬМО» в распознанной шапке не найден.')
    elif code == 'ORG_ATTACHMENT_POSITION':
        for p in blocks['attachment']:
            observed = {'first_line_mm': p.first_line_indent_mm, 'left_indent_mm': p.left_indent_mm,
                        'in_table': '/table[' in p.fragment_id}
            valid = None
            if not observed['in_table'] and not p.text.startswith('\t') and not p.numbered:
                if p.first_line_indent_mm is not None and p.left_indent_mm is not None:
                    observed['text_start_mm'] = round(p.first_line_indent_mm + p.left_indent_mm, 3)
                    valid = abs(observed['text_start_mm'] - 12.5) <= .1
            emit(p, observed, valid, f'Положение отметки о приложении: начало по отступам — {observed.get("text_start_mm", "не определено")} мм, требуется 12,5 мм.',
                 'Установите начало отметки на 1,25 см от левого поля; в таблице сопоставьте фактическую раскладку.')
        if not blocks['attachment']:
            emit(None, {}, 'not_applicable', 'Отметка о приложении не распознана; наличие приложений не установлено.')
    elif code == 'CONTENT_ATTACHMENT_DELIVERY_WORDING':
        for p in blocks['attachment']:
            match = re.fullmatch(r'\s*Приложени[ея]\s*:\s*(в\s+элект(?:рич|ирич)еском\s+виде)\s*\.?\s*', p.text, re.I)
            if match:
                emit(p, {'delivery_phrase': match[1]}, 'needs_review',
                     'Отметка описывает форму передачи приложения словом со значением «относящийся к электричеству».',
                     'Если файл передаётся в цифровой форме, укажите «в электронном виде». Уточните фактический способ передачи приложения.',
                     match[1], review=True)
            else:
                emit(p, {}, 'not_applicable', 'Этот шаблон не применим к формулировке приложения.')
        if not blocks['attachment']:
            emit(None, {}, 'not_applicable', 'Отметка о приложении не распознана.')
    elif code == 'ORG_ATTACHMENT_DETAILS':
        for p in blocks['attachment']:
            nearby = [p]
            for other in document.paragraphs[p.index + 1:p.index + 10]:
                if not other.text.strip():
                    continue
                if not re.match(r'^\s*\d+[.)]\s+\S', other.text):
                    break
                nearby.append(other)
            text = ' '.join(q.text for q in nearby)
            electronic = bool(re.search(r'электронн\w*\s+виде|электронн\w*\s+почт', text, re.I))
            ambiguous = bool(re.search(r'элект\w+\s+виде', text, re.I)) and not electronic
            bound = bool(re.search(r'сброшюрован', text, re.I))
            named = any(re.search(r'приложени[юяем]|согласно приложению', q.text, re.I) for q in blocks['body'])
            has_sheets = bool(re.search(r'\b\d+\s*л\.', text))
            has_copies = bool(re.search(r'\b\d+\s*экз\.', text))
            numbered = [int(re.match(r'^\s*(\d+)', q.text)[1]) for q in nearby[1:]]
            valid = None
            if electronic:
                outcome = 'not_applicable'
            elif ambiguous:
                outcome = None
            elif numbered:
                valid = numbered == list(range(1, len(numbered) + 1)) and all(
                    (bound or re.search(r'\b\d+\s*л\.', q.text)) and re.search(r'\b\d+\s*экз\.', q.text)
                    for q in nearby[1:])
                outcome = bool(valid)
            elif named or has_sheets or has_copies:
                outcome = (bound or has_sheets) and has_copies
            else:
                outcome = None
            emit(p, {'electronic': electronic, 'ambiguous_delivery_wording': ambiguous, 'bound': bound,
                     'named_in_body': named, 'sheets_found': has_sheets, 'copies_found': has_copies,
                     'item_numbers': numbered}, outcome,
                 'Отметка о приложении: проверены листы, экземпляры и последовательность пунктов с учётом электронного/сброшюрованного приложения.',
                 'Для бумажного приложения укажите листы и экземпляры в применимом случае; для нескольких приложений проверьте нумерацию и наименования. Не придумывайте количества.', p.text)
        if not blocks['attachment']:
            emit(None, {}, 'not_applicable', 'Приложение не установлено; требование состава отметки не применяется автоматически.')
    elif code == 'ORG_GREETING_CLOSING':
        for p in blocks['greeting']:
            valid = p.text.strip().endswith('!')
            emit(p, {'greeting': p.text[:200]}, valid, 'Приветствие: ' + ('завершено восклицательным знаком.' if valid else 'нет завершающего восклицательного знака.'),
                 'Если используете обращение «Уважаемый…», оформите его перед текстом и завершите знаком «!».', p.text)
        for p in blocks['closing']:
            valid = p.text.strip() == 'С уважением,'
            emit(p, {'closing': p.text[:200]}, valid, 'Заключительная этикетная фраза: ' + ('оформлена «С уважением,». ' if valid else 'отличается от «С уважением,». '),
                 'При использовании отдельной этикетной фразы оформите «С уважением,» перед подписью.', p.text)
        if not blocks['greeting'] and not blocks['closing']:
            emit(None, {}, 'not_applicable', 'Необязательные этикетные фразы не использованы; это не нарушение.')
    elif code in {'ORG_BODY_INITIALS_ORDER', 'ORG_LEGAL_REFERENCE_DETAILS'}:
        checked = False
        for p in blocks['body']:
            if code == 'ORG_BODY_INITIALS_ORDER':
                for match in NAME.finditer(unquoted(p.text)):
                    checked = True
                    emit(p, {'name_order': match[0]}, False, 'В основном тексте инициалы поставлены перед фамилией.',
                         'При упоминании лица в основном тексте поставьте инициалы после фамилии; реквизит подписи проверяется отдельно.', p.text[match.start():match.end()])
            elif re.search(r'(?:на основании|в соответствии с)\s+(?:требованиями\s+)?(?:приказ(?:а|ом)|распоряжени(?:я|ем)|постановлени(?:я|ем)|закон(?:а|ом))\b', p.text, re.I):
                checked = True
                observed = {'date_found': bool(re.search(r'\b\d{1,2}[.]\d{1,2}[.]\d{4}\b|\d{1,2}\s+[а-яё]+\s+\d{4}', p.text, re.I)),
                            'number_found': bool(re.search(r'№\s*\S+', p.text)),
                            'quoted_title_found': bool(re.search(r'«[^»]+»|“[^”]+”|"[^"]+"', p.text))}
                emit(p, observed, 'needs_review' if not all(observed.values()) else True,
                     'Ссылка на правовой акт: проверены наличие даты, номера и заголовка в кавычках; орган-автор и правильность реквизитов требуют сверки с актом.',
                     'Сверьте вид акта, орган, дату, номер и точный заголовок по исходному правовому акту.', p.text[:400], review=not all(observed.values()))
        if not checked:
            emit(None, {}, 'not_applicable', 'Применимое упоминание лица/ссылка на правовой акт не установлены.')
    elif code == 'ORG_RECIPIENT_COUNT':
        recipients = [p for p in blocks['recipient_anchor'] if not re.fullmatch(r'Копия\s*:?', p.text.strip(), re.I)]
        count = len(recipients)
        emit(recipients[0] if recipients else None, {'recognized_recipient_anchors': count},
             count <= 4 if count else None, f'Распознано отдельных адресных блоков: {count}. Подсчёт не является подсчётом строк документа.',
             'При количестве адресатов более четырёх оформите список рассылки; обобщённый адресат не считается множеством отдельных адресатов.')
    elif code == 'ORG_LETTER_LANGUAGE':
        text = ' '.join(p.text for p in blocks['body'])
        cyrillic, latin = len(re.findall('[А-Яа-яЁё]', text)), len(re.findall('[A-Za-z]', text))
        total = cyrillic + latin
        valid = True if total >= 30 and cyrillic / total >= .6 else 'needs_review' if total >= 30 else None
        emit(None, {'cyrillic_letters': cyrillic, 'latin_letters': latin}, valid,
             'Основной язык оценивается по алфавитным признакам; для иностранной переписки допустим подтверждённый английский бланк.',
             'Уточните язык и тип иностранной переписки; доля букв не доказывает грамматическую правильность.', review=valid == 'needs_review')
    elif code == 'ORG_RESPONSE_REFERENCE':
        headers = blocks['incoming_reference']
        pattern = r'\b\d{1,2}\.\d{1,2}\.\d{4}\b'
        header_dates = {v for p in headers for v in re.findall(pattern, p.text)}
        body_dates = {v for p in blocks['body'][:1] for v in re.findall(pattern, p.text[:600])}
        number_pattern = r'№\s*([0-9А-Яа-яЁёA-Za-z]+(?:[-/][0-9А-Яа-яЁёA-Za-z]+)*)'
        header_numbers = {v for p in headers for v in re.findall(number_pattern, p.text)}
        body_numbers = {v for p in blocks['body'][:1] for v in re.findall(number_pattern, p.text[:600])}
        date_conflict = bool(header_dates and body_dates and not header_dates.intersection(body_dates))
        number_conflict = bool(header_numbers and body_numbers and not header_numbers.intersection(body_numbers))
        conflict = date_conflict or number_conflict
        outcome = 'needs_review' if conflict else ('pass' if headers and (header_dates or header_numbers)
                  and (body_dates or body_numbers) else 'not_applicable')
        emit(headers[0] if headers else None, {'header_dates': sorted(header_dates), 'opening_dates': sorted(body_dates),
             'header_numbers': sorted(header_numbers), 'opening_numbers': sorted(body_numbers),
             'date_conflict': date_conflict, 'number_conflict': number_conflict},
             outcome,
             'В ссылке в шапке и начале текста различаются ' + ('даты и номера' if date_conflict and number_conflict else 'даты' if date_conflict else 'номера') + ' входящих документов.' if conflict else 'Совпадение проверяемых реквизитов подтверждено.' if outcome == 'pass' else 'Нет двух явно указанных ссылок для сравнения.',
             'Сопоставьте ссылки с входящим письмом. Несколько цитируемых писем могут иметь разные даты; правильное значение автоматически не выбирается.', review=conflict)
    elif code in {'LANG_DUPLICATES', 'LANG_BALANCED_MARKS', 'LANG_BUSINESS_CLARITY'}:
        found = False
        paragraphs = [p for p in [*blocks['body'], *blocks['attachment']] if not p.heading_level
                      and not any((r.effective_font_name or '').casefold() in {'consolas', 'courier new'} for r in p.runs)]
        marks = mark_problems(paragraphs) if code == 'LANG_BALANCED_MARKS' else {}
        for p in paragraphs:
            if p.heading_level or any((r.effective_font_name or '').casefold() in {'consolas', 'courier new'} for r in p.runs):
                continue
            text = unquoted(p.text)
            matches = []
            if code == 'LANG_DUPLICATES':
                matches = [m[0] for m in re.finditer(r'\b([А-Яа-яЁё]{2,})[ \t]+\1\b|[,!?]{2,}', text, re.I)]
            elif code == 'LANG_BUSINESS_CLARITY':
                matches = [m[0] for m in re.finditer(r'\b(?:плиз|сорян|ща|офигенн\w*|фигня|типа\s+(?:прислать|сделать|отправить))\b', text, re.I)]
            else:
                matches = marks.get(p.fragment_id, [])
            for evidence in matches[:10]:
                found = True
                emit(p, {'pattern': evidence}, 'needs_review',
                     {'LANG_DUPLICATES': 'Вероятный случайный повтор слова или знака.',
                      'LANG_BUSINESS_CLARITY': 'Вероятная разговорная формулировка в деловом тексте.',
                      'LANG_BALANCED_MARKS': 'Вероятное нарушение парности скобок или кавычек.'}[code],
                     'Проверьте контекст и при необходимости исправьте. Цитаты, термины и намеренные конструкции не исправляются автоматически.',
                     evidence if evidence in p.text else p.text[:200], review=True)
        if not found:
            emit(None, {'known_patterns_found': False}, True, 'Известные локальные языковые шаблоны не найдены; полная языковая корректность не подтверждается.')
    elif code == 'ORG_PAGE_NUMBERS':
        if layout is None:
            emit(None, {}, None, 'Нет раскладки страниц: фактическое число страниц и положение номеров неизвестны.')
        elif len(layout.pages) == 1:
            emit(None, {'pages': 1}, 'not_applicable', 'Документ занимает одну страницу в текущем рендерере; нумерация со второй страницы не требуется.')
        else:
            for page in layout.pages[1:]:
                candidates = [line for line in page.lines if line.text.strip() == str(page.number)
                              and line.bbox[1] < 65]
                centered = [line for line in candidates if abs((line.bbox[0] + line.bbox[2]) / 2 - page.width_pt / 2) <= 8]
                ambiguous_image = any(box[1] < 65 and box[0] <= page.width_pt / 2 + 8
                                      and box[2] >= page.width_pt / 2 - 8 for box in page.image_boxes)
                emit(None, {'page': page.number, 'matching_upper_numbers': len(candidates),
                            'centered_numbers': len(centered), 'layout_engine': layout.engine,
                            'upper_center_image': ambiguous_image,
                            'page_counter_unresolved': page.page_counter_unresolved,
                            'original_word_layout_verified': False}, True if centered else None if ambiguous_image or page.page_counter_unresolved else False,
                     f'Страница {page.number}: ' + ('номер найден посередине верхнего поля.' if centered else 'в текущей раскладке не найден соответствующий номер посередине верхнего поля.'),
                     'Проверьте нумерацию со второй страницы: арабские цифры по центру верхнего поля. Сверьте результат с Word.')
    elif code in {'ORG_SIGNATURE_POSITION', 'ORG_SUBJECT_TEXT_GAP', 'ORG_MULTIPLE_SIGNATURES'}:
        if code == 'ORG_SUBJECT_TEXT_GAP':
            if blocks['subject'] and blocks['body']:
                after = blocks['greeting'][0] if blocks['greeting'] else blocks['body'][0]
                observed, intervals = gap_observation(document, blocks['subject'][-1], after, layout,
                                                      paragraph_spacing=True)
                emit(after, observed, None if intervals is None else .9 <= intervals <= 3.1,
                     'Расстояние от заголовка до начала текста/приветствия сопоставляется с одним–тремя эффективными межстрочными интервалами этого блока в текущем рендерере.')
            else:
                emit(None, {}, None, 'Не установлены оба блока заголовка и текста.')
        elif code == 'ORG_MULTIPLE_SIGNATURES':
            signatures = [p for p in blocks['signature'] if p not in blocks['signature_name'] or not NAME.fullmatch(p.text.strip())]
            if len(signatures) < 2:
                emit(None, {'recognized_signatures': len(signatures)}, 'not_applicable', 'Несколько подписантов не установлены.')
            for left, right in zip(signatures, signatures[1:]):
                observed, intervals = gap_observation(document, left, right, layout)
                emit(right, observed, None if intervals is None else .9 <= intervals <= 2.1,
                     'Несколько подписей: проверяется вертикальная последовательность и одинарный/двойной промежуток в текущей раскладке.')
        else:
            titles = [p for p in blocks['signature'] if not NAME.fullmatch(p.text.strip())]
            for p in titles:
                spacing_ok = (None if p.line_spacing_mode is None or p.line_spacing_value is None else
                              p.line_spacing_mode == 'exact' and p.line_spacing_value == 12)
                position = locate(p, layout)
                section = next((s for s in document.sections if s.index == p.section_index), None)
                observed = {'alignment': p.alignment, 'spacing_mode': p.line_spacing_mode,
                            'spacing_value': p.line_spacing_value, 'rendered': position is not None}
                valid = False if spacing_ok is False or p.alignment not in {None, 'LEFT'} else None
                if position and exact_fonts(position, p) and section and section.left_margin_mm is not None:
                    observed['left_delta_mm'] = round(position.lines[0].bbox[0] * 25.4 / 72 - section.left_margin_mm, 3)
                    checks = [spacing_ok, None if p.alignment is None else p.alignment == 'LEFT',
                              abs(observed['left_delta_mm']) <= 1]
                    names = [q for q in blocks['signature_name'] if q.index >= p.index and q.index <= p.index + 3]
                    name_ok = None
                    if names and section.right_margin_mm is not None:
                        name_position = locate(names[0], layout)
                        if name_position and exact_fonts(name_position, names[0]) and name_position.page.number == position.page.number:
                            observed['name_baseline_delta_pt'] = round(name_position.last_baseline - position.last_baseline, 3)
                            observed['right_delta_mm'] = round((name_position.page.width_pt - name_position.lines[-1].bbox[2]) * 25.4 / 72 - section.right_margin_mm, 3)
                            name_ok = abs(observed['name_baseline_delta_pt']) <= 2 and abs(observed['right_delta_mm']) <= 1
                    checks.append(name_ok)
                    valid = False if False in checks else None if None in checks else True
                emit(p, observed, valid, 'Должность подписанта: проверяются левое выравнивание, интервал 12 пт и при доступной раскладке начало от левого поля.',
                     'Выровняйте должность по левому полю и задайте 12 пт; расшифровку сопоставьте с последней строкой должности в Word.')
            if not titles:
                emit(None, {}, None, 'Должность подписанта не распознана.')
    return True


def body_spacing(paragraph: ParagraphInfo, layout: LayoutResult | None) -> tuple[dict, bool | None]:
    position = locate(paragraph, layout)
    reference = single_height(paragraph, layout)
    observed = {'mode': paragraph.line_spacing_mode, 'value': paragraph.line_spacing_value,
                'rendered': position is not None, 'original_word_layout_verified': False}
    if not exact_fonts(position, paragraph) or reference is None:
        return observed, None
    steps = [right.baseline - left.baseline for left, right in zip(position.lines, position.lines[1:])
             if right.baseline - left.baseline > 1]
    if steps:
        step = median(steps)
    elif paragraph.line_spacing_mode == 'exact':
        step = paragraph.line_spacing_value
    elif paragraph.line_spacing_mode == 'multiple':
        step = paragraph.line_spacing_value * reference
    else:
        return observed, None
    observed.update(actual_line_step_pt=round(step, 3), single_line_pt=reference,
                    layout_engine=layout.engine)
    measured = steps or [step]
    observed.update(min_line_step_pt=round(min(measured), 3), max_line_step_pt=round(max(measured), 3))
    return observed, all(12 - .2 <= value <= reference * 2 + .2 for value in measured)

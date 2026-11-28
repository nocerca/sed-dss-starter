"""Broad reproducible defects and allowed controls; all content is synthetic."""
import argparse
import json
from copy import deepcopy
from pathlib import Path

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

if __package__:
    from .create_letter_demos import ROOT, _bytes, baseline_document
else:
    from create_letter_demos import ROOT, _bytes, baseline_document

DIRECTORY = ROOT / 'tests/materials/private/policy_suite'


def policy_cases() -> list[dict]:
    cases = []

    def add(name, change, required=(), forbidden=(), checks=()):
        doc = baseline_document()
        change(doc)
        cases.append({'filename': name + '.docx', 'data': _bytes(doc), 'required_codes': list(required),
                      'forbidden_codes': list(forbidden), 'required_outcomes': list(checks)})

    def text(index, value):
        return lambda d: setattr(d.paragraphs[index].runs[0], 'text', value)

    registry = json.loads((ROOT / 'config/rules.json').read_text(encoding='utf-8'))
    add('baseline_allowed', lambda d: None,
        forbidden=[rule['code'] for rule in registry['rules'] if rule['code'].startswith('ORG_')])

    for i, value in enumerate(('24/12/2025', '24-12-2025', '2025-12-24', '24.12.25', '31.02.2025',
                               '24.12.2025 г.', '08 января 2025 г.', '24 декабря 2025',
                               'Дата: 24/12/2025', 'Дата письма: 31.04.2025', 'от 4.01.2025')):
        add(f'date_bad_{i:02}', text(4, value), ['ORG_DATE_FORMAT'])
    for i, value in enumerate(('24.12.2025', '24 декабря 2025 г.', '8 января 2025 г.',
                               'Дата: 24.12.2025', 'от 24.12.2025 № УЧ-001')):
        add(f'date_allowed_{i:02}', text(4, value), forbidden=['ORG_DATE_FORMAT'])
    add('body_wrong_font', lambda d: setattr(d.paragraphs[7].runs[0].font, 'name', 'Arial'), ['ORG_BODY_FONT'])
    for size in (8, 16, 20):
        add(f'body_size_bad_{size}', lambda d, n=size: setattr(d.paragraphs[7].runs[0].font, 'size', Pt(n)), ['ORG_BODY_FONT_SIZE'])
    for size in (10, 12, 14):
        def body_size(d, n=size):
            for index in (5, 7, 8, 9, 11):
                d.paragraphs[index].runs[0].font.size = Pt(n)
        add(f'body_size_allowed_{size}', body_size, forbidden=['ORG_BODY_FONT_SIZE'])
    for value in (0., 30.):
        add(f'body_indent_bad_{value:g}', lambda d, n=value: setattr(d.paragraphs[7].paragraph_format, 'first_line_indent', Mm(n)), ['ORG_BODY_FIRST_LINE'])
    for spacing in (Pt(8), Pt(10), 3.):
        add(f'body_spacing_bad_{len(cases)}', lambda d, n=spacing: setattr(d.paragraphs[7].paragraph_format, 'line_spacing', n), ['ORG_BODY_LINE_SPACING'])
    for spacing in (Pt(12), 1., 1.5, 2.):
        add(f'body_spacing_allowed_{len(cases)}', lambda d, n=spacing: setattr(d.paragraphs[7].paragraph_format, 'line_spacing', n), forbidden=['ORG_BODY_LINE_SPACING'])
    for intervals in (1., 2., 4., 6.):
        add(f'signature_gap_bad_{intervals:g}',
            lambda d, n=intervals: setattr(d.paragraphs[11].paragraph_format, 'space_before', Pt(max(0, n * 13.8 - 12))), ['ORG_SIGNATURE_GAP'])
    add('signature_gap_allowed', lambda d: None, forbidden=['ORG_SIGNATURE_GAP'],
        checks=[{'code': 'ORG_SIGNATURE_GAP', 'outcome': 'pass'}])
    add('signature_name_spaces', text(11, 'Директор учебной организации    И. О. Примеров'), ['ORG_SIGNATURE_INITIALS'])
    add('signature_name_allowed', text(11, 'Директор учебной организации    И.О.Примеров'), forbidden=['ORG_SIGNATURE_INITIALS'])
    add('signature_prefix_forbidden', text(11, 'За Директора учебной организации    И.О.Примеров'), ['ORG_SIGNATURE_FORBIDDEN_PREFIX'])
    add('signature_wrong_alignment', lambda d: setattr(d.paragraphs[11], 'alignment', WD_ALIGN_PARAGRAPH.CENTER), ['ORG_SIGNATURE_POSITION'])
    add('signature_wrong_spacing', lambda d: setattr(d.paragraphs[11].paragraph_format, 'line_spacing', Pt(10)), ['ORG_SIGNATURE_POSITION'])
    add('recipient_name_wrong_font', lambda d: setattr(d.paragraphs[3].runs[0].font, 'size', Pt(9)), ['ORG_RECIPIENT_FONT'])
    add('reference_bold', lambda d: setattr(d.paragraphs[1].runs[0], 'bold', True), ['ORG_REFERENCE_DATA_FONT'])
    add('executor_initials_only', lambda d: setattr(d.sections[0].footer.paragraphs[1].runs[0], 'text', 'Исполнитель: И.О.Примеров'), ['ORG_EXECUTOR_CONTACT'])
    add('executor_missing_phone', lambda d: setattr(d.sections[0].footer.paragraphs[2], 'text', ''), ['ORG_EXECUTOR_CONTACT'])
    add('executor_phone_bad_font', lambda d: setattr(d.sections[0].footer.paragraphs[2].runs[0].font, 'size', Pt(10)), ['ORG_EXECUTOR_FONT'])
    add('executor_relative_spacing', lambda d: setattr(d.sections[0].footer.paragraphs[1].paragraph_format, 'line_spacing', 1.), ['ORG_EXECUTOR_SPACING'])
    add('attachment_indent', lambda d: setattr(d.paragraphs[9].paragraph_format, 'first_line_indent', Mm(0)), ['ORG_ATTACHMENT_POSITION'])
    add('attachment_missing_copies', text(9, 'Приложение: учебный перечень на 2 л.'), ['ORG_ATTACHMENT_DETAILS'])
    add('attachment_electronic_allowed', text(9, 'Приложение: в электронном виде.'),
        forbidden=['ORG_ATTACHMENT_DETAILS', 'CONTENT_ATTACHMENT_DELIVERY_WORDING'])
    add('attachment_electric_delivery', text(9, 'Приложение: в электрическом виде.'),
        ['CONTENT_ATTACHMENT_DELIVERY_WORDING'])
    add('attachment_electric_delivery_typo', text(9, 'Приложение: в электирическом виде.'),
        ['CONTENT_ATTACHMENT_DELIVERY_WORDING'])
    add('attachment_electric_equipment_allowed', text(9, 'Приложение: схема электрического подключения на 1 л. в 1 экз.'),
        forbidden=['CONTENT_ATTACHMENT_DELIVERY_WORDING'])
    add('attachment_bound_allowed', text(9, 'Приложение: сброшюровано, в 1 экз.'), forbidden=['ORG_ATTACHMENT_DETAILS'])
    add('greeting_punctuation', text(6, 'Уважаемый адресат,'), ['ORG_GREETING_CLOSING'])
    add('closing_punctuation', text(10, 'С уважением.'), ['ORG_GREETING_CLOSING'])
    add('subject_large_gap', lambda d: setattr(d.paragraphs[6].paragraph_format, 'space_before', Pt(70)), ['ORG_SUBJECT_TEXT_GAP'])
    add('extra_document_kind', text(0, 'ПИСЬМО'), ['ORG_NO_DOCUMENT_KIND_LABEL'])
    add('body_initials_order', text(7, 'Просим направить материалы И.О.Примерову до 24.12.2025.'), ['ORG_BODY_INITIALS_ORDER'])
    add('body_name_allowed', text(7, 'Просим направить материалы Примерову И.О. до 24.12.2025.'), forbidden=['ORG_BODY_INITIALS_ORDER'])
    add('duplicate_word', text(7, 'Просим просим направить учебные материалы.'), ['LANG_DUPLICATES'])
    add('duplicate_punctuation', text(7, 'Просим направить материалы,, до 24.12.2025.'), ['LANG_DUPLICATES'])
    add('spoken_style', text(7, 'Просим типа прислать материалы, плиз.'), ['LANG_BUSINESS_CLARITY'])
    add('noun_type_allowed', text(7, 'Просим направить сведения о приборах нового типа.'), forbidden=['LANG_BUSINESS_CLARITY'])
    add('unbalanced_parenthesis', text(7, 'Просим направить материалы (учебный перечень.'), ['LANG_BALANCED_MARKS'])
    add('unbalanced_quotes', text(7, 'Просим направить материалы «Учебный перечень.'), ['LANG_BALANCED_MARKS'])
    add('quoted_colloquial_allowed', text(7, 'Просим проверить цитату «плиз типа прислать». '), forbidden=['LANG_BUSINESS_CLARITY'])
    add('quote_shape_allowed', text(7, 'Просим направить материалы „Учебный перечень“.'), forbidden=['LANG_BALANCED_MARKS'])
    add('balanced_nested_quotes', text(7, 'Просим направить материалы «Перечень „Учебный“».'), forbidden=['LANG_BALANCED_MARKS'])
    def across(d):
        d.paragraphs[7].runs[0].text = 'Просим проверить текст (учебный перечень'
        d.paragraphs[8].runs[0].text = 'и дополнительные материалы).'
    add('balanced_across_paragraphs', across, forbidden=['LANG_BALANCED_MARKS'])
    add('date_number_first_bad', text(4, '№ УЧ-001 от 24/12/2025'), ['ORG_DATE_FORMAT'])
    add('date_header_bad', lambda d: setattr(d.sections[0].header.paragraphs[0], 'text', 'Дата: 24/12/2025'), ['ORG_DATE_FORMAT'])
    add('legal_reference_incomplete', text(7, 'В соответствии с приказом направляем учебные материалы.'), ['ORG_LEGAL_REFERENCE_DETAILS'])
    add('legal_reference_components', text(7, 'В соответствии с приказом учебной организации от 24.12.2025 № 1 «О материалах» направляем перечень.'), forbidden=['ORG_LEGAL_REFERENCE_DETAILS'])

    def pages(d, numbering):
        d.paragraphs[8].paragraph_format.page_break_before = True
        if numbering:
            p = d.sections[0].header.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            field = OxmlElement('w:fldSimple')
            field.set(qn('w:instr'), 'PAGE')
            run, value = OxmlElement('w:r'), OxmlElement('w:t')
            value.text = '1'
            run.append(value)
            field.append(run)
            p._p.append(field)
    add('pages_number_missing', lambda d: pages(d, False), ['ORG_PAGE_NUMBERS'])
    add('pages_number_allowed', lambda d: pages(d, True), forbidden=['ORG_PAGE_NUMBERS'])
    # Explicit controls cover table exceptions and inherited formatting.
    def table(d):
        p = d.paragraphs[8]
        t = d.add_table(rows=1, cols=1)
        p._p.addprevious(t._tbl)
        target = t.cell(0, 0).paragraphs[0]
        target.text = p.text
        target.runs[0].font.name, target.runs[0].font.size = 'Arial', Pt(8)
        p._p.getparent().remove(p._p)
    add('body_table_arial_allowed', table, forbidden=['ORG_BODY_FONT', 'ORG_BODY_FONT_SIZE'])

    def multiple(d, intervals):
        previous = d.paragraphs[11]
        element = deepcopy(previous._p)
        previous._p.addnext(element)
        p = d.paragraphs[12]
        p.runs[0].text = 'Заместитель директора\tП.П.Учебный'
        p.paragraph_format.space_before = Pt(intervals * 13.8 - 12)
    add('multiple_signatures_gap_bad', lambda d: multiple(d, 4), ['ORG_MULTIPLE_SIGNATURES'])
    add('multiple_signatures_allowed', lambda d: multiple(d, 1.5),
        forbidden=['ORG_MULTIPLE_SIGNATURES', 'ORG_SIGNATURE_GAP'],
        checks=[{'code': 'ORG_MULTIPLE_SIGNATURES', 'outcome': 'pass'}])

    def recipients(d, count):
        for i in range(count - 1):
            element = deepcopy(d.paragraphs[2]._p)
            d.paragraphs[2]._p.addprevious(element)
    add('five_recipients', lambda d: recipients(d, 5), ['ORG_RECIPIENT_COUNT'])
    add('four_recipients_allowed', lambda d: recipients(d, 4), forbidden=['ORG_RECIPIENT_COUNT'])
    add('english_language_needs_review', text(7, 'Please send the educational materials for the upcoming seminar.'),
        checks=[{'code': 'ORG_LETTER_LANGUAGE', 'outcome': 'needs_review'}])

    def reference(d, conflict):
        element = deepcopy(d.paragraphs[4]._p)
        d.paragraphs[4]._p.addnext(element)
        d.paragraphs[5].runs[0].text = 'На № УЧ-01 от 23.12.2025'
        d.paragraphs[8].runs[0].text = 'В ответ на письмо от ' + ('22.12.2025' if conflict else '23.12.2025') + ' № УЧ-01 направляем учебные материалы.'
    add('incoming_reference_conflict', lambda d: reference(d, True), ['ORG_RESPONSE_REFERENCE'])
    add('incoming_reference_allowed', lambda d: reference(d, False), forbidden=['ORG_RESPONSE_REFERENCE'])

    def narrow(d):
        d.paragraphs[7].runs[0].font.size = Pt(10)
        d.paragraphs[7].paragraph_format.line_spacing = 1.
    add('single_spacing_10pt_too_small', narrow, ['ORG_BODY_LINE_SPACING'])
    return cases


def export_suite(directory: Path = DIRECTORY) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    rows = []
    for case in policy_cases():
        data = case.pop('data')
        (directory / case['filename']).write_bytes(data)
        rows.append(case)
    manifest = {'synthetic': True, 'source_letters_used': False, 'use_llm': False,
                'cases': rows, 'meaning': 'Техническая регрессия, не экспертные метки'}
    (directory / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Created {len(rows)} synthetic DOCX cases and controls')


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    export_suite()

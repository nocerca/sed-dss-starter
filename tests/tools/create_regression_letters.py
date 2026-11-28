"""New synthetic DOCX regressions for spacing and block content controls (T06/T07)."""
import argparse
import json
from pathlib import Path

from docx.oxml import OxmlElement
from docx.shared import Mm
from docx.text.paragraph import Paragraph

if __package__:
    from .create_letter_demos import ROOT, _bytes, baseline_document
else:
    from create_letter_demos import ROOT, _bytes, baseline_document

DIRECTORY = ROOT / 'tests' / 'materials' / 'private' / 'regression_letters'


def wrap_control(paragraph: Paragraph) -> None:
    wrapper, content = OxmlElement('w:sdt'), OxmlElement('w:sdtContent')
    paragraph._p.addprevious(wrapper)
    wrapper.append(content)
    content.append(paragraph._p)


def regression_cases() -> list[dict]:
    definitions = [
        ('01_triple_spacing.docx', 'Тройной межстрочный интервал основного текста', ['ORG_BODY_LINE_SPACING']),
        ('02_control_typo_indent.docx', 'Отступ 30 мм внутри content control; опечатка в начале текста', ['ORG_BODY_FIRST_LINE']),
        ('03_signature_control_font.docx', 'Подпись в таблице/content control: Arial вместо шрифта текста', ['ORG_SIGNATURE_FONT']),
        ('04_control_executor_no_phone.docx', 'Исполнитель внутри content control, телефон удалён', ['ORG_EXECUTOR_CONTACT']),
        ('05_executor_multiple_spacing.docx', 'У исполнителя полуторный интервал вместо 12 пт точно', ['ORG_EXECUTOR_SPACING']),
        ('06_combined_errors.docx', 'Тройной интервал, отступ 30 мм и префикс «За» перед подписью',
         ['ORG_BODY_LINE_SPACING', 'ORG_BODY_FIRST_LINE', 'ORG_SIGNATURE_FORBIDDEN_PREFIX']),
        ('07_allowed_double_spacing.docx', 'Контроль: двойной интервал не объявляется нарушением', []),
        ('08_executor_controls_same_cell.docx', 'Контроль: ФИО и телефон в соседних controls одной ячейки', []),
    ]
    cases = []
    for index, (filename, description, expected) in enumerate(definitions):
        document = baseline_document()
        body, footer = document.paragraphs, document.sections[0].footer
        if index == 0:
            body[7].paragraph_format.line_spacing = 3.0
        elif index == 1:
            body[6].runs[0].text = ''
            body[7].runs[0].text = 'В саатветствии с учебным запросом направляем перечень материалов.'
            body[7].paragraph_format.first_line_indent = Mm(30)
            wrap_control(body[7])
        elif index == 2:
            body[11].runs[0].font.name = 'Arial'
            cell = document.add_table(rows=1, cols=1).cell(0, 0)
            cell._tc.remove(cell.paragraphs[0]._p)
            cell._tc.append(body[11]._p)
            wrap_control(cell.paragraphs[0])
        elif index == 3:
            footer.paragraphs[2].text = ''
            wrap_control(footer.paragraphs[1])
        elif index == 4:
            footer.paragraphs[1].paragraph_format.line_spacing = 1.5
        elif index == 5:
            body[7].paragraph_format.line_spacing = 3.0
            body[7].paragraph_format.first_line_indent = Mm(30)
            body[11].runs[0].text = 'За ' + body[11].runs[0].text
        elif index == 6:
            body[7].paragraph_format.line_spacing = 2.0
        else:
            contact = tuple(footer.paragraphs[1:3])
            cell = footer.add_table(rows=1, cols=1, width=Mm(120)).cell(0, 0)
            cell._tc.remove(cell.paragraphs[0]._p)
            for paragraph in contact:
                cell._tc.append(paragraph._p)
                wrap_control(cell.paragraphs[-1])
        cases.append({'filename': filename, 'description': description,
                      'expected_codes': expected, 'data': _bytes(document)})
    return cases


def export_regression_letters(target: Path = DIRECTORY) -> None:
    cases = regression_cases()
    for folder in ('incorrect', 'controls'):
        (target / folder).mkdir(parents=True, exist_ok=True)
    for case in cases:
        folder = 'incorrect' if case['expected_codes'] else 'controls'
        (target / folder / case['filename']).write_bytes(case['data'])
    manifest = {
        'synthetic': True, 'source_letters_used': False,
        'policy_profile': 'office_instruction_letters', 'use_llm': False,
        'allow_external_transfer': False,
        'cases': [{k: v for k, v in case.items() if k != 'data'} for case in cases if case['expected_codes']],
        'controls': [case['filename'] for case in cases if not case['expected_codes']],
        'diagnostics': {'07_allowed_double_spacing.docx': [
            {'code': 'ORG_BODY_LINE_SPACING', 'outcome': 'pass'}]},
        'limitations': 'Технические регрессии, не экспертная разметка. REST использует локальный рендерер; его раскладка может отличаться от Word.',
    }
    (target / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    rows = '\n'.join(f"| {c['filename']} | {c['description']} | {', '.join(c['expected_codes']) or 'Нет нарушений проверяемых свойств'} |" for c in cases)
    (target / 'README.md').write_text(
        '# Новые синтетические письма\n\n'
        'Шесть документов с ошибками и два контроля. Частные письма не использовались. '
        'Проверка выполняется локальными правилами, без модели.\n\n'
        '| Файл | Изменение | Ожидаемые коды |\n|---|---|---|\n' + rows +
        '\n\nИз корня проекта: `python tests/tools/check_letter_demos.py --directory tests/materials/private/regression_letters`. '
        'Результат сохраняется в `rest_validation.json`. Двойной интервал допускается текущей спецификацией; '
        'REST подтверждает допустимый интервал по измеренной высоте строки локального рендерера. '
        'Контроли не являются образцами полного соответствия инструкции.\n', encoding='utf-8')


if __name__ == '__main__':
    argparse.ArgumentParser(description='Создать новые синтетические DOCX: 6 дефектных и 2 контроля').parse_args()
    export_regression_letters()
    print('Созданы 6 дефектных DOCX и 2 контроля в tests/materials/private/regression_letters; все данные синтетические.')

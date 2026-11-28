"""Explicit local rule/language check; write results only beside private material."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.tools.smoke_test import local_api_key  # noqa: E402


def check(letter: Path, expectations: Path | None = None) -> dict:
    private = (ROOT / 'tests/materials/private').resolve()
    letter = letter.resolve()
    if not letter.is_relative_to(private) or letter.suffix.lower() != '.docx':
        raise ValueError('Only a DOCX in the private materials directory is supported')
    if expectations is not None and not expectations.resolve().is_relative_to(private):
        raise ValueError('Expectations must remain in the private directory')
    data = letter.read_bytes()
    original_hash = hashlib.sha256(data).hexdigest()
    with httpx.Client(base_url='http://127.0.0.1:8000', timeout=90, trust_env=False,
                      headers={'X-API-Key': local_api_key(ROOT)}) as client:
        response = client.post('/api/v1/analyze',
            headers={'Idempotency-Key': uuid4().hex},
            data={'use_llm': False, 'use_cache': False},
            files={'file': (letter.name, data)})
        response.raise_for_status()
        report = response.json()
    (letter.parent / 'audit_report.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    assert hashlib.sha256(letter.read_bytes()).hexdigest() == original_hash
    assert report['provider'] == 'none' and report['status'] == 'completed'
    assert report['metrics']['language_check']['status'] == 'completed'
    checks = report['metrics']['policy_checks']['results']
    expected = json.loads(expectations.read_text(encoding='utf-8')) if expectations else {}
    for code in expected.get('required_codes', []):
        assert any(f['code'] == code for f in report['findings']), 'Expected defect missing'
    for quote in expected.get('language_evidence', []):
        assert any(f['method'] == 'language_tool' and quote.casefold() in f['evidence'].casefold()
                   for f in report['findings']), 'Expected spelling defect missing'
    for code in expected.get('forbidden_violation_codes', []):
        assert not any(f['code'] == code for f in report['findings']), 'False formatting violation'
    for code in expected.get('required_pass_codes', []):
        assert any(r['code'] == code and r['outcome'] == 'pass' for r in checks), 'Expected control missing'
    catalogue = json.loads((ROOT / 'config/letter_policy.json').read_text(encoding='utf-8'))
    lines = ['# Локальная сверка тестового письма', '',
             'Предварительная сверка с предоставленной инструкцией, не экспертные gold labels. '
             'Оригинал не изменён. Модель не вызывалась; внешней передачи не было.', '',
             '## Независимые наблюдения', '', *expected.get('observations', []), '',
             '## Матрица всех позиций каталога', '',
             '| Код | Требование | Результат и ограничение |', '|---|---|---|']
    for item in catalogue['checks']:
        results = [r for r in checks if r['code'] == item['id']]
        if item['level'] == 'unconfirmed':
            outcome = 'Не подтверждено инструкцией; обязательным требованием не считается'
        elif results:
            outcome = ', '.join(sorted({r['outcome'] for r in results}))
        elif item['method'] == 'language_tool':
            outcome = 'LanguageTool: рекомендации в отчёте; полнота и корректность требуют оценки человеком'
        else:
            outcome = 'needs_review: автоматическая проверка не реализована'
        lines.append(f"| {item['id']} | {item['requirement'].replace('|', '/')} | {outcome} |")
    layout = report['metrics'].get('layout_check', {})
    lines += ['', '## Локальная раскладка', '',
              f"Статус: {layout.get('status', 'неизвестно')}; страниц: {layout.get('pages', 'не установлено')}. "
              'Совпадение с Microsoft Word не подтверждено.']
    for row in checks:
        if row['code'] == 'ORG_SIGNATURE_GAP' and row['observed'].get('baseline_gap_pt') is not None:
            observed = row['observed']
            lines.append(f"Перед подписью: {observed['baseline_gap_pt']} пт; измеренная одинарная строка "
                         f"{observed['single_line_pt']} пт; промежуток {observed['intervals']} интервала. "
                         f"Исход: {row['outcome']}.")
    lines += ['', 'Неизвестные роли, стадия подписания/регистрации, полномочия, бланк и '
              'физическая вёрстка не объявляются правильными по отсутствию замечания. '
              'LanguageTool может предлагать ложные замечания к терминам и сокращениям; '
              'исходные цитаты и все рекомендации сохранены в соседнем audit_report.json.']
    (letter.parent / 'review.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return {'findings': len(report['findings']), 'catalogue_positions': len(catalogue['checks']),
            'expected_spelling_defects': len(expected.get('language_evidence', [])),
            'original_unchanged': True}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('letter', type=Path)
    parser.add_argument('--expectations', type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.letter, args.expectations), ensure_ascii=False))

from copy import deepcopy

import pytest

from tests.test_letter_checks import evaluate, parsed
from tests.tools.create_letter_demos import baseline_document
from tests.tools.check_report_expectations import compare


def referenced_letter(header_number, body_number):
    doc = baseline_document()
    element = deepcopy(doc.paragraphs[4]._p)
    doc.paragraphs[4]._p.addnext(element)
    doc.paragraphs[5].runs[0].text = f'На № {header_number} от 23.12.2025'
    doc.paragraphs[8].runs[0].text = f'В ответ на письмо от 23.12.2025 № {body_number} направляем учебные материалы.'
    return doc


def test_incoming_number_conflict_is_a_content_review_even_when_dates_match():
    findings, metrics = evaluate(parsed(referenced_letter('УЧ-01', 'УЧ-02')))
    matches = [f for f in findings if f.code == 'ORG_RESPONSE_REFERENCE']
    assert len(matches) == 1 and matches[0].category == 'content'
    row = next(r for r in metrics['results'] if r['code'] == 'ORG_RESPONSE_REFERENCE')
    assert row['outcome'] == 'needs_review'
    assert row['observed']['header_numbers'] == ['УЧ-01']
    assert row['observed']['opening_numbers'] == ['УЧ-02']


def test_matching_incoming_references_are_not_flagged_as_inconsistent():
    findings, _ = evaluate(parsed(referenced_letter('УЧ-01', 'УЧ-01')))
    assert not any(f.code == 'ORG_RESPONSE_REFERENCE' for f in findings)


def test_incoming_reference_is_optional_and_outgoing_date_is_not_compared():
    findings, metrics = evaluate(parsed(baseline_document()))
    assert not any(f.code == 'ORG_RESPONSE_REFERENCE' for f in findings)
    row = next(r for r in metrics['results'] if r['code'] == 'ORG_RESPONSE_REFERENCE')
    assert row['outcome'] == 'not_applicable'


def test_delivery_spelling_duplicate_is_removed_but_other_locations_remain():
    from app.finding_verification import reconcile_contextual_advice
    from app.schemas import Finding
    spelling = Finding(code='LT_SPELLING', category='language', severity='info',
        message='Опечатка', evidence='электирическом', recommendation='Движок предлагает: электрическом',
        method='language_tool', verified=False, fragment_id='body/p[1]')
    elsewhere = spelling.model_copy(update={'fragment_id': 'body/p[2]'})
    advice = Finding(code='CONTENT_ATTACHMENT_DELIVERY_WORDING', category='content', severity='info',
        message='Проверьте смысл', evidence='в электирическом виде',
        recommendation='Укажите «в электронном виде».', fragment_id='body/p[1]')
    findings = [spelling, elsewhere, advice]
    assert reconcile_contextual_advice(findings) == 1
    assert findings == [elsewhere, advice]


@pytest.mark.parametrize(('text', 'expected'), [
    ('Приложение: в электрическом виде.', True),
    ('Приложение: в электирическом виде.', True),
    ('Приложение: в электронном виде.', False),
    ('Приложение: схема электрического подключения на 1 л. в 1 экз.', False),
    ('Приложение: «В электрическом виде» на 1 л. в 1 экз.', False),
])
def test_attachment_delivery_phrase_is_reviewed_only_as_a_delivery_description(text, expected):
    doc = baseline_document()
    doc.paragraphs[9].runs[0].text = text
    findings, _ = evaluate(parsed(doc))
    matches = [f for f in findings if f.code == 'CONTENT_ATTACHMENT_DELIVERY_WORDING']
    assert bool(matches) is expected
    if matches:
        assert matches[0].category == 'content'
        assert 'Если файл передаётся' in matches[0].recommendation
        assert matches[0].evidence in text


def test_expectation_comparison_does_not_accept_empty_or_wrong_category_findings():
    expected = {'issues': [{'id': 'delivery', 'expected': 'present', 'category': 'content',
                           'evidence_any': ['синтетическая цитата'], 'recommendation_any': ['проверить'],
                           'description': 'Контекстная проверка'}]}
    report = {'status': 'completed', 'findings': []}
    assert compare(report, expected)['ok'] is False
    report['findings'] = [{'category': 'language', 'evidence': 'синтетическая цитата',
                           'recommendation': 'Проверить смысл'}]
    assert compare(report, expected)['ok'] is False
    report['findings'][0]['category'] = 'content'
    assert compare(report, expected)['ok'] is True
    report['status'] = 'partial'
    assert compare(report, expected)['ok'] is False


def test_contextual_advice_removes_an_isolated_dictionary_replacement_but_keeps_the_spelling_finding():
    from app.finding_verification import reconcile_contextual_advice
    from app.schemas import Finding
    spelling = Finding(code='LT_SPELLING', category='language', severity='info',
        message='Возможная опечатка', evidence='железнам', recommendation='Движок предлагает: железном',
        method='language_tool', verified=False, fragment_id='body/p[1]')
    unrelated = spelling.model_copy(update={'fragment_id': 'body/p[2]'})
    contextual = Finding(code='SEMANTIC', category='content', severity='warning',
        message='Проверьте смысл способа передачи', evidence='в железнам виде',
        recommendation='Если имеется в виду передача файла, уточните электронный вид.',
        method='llm', verified=False, fragment_id='body/p[1]')
    findings = [spelling, unrelated, contextual]
    assert reconcile_contextual_advice(findings) == 1
    assert spelling.code == 'LT_SPELLING' and spelling.evidence == 'железнам'
    assert 'железном' not in spelling.recommendation
    assert unrelated.recommendation == 'Движок предлагает: железном'

"""Public defaults and missing checks, using synthetic letters only."""
from io import BytesIO

from docx.shared import Pt

from tests.test_letter_checks import evaluate, parsed
from tests.tools.create_letter_demos import baseline_document


def test_executor_contact_lines_are_checked_as_one_block():
    doc = baseline_document()
    executor = doc.sections[0].footer.paragraphs[1]
    executor.text = 'Исполнитель: Петров Пётр Петрович'
    for run in executor.runs:
        run.font.name = 'Times New Roman'
        run.font.size = Pt(12)
        run.bold = False
    phone = doc.sections[0].footer.paragraphs[2]
    phone.text = '+7 (000) 000-00-00'
    phone.paragraph_format.line_spacing = Pt(10)
    phone.runs[0].font.name = 'Arial'
    phone.runs[0].font.size = Pt(11)
    findings, _ = evaluate(parsed(doc))
    assert {'ORG_EXECUTOR_FONT', 'ORG_EXECUTOR_SPACING'} <= {f.code for f in findings}
    assert any(f.code == 'ORG_EXECUTOR_FONT' and f.observed['family'] == 'Arial' for f in findings)


def test_default_request_runs_profile_and_language(client, headers, monkeypatch):
    from app.language import LanguageResult
    calls = []
    async def language(settings, document):
        calls.append(document.text)
        return LanguageResult([], len(document.text), False, '6.6')
    monkeypatch.setattr('app.main.check_language', language)
    doc = baseline_document()
    stream = BytesIO()
    doc.save(stream)
    result = client.post('/api/v1/analyze', headers=headers,
                         files={'file': ('synthetic.docx', stream.getvalue())}).json()
    assert result['metrics']['policy_checks']['profile'] == 'office_instruction_letters'
    assert result['metrics']['language_check']['status'] == 'completed'
    assert len(calls) == 1


def test_explicit_legacy_options_preserve_repeat_and_do_not_call_language(client, headers, monkeypatch):
    from uuid import uuid4

    async def forbidden(*args, **kwargs):
        raise AssertionError('Explicitly disabled language must not run')
    monkeypatch.setattr('app.main.check_language', forbidden)
    stream = BytesIO()
    baseline_document().save(stream)
    file = ('synthetic.docx', stream.getvalue())
    auth = {**headers, 'Idempotency-Key': uuid4().hex}
    options = {'policy_profile': 'none', 'use_language_checks': False}
    first = client.post('/api/v1/analyze', headers=auth, files={'file': file}, data=options)
    assert first.status_code == 200
    assert first.json()['metrics']['policy_checks']['status'] == 'not_requested'
    assert not any(item['code'].startswith('ORG_') for item in first.json()['findings'])
    repeat = client.post('/api/v1/analyze', headers=auth, files={'file': file}, data=options)
    assert repeat.json()['id'] == first.json()['id']
    assert client.post('/api/v1/analyze', headers=auth, files={'file': file}).status_code == 409


def test_manual_review_covers_catalogue_without_inventing_violations():
    import json
    from pathlib import Path

    _, metrics = evaluate(parsed(baseline_document()))
    catalogue = json.loads(Path('config/letter_policy.json').read_text(encoding='utf-8'))
    implemented = set(catalogue['implemented_checks'])
    unconfirmed = {item['id'] for item in catalogue['checks'] if item['level'] == 'unconfirmed'}
    manual = metrics['manual_review']
    assert {item['code'] for item in manual} == {item['id'] for item in catalogue['checks']} - implemented - unconfirmed
    assert all(item['outcome'] == 'needs_review' for item in manual)

import json

import pytest

from app.document_parser import parse_docx
from app.letter_checks import PROFILE_ID, evaluate_policy
from app.rule_registry import load_registry
from app.rules import applicable_rules
from app.schemas import DocumentType
from tests.tools.create_regression_letters import export_regression_letters, regression_cases


@pytest.mark.parametrize('case', regression_cases(), ids=lambda case: case['filename'])
def test_new_synthetic_errors_and_allowed_controls(case):
    rules = applicable_rules(load_registry(), DocumentType.unspecified, None, policy_profile=PROFILE_ID)
    findings, metrics = evaluate_policy(parse_docx(case['data']), rules)
    assert {finding.code for finding in findings} == set(case['expected_codes'])
    assert metrics['truncated'] is False
    if case['filename'] == '03_signature_control_font.docx':
        assert '/table[' in metrics['roles']['signature']['fragments'][0]
        assert '/control[' in metrics['roles']['signature']['fragments'][0]
    if case['filename'] == '08_executor_controls_same_cell.docx':
        contacts = [row for row in metrics['results'] if row['code'] == 'ORG_EXECUTOR_CONTACT']
        assert contacts and all(row['outcome'] == 'pass' for row in contacts)


def test_exported_cases_are_synthetic_and_include_negative_controls(tmp_path):
    export_regression_letters(tmp_path)
    manifest = json.loads((tmp_path / 'manifest.json').read_text(encoding='utf-8'))
    assert manifest['synthetic'] and manifest['source_letters_used'] is False
    assert manifest['use_llm'] is False and manifest['allow_external_transfer'] is False
    assert len(list(tmp_path.rglob('*.docx'))) == 8
    assert len(manifest['cases']) == 6 and len(manifest['controls']) == 2


@pytest.mark.parametrize('mutation', ['private', 'source_letters', 'parent_path', 'absolute_path'])
def test_checker_rejects_private_or_escaping_manifest_before_network(tmp_path, monkeypatch, mutation):
    from tests.tools.check_letter_demos import check
    export_regression_letters(tmp_path)
    path = tmp_path / 'manifest.json'
    manifest = json.loads(path.read_text(encoding='utf-8'))
    if mutation == 'private':
        manifest['synthetic'] = False
    elif mutation == 'source_letters':
        manifest['source_letters_used'] = True
    else:
        manifest['cases'][0]['filename'] = '../private.docx' if mutation == 'parent_path' else 'C:\\private.docx'
    path.write_text(json.dumps(manifest), encoding='utf-8')
    monkeypatch.setattr('tests.tools.check_letter_demos.httpx.Client', lambda **kwargs: pytest.fail('No network allowed'))
    with pytest.raises(ValueError):
        check('http://127.0.0.1:8000', tmp_path)

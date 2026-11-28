import pytest

from app.document_parser import parse_docx
from tests.test_letter_checks import evaluate
from tests.tools.create_policy_suite import policy_cases


@pytest.mark.parametrize('case', policy_cases(), ids=lambda case: case['filename'])
def test_all_structurally_decidable_policy_cases(case):
    rendered_only = {'ORG_SIGNATURE_GAP', 'ORG_SUBJECT_TEXT_GAP', 'ORG_PAGE_NUMBERS', 'ORG_MULTIPLE_SIGNATURES'}
    if case['filename'] == 'single_spacing_10pt_too_small.docx':
        rendered_only.add('ORG_BODY_LINE_SPACING')
    findings, _ = evaluate(parse_docx(case['data']))
    actual = {finding.code for finding in findings}
    assert set(case['required_codes']) - rendered_only <= actual
    assert not (set(case['forbidden_codes']) & actual)

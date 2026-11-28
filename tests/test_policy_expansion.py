"""Behavioural regressions for gaps in the office-instruction profile."""
import pytest
from docx.shared import Mm

from tests.test_letter_checks import evaluate, parsed
from tests.tools.create_letter_demos import baseline_document


@pytest.mark.parametrize('text', ['Дата: 24/12/2025', '24 декабря 2025'])
def test_malformed_dates_are_not_lost_by_role_detection(text):
    doc = baseline_document()
    doc.paragraphs[4].text = text
    findings, _ = evaluate(parsed(doc))
    assert any(f.code == 'ORG_DATE_FORMAT' for f in findings)


def test_spaces_in_signature_initials_are_detected_only_in_signature():
    doc = baseline_document()
    doc.paragraphs[11].text = 'Директор учебной организации    И. О. Примеров'
    findings, _ = evaluate(parsed(doc))
    assert any(f.code == 'ORG_SIGNATURE_INITIALS' for f in findings)


def test_attachment_indent_is_checked_as_a_separate_requisite():
    doc = baseline_document()
    doc.paragraphs[9].paragraph_format.first_line_indent = Mm(0)
    doc.paragraphs[9].paragraph_format.left_indent = Mm(0)
    findings, _ = evaluate(parsed(doc))
    assert any(f.code == 'ORG_ATTACHMENT_POSITION' for f in findings)


def test_business_style_and_duplicate_words_have_local_evidence():
    doc = baseline_document()
    doc.paragraphs[7].text = 'Просим просим типа прислать учебные материалы.'
    findings, _ = evaluate(parsed(doc))
    assert {'LANG_DUPLICATES', 'LANG_BUSINESS_CLARITY'} <= {f.code for f in findings}

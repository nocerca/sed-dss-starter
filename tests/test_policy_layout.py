from dataclasses import replace
import pytest

from app.layout import LayoutLine, LayoutPage, LayoutResult
from app.policy_extended import body_spacing
from app.policy_layout import gap_observation
from app.policy_layout import exact_fonts, locate, single_height
from tests.test_letter_checks import parsed
from tests.tools.create_letter_demos import baseline_document


def line(text, baseline, font='TimesNewRomanPSMT'):
    return LayoutLine(text=text, bbox=[78, baseline - 10, 400, baseline + 3],
                      baseline=baseline, fonts=[font], sizes=[12])


def test_pdf_chunks_at_one_baseline_are_not_zero_line_spacing():
    doc = parsed(baseline_document())
    p = replace(doc.paragraphs[7], text='Просим направить материалы.', line_spacing_mode='multiple', line_spacing_value=2.)
    layout = LayoutResult(engine='synthetic', pages=[LayoutPage(number=1, width_pt=595, height_pt=842,
        lines=[line('Просим направить ', 100), line('материалы.', 100)])],
        single_line_heights={'Times New Roman:12': 13.8})
    observed, valid = body_spacing(p, layout)
    assert valid is True and observed['actual_line_step_pt'] == 27.6


def test_signature_gap_uses_rendered_distance_and_font_substitution_is_unknown():
    doc = parsed(baseline_document())
    before, after = doc.paragraphs[10], doc.paragraphs[11]
    page = LayoutPage(number=1, width_pt=595, height_pt=842,
        lines=[line(before.text, 100), line(after.text, 141.4)])
    layout = LayoutResult(engine='synthetic', pages=[page],
                          single_line_heights={'Times New Roman:12': 13.8})
    observed, intervals = gap_observation(doc, before, after, layout)
    assert abs(intervals - 3) < .001 and observed['rendered'] is True
    page.lines[1].fonts = ['LiberationSerif']
    _, intervals = gap_observation(doc, before, after, layout)
    assert intervals is None


def test_missing_font_on_one_run_does_not_confirm_geometric_compliance():
    doc = parsed(baseline_document())
    p = doc.paragraphs[7]
    p = replace(p, runs=[p.runs[0], replace(p.runs[0], effective_font_name=None)])
    layout = LayoutResult(engine='synthetic', pages=[LayoutPage(number=1, width_pt=595, height_pt=842,
        lines=[line(p.text, 100)])], single_line_heights={'Times New Roman:12': 13.8})
    assert not exact_fonts(locate(p, layout), p)
    assert single_height(p, layout) is None


@pytest.mark.parametrize('uncertainty', ['image', 'unresolved_counter'])
def test_uncertain_page_number_is_not_a_missing_number_violation(uncertainty):
    from app.letter_checks import evaluate_policy
    from app.rule_registry import load_registry
    doc = parsed(baseline_document())
    layout = LayoutResult(engine='synthetic', pages=[
        LayoutPage(number=1, width_pt=595, height_pt=842, lines=[]),
        LayoutPage(number=2, width_pt=595, height_pt=842, lines=[],
            image_boxes=[(290, 20, 305, 35)] if uncertainty == 'image' else [],
            page_counter_unresolved=uncertainty == 'unresolved_counter')])
    _, results = evaluate_policy(doc, load_registry().rules, layout)
    numbers = [r for r in results['results'] if r['code'] == 'ORG_PAGE_NUMBERS']
    assert numbers and all(r['outcome'] == 'insufficient_data' for r in numbers)


def test_one_too_small_line_step_is_not_hidden_by_other_allowed_steps():
    p = replace(parsed(baseline_document()).paragraphs[7], text='Просим направить учебные материалы.')
    layout = LayoutResult(engine='synthetic', pages=[LayoutPage(number=1, width_pt=595, height_pt=842,
        lines=[line(text, baseline) for text, baseline in zip(
            ['Просим ', 'направить ', 'учебные ', 'материалы.'], [100, 108, 120, 132])])],
        single_line_heights={'Times New Roman:12': 13.8})
    observed, valid = body_spacing(p, layout)
    assert valid is False
    from app.diagnostics import policy_text
    message, _ = policy_text('ORG_BODY_LINE_SPACING', p.fragment_id, {}, observed, 'violation')
    assert '8–12 пт' in message

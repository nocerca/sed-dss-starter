"""Conservative mapping from structural paragraphs to bounded rendered lines."""
import re
from dataclasses import dataclass

from app.document_parser import ParagraphInfo, ParsedDocument
from app.layout import LayoutLine, LayoutPage, LayoutResult


def normalized(text: str) -> str:
    return re.sub(r'\s+', '', text)


@dataclass(frozen=True)
class PositionedParagraph:
    page: LayoutPage
    lines: tuple[LayoutLine, ...]

    @property
    def first_baseline(self) -> float:
        return self.lines[0].baseline

    @property
    def last_baseline(self) -> float:
        return self.lines[-1].baseline


def locate(paragraph: ParagraphInfo, layout: LayoutResult | None) -> PositionedParagraph | None:
    if layout is None or not paragraph.text.strip():
        return None
    target = normalized(paragraph.text)
    matches = []
    for page in layout.pages:
        if 'first_page_footer' in paragraph.location and page.number != 1:
            continue
        for index, line in enumerate(page.lines):
            # Never identify a body block by a header/footer duplicate.
            if 'footer' in paragraph.location and line.bbox[1] < page.height_pt * .5:
                continue
            text = ''
            for end in range(index, min(index + 30, len(page.lines))):
                text += normalized(page.lines[end].text)
                if text == target:
                    matches.append(PositionedParagraph(page, tuple(page.lines[index:end + 1])))
                    break
                if not target.startswith(text):
                    break
    return matches[0] if len(matches) == 1 else None


def exact_fonts(position: PositionedParagraph | None, paragraph: ParagraphInfo) -> bool:
    if position is None:
        return False
    if any(r.text.strip() and (not r.effective_font_name or not r.effective_font_size_pt)
           for r in paragraph.runs):
        return False
    expected = {re.sub(r'[^a-z]', '', r.effective_font_name.casefold())
                for r in paragraph.runs if r.text.strip() and r.effective_font_name}
    if not expected or any(name not in {'timesnewroman', 'timesnewromancyr', 'arial'} for name in expected):
        return False
    actual = {re.sub(r'[^a-z]', '', font.casefold()) for line in position.lines for font in line.fonts}
    return bool(actual) and all(any(font.startswith(name.replace('cyr', '')) for name in expected)
                                for font in actual)


def single_height(paragraph: ParagraphInfo, layout: LayoutResult | None) -> float | None:
    if layout is None:
        return None
    if any(r.text.strip() and (not r.effective_font_name or not r.effective_font_size_pt)
           for r in paragraph.runs):
        return None
    keys = {f'{r.effective_font_name}:{r.effective_font_size_pt:g}' for r in paragraph.runs
            if r.text.strip() and r.effective_font_name and r.effective_font_size_pt}
    values = [layout.single_line_heights.get(key) for key in keys]
    return max(values) if values and all(v is not None and 1 < v < 100 for v in values) else None


def gap_observation(document: ParsedDocument, before: ParagraphInfo, after: ParagraphInfo,
                    layout: LayoutResult | None, *, paragraph_spacing: bool = False) -> tuple[dict, float | None]:
    left, right = locate(before, layout), locate(after, layout)
    observed = {'rendered': layout is not None, 'layout_engine': layout.engine if layout else None,
                'original_word_layout_verified': False}
    reference = single_height(after, layout)
    if paragraph_spacing and reference is not None:
        if after.line_spacing_mode == 'exact' and after.line_spacing_value:
            reference = after.line_spacing_value
        elif after.line_spacing_mode == 'multiple' and after.line_spacing_value:
            reference *= after.line_spacing_value
    if (not exact_fonts(left, before) or not exact_fonts(right, after) or reference is None
            or left.page.number != right.page.number):
        observed['reason'] = 'Неоднозначное сопоставление, подмена шрифта, разные страницы или нет эталона одинарной строки'
        return observed, None
    distance = right.first_baseline - left.last_baseline
    observed.update(page=right.page.number, baseline_gap_pt=round(distance, 3),
                    single_line_pt=reference, intervals=round(distance / reference, 3),
                    font_substitution=False)
    return observed, distance / reference

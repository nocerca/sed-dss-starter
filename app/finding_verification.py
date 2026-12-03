"""Conservative admission gates. Exact quotes are necessary but not proof of a claim."""

import re
from collections import Counter

from app.document_context import fragment_for_evidence, heading_like
from app.document_parser import ParsedDocument
from app.retrieval import Context
from app.schemas import Finding, LLMFindings


class FindingsResult(list[Finding]):
    def __init__(self, findings: list[Finding], received: int, rejected: dict[str, int]):
        super().__init__(findings)
        self.received = received
        self.rejected = rejected


def reconcile_contextual_advice(findings: list[Finding]) -> int:
    """Consolidate dictionary advice covered by a deterministic contextual check.

    An unverified model suggestion only qualifies the spelling recommendation.
    """
    contextual = [f for f in findings if (f.method == 'llm' or f.code == 'CONTENT_ATTACHMENT_DELIVERY_WORDING') and f.category == 'content'
                  and f.fragment_id and f.recommendation]
    changed = 0
    redundant = []
    for finding in findings:
        if finding.method != 'language_tool' or not finding.fragment_id or 'движок предлагает:' not in finding.recommendation.casefold():
            continue
        if any(f.fragment_id == finding.fragment_id and finding.evidence in f.evidence
               and len(f.evidence) <= len(finding.evidence) + 40 for f in contextual):
            if any(f.code == 'CONTENT_ATTACHMENT_DELIVERY_WORDING' and f.fragment_id == finding.fragment_id
                   and finding.evidence in f.evidence for f in contextual):
                redundant.append(finding)
                changed += 1
                continue
            finding.recommendation = ('Проверьте написание и смысл в контексте. По этому же фрагменту '
                'есть отдельное содержательное замечание. Сверьте смысл и фактические обстоятельства перед правкой.')
            changed += 1
    for finding in redundant:
        findings.remove(finding)
    return changed


ABSENCE = re.compile(
    r"отсутств\w*|\bнет\s+(?:описан\w*|код\w*|скриншот\w*|подпис\w*|реквизит\w*)|"
    r"не\s+(?:указан\w*|привед\w*|представлен\w*|описан\w*|раскрыт\w*|содержит)|"
    r"без\s+(?:описан\w*|код\w*|скриншот\w*|изображен\w*)|не\s+хвата\w*|"
    r"не\s+(?:присутств\w*|обнаруж\w*)|\bmissing\b|not\s+(?:provided|present)", re.IGNORECASE,
)
NORMATIVE = re.compile(
    r"\bГОСТ\b|\bзаконодательств\w*\b|обязательн\w*\s+(?:реквизит\w*|подпис\w*|печать)|наруш\w*\s+норм\w*|"
    r"\bсоответств\w*\s+(?:(?:действующ\w*|установленн\w*|общепринят\w*)\s+)?"
    r"(?:стандарт\w*|норматив\w*|нормам)\b",
    re.IGNORECASE,
)
GENERIC_REVIEW = re.compile(
    r"(?:(?:проверьте|перепроверьте|сверьте|оцените|уточните)\s+"
    r"(?:(?:содержание|контент|текст)(?:\s+(?:письма|документа))?|письмо|документ)(?:\s+вручную)?|"
    r"(?:используйте|укажите|примените)\s+(?:правильн|корректн|стандартн)\w*\s+(?:формат|запис\w*|формулировк\w*)|"
    r"(?:исправьте|устраните)\s+(?:эту\s+)?ошибку)[.!?…]*",
    re.IGNORECASE,
)
CONTACT_FIELD = re.compile(r"\b(?:контакт\w*|телефон\w*|электронн\w*\s+почт\w*|e-?mail)\b", re.IGNORECASE)
CONTACT_VALIDITY = re.compile(
    r"\b(?:неверн|некорректн|неправильн|недействительн|неактуальн)\w*\b|"
    r"\b(?:правильн|корректн|стандартн)\w*\s+формат\b",
    re.IGNORECASE,
)
POSITIVE_ASSESSMENT = re.compile(
    r"[^.!?\r\n]{1,150}\s+(?:(?:указан|оформлен|заполнен|привед[её]н|написан)\w*\s+(?:верно|корректно|правильно)|"
    r"(?:верно|корректно|правильно)\s+(?:указан|оформлен|заполнен|привед[её]н|написан)\w*)[.!…]*",
    re.IGNORECASE,
)
EXTRA_SPACES_CLAIM = re.compile(r"\b(?:лишн|двойн|повторн|избыточн)\w*\s+пробел\w*\b", re.IGNORECASE)
EXTRA_SPACES_EVIDENCE = re.compile(r"[ \t\u00a0\u202f]{2,}|[ \t\u00a0\u202f]+[,;.!?]")


def admit_findings(payload: dict, text: str, contexts: list[Context],
                   document: ParsedDocument | None = None) -> FindingsResult:
    candidates = LLMFindings.model_validate(payload)
    normative_refs = {ctx.source_ref for ctx in contexts if ctx.kind == "normative" and ctx.source_ref}
    accepted = []
    rejected: Counter = Counter()
    seen = set()
    for candidate in candidates.findings:
        claim = candidate.message + " " + candidate.recommendation
        recommendation = candidate.recommendation.strip()
        fragment_id = fragment_for_evidence(document, candidate.evidence) if document else None
        reason = None
        if not candidate.evidence.strip() or candidate.evidence not in text:
            reason = "quote_not_found"
        elif candidate.claim_type != "text_issue" or ABSENCE.search(claim):
            reason = "unobservable_claim"
        elif candidate.category == "formatting":
            reason = "visual_claim"
        elif NORMATIVE.search(claim):
            reason = "unverified_normative_claim"
        elif CONTACT_FIELD.search(claim) and CONTACT_VALIDITY.search(claim):
            reason = "unverified_contact_claim"
        elif POSITIVE_ASSESSMENT.fullmatch(candidate.message.strip()) or POSITIVE_ASSESSMENT.fullmatch(recommendation):
            reason = "positive_assessment"
        elif EXTRA_SPACES_CLAIM.search(claim) and not EXTRA_SPACES_EVIDENCE.search(candidate.evidence):
            reason = "unsupported_whitespace_claim"
        elif heading_like(candidate.evidence) or (document and any(
            p.heading_level and p.text.strip() == candidate.evidence.strip() for p in document.paragraphs
        )):
            reason = "heading_only"
        elif not recommendation or GENERIC_REVIEW.fullmatch(recommendation):
            reason = "generic_recommendation"
        elif document is not None and fragment_id is None:
            reason = "fragment_not_identified"
        key = (candidate.category, candidate.evidence.casefold().strip())
        if not reason and key in seen:
            reason = "duplicate"
        if not reason and len(accepted) >= 5:
            reason = "limit"
        if reason:
            rejected[reason] += 1
            continue
        seen.add(key)
        accepted.append(Finding(
            code=candidate.code, category=candidate.category, severity=candidate.severity,
            message=candidate.message, evidence=candidate.evidence,
            recommendation=candidate.recommendation,
            source_ref=candidate.source_ref if candidate.source_ref in normative_refs else None,
            method="llm", verified=False,
            fragment_id=fragment_id,
        ))
    return FindingsResult(accepted, len(candidates.findings), dict(rejected))

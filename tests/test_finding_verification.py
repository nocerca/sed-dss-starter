import pytest

from app.providers import verify_findings
from tests.test_document_context import parsed
from tests.test_providers import candidate


@pytest.mark.parametrize("change,reason", [
    ({"message": "В документе отсутствует скриншот"}, "unobservable_claim"),
    ({"recommendation": "Описание не представлено, добавьте его"}, "unobservable_claim"),
    ({"claim_type": "missing_content"}, "unobservable_claim"),
    ({"claim_type": "visual_issue"}, "unobservable_claim"),
    ({"category": "formatting"}, "visual_claim"),
    ({"message": "Это нарушение ГОСТ"}, "unverified_normative_claim"),
    ({"message": "Законодательство не запрещает отправку сведений"}, "unverified_normative_claim"),
    ({"evidence": "выдуманная цитата"}, "quote_not_found"),
])
def test_unobservable_or_unsupported_claims_are_discarded(change, reason):
    result = verify_findings({"findings": [candidate(**change)]}, "Просим в кратчайшие сроки", [])
    assert result == []
    assert result.received == 1 and result.rejected == {reason: 1}


def test_heading_only_is_not_proof_of_missing_content():
    d = parsed("Вывод:", "Описание результата уже есть.")
    result = verify_findings({"findings": [candidate(evidence="Вывод:", message="Неопределённый термин") ]}, d.text, [], d)
    assert result == [] and result.rejected == {"heading_only": 1}


def test_compliance_summary_does_not_become_a_finding():
    d = parsed("14.01.2025", "№ 042", "Просим направить сведения о поставке.")
    response = candidate(
        evidence=d.text[:d.text.index("Просим")].rstrip(),
        message="Контент письма соответствует стандартам.",
        recommendation="Проверьте содержание письма на соответствие стандартам.",
    )
    del response["code"]  # The gateway may omit the code, which defaults to SEMANTIC.
    result = verify_findings({"findings": [response]}, d.text, [], d)
    assert result == []
    assert result.rejected == {"unverified_normative_claim": 1}


def test_generic_request_to_review_content_is_not_a_finding_even_with_an_address():
    d = parsed("Просим направить сведения о поставке.")
    result = verify_findings({"findings": [candidate(
        evidence="сведения о поставке",
        message="Содержание письма требует сверки.",
        recommendation="Проверьте содержание письма.",
    )]}, d.text, [], d)
    assert result == []
    assert result.rejected == {"generic_recommendation": 1}


@pytest.mark.parametrize("message,recommendation", [
    ("Контакты ответственного лица указаны неверно.", "Правильный формат контактных данных должен быть использован."),
    ("Номер телефона неверный.", "Замените его на актуальный."),
    ("Некорректный формат электронной почты.", "Используйте стандартную запись."),
])
def test_contact_claims_require_an_independent_check(message, recommendation):
    evidence = "8(000)000-00-00; executor@example.test."
    d = parsed(evidence)
    result = verify_findings({"findings": [candidate(
        evidence=evidence, message=message, recommendation=recommendation,
    )]}, d.text, [], d)
    assert result == []
    assert result.rejected == {"unverified_contact_claim": 1}


def test_model_generic_quality_advice_without_a_change_is_discarded():
    d = parsed("Просим направить сведения о поставке.")
    result = verify_findings({"findings": [candidate(
        evidence="сведения о поставке",
        message="Формулировка требует доработки.",
        recommendation="Используйте корректный формат.",
    )]}, d.text, [], d)
    assert result == []
    assert result.rejected == {"generic_recommendation": 1}


@pytest.mark.parametrize("message,recommendation", [
    ("Контактные данные сотрудника указаны верно.", "Контактные данные сотрудника указаны корректно."),
    ("Дата и номер письма указаны верно.", "Дата и номер письма оформлены правильно."),
    ("Формулировка просьбы требует внимания.", "Срок правильно указан."),
])
def test_positive_assessment_is_not_a_model_finding(message, recommendation):
    d = parsed("Просим направить сведения о поставке.")
    result = verify_findings({"findings": [candidate(
        evidence="сведения о поставке", message=message, recommendation=recommendation,
    )]}, d.text, [], d)
    assert result == []
    assert result.rejected == {"positive_assessment": 1}


def test_contact_request_with_specific_ambiguity_still_admitted():
    d = parsed("Просим направить контакты исполнителя или отдела.")
    result = verify_findings({"findings": [candidate(
        evidence="контакты исполнителя или отдела",
        message="Неясно, какой из двух контактов нужен для ответа.",
        recommendation="Укажите, нужен ли телефон исполнителя или общий номер отдела.",
    )]}, d.text, [], d)
    assert len(result) == 1 and result[0].fragment_id == "body/p[0]"


@pytest.mark.parametrize("separator,expected", [("; ", False), (";  ", True)])
def test_model_claim_about_extra_spaces_needs_textual_evidence(separator, expected):
    evidence = f"8(000)000-00-00{separator}executor@example.test."
    d = parsed(evidence)
    result = verify_findings({"findings": [candidate(
        evidence=evidence,
        message="Контактная информация содержит лишние пробелы.",
        recommendation="Удалите лишние пробелы после точки с запятой.",
    )]}, d.text, [], d)
    assert bool(result) is expected
    assert result.rejected == ({} if expected else {"unsupported_whitespace_claim": 1})


@pytest.mark.parametrize("paragraphs,evidence", [
    (("Просим сообщить срок.", "Направьте ответ сегодня."), "срок.\nНаправьте"),
    (("Просим сообщить срок.", "Повторно просим сообщить срок."), "сообщить срок"),
])
def test_model_quote_must_identify_one_fragment(paragraphs, evidence):
    d = parsed(*paragraphs)
    result = verify_findings({"findings": [candidate(evidence=evidence)]}, d.text, [], d)
    assert result == []
    assert result.rejected == {"fragment_not_identified": 1}


def test_literal_issue_has_structural_address_and_duplicate_codes_do_not_bypass_filter():
    d = parsed("Просим в кратчайшие сроки сообщить ответ.")
    result = verify_findings({"findings": [candidate(), candidate(code="ANOTHER_CODE")]}, d.text, [], d)
    assert len(result) == 1 and result.rejected == {"duplicate": 1}
    assert result[0].fragment_id == "body/p[0]" and result[0].verified is False
    assert result[0].source_ref is None

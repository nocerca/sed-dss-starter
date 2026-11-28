"""Russian OpenAPI guidance and synthetic examples; no runtime settings or secrets."""

API_DESCRIPTION = """Локальная СППР для исходящих деловых писем DOCX. В Authorize введите APP_API_KEY из .env без Bearer. Загрузите file в POST /api/v1/analyze: правила инструкции и LanguageTool выполняются автоматически; use_llm=true отдельно включает локальную Qwen через OpenClaw. Внешние модели удалены. Решение принимает человек, оригинал не меняется. Completed означает завершение обработки, не полное соответствие. Partial сохраняет доступные результаты; processing не повторяется автоматически. Все /api/v1 требуют X-API-Key, health открыты. См. SPEC.md и docs/API.md."""

ANALYZE_DESCRIPTION = """Multipart/form-data: достаточно DOCX в поле file. По умолчанию выполняются эвристики, профиль office_instruction_letters и LanguageTool 6.6. Долгий локальный анализ через OpenClaw включается use_llm=true при серверном разрешении. Внешних backend нет. Сбой дополнительных модулей даёт partial с сохранёнными правилами. metrics.policy_checks содержит автоматические исходы и manual_review; полное соответствие не подтверждается. Idempotency-Key необязателен: прежний ключ/входы возвращают сохранённый отчёт, другие входы дают 409; удаление — 410. Analysis-Cache=hit/miss/bypass/busy, hit содержит исторические метрики. Для нового расчёта: use_cache=false и свежий ключ. При потерянном ответе сохраняйте прежний ключ и параметры."""

CAPABILITIES_DESCRIPTION = """Форматы, пределы, профиль, локальная модель и кэш без секретов. external_llm_enabled всегда false. local_llm_enabled означает серверное разрешение, а не успешный тест модели. required_llm_gateway=openclaw, direct_model_calls=false. Правила доступны независимо от модели."""

RULES_DESCRIPTION = """
Возвращает текущие спецификации правил, включая отключённые.

| Поле элемента | Значение |
|---|---|
| `code`, `version` | Стабильный код и версия условия проверки |
| `category`, `severity` | Категория и предварительная критичность замечания |
| `description`, `recommendation` | Объяснение условия и предлагаемое действие |
| `implementation` | Алгоритм: поиск фразы, пустого текста, длинного абзаца, числа шрифтов или letter_policy |
| `patterns`, `threshold` | Фразы и числовой порог соответствующего алгоритма |
| `source.kind/ref/title/uri/verified` | Тип, идентификатор, название, ссылка и подтверждение основания |
| `applicability.document_types/templates/policy_profiles/locations/explanation` | Типы писем, шаблоны, выбранные профили, части DOCX и границы применимости |
| `policy_specification` | Условия, исключения, ожидаемые свойства, опорные абзацы и реализованная область проверки профиля; null у эвристик |
| `enabled` | Включено ли правило; для выполнения также требуется совпадение применимости |

Пустой список шаблонов не ограничивает шаблон. Тип `unspecified` должен входить в список
применимых типов явно. Источники `heuristic` — экспериментальные эвристики,
`instruction` — предоставленная организационная инструкция. Это не сертификация ГОСТ.
Профиль выбирается явно; source.verified=false не подменяет экспертное подтверждение.
`source.verified` описывает источник и отличается от `verified`
у замечания. Источник модели сам по себе не доказывает применимость требования.
"""

TRACE_HEADER = {
    "description": "UUID текущего HTTP-запроса, сгенерированный сервером. В повторном ответе отличается от request_id исходного отчёта.",
    "schema": {"type": "string", "format": "uuid"},
}

AUTH_RESPONSE = {401: {"description": "Нет корректного X-API-Key. Нужен APP_API_KEY приложения, а не ключ модели."}}
NOT_FOUND_RESPONSE = {**AUTH_RESPONSE, 404: {"description": "Запись с таким идентификатором не найдена."}}


def report_example(mode: str, status: str) -> dict:
    """Synthetic report, never an actual document or measured quality result."""
    result = {
        "id": "00000000-0000-4000-8000-000000000001", "filename": "synthetic_letter.docx",
        "mode": mode, "status": status, "provider": "none" if mode == "rules_only" else "openclaw",
        "findings": [{
            "code": "CONTENT_VAGUE_DEADLINE", "category": "content", "severity": "warning",
            "message": "Основная часть, блок 1: фраза «в кратчайшие сроки» сама по себе не задаёт дату или длительность выполнения.", "evidence": "в кратчайшие сроки",
            "recommendation": "Проверьте, указан ли согласованный срок в другом месте письма или переписке. Если срок обязателен и не определён, замените эту фразу подтверждённой датой или периодом; дату автоматически не подставляем.", "source_ref": "LOCAL-DEMO-CONTENT-001",
            "method": "rule", "verified": True, "fragment_id": "body/p[0]", "rule_version": "1.0.1",
        }],
        "metrics": {"total_findings": 1, "by_category": {"content": 1},
                    "by_severity": {"warning": 1}, "paragraph_count": 1, "quality_score": None,
                    "applied_rules": {code: "1.0.1" for code in [
                        "EMPTY_DOCUMENT", "CONTENT_VAGUE_DEADLINE", "CONTENT_VAGUE_OBJECT",
                        "LANG_LONG_PARAGRAPH", "FMT_MANY_FONTS",
                    ]}, "policy_checks": {"profile": None, "status": "not_requested"}},
        "warnings": (["Профиль инструкции не выбран: поля, кегль, абзацные отступы, даты и телефон исполнителя по этой инструкции не проверялись. Для них передайте policy_profile=office_instruction_letters."]
                     + (["OpenClaw недоступен: HTTP 503"] if status == "partial" else [])
                     + (["Замечания модели требуют проверки человеком."] if mode == "hybrid" else [])),
        "created_at": "2026-01-01T12:00:00Z", "external_document_id": "synthetic-sed-001",
        "request_id": "00000000-0000-4000-8000-000000000002", "ruleset_version": "letters-0.5.0",
        "document_type": "request", "template_id": None,
    }
    if mode == "hybrid":
        result["findings"].append({
            "code": "SEMANTIC_DEMO", "category": "content", "severity": "info",
            "message": "Состав запрашиваемых материалов можно уточнить.",
            "evidence": "перечень учебных материалов",
            "recommendation": "При необходимости укажите, какие материалы ожидаются.",
            "source_ref": None, "method": "llm", "verified": False,
            "fragment_id": None, "rule_version": None,
        })
        result["metrics"].update(total_findings=2, by_category={"content": 2},
                                 by_severity={"warning": 1, "info": 1})
    return result


ANALYSIS_EXAMPLES = {
    name: {"summary": title, "description": "Искусственный пример формы ответа, не результат реальной проверки.",
           "value": report_example(mode, status)}
    for name, title, mode, status in [
        ("rules_only", "Правила завершились без модели", "rules_only", "completed"),
        ("hybrid", "Правила и модель завершились: пример замечаний обоих методов", "hybrid", "completed"),
        ("partial", "Ошибка модели; результаты правил сохранены", "rules_fallback", "partial"),
    ]
}

ANALYZE_RESPONSES = {
    **AUTH_RESPONSE,
    200: {
        "description": "Сохранённый отчёт. Проверьте status и warnings: partial тоже возвращается с HTTP 200.",
        "headers": {"X-Request-ID": TRACE_HEADER, "Idempotency-Replayed": {
            "description": "Присутствует со значением true при выдаче прежнего отчёта без нового анализа.",
            "schema": {"type": "string", "enum": ["true"]},
        }, "Analysis-Cache": {"description": "hit — выдан сохранённый успешный отчёт; miss — новый тяжёлый запуск; bypass — кэш обойдён, выключен, переполнен или запрос только с быстрыми правилами/идемпотентным повтором.",
                              "schema": {"type": "string", "enum": ["hit", "miss", "bypass"]}},
            "Cache-Control": {"description": "no-store: браузер/прокси не должны сохранять приватный ответ.", "schema": {"type": "string"}}},
        "content": {"application/json": {"examples": ANALYSIS_EXAMPLES}},
    },
    409: {
        "description": "Нет серверного разрешения; ключ использован для другого запроса; анализ ещё идёт; IDEMPOTENCY_SECRET не настроен; либо совпадающий тяжёлый запрос уже выполняется (Analysis-Cache=busy, Retry-After=2).",
        "headers": {"Retry-After": {"description": "При processing: 2 секунды до повторной проверки тем же ключом. Новый анализ не запускается.",
                                    "schema": {"type": "string", "example": "2"}}},
        "content": {"application/json": {"example": {"detail": "Локальная модель должна быть включена через OpenClaw и ALLOW_LOCAL_LLM=true"}}},
    },
    410: {"description": "Отчёт по этому ключу удалён или недоступен; повторный анализ не запускается."},
    413: {"description": "Размер файла превышает настроенный предел."},
    415: {"description": "Неподдерживаемое расширение: для анализа нужен DOCX."},
    422: {"description": "Неверные параметры (включая пустой Idempotency-Key), пустой или повреждённый DOCX. detail может быть строкой либо списком ошибок валидации."},
}

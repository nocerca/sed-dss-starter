# REST API и совместимость

Машинный контракт — [openapi.json](openapi.json), интерактивный — /docs. Веб-клиент использует тот же API. Все /api/v1 требуют X-API-Key; /health/live и /health/ready открыты. Ответы несут X-Request-ID, Cache-Control: no-store и Server-Timing.

## Анализ и отчёты

POST /api/v1/analyze: multipart/form-data, обязательный file — DOCX до 5 МиБ. Прочие параметры необязательны:

| Поле | По умолчанию | Значение |
|---|---|---|
| use_llm | false | Добавить долгую локальную модель через OpenClaw |
| use_language_checks | true | Локальный LanguageTool |
| policy_profile | office_instruction_letters | Профиль предоставленной инструкции |
| use_cache | true | Повторно использовать completed-отчёт |
| document_type | unspecified | request/response/notification/cover_letter для применимости |
| external_document_id | отсутствует | Локальная связь с карточкой СЭД, до 128 символов |
| template_id | отсутствует | Фильтр применимости, ASCII до 64 символов |
| allow_external_transfer | false | Устаревшее поле совместимости, внешнюю передачу не разрешает |

Отчёт: id, filename, mode, provider, status, findings, metrics, warnings, created_at и версии/метаданные. mode: rules_only/hybrid/rules_fallback; status: completed/partial/processing. Completed означает завершение обработки, не отсутствие ошибок и не полное соответствие. quality_score всегда null. Finding содержит метод, проверяемую цитату/наблюдение, рекомендацию, источник, версию и структурный адрес, когда они доступны. verified=false не превращается в экспертную оценку.

metrics.policy_checks.results: pass/violation/insufficient_data/not_applicable/needs_review по доступным свойствам. Последние два исхода добавлены для неприменимых требований и рекомендаций с неустановленной нормативной ошибкой; клиентам следует отображать все пять вариантов. manual_review перечисляет требования вне формальных проверок; это needs_review, а не нарушения. Язык проверяется отдельно LanguageTool, его рекомендации требуют оценки человеком. Неподтверждённые пожелания не включаются в обязательные проверки.

metrics.layout_check содержит requested, status (not_requested/completed/partial), а при успехе — engine, pages, original_word_layout_verified=false и single_line_reference_available. metrics.timings_ms.layout_ms — фактическое время этапа. При выбранном профиле локальная раскладка запускается автоматически без нового multipart-параметра. Координаты и полный текст PDF в БД не сохраняются; в observed остаются только относящиеся к проверке измерения. /capabilities дополнен layout_checks_available. Сбой/занятость renderer возвращает HTTP 200 с partial и доступными правилами, без автоматического POST-повтора.

GET /api/v1/reports — история с limit/offset, GET /api/v1/reports/{id} — сохранённый отчёт, DELETE — удаление со связанными ответами помощника. Открытие отчёта не запускает модель. GET /api/v1/rules и /rules/{code}/versions — активные правила и исторические основания. /capabilities показывает включение локальной модели, профили и лимиты без секретов. Поле external_llm_enabled сохранено как постоянное false для старых клиентов.

В реестре `letters-0.7.4` сверка ссылок на входящие документы учитывает номера и даты. `ORG_RESPONSE_REFERENCE` и `ORG_LEGAL_REFERENCE_DETAILS` относятся к `content`. `CONTENT_ATTACHMENT_DELIVERY_WORDING` добавляет рекомендацию по конкретной фразе о способе передачи приложения. Такие замечания имеют исход `needs_review` и `verified=false`. При совпадении смыслового и словарного замечаний по одному фрагменту орфографическая находка сохраняется с просьбой сверить смысл. Старые отчёты открываются с исходными категориями и версиями.

## Повторы и кэш

Idempotency-Key анализа необязателен: 8–128 ASCII из A–Z/a–z/цифр/_.:-. Тот же ключ, файл, имя и эффективные параметры возвращают прежний результат (Idempotency-Replayed: true). Изменённое тело — 409; processing — 409 без нового исполнения; удалённый отчёт — 410. Перед повтором модели заново проверяются доступ и серверное включение. Не обещается exactly-once при аварии внешнего процесса.

Analysis-Cache: hit/miss/bypass/busy. Кэш хранит только ссылки в RAM одного процесса, TTL 900 с/LRU 128; partial/processing не кэшируются. Идемпотентность предшествует кэшу. Одновременный совпадающий тяжёлый запрос другого ключа — 409/busy. Отчёт на hit имеет прежние id/created_at/тайминги; это не новый замер. Для независимой проверки: use_cache=false и свежий ключ.

## Помощник

POST /api/v1/reports/{id}/assistant: JSON finding_index, action (explain/fix/question/rephrase), use_llm=false. Explain/fix доступны по исторической RuleVersion без модели. Question требует вопроса до 1000 символов, rephrase — selected_text до 2000; модель включается явно. Модельный запрос всегда требует Idempotency-Key. Контекст ограничен 16000 символами и одним замечанием, без полной переписки/документа/корпуса.

Ответ содержит method/provider/status, answer, steps, suggestion, sources и warnings. Источники ограничены переданными основаниями; техническая сверка чисел/контактов не доказывает сохранение смысла. Ошибка модели — 502 без изменения исходного отчёта и автоматического повторного вызова. Повтор прежнего ошибочного ключа не перезапускает модель. Удаление/retention очищает ответы и ссылки, оставляя маркеры 410.

## Изменение поведения 21.11.2026

Быстрые проверки включены по умолчанию вместо прежних false/отсутствующего профиля. Это намеренное изменение defaults внутри /api/v1. Интеграциям со старыми ключами нужно передавать прежние явные параметры: например use_language_checks=false и policy_profile=none для прежнего прогона без инструкции. Нельзя повторять старый ключ с новыми неявными defaults. Поле allow_external_transfer сохраняет исходное значение в отпечатке, но не даёт полномочий. Поддержка внешних backend удалена; старые включения не открывают сеть. Старые отчёты/версии правил доступны.

401 — ключ не принят; 413 — размер; 415 — формат; 422 — повреждённый DOCX/параметры; 409 — выключенная модель, конфликт/занятость; 410 — удалённая операция; 503 — БД недоступна. Предусмотренный сбой анализа языком/моделью возвращает HTTP 200 с partial и сохранёнными локальными результатами.

## Postman

Импортируйте JSON из tests/postman/, укажите только app_api_key и localhost base_url. Синтетический DOCX — tests/materials/synthetic/postman_synthetic.docx. Долгие вызовы модели запускаются отдельным запросом. Экспорт: `python tests/tools/export_postman.py`. Удаление отчёта в коллекции требует явного allow_delete=true; коллекция не читает .env и не содержит секретов.

"""Local-only LanguageTool adapter. No public endpoint or model fallback."""

import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from app.config import Settings
from app.document_context import fragment_for_evidence
from app.document_parser import ParsedDocument
from app.schemas import Finding

MAX_TEXT_UNITS = 20000
MAX_RESPONSE_BYTES = 1024 * 1024
ACRONYM_COMPOUND = re.compile(r'([А-ЯЁA-Z]{2,12})-([а-яё]{2,60})')
RUSSIAN_SPELLING = 'MORFOLOGIK_RULE_RU_RU'
# Attested in the approved title of the university's centre: https://szgmu.ru/rus/s/1005/
KNOWN_MEDICAL_COMPOUND = re.compile(
    r'медико-профилактическ(?:ий|ая|ое|ие|ого|ому|им|ом|ой|ую|ою|их|ими)', re.I,
)


class LanguageCheckError(RuntimeError):
    """Safe diagnostic, never upstream bodies, URLs, source text or credentials."""


@dataclass(frozen=True)
class LanguageResult:
    findings: list[Finding]
    checked_characters: int
    truncated: bool
    engine_version: str


def local_endpoint(settings: Settings) -> str:
    if not settings.language_tool_enabled:
        raise LanguageCheckError("Локальные языковые проверки выключены; запустите сервис languagetool")
    try:
        url = urlsplit(settings.language_tool_base_url)
        valid = (url.scheme == "http" and url.hostname in {"languagetool", "localhost", "127.0.0.1", "::1"}
                 and not url.username and not url.password and not url.query and not url.fragment
                 and url.path.rstrip("/") == "/v2")
        _ = url.port
    except ValueError:
        valid = False
    if not valid:
        raise LanguageCheckError("LanguageTool допускается только как локальный сервис; внешний адрес запрещён")
    return settings.language_tool_base_url.rstrip("/") + "/check"


def decode_matches(payload: dict, text: str, document: ParsedDocument) -> list[Finding]:
    matches = payload.get("matches")
    if not isinstance(matches, list):
        raise LanguageCheckError("Ответ LanguageTool не содержит список matches; языковые замечания не приняты. Проверьте, что запущен локальный сервер версии 6.6.")
    encoded = text.encode("utf-16-le")
    findings = []
    seen = set()
    for match in matches[:100]:
        if not isinstance(match, dict):
            continue
        offset, length = match.get("offset"), match.get("length")
        if type(offset) is not int or type(length) is not int or offset < 0 or length <= 0:
            continue
        if (offset + length) * 2 > len(encoded):
            continue
        try:
            evidence = encoded[offset * 2:(offset + length) * 2].decode("utf-16-le")
        except UnicodeError:
            continue
        if not evidence.strip() or evidence not in text:
            continue
        rule = match.get("rule", {})
        if not isinstance(rule, dict):
            continue
        rule_id = rule.get("id")
        message = match.get("message")
        if not isinstance(rule_id, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,75}", rule_id):
            continue
        if not isinstance(message, str) or len(message) < 3:
            continue
        key = (rule_id, offset, length)
        if key in seen:
            continue
        seen.add(key)
        replacements = match.get("replacements", [])
        suggestions = [r["value"][:80] for r in replacements[:3]
                       if isinstance(r, dict) and isinstance(r.get("value"), str)] if isinstance(replacements, list) else []
        if rule_id == RUSSIAN_SPELLING and KNOWN_MEDICAL_COMPOUND.fullmatch(evidence):
            continue
        quoted = f'«{evidence[:100]}»'
        if suggestions:
            recommendation = f"Для фрагмента {quoted} движок предлагает: " + "; ".join(suggestions)
        elif rule_id == RUSSIAN_SPELLING:
            message = f"Словарь LanguageTool не распознал {quoted}."
            recommendation = "Сверьте написание со словарём или официальным названием. Правка нужна, если написание отличается от источника."
        else:
            recommendation = f"Сверьте фрагмент {quoted} с описанием замечания."
        findings.append(Finding(
            code=("LT_" + rule_id)[:90], category="language", severity="info",
            message=message[:1000], evidence=evidence[:600],
            recommendation=recommendation,
            source_ref=f"LanguageTool:6.6:{rule_id}", method="language_tool", verified=False,
            fragment_id=fragment_for_evidence(document, evidence), rule_version="6.6",
        ))
    return findings


async def check_language(settings: Settings, document: ParsedDocument) -> LanguageResult:
    endpoint = local_endpoint(settings)
    excerpt = document.text.encode("utf-16-le")[:MAX_TEXT_UNITS * 2].decode("utf-16-le", errors="ignore")
    if not excerpt.strip():
        return LanguageResult([], len(excerpt), False, "6.6")

    async def request_matches(client, value):
        async with client.stream('POST', endpoint, data={'language': 'ru', 'text': value}) as response:
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise LanguageCheckError('Ответ LanguageTool превысил лимит 1 МиБ; языковые результаты не приняты.')
        payload = json.loads(body)
        if not isinstance(payload, dict) or not str(payload.get('software', {}).get('version', '')).startswith('6.6'):
            raise LanguageCheckError('Ответ не подтвердил версию LanguageTool 6.6; языковые замечания не приняты.')
        return payload

    try:
        async with httpx.AsyncClient(timeout=settings.language_tool_timeout_seconds,
                                     trust_env=False, follow_redirects=False) as client:
            findings = decode_matches(await request_matches(client, excerpt), excerpt, document)
            compounds = {f.evidence: ACRONYM_COMPOUND.fullmatch(f.evidence) for f in findings
                         if f.code == 'LT_MORFOLOGIK_RULE_RU_RU' and ACRONYM_COMPOUND.fullmatch(f.evidence)}
            if compounds:
                suffixes = sorted({match[2] for match in compounds.values()})[:20]
                probe = '\n'.join(suffixes)
                checked = decode_matches(await request_matches(client, probe), probe, document)
                unknown = {f.evidence: f for f in checked if f.code == 'LT_MORFOLOGIK_RULE_RU_RU'}
                retained = []
                for finding in findings:
                    match = compounds.get(finding.evidence)
                    if not match or match[2] not in suffixes:
                        retained.append(finding)
                        continue
                    if match[2] not in unknown:
                        continue  # The Russian suffix is known; the acronym is not a spelling error.
                    suggestions = unknown[match[2]].recommendation.partition('движок предлагает: ')[2].split('; ')
                    safe = [match[1] + '-' + word for word in suggestions
                            if re.fullmatch(r'[А-Яа-яЁё-]{2,80}', word)]
                    finding.recommendation = ('Проверьте написание второй части, сохранив аббревиатуру. ' +
                                              ('Возможные варианты: ' + '; '.join(safe) if safe else 'Уточните термин по словарю.'))
                    retained.append(finding)
                findings = retained
        return LanguageResult(findings, len(excerpt),
                              len(excerpt) < len(document.text), "6.6")
    except httpx.TimeoutException as exc:
        raise LanguageCheckError(
            f"LanguageTool не ответил за {settings.language_tool_timeout_seconds:g} с. "
            "Локальные правила сохранены, языковых результатов нет. Проверьте готовность контейнера languagetool "
            "командой docker compose ps; после его запуска повторите анализ с новым Idempotency-Key."
        ) from exc
    except httpx.HTTPStatusError as exc:
        raise LanguageCheckError(
            f"Локальный LanguageTool вернул HTTP {exc.response.status_code}; языковая проверка не выполнена. "
            "Проверьте состояние контейнера languagetool и его локальные журналы. Результаты остальных правил сохранены."
        ) from exc
    except httpx.RequestError as exc:
        raise LanguageCheckError(
            "Не удалось соединиться с локальным LanguageTool. Запустите docker compose up -d "
            "и проверьте, что API и languagetool подключены к внутренней сети language. Языковых результатов нет; остальные правила сохранены."
        ) from exc
    except (ValueError, TypeError, AttributeError) as exc:
        raise LanguageCheckError(
            "LanguageTool вернул ответ, который не удалось разобрать по схеме 6.6. Языковые результаты не приняты. "
            "Проверьте версию локального контейнера languagetool; остальные правила сохранены."
        ) from exc

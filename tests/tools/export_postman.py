"""Portable local-only Postman imports. Never reads credentials."""
import argparse
import json
from pathlib import Path

if __package__:
    from .smoke_test import synthetic_docx
else:
    from smoke_test import synthetic_docx

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"

def event(kind, code):
    return {"listen": kind, "script": {"type": "text/javascript", "exec": code.splitlines()}}

def request(name, method, path, *, form=None, body=None, before="", public=False, headers=None):
    value = {"name": name, "request": {"method": method, "header": headers or [],
             "url": "{{base_url}}" + path}, "event": []}
    if public:
        value["request"]["auth"] = {"type": "noauth"}
    if form:
        value["request"]["body"] = {"mode": "formdata", "formdata": form}
    if body:
        value["request"]["body"] = {"mode": "raw", "raw": json.dumps(body, ensure_ascii=False),
            "options": {"raw": {"language": "json"}}}
    if before:
        value["event"].append(event("prerequest", before))
    value["event"].append(event("test", 'pm.test("HTTP success", () => pm.expect(pm.response.code).to.be.oneOf([200,204]));'))
    if method == 'POST' and path == '/api/v1/analyze':
        value['event'].append(event('test', 'const report = pm.response.json(); if (report.id) pm.collectionVariables.set("report_id", report.id);'))
    return value

def analysis_form(model=False, cache=True):
    return [{"key": "file", "type": "file", "src": "tests/materials/synthetic/postman_synthetic.docx"}] + [
        {"key": k, "value": v, "type": "text"} for k,v in {
            "use_llm": str(model).lower(), "use_cache": str(cache).lower(),
            "use_language_checks": "true", "policy_profile": "office_instruction_letters",
            "allow_external_transfer": "false"}.items()]

def build_collection():
    key = [{"key": "Idempotency-Key", "value": "{{analysis_key}}"}]
    fresh = 'pm.collectionVariables.set("analysis_key", pm.variables.replaceIn("{{$guid}}"));'
    items = [
        {"name": "01 — Сервис", "item": [request('Живость', 'GET', '/health/live', public=True),
            request('Готовность БД', 'GET', '/health/ready', public=True),
            request('Возможности', 'GET', '/api/v1/capabilities')]},
        {"name": "02 — Быстрая проверка", "item": [
            request('Проверить правила и язык', 'POST', '/api/v1/analyze', form=analysis_form(), headers=key, before=fresh),
            request('Повторить прежнюю операцию', 'POST', '/api/v1/analyze', form=analysis_form(), headers=key)]},
        {"name": "03 — Локальная агентская проверка", "item": [
            request('Проверить через OpenClaw и Qwen', 'POST', '/api/v1/analyze', form=analysis_form(True), headers=key, before=fresh),
            request('Независимый новый расчёт без кэша', 'POST', '/api/v1/analyze', form=analysis_form(True, False), headers=key, before=fresh)]},
        {"name": "04 — Отчёты и правила", "item": [
            request('История', 'GET', '/api/v1/reports?limit=20&offset=0'),
            request('Открыть отчёт', 'GET', '/api/v1/reports/{{report_id}}'),
            request('Правила', 'GET', '/api/v1/rules'),
            request('Версии правила', 'GET', '/api/v1/rules/CONTENT_VAGUE_DEADLINE/versions'),
            request('Удалить отчёт', 'DELETE', '/api/v1/reports/{{report_id}}',
                before='if (pm.environment.get("allow_delete") !== "true") pm.execution.skipRequest();')]},
    ]
    helpers=[]
    for action in ('explain', 'fix', 'question', 'rephrase'):
        body={'finding_index': 0, 'action': action, 'use_llm': action in {'question', 'rephrase'},
              'allow_external_transfer': False}
        if action == 'question':
            body['question']='Как уточнить замечание?'
        if action == 'rephrase':
            body['selected_text']='Просим направить учебные материалы.'
        helpers.append(request(action, 'POST', '/api/v1/reports/{{report_id}}/assistant', body=body,
            headers=[{'key': 'Content-Type', 'value': 'application/json'},
                     {'key': 'Idempotency-Key', 'value': '{{assistant_key}}'}],
            before='pm.collectionVariables.set("assistant_key", pm.variables.replaceIn("{{$guid}}"));'))
    items.append({'name': '05 — Помощник', 'item': helpers})
    return {'info': {'name': 'SED-DSS — локальный API v1', 'schema': SCHEMA,
                    'description': 'Ключ приложения из .env. Рабочая папка — корень проекта. Внешних моделей нет. Модельные операции запускаются отдельно; повторы после потери ответа требуют прежнего ключа и тела. docs/API.md.'},
        'auth': {'type': 'apikey', 'apikey': [{'key': 'key', 'value': 'X-API-Key', 'type': 'string'},
            {'key': 'value', 'value': '{{app_api_key}}', 'type': 'string'},
            {'key': 'in', 'value': 'header', 'type': 'string'}]},
        'variable': [{'key': k, 'value': '', 'type': 'string'} for k in ('report_id', 'analysis_key', 'assistant_key')],
        'item': items}

def build_environment():
    return {'name': 'SED-DSS — localhost', '_postman_variable_scope': 'environment',
        'values': [{'key': k, 'value': v, 'type': t, 'enabled': True} for k,v,t in (
            ('base_url', 'http://127.0.0.1:8000', 'default'), ('app_api_key', '', 'secret'),
            ('allow_delete', 'false', 'default'))]}

def export(root=ROOT):
    target=root/'tests/postman'
    target.mkdir(parents=True, exist_ok=True)
    for name,data in [('SED-DSS.postman_collection.json', build_collection()),
                      ('SED-DSS.local.postman_environment.json', build_environment())]:
        (target/name).write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    example=root/'tests/materials/synthetic/postman_synthetic.docx'
    example.parent.mkdir(parents=True, exist_ok=True)
    if not example.exists():
        example.write_bytes(synthetic_docx())

if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    export()
    print('Созданы локальные импорты Postman и синтетический DOCX без чтения секретов.')

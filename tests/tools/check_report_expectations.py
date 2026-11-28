"""Compare local private reports with independently recorded review expectations."""
import argparse
import hashlib
import json
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.tools.smoke_test import local_api_key  # noqa: E402


def compare(report: dict, expected: dict) -> dict:
    findings = report.get('findings', [])
    rows = []
    for issue in expected['issues']:
        matches = []
        for index, finding in enumerate(findings):
            if issue.get('method') and finding.get('method') != issue['method']:
                continue
            if issue.get('codes') and finding.get('code') not in issue['codes']:
                continue
            if issue.get('category') and finding.get('category') != issue['category']:
                continue
            if issue.get('evidence_any') and not any(
                value.casefold() in finding.get('evidence', '').casefold() for value in issue['evidence_any']):
                continue
            if issue.get('recommendation_any') and not any(
                value.casefold() in finding.get('recommendation', '').casefold() for value in issue['recommendation_any']):
                continue
            matches.append(index)
        passed = bool(matches) if issue['expected'] == 'present' else not matches
        rows.append({'id': issue['id'], 'expected': issue['expected'], 'ok': passed,
                     'matching_indices': matches, 'description': issue['description']})
    completed = report.get('status') == 'completed'
    matched = {index for row in rows if row['expected'] == 'present' for index in row['matching_indices']}
    return {'report_id': report.get('id'), 'status': report.get('status'),
            'completed': completed, 'issues': rows,
            'additional_content_indices': [index for index, finding in enumerate(findings)
                                           if finding.get('category') == 'content' and index not in matched],
            'passed': sum(row['ok'] for row in rows), 'total': len(rows),
            'ok': completed and all(row['ok'] for row in rows)}


def private_path(value: Path) -> Path:
    resolved = value.resolve()
    if not resolved.is_relative_to((ROOT / 'tests/materials/private').resolve()):
        raise ValueError('Review inputs and results must remain private')
    return resolved


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expectations', type=Path, required=True)
    parser.add_argument('--report', type=Path, help='Compare a supplied report without any model call')
    parser.add_argument('--letter', type=Path, help='Run a new local analysis explicitly')
    parser.add_argument('--llm', action='store_true', help='Explicitly invoke the isolated local model')
    args = parser.parse_args()
    expected_path = private_path(args.expectations)
    expected = json.loads(expected_path.read_text(encoding='utf-8'))
    if bool(args.report) == bool(args.letter):
        parser.error('Choose either --report or --letter')
    if args.report and args.llm:
        parser.error('--llm requires --letter')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S') + '-' + uuid4().hex[:6]
    if args.report:
        report_path = private_path(args.report)
        report = json.loads(report_path.read_text(encoding='utf-8-sig'))
        if expected.get('document_name') and unicodedata.normalize('NFC', report.get('filename', '')) != unicodedata.normalize('NFC', expected['document_name']):
            raise ValueError('Report filename differs from the reviewed document')
    else:
        letter = private_path(args.letter)
        data = letter.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if expected.get('document_sha256') != digest:
            raise ValueError('Source differs from the independently reviewed document')
        with httpx.Client(base_url='http://127.0.0.1:8000', timeout=700, trust_env=False,
                          headers={'X-API-Key': local_api_key(ROOT)}) as client:
            response = client.post('/api/v1/analyze', headers={'Idempotency-Key': uuid4().hex},
                files={'file': (letter.name, data)}, data={'use_llm': args.llm, 'use_cache': False})
            response.raise_for_status()
            report = response.json()
        assert hashlib.sha256(letter.read_bytes()).hexdigest() == digest
        report_path = expected_path.parent / f'run-{stamp}.json'
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    result = compare(report, expected)
    result['report_file'] = report_path.name
    result['meaning'] = 'Предварительные ожидания разработчика, не независимая экспертная разметка'
    result['export_source_hash_verified'] = bool(args.letter)
    (expected_path.parent / f'comparison-{stamp}.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': result['status'], 'passed': result['passed'], 'total': result['total'],
                      'failed_ids': [row['id'] for row in result['issues'] if not row['ok']],
                      'report_file': report_path.name}, ensure_ascii=True), flush=True)
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())

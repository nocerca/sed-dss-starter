"""Run synthetic policy cases through the full local API, including page layout."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

import httpx

if __package__:
    from .create_policy_suite import DIRECTORY, ROOT
    from .smoke_test import local_api_key
else:
    from create_policy_suite import DIRECTORY, ROOT
    from smoke_test import local_api_key


def check(directory: Path = DIRECTORY, *, language: bool = True) -> list[dict]:
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('synthetic') is not True or manifest.get('source_letters_used') is not False:
        raise ValueError('Only synthetic material is permitted')
    for case in manifest['cases']:
        name = case['filename']
        if not name.endswith('.docx') or any(c in name for c in '/\\:'):
            raise ValueError('Fixture path must remain inside its directory')
    rows = []
    with httpx.Client(base_url='http://127.0.0.1:8000', timeout=90, trust_env=False,
                      headers={'X-API-Key': local_api_key(ROOT)}) as client:
        for i, case in enumerate(manifest['cases']):
            path = directory / case['filename']
            response = client.post('/api/v1/analyze', headers={'Idempotency-Key': uuid4().hex},
                data={'use_llm': False, 'use_cache': False, 'use_language_checks': language},
                files={'file': (path.name, path.read_bytes())})
            report = response.json()
            actual = {f['code'] for f in report.get('findings', [])}
            outcomes = report.get('metrics', {}).get('policy_checks', {}).get('results', [])
            missing = set(case['required_codes']) - actual
            false = set(case['forbidden_codes']) & actual
            missing_outcomes = [expected for expected in case['required_outcomes'] if not any(
                row['code'] == expected['code'] and row['outcome'] == expected['outcome'] for row in outcomes)]
            ok = response.status_code == 200 and report.get('status') == 'completed' and not missing and not false and not missing_outcomes
            row = {'filename': case['filename'], 'ok': ok, 'http_status': response.status_code,
                   'status': report.get('status'), 'missing': sorted(missing), 'forbidden_found': sorted(false),
                   'missing_outcomes': missing_outcomes, 'actual_codes': sorted(actual)}
            rows.append(row)
            # Preserve completed evidence if the development runner is interrupted.
            (directory / 'rest_validation.json').write_text(
                json.dumps(rows, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            if not ok:
                (directory / (path.stem + '.report.json')).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
                print(json.dumps(row, ensure_ascii=True), flush=True)
            if (i + 1) % 10 == 0:
                print(f'Checked {i + 1}/{len(manifest["cases"])}; failures {sum(not r["ok"] for r in rows)}', flush=True)
    (directory / 'rest_validation.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'REST: {len(rows)} cases, {sum(not r["ok"] for r in rows)} failures', flush=True)
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--without-language', action='store_true')
    args = parser.parse_args()
    raise SystemExit(0 if all(row['ok'] for row in check(language=not args.without_language)) else 1)

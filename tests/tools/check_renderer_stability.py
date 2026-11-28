"""Repeat one synthetic DOCX to catch intermittent renderer failures."""
import argparse
import json
import subprocess
from uuid import uuid4

import httpx

if __package__:
    from .create_letter_demos import ROOT, _bytes, baseline_document
    from .smoke_test import local_api_key
else:
    from create_letter_demos import ROOT, _bytes, baseline_document
    from smoke_test import local_api_key


def check(attempts: int, *, check_processes: bool = False) -> None:
    data = _bytes(baseline_document())
    failures = []
    with httpx.Client(base_url='http://127.0.0.1:8000', timeout=60, trust_env=False,
                      headers={'X-API-Key': local_api_key(ROOT)}) as client:
        for index in range(attempts):
            response = client.post('/api/v1/analyze',
                files={'file': ('synthetic-stability.docx', data)},
                headers={'Idempotency-Key': uuid4().hex},
                data={'use_llm': False, 'use_cache': False, 'use_language_checks': False})
            response.raise_for_status()
            report = response.json()
            ok = report['metrics']['layout_check']['status'] == 'completed'
            print(json.dumps({'attempt': index + 1, 'layout_completed': ok}), flush=True)
            if not ok:
                failures.append(index + 1)
    assert not failures, f'Renderer failed on identical synthetic input: {failures}'
    if check_processes:
        script = ("import json; from pathlib import Path; "
                  "states=[(p/'stat').read_text().split()[2] for p in Path('/proc').iterdir() if p.name.isdigit()]; "
                  "print(json.dumps({'processes': len(states), 'zombies': states.count('Z')}))")
        result = subprocess.run(['docker', 'compose', 'exec', '-T', 'renderer', 'python', '-c', script],
                                capture_output=True, text=True, check=True)
        snapshot = json.loads(result.stdout)
        print(json.dumps(snapshot), flush=True)
        assert snapshot['zombies'] == 0, 'Renderer must reap completed child processes'
    print(f'OK: {attempts} independent renderer requests', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--attempts', type=int, default=10, choices=range(1, 101))
    parser.add_argument('--check-processes', action='store_true', help='Also check Docker child-process cleanup')
    args = parser.parse_args()
    check(args.attempts, check_processes=args.check_processes)

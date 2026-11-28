"""Synchronize the implemented, sourced policy subset without rewriting history.

Run only with an explicit new version when specifications or behaviour change.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.letter_checks import IMPLEMENTED  # noqa: E402


def synchronize(version: str, ruleset: str) -> None:
    policy_path = ROOT / 'config/letter_policy.json'
    registry_path = ROOT / 'config/rules.json'
    policy = json.loads(policy_path.read_text(encoding='utf-8'))
    registry = json.loads(registry_path.read_text(encoding='utf-8'))
    existing = {rule['code']: rule for rule in registry['rules']}
    for check in policy['checks']:
        if check['id'] not in IMPLEMENTED:
            continue
        if not check['sources'] or check['level'] == 'unconfirmed':
            raise ValueError('An active check needs sourced applicability')
        refs = [dict(id=source, **policy['references'][source]) for source in check['sources']]
        scope = check.get('implementation_scope',
            'Локальная проверка по достоверно выделенным ролям; неизвестное не считается нарушением. '
            'Геометрия относится к раскладке LibreOffice с точным шрифтом и не гарантирует совпадение с Word.')
        spec = {**check, 'source_anchors': refs, 'implementation_scope': scope}
        rule = {
            'code': check['id'], 'version': version,
            'category': ('content' if check['id'].startswith('CONTENT_') or check['id'] in {'ORG_RESPONSE_REFERENCE', 'ORG_LEGAL_REFERENCE_DETAILS'}
                         else 'language' if check['id'].startswith('LANG_') or check['id'] == 'ORG_LETTER_LANGUAGE'
                         else 'formatting'),
            'severity': 'info' if check['level'] == 'advisory' else 'warning',
            'description': check['requirement'],
            'recommendation': 'Сверьте указанное свойство и применимость с инструкцией; оригинал не изменяется.',
            'implementation': 'letter_policy', 'policy_specification': spec,
            'source': {'kind': 'instruction', 'ref': 'ORG-INSTRUCTION:' + check['sources'][0],
                       'title': 'Предоставленная инструкция, глава III: профиль исходящих писем',
                       'uri': 'urn:sed-dss:owner-supplied-office-instruction#' + check['sources'][0],
                       'verified': False},
            'applicability': {'document_types': ['unspecified', 'request', 'response', 'notification', 'cover_letter'],
                             'templates': [], 'policy_profiles': [policy['profile_id']],
                             'explanation': (check['applies_when'] + ' ' + scope)[:1000]},
        }
        if check['id'] in existing and existing[check['id']]['version'] == version and existing[check['id']] != rule:
            raise ValueError('Increase the rule version instead of changing a published specification')
        existing[check['id']] = rule
    registry['version'] = ruleset
    registry['rules'] = list(existing.values())
    policy['implemented_checks'] = list(IMPLEMENTED)
    registry_path.write_text(json.dumps(registry, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    policy_path.write_text(json.dumps(policy, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True)
    parser.add_argument('--ruleset', required=True)
    args = parser.parse_args()
    synchronize(args.version, args.ruleset)

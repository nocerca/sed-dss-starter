"""Export the bounded JSON contracts used by offline constrained generation."""
import json
from pathlib import Path

from app.assistant_schemas import AssistantModelOutput
from app.schemas import LLMFindings


def output_schema() -> dict:
    analysis = LLMFindings.model_json_schema()
    assistant = AssistantModelOutput.model_json_schema()
    definitions = analysis.pop('$defs', {}) | assistant.pop('$defs', {})
    # Enumerations are explicit so the decoder cannot invent another category.
    definitions['LLMFinding']['properties']['category'] = {'type': 'string', 'enum': ['language', 'content', 'formatting']}
    definitions['LLMFinding']['properties']['severity'] = {'type': 'string', 'enum': ['info', 'warning', 'critical']}
    definitions['LLMFinding']['additionalProperties'] = False
    definitions['LLMFinding']['properties']['message']['maxLength'] = 160
    definitions['LLMFinding']['properties']['evidence']['maxLength'] = 100
    definitions['LLMFinding']['properties']['recommendation']['maxLength'] = 240
    definitions['LLMFinding']['properties']['source_ref'] = {'anyOf': [{'type': 'string', 'maxLength': 255}, {'type': 'null'}]}
    analysis['properties']['findings']['maxItems'] = 2
    analysis['additionalProperties'] = False
    return {'anyOf': [analysis, assistant], '$defs': definitions}


if __name__ == '__main__':
    target = Path(__file__).resolve().parents[1] / 'deploy/local-output-schema.json'
    target.write_text(json.dumps(output_schema(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Локальная схема ответа обновлена')

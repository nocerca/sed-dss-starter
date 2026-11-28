"""Bounded CPU inference for OpenClaw, offline and without tools or file inputs."""
import json
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

MODEL_ID = 'Qwen2.5-1.5B-Instruct'
generation_lock = Lock()


def json_logits_guard(tokenizer, schema: dict, prompt_length: int, source_text: str):
    """Greedy decoding against actual decoded characters, with no force-stop shortcut.

    Only the most probable candidates are visited. Unlike vocabulary-wide tree
    traversal, ordinary free text usually needs a single candidate validation.
    State and source alphabet live only for the current inference.
    """
    import string
    import unicodedata
    import torch
    from lmformatenforcer import CharacterLevelParserConfig, JsonSchemaParser
    from transformers import LogitsProcessor

    alphabet = ''.join(sorted(set(source_text + unicodedata.normalize('NFKC', source_text) + string.printable +
        'АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя«»—–…')))
    config = CharacterLevelParserConfig(alphabet=alphabet)

    class JSONGuard(LogitsProcessor):
        def __init__(self):
            self.root = JsonSchemaParser(schema, config=config)
            self.tokens = ()
            self.text = ''
            self.parser = self.root
            self.pending_bytes = False

        def advance(self, parser, text):
            for char in text:
                if ord(char) < 32 or char not in parser.get_allowed_characters():
                    return None
                try:
                    parser = parser.add_character(char)
                except Exception:
                    return None
            return parser

        def __call__(self, input_ids, scores):
            if len(input_ids) != 1:
                raise ValueError('JSON decoding supports one local request')
            generated = tuple(input_ids[0, prompt_length:].tolist())
            if generated != self.tokens:
                self.text = tokenizer.decode(generated, skip_special_tokens=False,
                                             clean_up_tokenization_spaces=False)
                self.pending_bytes = self.text.endswith('\ufffd')
                self.text = self.text.rstrip('\ufffd')
                self.parser = self.advance(self.root, self.text)
                if self.parser is None:
                    raise ValueError('Invalid JSON decoding state')
                self.tokens = generated
            if self.parser.can_end() and not self.pending_bytes:
                scores.fill_(-float('inf'))
                scores[0, tokenizer.eos_token_id] = 0
                return scores
            size = scores.shape[-1]
            inspected = set()
            count = min(128, size)
            while True:
                candidates = torch.topk(scores[0], count).indices.tolist()
                for token in candidates:
                    if token in inspected or token in tokenizer.all_special_ids or not torch.isfinite(scores[0, token]):
                        continue
                    inspected.add(token)
                    if token >= len(tokenizer):
                        continue
                    candidate = tokenizer.decode((*generated, token), skip_special_tokens=False,
                                                  clean_up_tokenization_spaces=False)
                    pending = candidate.endswith('\ufffd')
                    candidate = candidate.rstrip('\ufffd')
                    if candidate.startswith(self.text):
                        parser = self.advance(self.parser, candidate[len(self.text):])
                    else:
                        parser = self.advance(self.root, candidate)
                    if parser is None or (candidate == self.text and not pending):
                        continue
                    value = scores[0, token].clone()
                    scores.fill_(-float('inf'))
                    scores[0, token] = value
                    self.tokens, self.text, self.parser = (*generated, token), candidate, parser
                    self.pending_bytes = pending
                    return scores
                if count == size:
                    raise ValueError('No valid JSON continuation')
                count = min(size, count * 4)
    return JSONGuard()


class Message(BaseModel):
    model_config = ConfigDict(extra='forbid')
    role: Literal['system', 'user', 'assistant']
    content: str = Field(max_length=64000)


def inference_messages(messages: list[Message]) -> list[dict]:
    """Use the bounded application prompt inside the mandatory gateway envelope.

    Only the trusted system channel selects this segment. User data cannot
    select a contract, terminate the segment or remove its safety instructions.
    """
    system = '\n'.join(m.content for m in messages if m.role == 'system')
    start, end = 'SED_DSS_OUTPUT=analysis_v1', 'SED_DSS_END_SYSTEM'
    if system.count(start) == 1 and system.count(end) == 1 and system.index(start) < system.index(end):
        bounded = system[system.index(start):system.index(end)]
        return [{'role': 'system', 'content': bounded},
                *[m.model_dump() for m in messages if m.role == 'user']]
    return [m.model_dump() for m in messages]


class Completion(BaseModel):
    model_config = ConfigDict(extra='forbid')
    model: Literal['Qwen2.5-1.5B-Instruct']
    messages: list[Message] = Field(min_length=1, max_length=16)
    stream: bool = False
    max_tokens: int = Field(default=1600, ge=1, le=1600)
    temperature: float = Field(default=0.1, ge=0, le=2)
    # OpenClaw may supply these OpenAI-compatible controls.
    top_p: float | None = None
    store: Literal[False] = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    app.state.tokenizer = AutoTokenizer.from_pretrained(
        '/models/qwen', local_files_only=True, trust_remote_code=False)
    app.state.model = AutoModelForCausalLM.from_pretrained(
        '/models/qwen', local_files_only=True, trust_remote_code=False,
        use_safetensors=True, torch_dtype=torch.float32, low_cpu_mem_usage=True).eval()
    app.state.output_schema = json.loads(Path('/srv/local-output-schema.json').read_text(encoding='utf-8'))
    try:
        yield
    finally:
        app.state.model = app.state.tokenizer = None


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def completion_response(text: str, finish_reason: str, stream: bool) -> dict | StreamingResponse:
    result = {'id': 'local-completion', 'object': 'chat.completion', 'model': MODEL_ID,
              'choices': [{'index': 0, 'finish_reason': finish_reason,
                           'message': {'role': 'assistant', 'content': text}}]}
    if not stream:
        return result
    # OpenClaw uses SSE to reach providers even for buffered client requests.
    chunk = {'id': result['id'], 'object': 'chat.completion.chunk', 'model': MODEL_ID,
             'choices': [{'index': 0, 'finish_reason': None,
                          'delta': result['choices'][0]['message']}]}
    end = {**chunk, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': finish_reason}]}
    events = [f'data: {json.dumps(item, ensure_ascii=False)}\n\n' for item in (chunk, end)]
    return StreamingResponse(iter([*events, 'data: [DONE]\n\n']), media_type='text/event-stream')


def response_schema(messages: list[Message], schema: dict) -> dict:
    # Only the system channel selects the contract. Letter/question data is user content.
    system = '\n'.join(message.content for message in messages if message.role == 'system')
    analysis = 'SED_DSS_OUTPUT=analysis_v1' in system
    assistant = 'SED_DSS_OUTPUT=assistant_v1' in system
    if analysis == assistant:
        raise HTTPException(400, 'Не установлен единственный контракт ответа SED-DSS')
    return {**schema['anyOf'][0 if analysis else 1], '$defs': schema['$defs']}


@app.get('/health')
def health() -> dict[str, str]:
    return {'status': 'ready'}


@app.post('/v1/chat/completions', response_model=None)
def complete(payload: Completion) -> dict | StreamingResponse:
    import torch

    if sum(len(m.content) for m in payload.messages) > 64000:
        raise HTTPException(413, 'Превышен размер контекста')
    schema = response_schema(payload.messages, app.state.output_schema)
    print(json.dumps({'event': 'inference_start', 'max_tokens': payload.max_tokens,
                      'stream': payload.stream}), flush=True)
    if not generation_lock.acquire(blocking=False):
        raise HTTPException(429, 'Модель занята')
    try:
        tokenizer = app.state.tokenizer
        messages = inference_messages(payload.messages)
        inputs = tokenizer.apply_chat_template(
            messages, add_generation_prompt=True,
            return_tensors='pt')
        if inputs.shape[-1] + payload.max_tokens > 32000:
            raise HTTPException(413, 'Превышен контекст модели')
        with torch.inference_mode():
            guard = json_logits_guard(tokenizer, schema, inputs.shape[-1],
                                      ''.join(m['content'] for m in messages))
            output = app.state.model.generate(
                inputs, attention_mask=torch.ones_like(inputs),
                max_new_tokens=payload.max_tokens, do_sample=False,
                logits_processor=[guard],
                eos_token_id=tokenizer.eos_token_id,
                max_time=540, pad_token_id=tokenizer.eos_token_id)
        generated = output[0, inputs.shape[-1]:]
        ended = bool(len(generated) and generated[-1].item() == tokenizer.eos_token_id)
        text = tokenizer.decode(generated, skip_special_tokens=True, clean_up_tokenization_spaces=False)
        try:
            json.loads(text)
            valid_json = True
        except ValueError as exc:
            valid_json = False
            print(json.dumps({'event': 'json_error', 'kind': getattr(exc, 'msg', type(exc).__name__),
                              'position': getattr(exc, 'pos', None),
                              'characters': len(text)}), flush=True)
        print(json.dumps({'event': 'inference_end', 'output_tokens': len(generated),
                          'max_tokens': payload.max_tokens, 'eos': ended,
                          'valid_json': valid_json}), flush=True)
        if not valid_json:
            raise HTTPException(422, 'Модель не завершила JSON-контракт; результат не принят')
        return completion_response(text, 'stop' if ended else 'length', payload.stream)
    finally:
        generation_lock.release()

"""Actual local tokenizer/JSON guard regression; no model weights or private text."""
import json

import torch
from local_model import json_logits_guard
from transformers import AutoTokenizer

tokenizer = AutoTokenizer.from_pretrained('/models/qwen', local_files_only=True)
schema = {'type': 'object', 'properties': {'answer': {'type': 'string', 'minLength': 3}},
          'required': ['answer'], 'additionalProperties': False}
vocabulary = len(tokenizer)

for word in ['Русский текст', 'ΩΩΩ', 'ΩΩΩ', '😀😀😀', 'слово "цитата"', 'первая\nвторая']:
    answer = json.dumps({'answer': word}, ensure_ascii=False)
    target_tokens = tokenizer.encode(answer, add_special_tokens=False)
    guard = json_logits_guard(tokenizer, schema, 1, word)
    seen = [42]
    for target in target_tokens:
        scores = torch.full((1, vocabulary), -1000.)
        scores[0, tokenizer.eos_token_id] = 1000.
        scores[0, target] = 100.
        selected = guard(torch.tensor([seen]), scores).argmax().item()
        assert selected == target, 'Valid JSON path must survive an early EOS preference'
        seen.append(selected)
    scores = guard(torch.tensor([seen]), torch.zeros((1, vocabulary)))
    assert scores.argmax().item() == tokenizer.eos_token_id
    assert json.loads(tokenizer.decode(seen[1:])) == json.loads(tokenizer.decode(target_tokens))
print('OK: Unicode, escapes and complete JSON despite a premature EOS preference', flush=True)

guard = json_logits_guard(tokenizer, schema, 1, 'synthetic text')
seen = [42] + tokenizer.encode('{"answer":"abc', add_special_tokens=False)
scores = torch.full((1, vocabulary), -1000.)
unsafe = tokenizer.encode('\t', add_special_tokens=False)[0]
safe = tokenizer.encode('text', add_special_tokens=False)[0]
scores[0, unsafe], scores[0, safe] = 1000., 100.
assert guard(torch.tensor([seen]), scores).argmax().item() == safe
print('OK: literal control rejected without dropping the valid continuation', flush=True)

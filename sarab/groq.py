"""Groq worker route. Same fixed index-selection contract as the Gemini route.

The key arrives only via the GROQ_API_KEY environment secret that Mohammed
pastes himself into GitHub Actions. No secret lives in code or logs.
"""
import json
from .network import read

URL = 'https://api.groq.com/openai/v1/chat/completions'
# Free-tier model (Llama chat models left the Groq free tier in 2026).
# Override with the GROQ_MODEL Actions variable if Groq rotates models.
DEFAULT_MODEL = 'openai/gpt-oss-120b'


def pick(task, bounds, fictional_options, env, now, transport=read):
    if not env.get('GROQ_API_KEY'):
        return None, 'disabled_or_review_expired'
    try:
        schema = {'type': 'object',
                  'properties': {k: {'type': 'integer', 'enum': list(range(v))}
                                 for k, v in bounds.items()},
                  'required': list(bounds), 'additionalProperties': False}
        payload = {'model': env.get('GROQ_MODEL') or DEFAULT_MODEL,
                   'messages': [
                       {'role': 'system', 'content':
                        'You are the fictional editorial selector for a bilingual story. '
                        'Choose only provided indices. Keep canon and tone coherent. '
                        'Never produce prose, tools, or links. Reply with JSON only.'},
                       {'role': 'user', 'content': json.dumps(fictional_options, ensure_ascii=False)}],
                   'temperature': 0.2, 'max_completion_tokens': 512,
                   'response_format': {'type': 'json_schema',
                                       'json_schema': {'name': 'selection', 'schema': schema}}}
        raw = transport(URL, allowed=frozenset({URL}), body=payload,
                        headers={'Authorization': 'Bearer ' + env['GROQ_API_KEY']},
                        limit=64_000, timeout=12)
        choice = json.loads(raw)['choices'][0]
        if choice.get('finish_reason') != 'stop':
            raise ValueError('incomplete')
        answer = json.loads(choice['message']['content'])
        if not isinstance(answer, dict) or set(answer) != set(bounds) or any(
                type(answer[k]) is not int or not 0 <= answer[k] < v
                for k, v in bounds.items()):
            raise ValueError('schema')
        return answer, 'selected'
    except Exception:
        # Raw text, API keys, HTTP errors and provider bodies never enter a log.
        return None, 'unavailable_or_invalid'

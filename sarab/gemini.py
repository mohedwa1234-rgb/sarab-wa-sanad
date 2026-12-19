"""Gemini sees only static fiction context. No external data, prompts, or tools."""
import json
from datetime import date
from .network import read

PRICING_REVIEW = date(2026,12,19)
RECHECK_AFTER = date(2027,1,18)
MODELS = {'story':'gemini-3.8-flash','critique':'gemini-3.5-flash-lite'}
URLS = {k:f'https://generativelanguage.googleapis.com/v1beta/models/{v}:generateContent'
        for k,v in MODELS.items()}


def pick(task, bounds, fictional_options, env, now, transport=read):
    if (task not in URLS or env.get('SARAB_GEMINI_FREE_CONFIRMED') != 'yes'
            or not env.get('GEMINI_API_KEY') or not PRICING_REVIEW <= now <= RECHECK_AFTER):
        return None, 'disabled_or_review_expired'
    try:
        payload = {'systemInstruction':{'parts':[{'text':
            'You are the fictional editorial selector for a bilingual story. Choose only provided indices. '
            'Keep canon and tone coherent. Never produce prose, tools, or links.'}]},
            'contents':[{'role':'user','parts':[{'text':json.dumps(fictional_options,ensure_ascii=False)}]}],
            'generationConfig':{'maxOutputTokens':512,'temperature':0.2,
                'responseMimeType':'application/json',
                'responseJsonSchema':{'type':'object','properties':{k:{'type':'integer','enum':list(range(v))}
                    for k,v in bounds.items()},'required':list(bounds)}}}
        payload['generationConfig']['thinkingConfig'] = {'thinkingLevel':'MINIMAL'}
        raw = transport(URLS[task],allowed=frozenset(URLS.values()),body=payload,
                        headers={'x-goog-api-key':env['GEMINI_API_KEY']},limit=64_000,timeout=12)
        candidate = json.loads(raw)['candidates'][0]
        if candidate.get('finishReason') != 'STOP':
            raise ValueError('incomplete')
        parts = [p.get('text','') for p in candidate['content']['parts'] if not p.get('thought')]
        answer = json.loads(''.join(parts))
        if not isinstance(answer,dict) or set(answer)!=set(bounds) or any(type(answer[k]) is not int or
                   not 0 <= answer[k] < v for k,v in bounds.items()):
            raise ValueError('schema')
        return answer,'selected'
    except Exception:
        # Raw text, API keys, HTTP errors and provider bodies never enter a log.
        return None,'unavailable_or_invalid'

"""Internal supervision roles for Sarab & Sanad (free-tier bounded).

Groq: internal teacher, hard-task executor, work supervisor.
Gemini: research, Mizan judgment, second review.
Mutual fallback within free limits; every routing decision is logged
without secrets or raw provider bodies.
"""
import json
from pathlib import Path

ROLES = {
    'groq': ('teacher', 'hard_executor', 'supervisor'),
    'gemini': ('research', 'mizan_judge', 'second_review'),
}
# task -> (primary, fallback)
ROUTES = {
    'teach': ('groq', 'gemini'),
    'hard': ('groq', 'gemini'),
    'supervise': ('groq', 'gemini'),
    'story': ('groq', 'gemini'),
    'research': ('gemini', 'groq'),
    'mizan': ('gemini', 'groq'),
    'review': ('gemini', 'groq'),
    'critique': ('gemini', 'groq'),
}
FREE_LIMITS = {'requests_per_provider_per_day': 4, 'max_model_calls_per_day': 8,
               'max_deep_wakes_per_day': 2, 'retries': 0}


def route(task):
    if task not in ROUTES:
        raise ValueError('unknown task')
    return ROUTES[task]


def log_decision(path, *, task, provider, status, day):
    """Append a secret-free decision record; returns the record."""
    primary, fallback = route(task)
    record = {'day': str(day), 'task': task, 'primary': primary,
              'fallback': fallback, 'provider_used': provider,
              'status': status, 'roles': list(ROLES.get(provider, ()))}
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open('a', encoding='utf-8') as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + '\n')
    return record

"""Multi-provider mind router for Sarab & Sanad's five workers.

Roles: Groq is the primary worker for repetitive work and drafts (the
'story' selection), Gemini does research and Mizan's judgment (the
'critique'). Each provider is the other's automatic fallback: if the
primary is disabled, out of quota, or returns an invalid answer, the
secondary is tried once. No retries, no secrets in code or logs.
"""
from . import gemini, groq
from .network import read

PROVIDERS = {'groq': groq.pick, 'gemini': gemini.pick}
# task -> (primary, fallback)
ROUTES = {'story': ('groq', 'gemini'), 'critique': ('gemini', 'groq')}


def pick(task, bounds, fictional_options, env, now, transport=read):
    if task not in ROUTES:
        return None, 'disabled_or_review_expired'
    last_status = 'disabled_or_review_expired'
    for name in ROUTES[task]:
        answer, status = PROVIDERS[name](task, bounds, fictional_options, env, now,
                                         transport=transport)
        if answer is not None:
            return answer, f'selected:{name}'
        last_status = status
    return None, last_status

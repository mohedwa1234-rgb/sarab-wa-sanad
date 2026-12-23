"""Multi-provider mind router for Sarab & Sanad's five workers.

Roles: Groq is the primary worker for repetitive work and drafts (the
'story' selection), Gemini does research and Mizan's judgment (the
'critique'). Each provider is the other's automatic fallback: if the
primary is disabled, out of quota, or returns an invalid answer, the
secondary is tried once. No retries, no secrets in code or logs.
"""
from . import gemini, groq, supervisor
from .network import read

PROVIDERS = {'groq': groq.pick, 'gemini': gemini.pick}
# task -> (primary, fallback)
ROUTES = {'story': ('groq', 'gemini'), 'critique': ('gemini', 'groq')}  # evidence tasks; supervisor.ROUTES adds teach/hard/supervise/research/mizan/review
GEMINI_TASK = {'teach':'story','hard':'story','supervise':'story','story':'story','research':'critique','mizan':'critique','review':'critique','critique':'critique'}


def pick(task, bounds, fictional_options, env, now, transport=read, *, evidence=None, live=False):
    if task not in supervisor.ROUTES:
        return None, 'disabled_or_review_expired'
    last_status = 'disabled_or_review_expired'
    for name in supervisor.ROUTES[task]:
        model = (gemini.MODELS[GEMINI_TASK[task]] if name == 'gemini' else
                 'configured_override' if env.get('GROQ_MODEL') else groq.DEFAULT_MODEL)
        entry = {'provider': name, 'requested_model': model, 'result': 'disabled'}
        if evidence is not None:
            evidence.append(entry)

        def observe(*args, **kwargs):
            try:
                raw = transport(*args, **kwargs)
            except Exception:
                entry['result'] = ('transport_unconfirmed' if getattr(transport, 'last_sent', True)
                                   else 'preflight_failed')
                raise
            entry['result'] = 'response_rejected'
            return raw

        answer, status = PROVIDERS[name](GEMINI_TASK[task] if name=='gemini' else task, bounds, fictional_options, env, now,
                                         transport=observe)
        if answer is not None:
            entry['result'] = 'response_valid'
        elif entry['result'] == 'disabled' and status != 'disabled_or_review_expired':
            entry['result'] = 'preflight_failed'
        if entry['result'] in ('response_valid', 'response_rejected', 'transport_unconfirmed'):
            entry['transport'] = 'provider' if live else 'fixture'
        if answer is not None:
            return answer, f'selected:{name}'
        last_status = status
    return None, last_status

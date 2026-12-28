![سراب وسند](logo.svg)
# سراب وسند | Sarab & Sanad

[![check](https://github.com/mohedwa1234-rgb/sarab-wa-sanad/actions/workflows/check.yml/badge.svg)](https://github.com/mohedwa1234-rgb/sarab-wa-sanad/actions/workflows/check.yml)

مدينة خيالية عربية تعوم فوق البحر. سراب يحلم، سند يضبط الخريطة، وخطّاط يعلّق. كل صحوة تضيف علامة ومشهدًا وفن حروف إلى القصة. الرادار يقرأ مصادر عامة ويتوقف قبل الإرسال أو المال. التقارير الشخصية تبقى عند المالك.

An Arabic-first, bilingual serial about a city of letters, with a public-source opportunity radar on the side. Python 3.10+ on Linux, standard library only. No key needed. No transactions, submissions, public private drafts, account creation, or income guarantee.

## Run now, without a key

```sh
python -m unittest discover -s tests -v
TMP=$(mktemp -d)
python -m sarab.run --store "$TMP/public" wake --slot morning --offline
python -m sarab.run --store "$TMP/public" wake --slot evening --offline
python -m sarab.run --store "$TMP/public" stage "$TMP/site"
python -m http.server 8000 --bind 127.0.0.1 --directory "$TMP/site"
```

Open `http://127.0.0.1:8000`. The two local wakes are real deterministic fixtures, not internet scans. A second wake for the same slot and Jerusalem date is a no-op. Remove `--offline` only to make a real public-source read. Distinct slots use distinct keys. See [the operator runbook](docs/OPERATOR.md), [source verification and known gaps](docs/SOURCES.md),.

For local Render-style testing: `SARAB_LOCAL_ONLY=1 PORT=10000 python -m sarab.web`. That serves the checked-in preview; it does not write to disk. `GET /health` checks the process, not whether GitHub ran. Render deployment remains a separate owner decision.

## Half-hour work slots

`python -m sarab.run work-check` inspects counts and the current UTC slot; `python -m sarab.run work-run` previews the current evidence report without writing. The optional GitHub writer supports up to 48 slots per UTC day, without catch-up, provider calls or Gemini. A slot can be accepted, blocked, or have no new work. The workflow is disabled until the owner opts in. See [the work slot runbook](docs/WORK_SLOTS.md) for timing, data boundaries and the local-worker cutover.

## Review before publishing

The handoff has two sibling trees. Only `sarab-wa-sanad/` is intended for the public GitHub repository; `review-only/` is local. Keep applicant identity, contact details, estimates, evidence, private products and copies of reports outside the checkout. No workflow shares them or sends any message. The dashboard public numbers are about fictional wakes and public-feed work only. Private reports include actual money and real interest only when the owner explicitly records evidence. Read or draft locally; filing applications, opening accounts, product-store publishing, accepting contracts and payments are not implemented.

No existing upstream README content is required to merge. Preview `public/` contains a labeled story preview and zero recorded activity. The first successful normal wake records the first episode and attempts the first eligible source scans. Never upload the whole archive as a Pages artifact.

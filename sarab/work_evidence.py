"""Fixed, read-only evidence checks for the rotating queue. No I/O with providers."""
import ast
import hashlib
import json
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from . import state

KINDS = ('corrections', 'build', 'opportunities', 'growth', 'development', 'content', 'conversion')
# Existing snapshot rows only. Nothing in this module ever contacts a source.
REVIEW_SOURCES = ('Algora', 'Grants.gov', 'Remotive')
TEST_SOURCES = ('tests/test_project.py', 'tests/test_workqueue.py', 'bot/test_bot.py')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encoded(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'))+'\n').encode()


def safe_path(path):
    path = Path(path).absolute()
    if '..' in path.parts or any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('unsafe evidence path')
    return path


def read(path, maximum=256_000):
    path = safe_path(path)
    if not path.is_file():
        raise ValueError('not a regular evidence file')
    with path.open('rb') as handle:
        content = handle.read(maximum+1)
    if len(content) > maximum:
        raise ValueError('oversize evidence')
    return content


def snapshot(repo, now):
    data = state.decode(read(repo/'public'/'snapshot.json', state.VAR_MAX))
    if not data['updated'] or not timedelta() <= now-datetime.fromisoformat(data['updated']) <= timedelta(hours=48):
        raise ValueError('no fresh snapshot')
    return data


def result_inventory(tasks, results):
    counts = dict(pending=0, oldest_pending_date=None, done=0, readable=0, missing=0, invalid=0, template_only=0)
    manifest = []
    for task in tasks:
        if task['status'] == 'pending':
            counts['pending'] += 1
            counts['oldest_pending_date'] = min(counts['oldest_pending_date'] or task['created'], task['created'])
            continue
        counts['done'] += 1
        try:
            raw = read(results/(task['id']+'.md'))
            if not raw.strip():
                raise ValueError('empty result')
            counts['readable'] += 1
            if b'Worked in a batch wake; deep review happens at the next deep wake.' in raw:
                counts['template_only'] += 1
            manifest.append(digest(raw))
        except (OSError, ValueError):
            counts['invalid' if (results/(task['id']+'.md')).exists() else 'missing'] += 1
    return counts, manifest


def review(kind, repo, tasks, results, now):
    """Return a typed report; no task titles, listing copy, links or private data are emitted."""
    if kind == 'corrections':
        inventory, manifest = result_inventory(tasks, results)
        try:
            data = snapshot(repo, now)
            inventory['review_feed_failed'] = sum(data['feed'].get(s, {}).get('status') == 'failed' for s in REVIEW_SOURCES)
        except (OSError, ValueError, TypeError, KeyError):
            inventory['review_feed_failed'] = None
        defects = inventory['missing'] or inventory['invalid'] or inventory['template_only'] or inventory['review_feed_failed']
        return ('accepted' if defects else 'no_work', 'result_qa_findings' if defects else 'no_observed_result_defects',
                inventory, manifest)
    if kind == 'build':
        hashes = {}
        for name in state.PUBLIC_FILES:
            hashes[name] = digest(read(repo/'public'/name, state.VAR_MAX))
        declared = 0
        for name in TEST_SOURCES:
            source = ast.parse(read(repo/name), filename=name)
            declared += sum(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test_')
                            for node in ast.walk(source))
        data = state.decode(read(repo/'public'/'snapshot.json', state.VAR_MAX))
        return ('accepted', 'offline_release_inventory', {'public_files': hashes,
                'public_snapshot_schema_valid': True, 'declared_test_methods_not_executed': declared,
                'snapshot_total_story_runs': data['total']}, [])
    if kind == 'growth':
        audit = {}
        fingerprints = []
        for name in (PurePosixPath('index.html'), PurePosixPath('public/index.html')):
            raw = read(repo/name)
            links = LinkAudit(repo, name)
            links.feed(raw.decode())
            links.close()
            audit[str(name)] = links.metrics()
            fingerprints.extend(links.fingerprints)
        return ('accepted', 'offline_landing_link_audit', audit, fingerprints)

    data = snapshot(repo, now)
    if kind == 'opportunities':
        # A feed date has no source timezone or cutoff. Do not drop yesterday's date
        # while it may still be that date at a source west of UTC.
        horizon = (now.date()-timedelta(days=1)).isoformat()
        rows = []
        lacking_deadline = expired = skipped = stale = 0
        for row in data['listings']:
            source = row['source']
            if source not in REVIEW_SOURCES:
                skipped += 1
                continue
            if not timedelta() <= now-datetime.fromisoformat(data['checked'][source]) <= timedelta(hours=48):
                stale += 1
                continue
            deadline = row['deadline']
            if deadline and deadline < horizon:
                expired += 1
                continue
            if not deadline:
                lacking_deadline += 1
            rows.append({'source': source, 'category': row['category'], 'date_only': deadline,
                         'source_locator_sha256': digest(row['url'].encode())})
        rows.sort(key=lambda row: (row['date_only'] is None, row['date_only'] or '', row['source_locator_sha256']))
        metrics = {'listing_references': rows[:12], 'snapshot_candidates_unverified': len(rows),
                   'missing_deadline': lacking_deadline, 'out_of_scope': skipped, 'past_date_buffer': expired,
                   'stale': stale, 'verified_applications': 0}
        return ('blocked' if rows else 'no_work', 'verify_eligibility_cutoff_and_terms' if rows else 'no_current_snapshot_candidates', metrics, [])
    if kind == 'development':
        floor = now-timedelta(days=7)
        metrics = {}
        for source in REVIEW_SOURCES:
            observations = []
            for pulse in data['pulses']:
                instant = datetime.fromisoformat(pulse['id']).replace(tzinfo=timezone.utc)
                if source in pulse['sources'] and floor <= instant <= now:
                    observations.append((instant, pulse['sources'][source]['status']))
            for run in data['runs']:
                instant = datetime.fromisoformat(run['utc'])
                if source in run['sources'] and floor <= instant <= now:
                    observations.append((instant, run['sources'][source]['status']))
            last_states = [status for _, status in sorted(observations)[-8:] if status != 'offline']
            streak = 0
            for status in reversed(last_states):
                if status != 'failed':
                    break
                streak += 1
            metrics[source] = {'checks_considered': len(last_states), 'failure_streak': streak}
        repeated = any(item['failure_streak'] >= 2 for item in metrics.values())
        return ('accepted' if repeated else 'no_work', 'repeated_failure_add_offline_regression' if repeated else 'no_repeated_failures_observed', metrics, [])
    if kind == 'content':
        current = data['episodes'][-1] if data['episodes'] else None
        if not current:
            return ('no_work', 'no_episode_to_summarize', {'story_runs': data['total']}, [])
        return ('accepted', 'factual_public_story_brief', {'latest_episode': current['id'], 'story_runs': data['total'],
                'mode': current['mode'], 'retained_episodes': len(data['episodes']),
                'brief_ar': f"آخر حلقة خيالية: {current['id']}. عدد الصحوات القصصية المسجّلة: {data['total']}."}, [])
    if kind == 'conversion':
        # The public lane has no access to ledgers, receipts, payouts or paid accounts.
        return ('blocked', 'owner_private_receipts_not_checked', {'in_scope_listings': sum(row['source'] in REVIEW_SOURCES for row in data['listings']),
                'settlement_evidence_checked': False, 'confirmed_income': None}, [])
    raise ValueError('unknown work kind')


class LinkAudit(HTMLParser):
    """Check local relative file targets, without web requests or page rendering."""
    def __init__(self, root, page):
        super().__init__(convert_charrefs=True)
        self.root, self.page = root, page
        self.counts = dict(local_targets_found=0, local_targets_missing=0, external_not_checked=0,
                           fragments_not_checked=0, root_relative_not_checked=0, malformed_or_unsafe=0)
        self.broken = []
        self.fingerprints = []
        self.index = 0

    def handle_starttag(self, tag, attrs):
        if tag not in {'a', 'link', 'img', 'script'}:
            return
        for key, value in attrs:
            if key != ('href' if tag in {'a', 'link'} else 'src') or not value:
                continue
            self.index += 1
            target = 'malformed_or_unsafe'
            try:
                link = urlsplit(value)
                path = unquote(link.path)
                parts = PurePosixPath(path).parts
                if link.scheme in {'http', 'https', 'mailto', 'tel'} or (not link.scheme and link.netloc):
                    target = 'external_not_checked'
                elif not link.scheme and not link.netloc and not path and link.fragment:
                    target = 'fragments_not_checked'
                elif not link.scheme and not link.netloc and path.startswith('/'):
                    target = 'root_relative_not_checked'
                elif not link.scheme and not link.netloc and path and '..' not in parts and '\\' not in path and '\x00' not in path:
                    local = safe_path(self.root/self.page.parent/path)
                    self.fingerprints.append(digest(path.encode()))
                    present = local.is_file() or (local.is_dir() and safe_path(local/'index.html').is_file())
                    target = 'local_targets_found' if present else 'local_targets_missing'
            except (OSError, ValueError):
                pass
            self.counts[target] += 1
            if target in {'local_targets_missing', 'malformed_or_unsafe'} and len(self.broken) < 16:
                self.broken.append(self.index)

    def metrics(self):
        return {**self.counts, 'local_issue_ordinals': self.broken}

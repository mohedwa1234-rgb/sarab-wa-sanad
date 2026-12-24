"""مفاتيح شهر ونقاط سراب وسند — Access keys & points.

قرار محمد 2026-12-23: أي شخص يدفع مباشرة يأخذ مفتاحاً صالحاً
لشهر أو نظام نقاط.

الصدق أولاً: لا تحقق دفع تلقائي بعد. المفتاح يُصدر فقط بعد أن
يؤكد محمد/المشرف وصول الدفع (USDT على Solana برقم العملية TxID
أو غيره) ويمرر --payment-confirmed مع مرجع الدفع. حتى يُبنى
متحقق Solana آلي، الإصدار بعد تأكيد الدفع لا لحظياً تلقائياً.

الأمان:
- مفتاح عشوائي قوي (secrets.token_urlsafe) يُعرض مرة واحدة عند
  الإصدار، ويُحفظ SHA-256 hash فقط — الخام لا يُكتب في أي ملف.
- صالح 30 يوماً من الإصدار، مرتبط ببريد/شركة العميل وخطة
  (launch=90 أو official=200)، قابل للإلغاء والتجديد.
- نقاط مرافقة: 10 نقاط لكل 1 USDT مدفوع (إطلاق 900، رسمي
  2000)، تنتهي بانتهاء المفتاح، لا رصيد سالب أبداً، وسجل
  حركات كامل لكل شحن وخصم.
- كل عملية تحميل-تعديل-حفظ تحت قفل ملف (flock) وكتابة ذرية،
  فالخصم المتزامن لا يضيع ولا يتجاوز الرصيد.
- ملف التخزين work/access_keys.json خاص بالعملاء: مستثنى من git.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import hmac
import json
import os
import secrets
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / 'work' / 'access_keys.json'

KEY_PREFIX = 'ss_live_'
VALID_DAYS = 30
PLANS = {'launch': {'price_usdt': 90, 'points': 900,
                    'service': 'code_protection'},
         'official': {'price_usdt': 200, 'points': 2000,
                      'service': 'code_protection'},
         # اشتراك الأمن السيبراني الدفاعي المنفصل (قرار محمد
         # 2026-12-24): إطلاق 150 لأول خمسة، رسمي 300 شهرياً
         'security_launch': {'price_usdt': 150, 'points': 1500,
                             'service': 'cybersecurity'},
         'security_official': {'price_usdt': 300, 'points': 3000,
                               'service': 'cybersecurity'}}
POINTS_PER_USDT = 10
# كلفة كل عملية بالنقاط — معلنة للعميل قبل الخصم
SCAN_COSTS = {'instant_scan': 5, 'light_scan': 10,
              'weekly_check': 50, 'full_scan': 100,
              'monthly_report': 200,
              # عمليات اشتراك الأمن السيبراني
              'firewall_audit': 100, 'deception_check': 50,
              'isolation_drill': 100, 'incident_review': 200}


class AccessKeyError(ValueError):
    pass


def _now(now=None):
    return now or datetime.now(timezone.utc)


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat()


def _parse(value):
    return datetime.fromisoformat(value)


def hash_key(raw):
    return hashlib.sha256(str(raw).encode()).hexdigest()


def generate_key():
    return KEY_PREFIX + secrets.token_urlsafe(32)


class AccessKeyStore:
    """تخزين JSON بقفل ملف؛ كل عملية تقرأ من القرص داخل القفل."""

    def __init__(self, path=STORE):
        self.path = Path(path)

    @contextmanager
    def _locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_suffix(self.path.suffix + '.lock')
        with open(lock_path, 'a+') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def _load(self):
        if self.path.exists():
            return json.loads(self.path.read_text(encoding='utf-8'))
        return {'keys': {}}

    def _save(self, data):
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent),
                                   prefix='.access-keys-')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
                fh.write('\n')
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    # --- issue ----------------------------------------------------
    def issue(self, email, company, plan, payment_ref,
              payment_confirmed=False, points=None, now=None):
        """إصدار بعد تأكيد الدفع فقط. يرجع (المفتاح الخام، السجل).

        الخام يُعرض مرة واحدة للمشرف ليسلمه للعميل؛ لا يُحفظ.
        """
        if not payment_confirmed:
            raise AccessKeyError(
                'payment not confirmed: verify the payment first '
                '(e.g. USDT Solana TxID), then issue')
        if plan not in PLANS:
            raise AccessKeyError(f'unknown plan: {plan}')
        email = str(email).strip().lower()
        if '@' not in email:
            raise AccessKeyError('valid client email required')
        if not str(payment_ref).strip():
            raise AccessKeyError('payment reference (TxID) required')
        if points is None:
            points = PLANS[plan]['points']
        if not isinstance(points, int) or points < 0:
            raise AccessKeyError('points must be a non-negative integer')
        now = _now(now)
        raw = generate_key()
        record = {
            'key_hash': hash_key(raw),
            'email': email, 'company': str(company).strip(),
            'plan': plan, 'service': PLANS[plan]['service'],
            'price_usdt': PLANS[plan]['price_usdt'],
            'points_balance': points,
            'issued_at': _iso(now),
            'expires_at': _iso(now + timedelta(days=VALID_DAYS)),
            'revoked': False, 'revoked_at': None, 'revoke_reason': '',
            'payment_ref': str(payment_ref).strip(),
            'movements': [{'kind': 'issue', 'points': points,
                           'balance_after': points,
                           'payment_ref': str(payment_ref).strip(),
                           'at': _iso(now)}],
        }
        with self._locked():
            data = self._load()
            if any(r['payment_ref'] == record['payment_ref']
                   for r in data['keys'].values()):
                raise AccessKeyError(
                    'payment reference already used for a key')
            data['keys'][record['key_hash']] = record
            self._save(data)
        return raw, self._public(record, now)

    # --- verify / spend -------------------------------------------
    def _find(self, data, raw):
        digest = hash_key(raw)
        for stored, record in data['keys'].items():
            if hmac.compare_digest(stored, digest):
                return record
        return None

    def _status(self, record, now):
        if record is None:
            return 'invalid'
        if record['revoked']:
            return 'revoked'
        if now >= _parse(record['expires_at']):
            return 'expired'
        return 'valid'

    def _public(self, record, now):
        return {'status': self._status(record, now),
                'email': record['email'], 'company': record['company'],
                'plan': record['plan'],
                'service': record.get('service', 'code_protection'),
                'points_balance': record['points_balance'],
                'issued_at': record['issued_at'],
                'expires_at': record['expires_at']}

    def verify(self, raw, now=None):
        now = _now(now)
        with self._locked():
            record = self._find(self._load(), raw)
        if record is None:
            return {'status': 'invalid'}
        return self._public(record, now)

    def spend(self, raw, operation, now=None):
        """خصم ذري تحت القفل؛ لا رصيد سالب، والرفض بسبب واضح."""
        if operation not in SCAN_COSTS:
            raise AccessKeyError(f'unknown operation: {operation}')
        cost = SCAN_COSTS[operation]
        now = _now(now)
        with self._locked():
            data = self._load()
            record = self._find(data, raw)
            status = self._status(record, now)
            if status != 'valid':
                raise AccessKeyError(f'key is {status}')
            if record['points_balance'] < cost:
                raise AccessKeyError(
                    f"insufficient points: balance "
                    f"{record['points_balance']}, cost {cost}")
            record['points_balance'] -= cost
            record['movements'].append(
                {'kind': 'spend', 'operation': operation,
                 'points': -cost,
                 'balance_after': record['points_balance'],
                 'at': _iso(now)})
            self._save(data)
            return {'status': 'valid', 'operation': operation,
                    'cost': cost,
                    'points_balance': record['points_balance'],
                    'expires_at': record['expires_at']}

    # --- admin: revoke / renew / topup ------------------------------
    def revoke(self, raw_or_hash, reason='', now=None):
        now = _now(now)
        with self._locked():
            data = self._load()
            record = (data['keys'].get(str(raw_or_hash))
                      or self._find(data, raw_or_hash))
            if record is None:
                raise AccessKeyError('unknown key')
            record['revoked'] = True
            record['revoked_at'] = _iso(now)
            record['revoke_reason'] = str(reason)
            record['movements'].append(
                {'kind': 'revoke', 'points': 0,
                 'balance_after': record['points_balance'],
                 'reason': str(reason), 'at': _iso(now)})
            self._save(data)
            return self._public(record, now)

    def renew(self, raw, payment_ref, payment_confirmed=False,
              plan=None, now=None):
        """تجديد 30 يوماً من نهاية الصلاحية أو الآن، أيهما أبعد،
        مع شحن نقاط الخطة. بعد تأكيد دفع التجديد فقط."""
        if not payment_confirmed:
            raise AccessKeyError('renewal payment not confirmed')
        if not str(payment_ref).strip():
            raise AccessKeyError('payment reference (TxID) required')
        now = _now(now)
        with self._locked():
            data = self._load()
            record = self._find(data, raw)
            if record is None:
                raise AccessKeyError('unknown key')
            if record['revoked']:
                raise AccessKeyError('key is revoked; issue a new key')
            if any(r['payment_ref'] == str(payment_ref).strip()
                   or any(m.get('payment_ref')
                          == str(payment_ref).strip()
                          for m in r['movements'])
                   for r in data['keys'].values()):
                raise AccessKeyError(
                    'payment reference already used')
            plan = plan or record['plan']
            if plan not in PLANS:
                raise AccessKeyError(f'unknown plan: {plan}')
            base = max(now, _parse(record['expires_at']))
            record['expires_at'] = _iso(base + timedelta(days=VALID_DAYS))
            record['plan'] = plan
            record['service'] = PLANS[plan]['service']
            record['points_balance'] += PLANS[plan]['points']
            record['movements'].append(
                {'kind': 'renew', 'points': PLANS[plan]['points'],
                 'balance_after': record['points_balance'],
                 'payment_ref': str(payment_ref).strip(),
                 'expires_at': record['expires_at'], 'at': _iso(now)})
            self._save(data)
            return self._public(record, now)

    def topup(self, raw, amount_usdt, payment_ref,
              payment_confirmed=False, now=None):
        """شحن نقاط بدفعة إضافية: 10 نقاط لكل 1 USDT. لا يمدد
        الصلاحية — التمديد بالتجديد فقط، والنقاط تنتهي مع المفتاح."""
        if not payment_confirmed:
            raise AccessKeyError('topup payment not confirmed')
        if amount_usdt <= 0:
            raise AccessKeyError('amount must be positive')
        points = int(amount_usdt * POINTS_PER_USDT)
        now = _now(now)
        with self._locked():
            data = self._load()
            record = self._find(data, raw)
            status = self._status(record, now)
            if status != 'valid':
                raise AccessKeyError(f'key is {status}')
            record['points_balance'] += points
            record['movements'].append(
                {'kind': 'topup', 'points': points,
                 'balance_after': record['points_balance'],
                 'payment_ref': str(payment_ref).strip(),
                 'at': _iso(now)})
            self._save(data)
            return self._public(record, now)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Sarab & Sanad access keys & points '
                    '(issue only after confirmed payment)')
    parser.add_argument('--store', default=str(STORE))
    sub = parser.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('issue')
    p.add_argument('--email', required=True)
    p.add_argument('--company', default='')
    p.add_argument('--plan', choices=sorted(PLANS), required=True)
    p.add_argument('--payment-ref', required=True,
                   help='TxID / payment reference already verified')
    p.add_argument('--payment-confirmed', action='store_true',
                   help='you personally verified the payment arrived')
    p = sub.add_parser('verify')
    p.add_argument('key')
    p = sub.add_parser('spend')
    p.add_argument('key')
    p.add_argument('operation', choices=sorted(SCAN_COSTS))
    p = sub.add_parser('revoke')
    p.add_argument('key')
    p.add_argument('--reason', default='')
    p = sub.add_parser('renew')
    p.add_argument('key')
    p.add_argument('--payment-ref', required=True)
    p.add_argument('--payment-confirmed', action='store_true')
    p.add_argument('--plan', choices=sorted(PLANS))
    p = sub.add_parser('topup')
    p.add_argument('key')
    p.add_argument('--amount-usdt', type=float, required=True)
    p.add_argument('--payment-ref', required=True)
    p.add_argument('--payment-confirmed', action='store_true')
    args = parser.parse_args(argv)
    store = AccessKeyStore(args.store)
    try:
        if args.cmd == 'issue':
            raw, info = store.issue(
                args.email, args.company, args.plan, args.payment_ref,
                payment_confirmed=args.payment_confirmed)
            print(json.dumps({'key_shown_once': raw, **info},
                             ensure_ascii=False, indent=2))
            print('سلّم المفتاح للعميل الآن؛ لن يظهر مرة أخرى.',
                  file=sys.stderr)
        elif args.cmd == 'verify':
            print(json.dumps(store.verify(args.key),
                             ensure_ascii=False, indent=2))
        elif args.cmd == 'spend':
            print(json.dumps(store.spend(args.key, args.operation),
                             ensure_ascii=False, indent=2))
        elif args.cmd == 'revoke':
            print(json.dumps(store.revoke(args.key, args.reason),
                             ensure_ascii=False, indent=2))
        elif args.cmd == 'renew':
            print(json.dumps(store.renew(
                args.key, args.payment_ref,
                payment_confirmed=args.payment_confirmed,
                plan=args.plan), ensure_ascii=False, indent=2))
        elif args.cmd == 'topup':
            print(json.dumps(store.topup(
                args.key, args.amount_usdt, args.payment_ref,
                payment_confirmed=args.payment_confirmed),
                ensure_ascii=False, indent=2))
    except AccessKeyError as exc:
        print(f'error: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

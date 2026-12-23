"""Referral system — نظام إحالة سراب وسند بروابط خاصة.

كل شريك (صاحب قناة) له كود فريد ورابط خاص به وحده:
    <base>/?ref=<code>
ينسخه ويضعه في وصف فيديوهاته. أي عميل يأتي من رابطه يُنسب إليه.

العمولة: 30% من اشتراك الحماية الشهرية لكل عميل يجلبه الشريك،
طوال مدة بقاء العميل مشتركاً، دون أي حد زمني — نظام دائم.
تُدفع شهرياً بـ USDC. سعر الإطلاق 90 (أول خمسة عملاء) ثم الرسمي
200، فالعمولة 27 ثم 60 USDC شهرياً عن كل عميل.

قواعد صارمة:
- منع إحالة النفس: لا يُنسب عميل هو الشريك نفسه.
- منع التكرار: العميل يُنسب لأول شريك جلبه فقط، ولا يتغير.
- المبالغ بالسنت الصحيح (تقريب للأسفل)، بلا أسرار في السجل.

التخزين: ملف JSON واحد (work/referral.json) يتغير مع العمل، لذا
يُحمى بنيوياً لا ببصمة ثابتة — مثل work/queue.json.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / 'work' / 'referral.json'
BASE_URL = 'https://mohedwa1234-rgb.github.io/sarab-wa-sanad-site'
COMMISSION_PERCENT = 30
LAUNCH_PRICE_USDC = 90
OFFICIAL_PRICE_USDC = 200

_CODE_RE = re.compile(r'^[a-z0-9][a-z0-9-]{1,63}$')


class ReferralError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat()


def slugify(name):
    slug = re.sub(r'[^a-z0-9]+', '-', str(name).lower()).strip('-')
    return slug or 'partner'


def commission_cents(amount_cents):
    """30% بالسنت الصحيح، تقريب للأسفل. دائمة بلا حد زمني."""
    if amount_cents < 0:
        raise ReferralError('negative amount')
    return amount_cents * COMMISSION_PERCENT // 100


class ReferralStore:
    def __init__(self, path=STORE):
        self.path = Path(path)
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding='utf-8'))
        else:
            self.data = {'partners': {}, 'clicks': [], 'clients': {},
                          'payments': []}

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2),
                       encoding='utf-8')
        tmp.replace(self.path)

    # --- partners -------------------------------------------------
    def add_partner(self, name, contact=''):
        base = slugify(name)
        code, n = base, 2
        while code in self.data['partners']:
            code = f'{base}-{n}'
            n += 1
        if not _CODE_RE.match(code):
            raise ReferralError(f'invalid code: {code}')
        self.data['partners'][code] = {
            'code': code, 'name': str(name), 'contact': str(contact),
            'created_at': _now()}
        return code

    def link(self, code, base_url=BASE_URL):
        if code not in self.data['partners']:
            raise ReferralError(f'unknown partner: {code}')
        return f'{base_url}/?ref={code}'

    # --- attribution ----------------------------------------------
    def record_click(self, code):
        if code not in self.data['partners']:
            return False  # كود مجهول يُتجاهل بصمت، لا يكسر شيئاً
        self.data['clicks'].append({'code': code, 'at': _now()})
        return True

    def attribute_client(self, code, client_id, monthly_usdc):
        partner = self.data['partners'].get(code)
        if partner is None:
            raise ReferralError(f'unknown partner: {code}')
        client_id = str(client_id).strip()
        if not client_id:
            raise ReferralError('empty client id')
        if client_id.lower() in (code.lower(),
                                 partner['contact'].strip().lower()):
            raise ReferralError('self-referral is not allowed')
        if client_id in self.data['clients']:
            raise ReferralError('client already attributed; first wins')
        if monthly_usdc <= 0:
            raise ReferralError('monthly price must be positive')
        self.data['clients'][client_id] = {
            'client_id': client_id, 'code': code,
            'monthly_usdc': monthly_usdc, 'active': True,
            'started_at': _now()}
        return self.data['clients'][client_id]

    def record_payment(self, client_id, amount_usdc, month):
        client = self.data['clients'].get(str(client_id))
        if client is None:
            raise ReferralError(f'unknown client: {client_id}')
        if any(p['client_id'] == client['client_id'] and p['month'] == month
               for p in self.data['payments']):
            raise ReferralError('duplicate payment for this month')
        amount_cents = int(round(amount_usdc * 100))
        entry = {'client_id': client['client_id'], 'code': client['code'],
                 'month': str(month), 'amount_cents': amount_cents,
                 'commission_cents': commission_cents(amount_cents),
                 'paid_to_partner': False, 'at': _now()}
        self.data['payments'].append(entry)
        return entry

    def deactivate_client(self, client_id):
        client = self.data['clients'].get(str(client_id))
        if client is None:
            raise ReferralError(f'unknown client: {client_id}')
        client['active'] = False
        return client

    # --- stats ------------------------------------------------------
    def stats(self, code):
        if code not in self.data['partners']:
            raise ReferralError(f'unknown partner: {code}')
        clients = [c for c in self.data['clients'].values()
                   if c['code'] == code]
        payments = [p for p in self.data['payments'] if p['code'] == code]
        due = sum(p['commission_cents'] for p in payments
                  if not p['paid_to_partner'])
        paid = sum(p['commission_cents'] for p in payments
                   if p['paid_to_partner'])
        return {
            'code': code,
            'link': self.link(code),
            'clicks': sum(1 for c in self.data['clicks']
                          if c['code'] == code),
            'clients_total': len(clients),
            'clients_active': sum(1 for c in clients if c['active']),
            'monthly_commission_usdc': sum(
                commission_cents(int(round(c['monthly_usdc'] * 100)))
                for c in clients if c['active']) / 100,
            'commission_due_usdc': due / 100,
            'commission_paid_usdc': paid / 100,
        }

    def stats_text(self, code):
        s = self.stats(code)
        return (
            f"رابطك الخاص | Your link: {s['link']}\n"
            f"النقرات | Clicks: {s['clicks']}\n"
            f"عملاؤك | Your clients: {s['clients_active']} نشط / "
            f"{s['clients_total']} الكل\n"
            f"عمولتك الشهرية الحالية | Current monthly commission: "
            f"{s['monthly_commission_usdc']:.2f} USDC\n"
            f"المستحق غير المدفوع | Due: {s['commission_due_usdc']:.2f} "
            f"USDC · المدفوع | Paid: {s['commission_paid_usdc']:.2f} USDC")

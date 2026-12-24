"""Referral system — نظام إحالة سراب وسند بروابط خاصة.

كل شريك (صاحب قناة) له كود فريد ورابط خاص به وحده:
    <base>/?ref=<code>
ينسخه ويضعه في وصف فيديوهاته. أي عميل يأتي من رابطه يُنسب إليه.

العمولة: 30% من اشتراك الحماية الشهرية لكل عميل يجلبه الشريك،
طوال مدة بقاء العميل مشتركاً، دون أي حد زمني — نظام دائم.
تُدفع شهرياً بـ USDC. سعر الإطلاق 90 (أول خمسة عملاء) ثم الرسمي
200، فالعمولة 27 ثم 60 USDC شهرياً عن كل عميل. واشتراك
الأمن السيبراني المنفصل إطلاق 150 ورسمي 300، فعمولته 45 ثم
90 USDC شهرياً عن كل عميل، بنفس منع الإحالة الذاتية.

قواعد صارمة:
- منع إحالة النفس: الشريك طرف مختلف عن العميل. تُرفض النسبة عند
  تطابق نطاق إيميل الشركة، أو الاسم بعد التطبيع، أو محفظة الدفع
  مع محفظة قبض الشريك. أول عمولة لكل عميل جديد معلّقة للمراجعة
  اليدوية ولا تصبح مستحقة إلا باعتماد، وتُلغى إن ثبتت إحالة ذاتية.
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
# اشتراك الأمن السيبراني المنفصل: عمولة 30% دائمة أيضاً
# (45 إطلاق / 90 رسمي شهرياً عن كل عميل)
SECURITY_LAUNCH_PRICE_USDC = 150
SECURITY_OFFICIAL_PRICE_USDC = 300

_CODE_RE = re.compile(r'^[a-z0-9][a-z0-9-]{1,63}$')
# نطاقات بريد عامة: تطابقها لا يعني نفس الشركة، فلا تُحسب إحالة ذاتية
_PUBLIC_MAIL_DOMAINS = frozenset({
    'gmail.com', 'googlemail.com', 'yahoo.com', 'outlook.com',
    'hotmail.com', 'live.com', 'icloud.com', 'proton.me',
    'protonmail.com', 'aol.com', 'mail.com', 'yandex.com'})
_COMPANY_SUFFIXES = frozenset({
    'ltd', 'llc', 'inc', 'co', 'company', 'corp', 'corporation',
    'limited', 'gmbh', 'sarl', 'bv', 'pty', 'شركة', 'مؤسسة'})


def _email_domain(value):
    value = str(value or '').strip().lower()
    if '@' not in value:
        return ''
    domain = value.rsplit('@', 1)[1].strip().strip('.>')
    return domain if '.' in domain else ''


def _normalize_name(value):
    words = re.sub(r'[^0-9a-z\u0600-\u06ff]+', ' ',
                   str(value or '').lower()).split()
    words = [w for w in words if w not in _COMPANY_SUFFIXES]
    return ' '.join(words)


def _normalize_wallet(value):
    return re.sub(r'\s+', '', str(value or '')).lower()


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
    def add_partner(self, name, contact='', payout_wallet=''):
        base = slugify(name)
        code, n = base, 2
        while code in self.data['partners']:
            code = f'{base}-{n}'
            n += 1
        if not _CODE_RE.match(code):
            raise ReferralError(f'invalid code: {code}')
        self.data['partners'][code] = {
            'code': code, 'name': str(name), 'contact': str(contact),
            'payout_wallet': _normalize_wallet(payout_wallet),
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

    def attribute_client(self, code, client_id, monthly_usdc,
                         client_name='', client_email='',
                         client_wallet=''):
        partner = self.data['partners'].get(code)
        if partner is None:
            raise ReferralError(f'unknown partner: {code}')
        client_id = str(client_id).strip()
        if not client_id:
            raise ReferralError('empty client id')
        # --- سد ثغرة الإحالة الذاتية: الشريك طرف مختلف عن العميل ---
        if client_id.lower() in (code.lower(),
                                 partner['contact'].strip().lower()):
            raise ReferralError('self-referral is not allowed')
        partner_domain = _email_domain(partner['contact'])
        client_domain = (_email_domain(client_email)
                         or _email_domain(client_id))
        if (partner_domain and client_domain
                and partner_domain == client_domain
                and partner_domain not in _PUBLIC_MAIL_DOMAINS):
            raise ReferralError(
                'self-referral: same company email domain as partner')
        partner_name = _normalize_name(partner['name'])
        for candidate in (client_name, client_id):
            if partner_name and _normalize_name(candidate) == partner_name:
                raise ReferralError(
                    'self-referral: client name matches partner')
        partner_wallet = _normalize_wallet(partner.get('payout_wallet'))
        if (partner_wallet
                and _normalize_wallet(client_wallet) == partner_wallet):
            raise ReferralError(
                'self-referral: client wallet matches partner payout '
                'wallet')
        if client_id in self.data['clients']:
            raise ReferralError('client already attributed; first wins')
        if monthly_usdc <= 0:
            raise ReferralError('monthly price must be positive')
        self.data['clients'][client_id] = {
            'client_id': client_id, 'code': code,
            'monthly_usdc': monthly_usdc, 'active': True,
            'client_name': str(client_name),
            'client_email': str(client_email),
            'client_wallet': _normalize_wallet(client_wallet),
            # أول عمولة معلّقة حتى اعتماد يدوي بعد مراجعة الإحالة
            'commission_review': 'pending', 'review_reason': '',
            'started_at': _now()}
        return self.data['clients'][client_id]

    def _review_client(self, client_id, decision, reason):
        client = self.data['clients'].get(str(client_id))
        if client is None:
            raise ReferralError(f'unknown client: {client_id}')
        if decision == 'rejected' and not str(reason).strip():
            raise ReferralError('rejection requires a reason')
        client['commission_review'] = decision
        client['review_reason'] = str(reason)
        client['reviewed_at'] = _now()
        for p in self.data['payments']:
            if (p['client_id'] == client['client_id']
                    and p.get('commission_status') == 'pending'):
                p['commission_status'] = (
                    'due' if decision == 'approved' else 'rejected')
        return client

    def approve_client_commission(self, client_id, reason=''):
        """اعتماد يدوي: العمولات المعلّقة تصبح مستحقة للدفع."""
        return self._review_client(client_id, 'approved', reason)

    def reject_client_commission(self, client_id, reason):
        """رفض بسبب مكتوب: المعلّقة تُلغى ولا تُدفع (إحالة ذاتية مثلاً)."""
        return self._review_client(client_id, 'rejected', reason)

    def record_payment(self, client_id, amount_usdc, month):
        client = self.data['clients'].get(str(client_id))
        if client is None:
            raise ReferralError(f'unknown client: {client_id}')
        if any(p['client_id'] == client['client_id'] and p['month'] == month
               for p in self.data['payments']):
            raise ReferralError('duplicate payment for this month')
        amount_cents = int(round(amount_usdc * 100))
        review = client.get('commission_review', 'approved')
        status = {'pending': 'pending', 'approved': 'due',
                  'rejected': 'rejected'}[review]
        entry = {'client_id': client['client_id'], 'code': client['code'],
                 'month': str(month), 'amount_cents': amount_cents,
                 'commission_cents': commission_cents(amount_cents),
                 'commission_status': status,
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
                  if not p['paid_to_partner']
                  and p.get('commission_status', 'due') == 'due')
        pending = sum(p['commission_cents'] for p in payments
                      if p.get('commission_status') == 'pending')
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
            'commission_pending_usdc': pending / 100,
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
            f"USDC · المعلّق للمراجعة | Pending review: "
            f"{s['commission_pending_usdc']:.2f} USDC · "
            f"المدفوع | Paid: {s['commission_paid_usdc']:.2f} USDC")

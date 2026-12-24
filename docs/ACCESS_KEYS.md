# مفاتيح الشهر والنقاط — Sarab & Sanad Access Keys & Points

قرار محمد 2026-12-23: أي شخص يدفع مباشرة يأخذ مفتاحاً صالحاً
لشهر أو نظام نقاط.

## حد الصدق | Honest limit
لا تحقق دفع تلقائي بعد، ولا بوابة دفع. العميل يدفع USDT على
Solana (أو USDC/تحويل بنكي متفق عليه) ويرسل رقم العملية TxID؛
محمد/المشرف يتحقق أن المبلغ وصل فعلاً، ثم يصدر المفتاح.
الإصدار إذن **بعد تأكيد الدفع**، لا لحظياً تلقائياً، حتى يُبنى
متحقق Solana آلي لاحقاً. No automatic payment verification yet:
the key is issued after a human confirms the payment arrived.

## العرض | Offer
- حماية الكود إطلاق **90 USDT**: مفتاح صالح **30 يوماً** + **900 نقطة**.
- حماية الكود رسمي **200 USDT**: مفتاح 30 يوماً + **2000 نقطة**.
- الأمن السيبراني الدفاعي (اشتراك منفصل، قرار محمد 2026-12-24)
  إطلاق **150 USDT** لأول خمسة + **1500 نقطة**، ورسمي
  **300 USDT** شهرياً + **3000 نقطة**: جدار Cloudflare تركيباً
  وضبطاً ومراقبة، دفاع لحظي، تمويه وفخاخ، عزل بدرجات بموافقة
  مسبقة، تسجيل IP مختوم، جدران متعددة، إلغاء قيمة المسروق،
  تنبيهات وتقرير شهري عربي+إنجليزي. التفعيل بعد اتفاق وإذن
  وتركيب عند العميل؛ صد الإغراق من شبكة Cloudflare، ولا وعد
  بصد كل هجوم.
- النقاط: 10 نقاط لكل 1 USDT، وتنتهي بانتهاء المفتاح.
- كلفة العمليات بالنقاط: فحص لحظي 5، فحص خفيف يومي 10،
  فحص أسبوعي 50، فحص شامل 100، تقرير شهري 200؛ أمنياً:
  تدقيق جدار 100، فحص تمويه 50، تمرين عزل 100، مراجعة حادث 200.
- شحن إضافي: أي مبلغ USDT × 10 نقاط (لا يمدد الصلاحية).
- التجديد بدفعة جديدة: +30 يوماً من نهاية الصلاحية ونقاط الخطة.

## التشغيل للمشرف | Operator
```bash
# 1) تحقق بنفسك أن الدفع وصل (المبلغ والشبكة والعنوان)، ثم:
python -m sarab.access_keys issue --email client@company.com \
  --company "Company" --plan launch \
  --payment-ref <TxID> --payment-confirmed
# المفتاح يظهر مرة واحدة: سلّمه للعميل فوراً، لا يُحفظ خاماً.
python -m sarab.access_keys verify <key>
python -m sarab.access_keys spend <key> full_scan
python -m sarab.access_keys topup <key> --amount-usdt 15 \
  --payment-ref <TxID> --payment-confirmed
python -m sarab.access_keys renew <key> --payment-ref <TxID> \
  --payment-confirmed
python -m sarab.access_keys revoke <key> --reason "..."
```
بدون `--payment-confirmed` يرفض النظام الإصدار/التجديد/الشحن،
ومرجع دفع مستعمل لا يُقبل مرتين.

## للعميل | For the client
بعد تأكيد دفعك يصلك مفتاحك الخاص الصالح 30 يوماً مع رصيد نقاطك؛
بعد الشهر يموت المفتاح مع النقاط المتبقية، لا تجديد ولا خصم
تلقائي، وبعد أخذ المفتاح لا إلغاء ولا استرجاع عن ذلك الشهر —
التراجع ممكن قبل إصدار المفتاح/تأكيد الدفع فقط. احتفظ به سراً:
من يملكه يستطيع صرف نقاطك، والتجديد/الشحن بدفعة جديدة. After
your payment is confirmed you receive your personal 30-day key with
your points balance; after the month the key dies with any remaining
points, there is no automatic renewal or charge, and once you have
the key there is no cancellation or refund for that month — you may
back out only before the key is issued/payment is confirmed. Keep it
secret — whoever holds it can spend your points; renewal/top-up is
by a new payment.

## الأمان | Security
- مفتاح عشوائي قوي يُعرض مرة واحدة؛ يُحفظ SHA-256 hash فقط.
- مرتبط ببريد/شركة العميل والخطة ومرجع الدفع؛ قابل للإلغاء.
- لا رصيد سالب؛ خصم ذري تحت قفل ملف وكتابة ذرية؛ سجل حركات كامل.
- التخزين `work/access_keys.json` خاص، مستثنى من git، لا يُنشر.
- التنفيذ `sarab/access_keys.py` ضمن ملفات السلامة الحرجة.

# تقرير نموذجي — Sample Report

> **مشروع وهمي بالكامل.** كل الأسماء والنتائج والأرقام تحت مخترعة
> لتوضيح شكل التقرير فقط، ولا تخص أي زبون أو نظام حقيقي.
>
> **Fully fictional project.** Every name, finding and number below is
> invented to show the report format only. No real client or system.

## العربية

**المشروع:** متجر «نور» التجريبي (وهمي) — تطبيق ويب + مستودع كود
**النطاق المتفق عليه:** مستودع الكود وإعدادات النشر، بموافقة مكتوبة
**تاريخ الفحص النموذجي:** 2026-01-15 · **المدة:** يوم عمل واحد

### الخلاصة
فحصنا الكود والإعدادات ضمن النطاق المتفق عليه. وجدنا 3 ملاحظات:
واحدة عالية واثنتين متوسطتين. لا أسرار مكشوفة في التقرير نفسه —
نذكر بصمة السر فقط (sha256 مختصرة) ومكانه، أبداً قيمته.

### النتائج

1. **عالية — سرّ في سجلّ الكود (وهمي)**
   - الدليل: ملف إعدادات في commit قديم، بصمة sha256:3f9a… فقط.
   - الأثر: أي شخص يصل للمستودع يقدر يستخدم المفتاح.
   - الإصلاح: تدوير المفتاح فوراً، نقله لمتغيرات بيئة، ومسحه من
     التاريخ. إعادة فحص مجانية بعد الإصلاح للتأكد.

2. **متوسطة — ترويسات أمان ناقصة (وهمي)**
   - الدليل: رد الخادم بدون CSP وHSTS على صفحات الدخول.
   - الأثر: سطح هجوم أوسع لحقن المحتوى وتخفيض الاتصال.
   - الإصلاح: إضافة الترويسات بقيم مقترحة في ملحق التقرير.

3. **متوسطة — مكتبة قديمة معروفة الثغرات (وهمي)**
   - الدليل: إصدار مكتبة أقدم من إصدار الإصلاح المنشور.
   - الأثر: ثغرة معروفة علناً في مكوّن مستخدم فعلياً.
   - الإصلاح: الترقية للإصدار المصحّح وتشغيل اختبارات المشروع.

### ما لم نفحصه
خارج النطاق المتفق عليه: خوادم الإنتاج الحية، حسابات الموظفين،
وأي نظام لا يملكه الزبون. لا نضمن منع الاختراق ولا كشفاً كاملاً؛
نفحص ونبلّغ ونساعد بالإصلاح ضمن النطاق.

### الخطوة التالية
أصلحوا النتيجة العالية أولاً (تدوير المفتاح)، ثم أعيدوا طلب
الفحص المجاني للتأكد، وبعدها المتوسطتين بترتيب الأثر.

---

## English

**Project:** "Noor" demo store (fictional) — web app + code repository
**Agreed scope:** code repository and deployment config, written consent
**Sample scan date:** 2026-01-15 · **Duration:** one working day

### Summary
We scanned the code and configuration within the agreed scope and found
3 findings: one high, two medium. No raw secrets appear in this report —
only a short sha256 fingerprint and location, never the value.

### Findings

1. **High — secret in code history (fictional)**
   - Evidence: config file in an old commit, fingerprint sha256:3f9a… only.
   - Impact: anyone with repo access could use the key.
   - Fix: rotate the key now, move it to environment variables, purge it
     from history. Free rescan after the fix to confirm.

2. **Medium — missing security headers (fictional)**
   - Evidence: server response without CSP and HSTS on login pages.
   - Impact: wider surface for content injection and downgrade attacks.
   - Fix: add the headers with values suggested in the report appendix.

3. **Medium — outdated library with known vulnerabilities (fictional)**
   - Evidence: library version older than the published fixed release.
   - Impact: a publicly known flaw in a component actually in use.
   - Fix: upgrade to the fixed release and run the project tests.

### What we did not scan
Outside the agreed scope: live production servers, staff accounts, and
any system the client does not own. We do not guarantee breach
prevention or complete detection; we scan, report, and help fix within
the agreed scope.

### Next step
Fix the high finding first (rotate the key), request the free rescan to
confirm, then address the two medium findings in impact order.

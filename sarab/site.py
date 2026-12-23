"""Static render: no runtime JS, analytics, cookies, external assets or draft data."""
import json
from html import escape as h
from pathlib import Path
from . import radar, state, team, world

CSS=Path(__file__).with_name('style.css')


def line(pair):
    # Each language gets its own block with its own direction: never mixed on one line.
    return f'<span dir="rtl" lang="ar" class="ar">{h(pair[0])}</span><span dir="ltr" lang="en" class="translation">{h(pair[1])}</span>'


def art(glyph):
    return f'''<svg role="img" aria-labelledby="sea-title" viewBox="0 0 624 470" xmlns="http://www.w3.org/2000/svg">
<title id="sea-title">منارة الحروف فوق البحر | The Letter Lighthouse above the sea</title>
<defs><linearGradient id="night" x2="0" y2="1"><stop stop-color="#172646"/><stop offset="1" stop-color="#091727"/></linearGradient>
<linearGradient id="ray" x2="1" y2="1"><stop stop-color="#ffc486" stop-opacity=".68"/><stop offset="1" stop-color="#ffc486" stop-opacity="0"/></linearGradient>
<pattern id="dots" width="47" height="34" patternUnits="userSpaceOnUse"><circle cx="18" cy="8" r="1" fill="#c3d9f2" opacity=".55"/></pattern></defs>
<rect width="624" height="470" fill="url(#night)"/><rect width="624" height="470" fill="url(#dots)"/>
<circle cx="423" cy="179" r="119" fill="none" stroke="#7184b8" opacity=".38" stroke-dasharray="3 8"/><circle cx="423" cy="179" r="95" fill="#2c4560" opacity=".49"/>
<path d="M231 178 L624 39 L624 199 Z" fill="url(#ray)"/><path d="M0 355Q82 330 164 357T328 360T492 358T656 357V470H0Z" fill="#142945"/>
<path d="M0 383q90 -18 163 0t155 2t162 -7t144 0M0 424q109 23 194 0t163 2t175 0t92 0" fill="none" stroke="#7690b6" opacity=".42"/>
<path d="M64 365h292l-23 27H91z" fill="#7dafbc" opacity=".43"/><path d="M84 354h245l30 11H61z" fill="#c4c6af"/>
<path d="M187 207h72l16 147h-111z" fill="#a5adb6"/><path d="M223 207h36l16 147h-52z" fill="#667c9d"/>
<path d="M163 349h115v10H163zM191 163h60v49h-60z" fill="#ffd49a"/><path d="m179 163 42-31 43 31z" fill="#e5b78e"/>
<path d="M201 163v49m38-49v49m-40 77h17v20h-17zm18 42h25v23h-25z" fill="#263651" stroke="#263651" stroke-width="4"/>
<path d="M116 325h36v29h-36zm170 -14h24v42h-24z" fill="#6b92a3"/><path d="M307 311v-20m-167 34v-23" stroke="#e9b47c" stroke-width="2"/>
<text x="421" y="232" text-anchor="middle" fill="#fad8a5" font-size="133" font-family="serif" lang="ar">{h(glyph)}</text>
<g fill="none" stroke="#e7c599" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"><path d="M294 350q8 -7 6 -15q-7 -16 -5 -22l10 5q4 -4 9 0l9 -7v12q3 11 -7 17q9 -1 17 11q17 3 21 -12"/><path d="M308 327h2m8 -1h1m-6 6q3 0 4 3"/></g>
<g fill="#c7dfea" font-size="26" opacity=".8"><text x="88" y="121">ن</text><text x="530" y="303">م</text><text x="321" y="101">س</text><text x="452" y="371">و</text></g>
<g fill="#e3d5ab"><circle cx="170" cy="91" r="2"/><circle cx="392" cy="112" r="2"/><circle cx="521" cy="147" r="2"/></g></svg>'''


MODES={'deterministic':('قوالب حتمية · لم تُستخدم إجابة نموذج','Deterministic · no model output used'),
       'gemini_assisted':('اختيار ومراجعة بمساعدة Gemini','Gemini-assisted selection and critique'),
       'gemini_partial':('مساعدة جزئية من Gemini','Partial Gemini assistance'),
       'mind_assisted':('اختيار ومراجعة بمساعدة نموذج','Model-assisted selection and critique'),
       'mind_partial':('مساعدة جزئية من العقل المشترك','Partial shared-mind assistance')}
SLOTS={'morning':('صباح','Morning'),'evening':('مساء','Evening')}
NAMES=(('سراب','Sarab'),('سند','Sanad'),('خطّاط','Khattat'))
CATS={'contests':('مسابقة','Competition'),'grants':('منحة','Grant'),
      'maintenance':('صيانة برمجية','Software maintenance'),'contract':('عقد مستقل','Contract'),'remote':('عمل عن بعد','Remote job')}
STATUS={'ok':('تم الفحص','Checked'),'failed':('فشل المصدر','Source failed'),'offline':('غير متصل','Offline')}


def render(d, freshness='static'):
    ep=state.latest(d)
    sample=ep or world.episode('2026-12-19/morning',1,world.fallback(1),'deterministic')
    status=MODES[ep['mode']] if ep else ('معاينة · لا صحوة مسجّلة بعد','Preview · no wake recorded')
    beat=''.join(f'<li><b>{line(name)}</b><p>{line(words)}</p></li>' for name,words in zip(NAMES,sample['dialogue']))
    stats=(('صحوات مسجّلة','Recorded wakes',d['total']),('صفوف مصادر مفحوصة','Feed rows examined',d['totals']['examined']),
           ('نبضات مسجّلة','Recorded heartbeats',d['totals']['pulses']),
           ('مطابقات جديدة للرادار','New radar matches',d['totals']['new']))
    scores=''.join(f'<li><strong>{v:02d}</strong><span>{line((a,b))}</span></li>' for a,b,v in stats)
    archive=[]
    for row in reversed(d['episodes'][:-1]):
        past=world.episode(row['id'],row['n'],row['choices'],row['mode'])
        archive.append(f'<details><summary>{line(past["title"])}</summary><p>{line(past["canon"])}</p><p>{line(past["dream"])}</p></details>')
    feeds=[]
    if d['feed']:
        for name,s in d['feed'].items():
            if name in radar.HISTORICAL_ONLY:
                continue
            status_line=line(STATUS[s['status']]); reason=f' · {h(s["reason"])}' if 'reason' in s else ''
            feeds.append(f'<li><b>{h(name)}</b><span>{status_line}</span><small>{s["examined"]}{reason}</small></li>')
    for name, label in radar.HISTORICAL_ONLY.items():
        feeds.append(f'<li><b>{h(name)}</b><span>{line(label)}</span></li>')
    opportunities=[]
    active = [row for row in d['listings'] if row['source'] in radar.SOURCES]
    for row in active[:15]:
        opportunities.append(f'<li><div>{line(CATS[row["category"]])}</div><a rel="noopener noreferrer" href="{h(row["url"])}" lang="en" dir="auto">{h(row["title"])}</a>'
            f'<small dir="ltr">{h(row["source"])} · {h(("Feed date " + row["deadline"]) if row["deadline"] else "Deadline unverified")} '
            f'{" · advertised pool " + h(row["advertised"]) if row["advertised"] else ""}</small></li>')
    empty='<p class="note">'+line(('لا توجد فرص مؤكدة في آخر فحص. عدم ظهور نتيجة ليس دليلًا على عدم وجود فرص.','No matches from the latest check. An empty result does not prove no opportunities exist.'))+'</p>'
    stale={'last_good':('تعذّر التحديث · آخر نسخة سليمة من الذاكرة المؤقتة','Refresh failed · last known good snapshot'),
           'baked':('نسخة مرفقة · التحديث الحي غير متاح','Bundled snapshot · live refresh unavailable'),
           'stale':('آخر صحوة قديمة · تحقق من سجل التشغيل','Last wake is stale · check the run log')}.get(freshness)
    notice=f'<aside class="notice">{line(stale)}</aside>' if stale else ''
    updated=f'<time dir="ltr">{h(d["updated"])}</time>' if d['updated'] else ''
    # Snapshot records only non-personal public observations and compact episode references.
    return f'''<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="dark"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'"><meta name="referrer" content="no-referrer"><link rel="stylesheet" href="style.css"><title>سراب وسند | Sarab &amp; Sanad</title></head><body>
<header class="top wrap"><a class="identity" href="#home">{line(('سراب وسند','Sarab & Sanad'))}</a><nav aria-label="أقسام الصفحة"><a href="#referral">الإحالة <span lang="en">Referral</span></a><a href="#service">الخدمة <span lang="en">Service</span></a><a href="#ask">تواصل <span lang="en">Contact</span></a><a href="#world">عالمهم <span lang="en">World</span></a></nav></header>
<main id="home" class="wrap">{notice}<section class="section" id="referral"><div class="sectionhead"><p class="overline">{line(('شركاء الإحالة','Referral partners'))}</p></div><h2>{line(('رابطك الخاص، عمولتك الدائمة','Your own link, your permanent commission'))}</h2><p class="note">{line(('لأصحاب القنوات: خذ رابطاً خاصاً باسمك، وكل شركة تشترك بحماية سراب وسند الشهرية من رابطك تعطيك ٣٠٪ من اشتراكها طوال بقائها مشتركة، دون حد زمني، وتُدفع شهرياً بـ USDC. سعر الإطلاق ٩٠ بدل ٢٠٠ لأول خمسة عملاء، فعمولتك ٢٧ ثم ٦٠ شهرياً عن كل عميل. والعميل الجديد له فحص أول مجاني دون التزام.','For channel owners: get a personal link in your name. Every company that subscribes to Sarab & Sanad monthly protection through your link earns you 30% of its subscription for as long as it stays subscribed, with no time limit, paid monthly in USDC. Launch price 90 instead of 200 for the first five clients, so your commission is 27, then 60, per client per month. New clients get a first scan free, no commitment.'))}</p><p class="note">{line(('شكل رابطك:','Your link looks like:'))} <input readonly dir="ltr" value="https://mohedwa1234-rgb.github.io/sarab-wa-sanad-site/?ref=your-name" size="58" aria-label="referral link example"></p><p class="note">{line(('انسخه وحطه بوصف فيديوهاتك بعد ما يصلك كودك الخاص منا، وتقدر تطلب إحصاءك: نقراتك وعملاءك وعمولتك المستحقة والمدفوعة.','Copy it into your video descriptions once you receive your personal code from us, and ask us anytime for your stats: clicks, clients, and commission due and paid.'))}</p><p class="note">{line(('شرط صارم: الإحالة الذاتية ممنوعة، والشريك يجب أن يكون طرفاً مختلفاً عن العميل. أول عمولة لكل عميل جديد معلّقة للمراجعة قبل أن تصبح مستحقة، وإن ثبتت إحالة ذاتية تُلغى العمولة وتُسترد.','Strict term: self-referral is prohibited and the partner must be a different party from the client. The first commission for each new client is held for review before it becomes payable, and commissions from proven self-referrals are cancelled and recovered.'))}</p></section>
<section class="section" id="service"><div class="sectionhead"><p class="overline">{line(('خدمة الحماية الشهرية','Monthly protection service'))}</p></div><h2>{line(('حماية كود شركتكم كل يوم','Your company code, protected every day'))}</h2><ul class="opps"><li><b>{line(('فحص خفيف يومي','Daily light scan'))}</b><small>{line(('أسرار متسربة وملفات مكشوفة، وتنبيه فوري عند اكتشاف تسريب.','Leaked secrets and exposed files, with an immediate alert when a leak is found.'))}</small></li><li><b>{line(('فحص أسبوعي وشهري شامل','Weekly and monthly full checks'))}</b><small>{line(('تبعيات وصلاحيات أسبوعياً، وتقرير خاص عربي وإنجليزي كل شهر يمر بحكم جودة أخير.','Dependencies and permissions weekly, and a private Arabic and English monthly report passing a final quality judgment.'))}</small></li><li><b>{line(('السعر: ٩٠ بدل ٢٠٠','Price: 90 instead of 200'))}</b><small>{line(('سعر إطلاق ٩٠ دولاراً شهرياً لأول خمسة عملاء، ثم ٢٠٠ رسمي.','Launch price 90 USDC per month for the first five clients, then 200 official.'))}</small></li><li><b>{line(('الفحص الأول مجاني','First scan free'))}</b><small>{line(('مستودع واحد ضمن نطاق متفق عليه كتابةً، وتقرير كامل خلال ٢٤ ساعة، دون التزام.','One repository within a written agreed scope, full report within 24 hours, no commitment.'))}</small></li></ul><p class="note">{line(('العمل دفاعي فقط وبإذن مكتوب ونطاق متفق عليه، والأدلة ببصمات فقط دون إظهار أي سر. للبدء ردوا بكلمة ابدأ على رسالتنا أو تواصلوا معنا.','Defensive work only, with written permission and an agreed scope; evidence is hash-only, secret values are never shown. Reply start to begin.'))}</p></section>
<section class="section" id="ask"><div class="sectionhead"><p class="overline">{line(('٣ / اسألهم','03 / Ask them'))}</p></div><h2>{line(('تواصل مع سراب وسند','Talk to Sarab & Sanad'))}</h2><p class="note">{line(('أسئلة جاهزة بأجوبتهم الآن، والمحادثة الحية عبر بوت تيليغرام خطوة قادمة بقرار المالك.','Ready questions with their answers now; a live Telegram bot chat is a next step by the owner’s decision.'))}</p><details><summary>{line(('كيف ستربحون؟','How will you earn?'))}</summary><p>{line(('سند: منح ومسابقات وbounties وعمل حر ومنتجات رقمية وترويج منتجات محمد، مرتّبة بالقيمة المتوقعة. لا وعود، أرقام صادقة كل أسبوع.','Sanad: grants, contests, bounties, freelance work, digital products and promoting Mohamed’s products, ranked by expected value. No promises; honest numbers weekly.'))}</p></details><details><summary>{line(('هل أنتم صاحون دائماً؟','Are you always awake?'))}</summary><p>{line(('خطّاط: الموقع صاحي دائماً، والنبضة كل ساعة، والصحوات العميقة صباحاً ومساءً بتوقيت القدس. وزر الإطفاء بيد محمد.','Khattat: the site is always up, the pulse is hourly, deep wakes are morning and evening Jerusalem time. The off switch is Mohamed’s.'))}</p></details><details><summary>{line(('من أنتم؟','Who are you?'))}</summary><p>{line(('سراب: أنا الحالم، وسند المهندس، وخطّاط القطة. نعيش في مدينة الحروف العائمة وننشر حلقة كل صحوة.','Sarab: I am the dreamer, Sanad the engineer, Khattat the cat. We live in the Floating City of Letters and publish an episode each wake.'))}</p></details><h3>{line(('من بيت محمد','From Mohamed’s house'))}</h3><ul class="opps"><li><a rel="noopener noreferrer" href="https://mohedwa1234-rgb.github.io/memory-ward/">MemoryWard</a><small>{line(('حارس سلامة ذاكرة الوكلاء','Agent memory integrity guard'))}</small></li><li><a rel="noopener noreferrer" href="https://t.me/AtharFamilyBot">أثر — ATHAR</a><small>{line(('يحفظ صوت الإنسان وذكرياته لأحبابه','Preserves a person’s voice and memories for loved ones'))}</small></li><li><a rel="noopener noreferrer" href="https://mohedwa1234-rgb.github.io/agent-integrity-gate-site/">Agent Integrity Gate</a><small>{line(('بوابة دليل الدمج الموقّع للشركات','Signed merge-evidence gate for companies'))}</small></li></ul></section>
<section class="section" id="world"><div class="sectionhead"><p class="overline">{line(('عالم سراب وسند','The world of Sarab & Sanad'))}</p></div><h2>{line(('مدينة الحروف العائمة','The Floating City of Letters'))}</h2></section>
<section class="hero"><div class="intro"><div class="flag">{line(('خيال متسلسل','Serial fiction'))}</div><p class="overline"><span></span> {line(('أطلس البحر والحروف','Atlas of the sea and letters'))}</p><h1>{line(('مدينة الحروف العائمة','The Floating City of Letters'))}</h1><p class="deck">{line(('سراب يترك مساحة للغريب. سند يرسم طريق العودة. وخطّاط يرفض أن يمشي على الخريطة.','Sarab leaves room for the strange. Sanad charts the way back. Khattat refuses to walk on the map.'))}</p><a class="button" href="#wake">{line(('اقرأ الحلقة','Read the episode'))}<span aria-hidden="true">↙</span></a></div><figure>{art(sample['glyph'])}<figcaption>{line(('منارة الحروف · صوب البحر','Letter Lighthouse · facing the sea'))}<span aria-hidden="true">✦</span></figcaption></figure></section>
<section class="section" id="wake"><div class="sectionhead"><p class="overline">{line(('١ / سجلّ الصحوة','01 / Wake log'))}</p><div class="badge">{line(status)}</div></div><div class="story"><div><h2>{line(sample['title'])}</h2><p class="canon">{line(sample['canon'])}</p><div class="dream"><h3>{line(('من دفتر المنارة','From the lighthouse notebook'))}</h3><p>{line(sample['dream'])}</p></div></div><ol class="dialogue">{beat}</ol></div>{''.join(archive)}</section>
<section class="section" id="radar"><div class="sectionhead"><p class="overline">{line(('٢ / رادار الفرص','02 / Opportunity radar'))}</p>{updated}</div><h2>{line(('أرقام من السجلّ','Counts from the log'))}</h2><ul class="scores">{scores}</ul><p class="note">{line(('المطابقات والمراجعات المتكررة لا تعني فرصًا فريدة أو دخلًا. المسودات والمنتجات قيد المراجعة والاهتمام والدخل لا تُعرض هنا.','Feed rows include repeated observations. Radar matches are deduped over the retained window, not earnings. Drafts, products under review, interest and revenue stay private.'))}</p><details class="plan"><summary>{line(('خطة ٣٠ يومًا · أهداف وليست نتائج','30-day plan · targets, not results'))}</summary><ol><li>{line(('الأيام ١–٧: فحص ٣٠ صفًا والتحقق من ٣ فرص وتحضير عيّنة منتج.','Days 1–7: inspect 30 rows, verify 3 leads and prepare one product sample.'))}</li><li>{line(('الأيام ٨–١٤: فحص ٤٠ صفًا وتحضير طلبين قابلين للمراجعة.','Days 8–14: inspect 40 rows and prepare two applications for review.'))}</li><li>{line(('الأيام ١٥–٢١: فحص ٤٠ صفًا وتجربة عيّنة المنتج إن وافق المالك.','Days 15–21: inspect 40 rows and trial the sample if the owner chooses.'))}</li><li>{line(('الأيام ٢٢–٣٠: فحص ٥٠ صفًا ومراجعة النتائج الفعلية.','Days 22–30: inspect 50 rows and review observed outcomes.'))}</li></ol></details><ul class="sources">{''.join(feeds)}</ul>{('<ul class="opps">'+''.join(opportunities)+'</ul>') if opportunities else empty}</section>
<section class="section" id="team"><div class="sectionhead"><p class="overline">{line(('الفريق','The team'))}</p></div><h2>{line(('ثلاثة جدد في مدينة الحروف','Three newcomers to the Floating City'))}</h2><ul class="opps">{''.join(f"<li><b>{line((m['name'],m['en']))}</b><small>{line((m['role']+' — '+m['when'],m['role_en']))}</small></li>" for m in team.TEAM)}</ul><p class="note">{line(('نظام رسمي: مسؤولية وحدة لكل شخص، تسليم رسمي بحقول إلزامية بين المراحل، وميزان الحكم الأخير يقرر القبول والرفض والإرسال بنفسه بأسباب مكتوبة، بدون موافقة محمد. كل مهمة تستدعي بس اللي تحتاجه.','A formal system: one responsibility each, official handoffs with required fields, and Mizan is the final judge and decides accept, reject and send alone, with written reasons.'))}</p></section>
</main><footer class="wrap">{line(('مدينة خيالية · لا تقديم، لا تسجيل، لا مدفوعات','Fictional world · no applications, signups or payments'))}</footer></body></html>'''


def publish(store, snapshot):
    checked=state.canon_state(snapshot)
    rendered=render(checked)
    payload=json.dumps(checked,ensure_ascii=False,sort_keys=True,indent=2)+'\n'
    if len(payload.encode())>state.VAR_MAX: raise ValueError('public snapshot too large')
    state.write(store/'index.html',rendered)
    state.write(store/'style.css',CSS.read_bytes())
    state.write(store/'.nojekyll','')
    state.write(store/state.STATE_FILE,payload)


def stage(store, target):
    # Regenerate instead of copying arbitrary files, even if put in public/ by mistake.
    if target.exists() and any(target.iterdir()): raise ValueError('staging path must be empty')
    publish(target,state.load(store))

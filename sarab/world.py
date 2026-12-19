"""Curated bilingual canon. Model choices are indices, never publishable prose."""
from datetime import date

LANDMARKS = (
 ('رصيف الهمزة','Hamza Quay','همزة','ء'),
 ('مشتل النقاط','The Dot Nursery','نقطة','ن'),
 ('جسر السين','Bridge of Seen','سين','س'),
 ('مرسى الواو','Waw Harbor','واو','و'),
 ('مكتبة المدّ','Tide Library','مدّ','آ'),
 ('سوق الظلال','The Shadow Market','ظل','ظ'),
 ('بئر الحبر','The Ink Well','حبر','ح'),
 ('حديقة الصمت','The Quiet Garden','صمت','ص'),
 ('سطح الريح','The Wind Roof','ريح','ر'),
 ('خليج القاف','Qaf Bay','قاف','ق'),
)
ARTIFACTS = (
 ('ناقوس يرنّ إذا ضاعت كلمة','a bell that rings when a word goes missing'),
 ('كرسي يطوي ظله وقت الظهر','a chair that folds its shadow at noon'),
 ('نافذة تجمع أسماء القوارب','a window that collects boat names'),
 ('دفتر يقيس طول السكون','a notebook that measures the length of silence'),
 ('مصباح يضيء من حرف واحد','a lamp lit by a single letter'),
 ('ساعة تقيس المدّ بلا عقارب','a clock that measures the tide without hands'),
)
SARAB = (
 ('البحر مش دفتر حسابات. خلّينا نترك له سطرًا ما بنعرف آخره.','The sea is no ledger. Leave it a line whose ending we do not know.'),
 ('لو الحرف غرق، يمكن يكون اتعلّم لغة جديدة.','If a letter sinks, maybe it has learned a new language.'),
 ('لقيت ظلًّا ما إله صاحب. بنعطيه بيت؟','I found a shadow with no owner. Can we give it a home?'),
 ('المدينة بتطفو لأنّا بنترك مكان للأشياء اللي ما إلها اسم.','The city floats because we leave room for things with no name.'),
 ('نفسي أرسم الباب مفتوح حتى وإحنا نايمين.','I want to draw the door open even while we sleep.'),
)
SANAD = (
 ('اتفقنا. بس رح أترك علامة نعرف منها طريق الرجعة.','Agreed. But I will leave a mark so we know the way back.'),
 ('بنجرّبها عند المدّ. إذا صمدت، بسجلها بالخريطة.','We try it at high tide. If it holds, it goes on the map.'),
 ('المسمار الأخير للرصيف، مش للنجوم.','The last nail is for the quay, not the stars.'),
 ('خلّينا نفرّق بين اللي شفناه واللي تمنّيناه.','Let us keep what we saw separate from what we wished for.'),
)
CAT = (
 ('إذا الورقة بتعوم، جرّبوها وهي مبلولة.','If the paper floats, try it wet.'),
 ('الخريطة ممتازة. وين العشا؟','Excellent map. Where is dinner?'),
 ('همزة وحدة كفاية. لا تعملوها لجنة.','One hamza is enough. Do not make it a committee.'),
 ('سجلتوا الريح. مين سكّر الشبّاك؟','You logged the wind. Who closed the window?'),
)
DREAMS = (
 ('حلمت أن المنارة نزلت إلى البحر لتقرأ انعكاسها، فوجدت فيه مدينة ثانية لا تعرف النوم.','I dreamed the lighthouse climbed into the sea to read its reflection and found a second city that never sleeps.'),
 ('كتبت اليوم اسم البحر من دون نقاط. خطّاط نثرها على الدرج كي نجد الطريق تحت المطر.','Today I wrote the sea without dots. Khattat scattered them on the stairs so we could find the way in the rain.'),
 ('بقيت بقعة حبر على كفّي. في الحلم كانت جزيرة تتّسع لشخص ما وصل بعد.','A stain stayed on my palm. In the dream it was an island with room for someone not yet here.'),
 ('قبل النوم سمعنا العوّامات تنطق حرفًا واحدًا. سنترك معناه لليوم التالي.','Before sleep the buoys spoke a single letter. We will leave its meaning for tomorrow.'),
 ('عدّيت الدرج بالعكس. عند الدرجة الأخيرة صار البيت يطلّ على طفولته.','I counted the stairs backward. At the last step, the house looked out at its own childhood.'),
)
SLOTS = ('morning','evening')

def fallback(n):
    return {'sarab': n % len(SARAB), 'sanad': (n // 2) % len(SANAD),
            'cat': (2*n + n // 3) % len(CAT), 'dream': (n+1) % len(DREAMS)}


def episode(key, n, choices, mode):
    day, slot = key.split('/')
    if date.fromisoformat(day).isoformat() != day or slot not in SLOTS or not 1 <= n <= 999999:
        raise ValueError('slot')
    if any(type(choices.get(k)) is not int or not 0 <= choices[k] < len(v)
           for k,v in (('sarab',SARAB),('sanad',SANAD),('cat',CAT),('dream',DREAMS))):
        raise ValueError('choice')
    loc = LANDMARKS[(n-1)%len(LANDMARKS)]
    obj = ARTIFACTS[((n-1)//len(LANDMARKS))%len(ARTIFACTS)]
    prior = LANDMARKS[(n-2)%len(LANDMARKS)] if n > 1 else ('منارة الحروف','the Letter Lighthouse')
    return {'id':key,'n':n,'mode':mode, 'glyph':loc[3],
      'title': (f'{loc[0]}، علامة {n}',f'{loc[1]}, Marker {n:02d}'),
      'canon': (f'وصلنا من {prior[0]} إلى {loc[0]} وثبّتنا {obj[0]}. رقم العلامة على خريطة المدينة: {n}.',
                f'We came from {prior[1]} to {loc[1]} and installed {obj[1]}. Its marker on the city map is {n:02d}.'),
      'dialogue': [SARAB[choices['sarab']],SANAD[choices['sanad']],CAT[choices['cat']]],
      'dream': DREAMS[choices['dream']], 'choices': choices}

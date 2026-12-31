<div lang="ar" dir="rtl">

<a id="top"></a>

<div align="center" dir="ltr">

<!-- languages:begin -->
[English](README.md) · [简体中文](README.zh-CN.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Português (Brasil)](README.pt-BR.md) · [Русский](README.ru.md) · [Norsk bokmål](README.nb.md) · **العربية** · [한국어](README.ko.md) · [日本語](README.ja.md)
<!-- languages:end -->

<img src="docs/images/lspp-mcp.svg" width="100%" alt="LS-PrePost MCP">

</div>

<div align="center" dir="rtl">

# LS-PrePost-MCP · إعداد نماذج LS-DYNA وتحليل نتائجها

يستطيع مساعد الذكاء الاصطناعي فحص ملفات K وتحرير شبكة العناصر واستخراج المنحنيات الزمنية وتصدير خرائط النتائج باستخدام نسخة LS-PrePost المثبتة على جهازك.

<div dir="ltr">

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-176B68)
[![LS-PrePost Windows 4.10–4.14](https://img.shields.io/badge/LS--PrePost-Windows%204.10%E2%80%934.14-24589C "التوافق والقيود حسب الإصدار")](#versions)
![Package](https://img.shields.io/badge/Package-v0.4.0-49566E)
[![License](https://img.shields.io/badge/License-MIT-278653)](LICENSE)

</div>

[معرض الصور](#gallery) · [التثبيت](#install) · [البدء السريع](#quick) · [ربط مساعد الذكاء الاصطناعي](#mcp) · [التحقق من النتائج](#impact) · [الإصدارات](#versions) · [الأسئلة الشائعة](#faq) · [تقدم التطوير](#docs)

</div>

<a id="gallery"></a>

## معرض الصور

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/airliner.png"><img src="docs/images/gallery/airliner.png" width="100%" alt="طائرة ركاب بمحركين · جناحان مرتدان إلى الخلف وجنيحات طرفية وحاضنتا المحركين"></a><br><b>طائرة ركاب بمحركين</b><br><sub>جناحان مرتدان إلى الخلف وجنيحات طرفية وحاضنتا المحركين</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/turbofan.png"><img src="docs/images/gallery/turbofan.png" width="100%" alt="محرك توربيني مروحي · يكشف المقطع في الغلاف عن عدة صفوف من الريش الدوارة والثابتة"></a><br><b>محرك توربيني مروحي</b><br><sub>يكشف المقطع في الغلاف عن عدة صفوف من الريش الدوارة والثابتة</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/impeller.png"><img src="docs/images/gallery/impeller.png" width="100%" alt="دفّاعة طرد مركزي · 12 ريشة منحنية و19٬248 عنصرًا سداسي الأوجه"></a><br><b>دفّاعة طرد مركزي</b><br><sub>12 ريشة منحنية و19٬248 عنصرًا سداسي الأوجه</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/honeycomb.png"><img src="docs/images/gallery/honeycomb.png" width="100%" alt="لوح ساندويتش · تُظهر الفتحة في الطبقة العلوية القلب ذا البنية الخلوية والطبقة السفلية"></a><br><b>لوح ساندويتش</b><br><sub>تُظهر الفتحة في الطبقة العلوية القلب ذا البنية الخلوية والطبقة السفلية</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-closed.png"><img src="docs/images/gallery/bascule-closed.png" width="100%" alt="جسر متحرك مغلق · المسافة بين نقطتي القياس عند طرفي ضلفتي الجسر 0.280 م"></a><br><b>جسر متحرك مغلق</b><br><sub>المسافة بين نقطتي القياس عند طرفي ضلفتي الجسر 0.280 م</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/bascule-open.png"><img src="docs/images/gallery/bascule-open.png" width="100%" alt="رفع ضلفتي الجسر بزاوية 55° لكل منهما · زادت المسافة بين نقطتي القياس إلى 22.335 م"></a><br><b>رفع ضلفتي الجسر بزاوية 55° لكل منهما</b><br><sub>زادت المسافة بين نقطتي القياس إلى 22.335 م</sub></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rails.png"><img src="docs/images/gallery/rails.png" width="100%" alt="مسار سكة حديد مرتفع ومنحنٍ · القضبان والمثبتات والعوارض العرضية"></a><br><b>مسار سكة حديد مرتفع ومنحنٍ</b><br><sub>القضبان والمثبتات والعوارض العرضية</sub></td>
<td width="50%" align="center" valign="top"><a href="docs/images/gallery/rail-tanker.png"><img src="docs/images/gallery/rail-tanker.png" width="100%" alt="عربة صهريج للسكك الحديدية · الخزان والإطار السفلي ومجموعات العجلات والمحاور"></a><br><b>عربة صهريج للسكك الحديدية</b><br><sub>الخزان والإطار السفلي ومجموعات العجلات والمحاور</sub></td>
</tr>
</table>

يقطع المستوى عند نهاية المسار المنحني مكوّنات أخرى أيضًا. لاختيار عُقد القضيبين فقط، حدّد موقع كل عقدة والجزء الذي تنتمي إليه.

1. استخدم `model_info` لعرض قائمة تضم 10 أجزاء. تمثّل الأجزاء 1 و2 و3 رأس القضيب وعنقه وقاعدته على الترتيب.
2. استخدم `query_entities` لاختيار العُقد الـ164 على الوجه الطرفي، ثم احسب تقاطع هذه المجموعة مع عُقد الأجزاء الثلاثة. يتبقى **82 عقدة**، منها 41 على القضيب الداخلي و41 على القضيب الخارجي.
3. احفظ العُقد المختارة في المجموعة **8201** ضمن نسخة من النموذج باستخدام `create_entities`. أعد قراءة النسخة وطابق معرّفات العُقد الـ82، وتحقّق من بقاء إحداثيات العُقد واتصال العناصر بعُقدها دون تغيير.

<div dir="ltr">

[English ↗](README.md#gallery) · [简体中文 ↗](README.zh-CN.md#gallery)

</div>

<a id="install"></a>

## التثبيت

ثبّت Git ولغة Python بالإصدار 3.11 أو أحدث وأداة [uv](https://docs.astral.sh/uv/getting-started/installation/). نفّذ الأوامر كلها في جلسة واحدة من PowerShell بالإصدار 7.3 أو أحدث.

<div dir="ltr">

```powershell
git clone https://github.com/lwz20210407/LS-PrePost-MCP.git
Set-Location LS-PrePost-MCP
uv sync --locked --extra results --extra pydyna
```

</div>

يضيف الخيار `results` قارئ النتائج LASSO، ويتيح `pydyna` التعامل مع الكلمات المفتاحية في LS-DYNA. تكفي الحزم الأساسية لتشغيل المثال التالي.

<a id="quick"></a>

## البدء السريع

### إنشاء عنصرين قشريين يشتركان في حافة واحدة

<div dir="ltr">

```powershell
$env:LSPP_WORKSPACE = Join-Path $env:TEMP ('lspp-' + [guid]::NewGuid().ToString('N'))
New-Item -Path $env:LSPP_WORKSPACE -ItemType Directory -ErrorAction Stop | Out-Null
$model = Join-Path $env:LSPP_WORKSPACE 'panels.k'
@'
*KEYWORD
*TITLE
Two unit panels with a common edge
*NODE
11,-1,0,2
23,0,0,2
37,0,1,2
41,-1,1,2
53,1,0,2
67,1,1,2
*ELEMENT_SHELL
105,7,11,23,37,41
207,9,23,53,67,37
*PART
Left
7,1,1
*PART
Right
9,1,1
*SECTION_SHELL
1,2
0.1,0.1,0.1,0.1
*MAT_ELASTIC
1,1,100,0.3
*SET_NODE_LIST
31
11,23,37,41
*SET_NODE_LIST
35
23,53,67,37
*SET_SHELL_LIST
31
105,207
*SET_PART_LIST
31
7,9
*END
'@ | Set-Content -LiteralPath $model -Encoding ascii
```

</div>

افحص الملف `panels.k`. يحتوي كل من الجزأين 7 و9 على عنصر قشري واحد. يستخدم كلاهما المقطع 1 والمادة 1. يتكرر المعرّف 31 في مجموعات من أنواع مختلفة، لذا حدّد نوع المجموعة ومعرّفها معًا عند الاستعلام.

<div dir="ltr">

```powershell
$request = @{ model = $model } | ConvertTo-Json -Compress
$info = uv run --no-sync lspp model_info --json $request | ConvertFrom-Json

$info.status
$info.backend
$info.data.parts | Format-Table pid, heading, secid, mid
$info.data.elements
$info.data.sets | Format-Table keyword, sid, members
```

</div>

حدّد العقد الواقعة في المستوى `X = 0` واحفظ نسخة من النموذج. تأكد من أن مجموعة العقد 61 في الملف `$copy.data.main` تضم العقدتين 23 و37. يعيد السطر الأخير القيمة `True` إذا بقي الملف الأصلي دون تغيير.

<div dir="ltr">

```powershell
$before = (Get-FileHash -LiteralPath $model).Hash
$edit = @{
    model = $model
    entities = @(
        @{
            op = 'create_set'
            kind = 'node'
            sid = 61
            select = @{ plane = @{ point = @(0,0,0); normal = @(1,0,0) } }
        }
    )
} | ConvertTo-Json -Depth 8 -Compress
$copy = uv run --no-sync lspp create_entities --json $edit | ConvertFrom-Json
if ($copy.status -ne 'succeeded') { throw ($copy.error | ConvertTo-Json) }
$next = @{ model = $copy.data.main } | ConvertTo-Json -Compress
$after = uv run --no-sync lspp model_info --json $next | ConvertFrom-Json
$after.data.sets | Format-Table keyword, sid, members
$check = uv run --no-sync lspp check_model --json $next | ConvertFrom-Json
$check.data.references | Select-Object dangling, duplicates
$before -eq (Get-FileHash -LiteralPath $model).Hash
```

</div>

<a id="mcp"></a>

## ربط مساعد الذكاء الاصطناعي

أضف خادم MCP محليًا باستخدام `stdio`. استبدل مسارات المثال بالمسارات على جهازك وتأكد من أن التطبيق يستطيع تشغيل `uv`. انسخ الملف `panels.k` إلى مجلد العمل الذي حدّدته.

<div dir="ltr">

```json
{
  "mcpServers": {
    "ls-prepost": {
      "command": "uv",
      "args": ["--directory", "D:/work/LS-PrePost-MCP", "run", "--no-sync", "ls-prepost-mcp"],
      "env": {
        "LSPP_WORKSPACE": "D:/lspp-jobs",
        "LSPP_ALLOWED_ROOTS": "D:/models;D:/results",
        "LSPP_EXECUTABLE": "C:/path/to/lsprepost4.13.exe",
        "LSPP_TOOL_PROFILE": "compact"
      }
    }
  }
}
```

</div>

> افحص `panels.k` باستخدام `model_info`. اعرض معرّف كل جزء واسمه والمادة والمقطع المرتبطين به. اترك الملف الأصلي دون تعديل.

<div dir="ltr">

`lspp_find_operations` → `lspp_describe_operation` → `lspp_run_operation`

</div>

<a id="impact"></a>

## التحقق من النتائج

<div dir="ltr">

[Ansys · Projectile Penetrating Plate](https://github.com/ansys/example-data/tree/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile)

</div>

نزّل ملفات مثال Ansys العام وعددها 17 وضعها في مجلد واحد. في الحالة 16، حدّد العنصر الحجمي النشط الذي يسجّل أعلى إجهاد مكافئ حسب معيار فون ميزس، ثم استخرج منحنى الإجهاد لهذا العنصر مع الزمن.

<div dir="ltr">

```powershell
$base = 'https://raw.githubusercontent.com/ansys/example-data/f23145746df5a2711d5144bdcecf2bdca01bcdf4/result_files/d3plot_projectile'
$folder = Join-Path $env:LSPP_WORKSPACE 'd3plot_projectile'
New-Item -Path $folder -ItemType Directory -ErrorAction Stop | Out-Null
$files = @('d3plot') + (1..16 | ForEach-Object { 'd3plot{0:D2}' -f $_ })
foreach ($file in $files) {
    Invoke-WebRequest -Uri "$base/$file" -OutFile (Join-Path $folder $file) -ErrorAction Stop
}
$source = Join-Path $folder 'd3plot'
Get-FileHash $source -Algorithm SHA256
```

</div>

<div dir="ltr">

```powershell
$field = @{
    path = $source
    family = 'solid'
    quantity = 'von_mises'
    state = 16
    mask = 'alive'
    units = 'as_stored'
} | ConvertTo-Json -Compress
$result = uv run --no-sync lspp extract_field --json $field | ConvertFrom-Json
$result.data.extrema.max
$result.data.row_count
```

</div>

<div dir="ltr">

```powershell
$history = @{
    path = $source
    domain = 'solid'
    quantity = 'von_mises'
    entity_ids = @($result.data.extrema.max.id)
    units = 'as_stored'
    time_units = 'as_stored'
} | ConvertTo-Json -Depth 4 -Compress
$curve = uv run --no-sync lspp extract_history --json $history | ConvertFrom-Json
$curve.status
$curve.data.total_samples
$curve.artifacts | Format-Table path, verification
Get-Content -LiteralPath $curve.artifacts[0].path -Tail 2
```

</div>

حُذف 614 عنصرًا من أصل 5٬664 عنصرًا حجميًا. من بين العناصر النشطة البالغ عددها 5٬050، سجّل العنصر 1722 أعلى قيمة وهي نحو 0.01781219. بلغ هذا العنصر ذروته أول مرة في الحالة 15 وحافظ على القيمة نفسها في الحالة 16. راجع وحدات النموذج قبل إجراء أي تحويل.

<a id="versions"></a>

## الإصدارات

أُجريت معظم الاختبارات على LS-PrePost 4.13.4 في Windows. جرى التحقق من تصدير صور PNG على دفعات في الإصدارات 4.10 و4.11 و4.12 و4.13 و4.14. اقتصر اختبار الإصدار 4.11 على فرع تطوير، ويرفضه الفرع `main` قبل التشغيل. دعم الإصدار 4.8 محدود.

[التثبيت](docs/INSTALL.md) · [التوافق](docs/COMPATIBILITY.md) · [المشكلات المعروفة](docs/KNOWN_ISSUES.md)

<a id="faq"></a>

## الأسئلة الشائعة

### هل يلزمني تثبيت LS-PrePost؟

يمكنك قراءة ملفات K من دون ضبط `LSPP_EXECUTABLE`. حدّد مسار الملف التنفيذي لإنشاء الصور وتشغيل البرامج النصية داخل LS-PrePost.

### لماذا أرى ثلاث أدوات فقط؟

يتيح الوضع المختصر البحث عن العمليات وعرض تفاصيلها وتنفيذها. يوفّر الوضع الكامل في الإصدار v0.4.0 وصولًا مباشرًا إلى 163 أداة.

### أين توجد الملفات؟

تبدأ المسارات النسبية من `LSPP_WORKSPACE`. حدّد مجلدات الإدخال الإضافية المسموح بها في `LSPP_ALLOWED_ROOTS`. لا تشغّل إلا البرامج النصية التي تثق بمصدرها.

<a id="docs"></a>

## تقدم التطوير

<!-- tasks:begin -->
| الفئة | المهمة | الحالة | الإصدار المستهدف |
|---|---|---|---|
| المعالجة المسبقة | P01 استعراض النموذج | منفذة جزئيًا | v0.5 |
| المعالجة المسبقة | P02 قراءة بطاقات الكلمات المفتاحية وتعديلها وإضافتها وحذفها مع الحفاظ على بنية تضمين الملفات | منفذة جزئيًا | v0.5 |
| المعالجة المسبقة | P03 إنشاء المواد والمقاطع والأجزاء وربطها | منفذة جزئيًا | v0.5 |
| المعالجة المسبقة | P04 إنشاء المجموعات | منفذة جزئيًا | v0.5 |
| المعالجة المسبقة | P05 الشروط الحدية والأحمال | منفذة جزئيًا | v0.5 |
| المعالجة المسبقة | P06 تعريف التلامس وفحص التداخلات الأولية | منفذة جزئيًا | v0.5 |
| المعالجة المسبقة | P07 توليد شبكات مهيكلة | منفذة جزئيًا | v0.6 |
| المعالجة المسبقة | P08 تعديل الشبكة | منفذة جزئيًا | v0.5 |
| المعالجة المسبقة | P09 التحقق من النموذج | منفذة جزئيًا | v0.5 |
| المعالجة المسبقة | P10 بطاقات التحكم والإخراج | منفذة جزئيًا | v0.5 |
| المعالجة المسبقة | P11 حفظ النموذج والتحقق منه بإعادة فتحه في LS-PrePost | منفذة جزئيًا | v0.5 |
| المعالجة المسبقة | P12 المفاصل والوصلات بين الأجسام الجاسئة | منفذة جزئيًا | v0.5 |
| المعالجة اللاحقة | Q01 نظرة عامة على النتائج | منفذة جزئيًا | v0.5 |
| المعالجة اللاحقة | Q02 مخططات تساوي القيم | منفذة جزئيًا | v0.5 |
| المعالجة اللاحقة | Q03 استخراج بيانات الحقول | منفذة جزئيًا | v0.5 |
| المعالجة اللاحقة | Q04 الكميات الهندسية وأقنعة الفشل | مقبولة | v0.5 |
| المعالجة اللاحقة | Q05 منحنيات التغير مع الزمن | منفذة جزئيًا | v0.5 |
| المعالجة اللاحقة | Q06 منحنيات من جميع قواعد بيانات binout وASCII | منفذة جزئيًا | v0.5 |
| المعالجة اللاحقة | Q07 العمليات على المنحنيات | منفذة جزئيًا | v0.5 |
| المعالجة اللاحقة | Q08 رسم المنحنيات باستخدام XYPlot | مقبولة | v0.5 |
| المعالجة اللاحقة | Q09 تصدير الرسوم المتحركة | منفذة جزئيًا | v0.5 |
| المعالجة اللاحقة | Q10 قوى المقاطع ومستويات القطع | بانتظار التنفيذ | v0.6 |
| المعالجة اللاحقة | Q11 القياسات | منفذة جزئيًا | v0.6 |
| المعالجة اللاحقة | Q12 فحوص الطاقة | منفذة جزئيًا | v0.5 |
| الأتمتة | A01 تنفيذ أوامر البرنامج الأصلية فرادى في شريط الأوامر | مقبولة | v0.5 |
| الأتمتة | A02 تسلسلات أوامر cfile | مقبولة | v0.5 |
| الأتمتة | A03 برامج SCL النصية | مقبولة | v0.5 |
| الأتمتة | A04 برامج نصية لمفسر Python المدمج | مقبولة | v0.5 |
| الأتمتة | A05 تنفيذ وحدات الماكرو الأصلية | منفذة جزئيًا | v0.5 |
| الأتمتة | A06 تثبيت وحدات الماكرو وإدارة اختصارات لوحة المفاتيح | بانتظار التنفيذ | v0.6 |
| الأتمتة | A07 تحويل الأوامر المسجلة إلى وصفات | منفذة جزئيًا | v0.5 |
| الأتمتة | A08 مكتبة الوصفات | منفذة جزئيًا | v0.5 |
| الأتمتة | A09 المعالجة على دفعات بمعلمات قابلة للضبط | منفذة جزئيًا | v0.5 |
| الأتمتة | A10 البحث في قاعدة المعرفة | منفذة جزئيًا | v0.5 |
| عام | G01 التحكم في زاوية الرؤية ونطاقها | منفذة جزئيًا | v0.5 |
| عام | G02 التحكم في العرض | منفذة جزئيًا | v0.6 |
| عام | G03 أداة تحديد موحدة | منفذة جزئيًا | v0.5 |
| عام | G04 التعرف على الكيانات | منفذة جزئيًا | v0.5 |
<!-- tasks:end -->

**الأدلة الكاملة** · [English](README.md) · [简体中文](README.zh-CN.md)

[المصادر والترخيص](README.md#license) · [MIT](LICENSE) · [↑ العودة إلى الأعلى](#top)

</div>

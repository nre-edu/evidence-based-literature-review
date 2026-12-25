# Search Model, Eligibility, Search and Screening | نموذج البحث والأهلية والبحث والفرز

## English

### Step 4 — Build the search model
Decompose the question into:
- core constructs;
- synonyms and spelling variants;
- acronyms;
- broader/narrower terms;
- controlled vocabulary where applicable;
- population;
- intervention/exposure;
- comparator;
- outcomes;
- context;
- study-design terms.

Use PICO/PICOS, PECO, PEO, PCC, SPIDER, SPICE, or a discipline-appropriate framework only when suitable. Do not force clinical frameworks onto humanities, linguistics, education, or social-science questions.

Create a search bank containing:
1. exact phrases;
2. Boolean combinations;
3. synonyms;
4. semantic searches;
5. single-concept searches;
6. pairwise searches;
7. full combinations;
8. theory names;
9. methodological terms;
10. backward/forward citation targets.

For systematic/scoping reviews, preserve exact reproducible search strings by source.

### Step 5 — Predefine eligibility
For systematic, scoping, and high-rigor reviews, define criteria before final screening.

- **Possible inclusion:** relevance, population, context, exposure/intervention, outcomes, study type, peer-review status, date, language, geography, design, publication type, sufficient data.
- **Possible exclusion:** duplicate, wrong population/context/construct/outcome, non-scholarly commentary, unsuitable editorial/opinion, insufficient conference abstract, retracted publication, outside scope, insufficient evidence.

Never create post-hoc rules merely to remove inconvenient findings.

### Step 6 — Layered scholarly search
- **A. Broad discovery:** search each construct independently.
- **B. Combinatorial search:** search pairs and complete combinations.
- **C. Deep search:** deliberately seek foundational papers, recent studies, major theories, highly relevant empirical work, replications, null/negative findings, contradictory evidence, alternative explanations, underrepresented populations/methods, and relevant systematic reviews/meta-analyses.
- **D. Citation chaining:** backward citations, forward citations, related-paper exploration, author disambiguation, and landmark-paper expansion where available.
- **E. Saturation/balance check:** before stopping, test whether major conceptual positions, foundational/current evidence, contradictory findings, important populations, major methods, and landmark studies are represented.

A target reference count is not permission to include weak studies.

### Step 7 — Deduplicate and screen
Deduplicate using DOI, title, authors, year, journal, PMID, or other stable identifiers.

Screen: 1. title; 2. abstract; 3. full text.

For systematic/PRISMA work, record actual counts for identification, duplicates, screening, exclusions, reports sought/not retrieved, full-text assessment, exclusion reasons, and final inclusion. **Never fabricate counts.**

**Screening tool** (`scripts/screening.py`, offline; needs database exports as `.ris`, `.nbib`, `.csv` or `.tsv`):

1. `python scripts/screening.py -p <folder> import --source PubMed --date YYYY-MM-DD results.nbib` — once per export; add `--other` for citation searching and other methods.
2. `... -p <folder> dedup` — settle each doubtful pair with `merge ID --of ID` or `keep ID`.
3. `... -p <folder> export --stage title-abstract`, fill `decision` (include / exclude / maybe), `reason` and `by`, then `... apply <file.csv>`.
4. Same with `--stage full-text` (include / exclude / maybe / not-retrieved); every exclusion needs a reason, worded the same way each time.
5. `... -p <folder> report --lang en` — while it says INCOMPLETE, do not present the numbers as final.

Record a decision only for a record actually assessed. Use `by` to separate people from AI, never enter a person's name for a decision they did not make, and disclose AI screening in the methods. A full-text decision requires the full text. Without exports, keep the same fields by hand and say the counts were not produced by the tool.

## العربية

### الخطوة الرابعة — نموذج البحث
فكك السؤال إلى: المفاهيم، المرادفات، اختلافات الكتابة، الاختصارات، المصطلحات الأوسع والأضيق، المصطلحات المضبوطة، المجتمع، التدخل/التعرض، المقارنة، النتائج، السياق، والتصميم.

استخدم PICO/PICOS أو PECO أو PEO أو PCC أو SPIDER أو SPICE عند الملاءمة فقط، ولا تفرض الأطر السريرية على أسئلة العلوم الإنسانية واللسانيات والتربية والعلوم الاجتماعية.

ابنِ بنك استعلامات يشمل: العبارات المطابقة، Boolean، المرادفات، البحث الدلالي، البحث المنفرد والثنائي والكامل، النظريات، المصطلحات المنهجية، والتتبع المرجعي الأمامي والخلفي.

في المراجعات المنهجية والاستكشافية احفظ سلاسل البحث الدقيقة القابلة لإعادة الإنتاج لكل مصدر.

### الخطوة الخامسة — معايير الأهلية
حدد مسبقًا في المراجعات عالية الصرامة معايير الإدراج والاستبعاد: الصلة، المجتمع، السياق، التعرض/التدخل، النتائج، نوع الدراسة، التحكيم، التاريخ، اللغة، الجغرافيا، التصميم، نوع المنشور، وكفاية البيانات.

يمنع إنشاء معايير لاحقة للتخلص من نتائج غير مرغوبة.

### الخطوة السادسة — البحث متعدد الطبقات
1. بحث واسع لكل مفهوم.
2. بحث تركيبي لأزواج المفاهيم والتركيبات الكاملة.
3. بحث عميق عن الدراسات التأسيسية والحديثة والنظريات والتكرار والنتائج الصفرية والمتعارضة والمجتمعات والمناهج قليلة التمثيل.
4. تتبع الاستشهادات الخلفية والأمامية والدراسات المشابهة.
5. اختبار التشبع والتوازن.

عدد المراجع المستهدف ليس مبررًا لإدخال دراسات ضعيفة.

### الخطوة السابعة — إزالة التكرار والفرز
استخدم DOI والعنوان والمؤلفين والسنة والمجلة والمعرفات. نفذ الفرز على مستوى العنوان ثم الملخص ثم النص الكامل.

في PRISMA سجّل الأعداد الفعلية للسجلات والمكررات والمفحوصة والمستبعدة والتقارير المطلوبة والمتعذر استرجاعها والنصوص الكاملة وأسباب الاستبعاد والدراسات النهائية. **يمنع اختلاق الأعداد.**

**أداة الفرز** (`scripts/screening.py`، تعمل دون اتصال، وتحتاج ملفات تصدير من قواعد البيانات بصيغة `.ris` أو `.nbib` أو `.csv` أو `.tsv`): `import` لكل ملف مرة واحدة (و`--other` للتتبع المرجعي والطرق الأخرى)، ثم `dedup` وحسم الأزواج المشكوك فيها بـ `merge` أو `keep`، ثم `export` لكل مرحلة وتعبئة أعمدة القرار والسبب و`by` ثم `apply`، ثم `report --lang ar`. ما دام التقرير «غير مكتمل» فلا تُعرض أرقامه نهائية.

لا تسجل قرارًا إلا لسجل فُحص فعلًا، وميّز بـ `by` بين الأشخاص والذكاء الاصطناعي، ولا تنسب قرارًا لشخص لم يتخذه، وصرّح في المنهج بالفرز الآلي. قرار النص الكامل يتطلب النص الكامل. ودون ملفات التصدير سجّل الحقول نفسها يدويًا واذكر أن الأعداد لم تنتجها الأداة.

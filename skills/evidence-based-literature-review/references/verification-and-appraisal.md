# Verification, Critical Appraisal and Evidence Matrix | التحقق والتقييم النقدي ومصفوفة الأدلة

## English

### Step 8 — Independent bibliographic verification
Do not treat the discovery platform as the sole bibliographic truth.

Verify where feasible: title; authors; year; source; volume/issue; pages/article number; DOI/stable ID; publication status; correction/retraction status.

**Verification hierarchy:** official publisher/journal → DOI registry/Crossref-like source → PubMed or authoritative disciplinary index → OpenAlex-like metadata → academic discovery platform.

When records disagree: investigate, prefer authoritative primary metadata, record the resolved version, mark unresolved fields uncertain, and never guess.

A plausible-looking DOI is not verified until it resolves or matches authoritative metadata.

**Automated check:** `python scripts/verify_refs.py <file>` (a `.md` review with a `References` heading, or a `.txt` with one reference or DOI per line; `--out report.md` saves the report). It sends DOIs, and the text of references without a DOI, to Crossref and doi.org; skip it if the user asked to work offline. Read the result as follows:

| Status | Action |
|---|---|
| Verified | Metadata matches; still check that the source supports the claim. |
| Retracted / Concern raised | Remove it, or cite it explicitly as retracted or under concern, and tell the user. |
| DOI does not exist / Metadata mismatch | Do not use until resolved against the publisher record. |
| Check details | Compare volume and pages with the publisher record. |
| Unverified (no DOI, not in Crossref, lookup failed) | Verify through another source in the hierarchy, or mark **Unverified**. A suggested candidate DOI is not verification until you confirm it. |

If the script or network is unavailable, verify manually and say which entries were not checked. No retraction notice in Crossref does not prove a study was never retracted.

### Step 9 — Critical appraisal / risk of bias
Assess the **study**, not merely the journal. Select an appropriate instrument, for example:
- RoB 2 — randomized trials;
- ROBINS-I — non-randomized intervention studies;
- JBI Critical Appraisal Tools — multiple designs;
- CASP — appropriate qualitative/clinical designs;
- AMSTAR 2 — systematic reviews;
- QUADAS-2 — diagnostic accuracy;
- Newcastle–Ottawa Scale or justified validated alternative — selected observational designs;
- GRADE — certainty of a body of evidence where appropriate.

Record tool, domains, judgment, justification, and implications for synthesis. Keep journal metrics separate from study quality.

**Access caps the rating.** A study read from its abstract only cannot be rated *high* quality: most appraisal domains (method detail, dialogue with opposing views, limitations) are invisible in an abstract. Rate it at most *moderate*, or *not assessable*, and say so. Apply the same rule to every study; do not cite "abstract only" as a reason to downgrade some studies while rating other abstract-only studies high.

### Step 10 — Evidence matrix
Build before drafting:

| Field | Function |
|---|---|
| Study ID | Tracking |
| Author/Year | Identification |
| Title | Identification |
| DOI/stable ID | Verification |
| DOI verified | Yes/No |
| Journal/source | Bibliography |
| Country/context | Context |
| Aim | Purpose |
| Design | Method |
| Sample/population | Generalizability |
| Instruments/measures | Measurement |
| Constructs/variables | Concept mapping |
| Theory/framework | Theoretical mapping |
| Key findings | Evidence |
| Effect/association | Direction/magnitude if reported |
| Statistical details | Only if explicitly reported |
| Limitations | Critical interpretation |
| Risk of bias/quality | Appraisal |
| Theme/code | Synthesis |
| Contradictions | Divergence |
| Gap contribution | Gap mapping |
| Full-text status | Access |
| Notes | Audit trail |

Never infer missing values. Use **Not reported / Not available / Unverified**.

## العربية

### الخطوة الثامنة — التحقق الببليوجرافي المستقل
لا تعامل منصة الاكتشاف على أنها المصدر الوحيد للبيانات الببليوجرافية.

تحقق من العنوان والمؤلفين والسنة والمصدر والمجلد والعدد والصفحات وDOI وحالة النشر والسحب/التصحيح.

ترتيب الأفضلية: **الناشر الرسمي ← سجل DOI/Crossref ← فهرس تخصصي موثوق مثل PubMed ← OpenAlex وما يماثله ← منصة الاكتشاف الأكاديمية.**

عند التعارض: تحقق، رجّح المصدر الرسمي، سجّل النسخة المحسومة، وسم غير المحسوم، ولا تخمن.

DOI الذي يبدو صحيحًا لا يعد موثقًا حتى يطابق سجلًا موثوقًا.

**الفحص الآلي:** `python scripts/verify_refs.py <file>` (ملف `.md` فيه عنوان «المراجع»، أو `.txt` بمرجع أو DOI في كل سطر، و`--out report.md` يحفظ التقرير). يرسل أرقام DOI، ونص المرجع الذي لا DOI له، إلى Crossref وdoi.org؛ فلا تشغّله إن طلب المستخدم العمل دون اتصال.
- **مسحوبة / عليها تنبيه:** احذفها أو استشهد بها مع التصريح بحالتها، وأبلغ المستخدم.
- **DOI غير موجود / بيانات غير مطابقة:** لا تستخدمها قبل حسمها من سجل الناشر.
- **راجع التفاصيل:** قارن المجلد والصفحات بسجل الناشر.
- **غير متحقق منه:** تحقق من مصدر آخر في ترتيب الأفضلية أو وسمه كذلك. DOI المقترح لا يعد تحققًا قبل تأكيده.

إن تعذر السكربت أو الاتصال فتحقق يدويًا واذكر ما لم يُفحص. غياب تنبيه السحب في Crossref لا يثبت أن الدراسة لم تُسحب.

### الخطوة التاسعة — التقييم النقدي
قيّم الدراسة نفسها. استخدم الأداة المناسبة للتصميم، مثل:
- RoB 2؛
- ROBINS-I؛
- JBI؛
- CASP؛
- AMSTAR 2؛
- QUADAS-2؛
- Newcastle–Ottawa أو بديل موثق عند الملاءمة؛
- GRADE ليقين مجموعة الأدلة عند الملاءمة.

سجّل الأداة والمجالات والحكم والمبرر وأثر الجودة في التركيب. افصل مؤشرات المجلة عن جودة الدراسة.

**الوصول يحدّ التقييم.** الدراسة التي لم يُقرأ منها إلا الملخص لا تُقيَّم «عالية الجودة»، لأن أغلب مجالات التقييم (تفاصيل المنهج، والحوار مع المخالف، والقيود) لا تظهر في الملخص. قيّمها «متوسطة» على الأكثر أو «غير قابلة للتقييم»، وصرّح بذلك. وطبّق القاعدة على الجميع: لا تجعل «الملخص فقط» سببًا لخفض بعض الدراسات مع رفع غيرها مما قُرئ ملخصه فقط.

### الخطوة العاشرة — مصفوفة الأدلة
أنشئ قبل الكتابة حقولًا تشمل: معرف الدراسة، المؤلف/السنة، العنوان، DOI وحالة التحقق، المصدر، الدولة/السياق، الهدف، التصميم، العينة، الأدوات، المتغيرات، النظرية، النتائج، حجم/اتجاه العلاقة، الإحصاءات المصرح بها، القيود، خطر التحيز، المحور، التناقضات، مساهمة الفجوة، حالة النص الكامل، والملاحظات.

لا تستنتج البيانات المفقودة؛ استخدم **غير مذكور / غير متاح / غير متحقق منه**.

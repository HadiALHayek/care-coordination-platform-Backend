from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Set, Tuple, Iterable

import re
import sys
import textwrap
from collections import defaultdict

from .rules import RULES, Rule
from .groups import GROUPS

SEV_ORDER = {
    "Contraindicated": 5,
    "Avoid": 4,
    "Modify/Monitor": 3,
    "Monitor": 2,
    "Info": 1,
}

def sev_rank(sev: str) -> int:
    return SEV_ORDER.get(sev, 0)

CANCER_TYPES: Dict[str, List[str]] = {
    "سرطان الثدي": [
        "tamoxifen", "toremifene", "exemestane",
        "palbociclib", "ribociclib", "abemaciclib",
        "alpelisib", "elacestrant",
        "capecitabine", "neratinib", "tucatinib",
        "olaparib", "talazoparib", "everolimus",
        "sacituzumab_govitecan",
        "docetaxel", "vinorelbine", "paclitaxel",
        "capivasertib",
        "lapatinib",

    ],
    "سرطان الدماغ": [
        "temozolomide", "vorasidenib", "procarbazine", "ivosidenib",
        "carmustine", "vincristine", "methotrexate_hd", "ibrutinib",
        "lomustine", "regorafenib", "dabrafenib",
        "larotrectinib",
        "entrectinib",
        "selumetinib",

    ],
}


CHRONIC_DISEASES: Dict[str, List[str]] = {
    "اكتئاب/قلق": [
        "paroxetine", "fluoxetine", "fluvoxamine", "bupropion", "duloxetine", "sertraline", "citalopram",
        "amitriptyline", "escitalopram"
    ],
    "اضطراب نظم/قلب": ["amiodarone", "sotalol", "digoxin", "dronedarone", "dofetilide", "ranolazine", "diltiazem", "verapamil"],
    "صرع": [
        "valproic_acid", "phenytoin", "carbamazepine", "phenobarbital", "oxcarbazepine", "primidone",
        "topiramate", "levetiracetam", "lamotrigine", "lacosamide"
    ],
    "مضاد تخثر": ["warfarin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban"],
    "مضاد صفيحات": ["aspirin", "clopidogrel"],
    "ارتفاع شحوم": ["gemfibrozil", "simvastatin", "atorvastatin"],
    "ضغط": ["diltiazem", "verapamil", "hydrochlorothiazide"],
    "سكري": [
        "metformin", "insulin_glargine", "empagliflozin", "dapagliflozin", "semaglutide", "liraglutide",
        "sitagliptin", "glimepiride"
    ],
    "غدة": ["levothyroxine", "methimazole", "propylthiouracil", "carbimazole", "hydrocortisone", "prednisone", "dexamethasone"],
    "الربو": [
        "fluticasone_inhaled", "budesonide_inhaled",
        "albuterol", "formoterol", "salmeterol", "theophylline",
    ],
    "حموضة/ارتجاع (مزمن)": ["omeprazole", "pantoprazole", "esomeprazole", "lansoprazole", "rabeprazole", "famotidine", "cimetidine", "antacid"],
    "HIV": ["ritonavir", "cobicistat"],
}


NONCHRONIC_CATEGORIES: Dict[str, List[str]] = {
    "أدوية الحموضة": ["omeprazole", "famotidine", "cimetidine", "antacid"],
    "مسكنات/التهاب": ["ibuprofen"],
    "مضادات حيوية": [
        "clarithromycin", "rifampin", "ciprofloxacin", "amoxicillin", "trimethoprim_sulfamethoxazole", "erythromycin",
        "azithromycin", "levofloxacin", "moxifloxacin"
    ],
    "مضادات فطرية": ["ketoconazole", "itraconazole", "voriconazole", "posaconazole", "fluconazole", "terbinafine"],
    "مكمّلات/أدوية داعمة": [
        "st_johns_wort", "allopurinol", "leucovorin", "aprepitant", "fosaprepitant", "dexamethasone",
        "prednisone"
    ],
    "مزيل احتقان": ["pseudoephedrine"],
    "أدوية للغثيان": ["ondansetron", "metoclopramide", "prochlorperazine"],
    "مانع حمل": ["oral_contraceptive"],
}

DISPLAY: Dict[str, str] = {
    "lomustine": "Lomustine (CCNU/Gleostine)",
    "regorafenib": "Regorafenib (STIVARGA)",
    "dabrafenib": "Dabrafenib (TAFINLAR)",

    "st_johns_wort": "St John's wort",
    "oral_contraceptive": "Oral contraceptive (hormonal)",
    "levothyroxine": "Levothyroxine",
    "methimazole": "Methimazole (antithyroid)",
    "propylthiouracil": "Propylthiouracil / PTU (antithyroid)",
    "carbimazole": "Carbimazole (antithyroid)",
    "hydrocortisone": "Hydrocortisone (systemic)",
    "prednisone": "Prednisone (systemic)",
    "dexamethasone": "Dexamethasone (systemic)",
    "fluticasone_inhaled": "Fluticasone (inhaled)",
    "budesonide_inhaled": "Budesonide (inhaled)",
    "methotrexate_hd": "Methotrexate (high-dose)",
    "trimethoprim_sulfamethoxazole": "Trimethoprim-sulfamethoxazole (TMP-SMX)",
    "capivasertib": "Capivasertib (TRUQAP)",
    "lapatinib": "Lapatinib (TYKERB)",
    "larotrectinib": "Larotrectinib (VITRAKVI)",
    "entrectinib": "Entrectinib (ROZLYTREK)",
    "selumetinib": "Selumetinib (KOSELUGO)",


    "escitalopram": "Escitalopram",
    "oxcarbazepine": "Oxcarbazepine",
    "primidone": "Primidone",
    "topiramate": "Topiramate",
    "levetiracetam": "Levetiracetam",
    "lamotrigine": "Lamotrigine",
    "lacosamide": "Lacosamide",
    "dronedarone": "Dronedarone",
    "dofetilide": "Dofetilide",
    "ranolazine": "Ranolazine",
    "insulin_glargine": "Insulin glargine",
    "empagliflozin": "Empagliflozin",
    "dapagliflozin": "Dapagliflozin",
    "semaglutide": "Semaglutide",
    "liraglutide": "Liraglutide",
    "sitagliptin": "Sitagliptin",
    "glimepiride": "Glimepiride",
    "terbinafine": "Terbinafine",
    "erythromycin": "Erythromycin",
    "azithromycin": "Azithromycin",
    "levofloxacin": "Levofloxacin",
    "moxifloxacin": "Moxifloxacin",
    "metoclopramide": "Metoclopramide",
    "prochlorperazine": "Prochlorperazine",
    "aprepitant": "Aprepitant",
    "fosaprepitant": "Fosaprepitant",
    "dexamethasone": "Dexamethasone",
    "prednisone": "Prednisone",
    "fluconazole": "Fluconazole",
}

def disp(name: str) -> str:
    return DISPLAY.get(name, name)



def run_integrity_or_die() -> None:
    selectable_other: Set[str] = set()
    for meds in CHRONIC_DISEASES.values():
        selectable_other.update(meds)
    for meds in NONCHRONIC_CATEGORIES.values():
        selectable_other.update(meds)

   
    for r in RULES:
        if r.group is not None:
            if r.group not in GROUPS:
                raise RuntimeError(f"Rule references unknown group: {r.group} (rule={r})")
            if not GROUPS[r.group]:
                raise RuntimeError(f"Group is empty: {r.group}")

  
    onco_in_ui: Set[str] = set()
    for meds in CANCER_TYPES.values():
        onco_in_ui.update(meds)
    onco_in_rules = {r.onco for r in RULES if r.onco != "*"}
    missing_onco = sorted(onco_in_ui - onco_in_rules)
    if missing_onco:
        raise RuntimeError("Onco options with no rules: " + ", ".join(missing_onco))

 
    for r in RULES:
        if r.other is not None:
            if r.other not in selectable_other:
                raise RuntimeError(f"Unreachable rule (other not selectable): {r.other} (rule={r})")
        elif r.group is not None:
            if not (GROUPS[r.group] & selectable_other):
                raise RuntimeError(f"Unreachable rule (group has no selectable members): {r.group} (rule={r})")
        else:
            raise RuntimeError(f"Invalid rule: must specify other or group: {r}")

   
    covered_other: Set[str] = set()
    for r in RULES:
        if r.other:
            covered_other.add(r.other)
        if r.group:
            covered_other.update(GROUPS[r.group] & selectable_other)

    uncovered = sorted(selectable_other - covered_other)
    if uncovered:
        raise RuntimeError("Selectable meds with no executable rules: " + ", ".join(uncovered))



@dataclass
class Hit:
    onco: str
    other: str
    severity: str
    mechanism: str
    recommendation: str
    mechanism_ar: str = ""
    recommendation_ar: str = ""

def check_pair(onco: str, other: str) -> List[Hit]:
    hits: List[Hit] = []
    for r in RULES:
        if not (r.onco == onco or r.onco == "*"):
            continue
        if r.other and r.other == other:
            hits.append(Hit(onco, other, r.severity, r.mechanism, r.recommendation, r.mechanism_ar, r.recommendation_ar))
            continue
        if r.group and other in GROUPS.get(r.group, set()):
            hits.append(Hit(onco, other, r.severity, r.mechanism, r.recommendation, r.mechanism_ar, r.recommendation_ar))
    return hits

def merge_hits(hits: List[Hit]) -> List[Hit]:
    """Merge multiple rule hits for the same drug pair.

    Behavior:
    - Keep the *highest* severity as the primary severity for the pair.
    - Do NOT drop lower-severity mechanisms/recommendations; include them as
      'Additional notes' so clinically relevant multi-mechanism interactions
      aren't hidden.
    """
    by_pair: Dict[Tuple[str, str], List[Hit]] = {}
    for h in hits:
        by_pair.setdefault((h.onco, h.other), []).append(h)

    def uniq(vals: Iterable[str]) -> List[str]:
        out: List[str] = []
        for v in vals:
            v = (v or "").strip()
            if not v:
                continue
            if v not in out:
                out.append(v)
        return out

    def sev_rank(s: str) -> int:
        
            return SEV_ORDER.get((s or "").strip(), 0)
        

    merged: List[Hit] = []
    for (onco, other), pair_hits in by_pair.items():
        # Determine the top severity for this pair.
        severity = max((h.severity for h in pair_hits), key=sev_rank)

        top = [h for h in pair_hits if h.severity == severity]
        others = [h for h in pair_hits if h.severity != severity]

        main_mech = "\n".join(uniq(h.mechanism for h in top))
        main_rec = "\n".join(uniq(h.recommendation for h in top))
        main_mech_ar = "\n".join(uniq(h.mechanism_ar for h in top))
        main_rec_ar = "\n".join(uniq(h.recommendation_ar for h in top))

        extra_mech = " | ".join(uniq(h.mechanism for h in others))
        extra_rec = " | ".join(uniq(h.recommendation for h in others))
        extra_mech_ar = " | ".join(uniq(h.mechanism_ar for h in others))
        extra_rec_ar = " | ".join(uniq(h.recommendation_ar for h in others))

        if extra_mech:
            main_mech = (main_mech + "\nAdditional notes: " + extra_mech) if main_mech else ("Additional notes: " + extra_mech)
        if extra_rec:
            main_rec = (main_rec + "\nAdditional notes: " + extra_rec) if main_rec else ("Additional notes: " + extra_rec)

        if extra_mech_ar:
            main_mech_ar = (main_mech_ar + "\nملاحظات إضافية: " + extra_mech_ar) if main_mech_ar else ("ملاحظات إضافية: " + extra_mech_ar)
        if extra_rec_ar:
            main_rec_ar = (main_rec_ar + "\nملاحظات إضافية: " + extra_rec_ar) if main_rec_ar else ("ملاحظات إضافية: " + extra_rec_ar)

        merged.append(Hit(onco, other, severity, main_mech, main_rec, main_mech_ar, main_rec_ar))

    merged.sort(key=lambda h: (-sev_rank(h.severity), h.onco, h.other))
    return merged



# --- API-friendly helper: return interactions instead of printing ---
def get_interactions_onco_other(onco_drugs: List[str], other_drugs: List[str]) -> List[Hit]:
    """Return merged interaction hits for all (onco, other) pairs.

    This is the same core logic used by `print_results`, but it returns data
    instead of printing, making it easier to use from an API/UI.
    """
    all_hits: List[Hit] = []
    for o in onco_drugs:
        for x in other_drugs:
            all_hits.extend(check_pair(o, x))
    return merge_hits(all_hits)

def prompt_choice(title: str, options: List[str], allow_multi: bool = True) -> List[str]:
    print("\n" + title)
    for i, opt in enumerate(options, 1):
        print(f"  {i}) {disp(opt)}")

    while True:
        raw = input("أدخل الرقم): ").strip()
        if not raw:
            print("رجاءً أدخل اختياراً.")
            continue
        try:
            idxs = [int(p.strip()) for p in raw.split(",") if p.strip()]
        except ValueError:
            print("إدخال غير صالح. استخدم أرقاماً مثل 1 أو 1,3.")
            continue
        if not idxs:
            print("رجاءً أدخل رقم واحد على الأقل.")
            continue
        if not allow_multi and len(idxs) != 1:
            print("رجاءً اختر خياراً واحداً فقط.")
            continue
        if any(i < 1 or i > len(options) for i in idxs):
            print("الاختيار خارج النطاق.")
            continue
        seen = set()
        selected: List[str] = []
        for i in idxs:
            opt = options[i - 1]
            if opt not in seen:
                selected.append(opt)
                seen.add(opt)
        return selected

def prompt_yes_no(question: str) -> bool:
    print("\n" + question)
    print("  1) نعم")
    print("  2) لا")
    while True:
        raw = input("أدخل 1 أو 2: ").strip()
        if raw == "1":
            return True
        if raw == "2":
            return False
        print("إدخال غير صالح. أدخل 1 أو 2.")


def _looks_arabic(s: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF]", s or ""))


def translate_pharm_en_to_ar(text: str) -> str:
    if not text:
        return ""
    t = text.strip()

   
    if _looks_arabic(t):
        return t

   
    t = re.sub(r"\s+", " ", t)

    
    repl = [
        ("coadministration", "الاستخدام المتزامن"),
        ("concomitant use", "الاستخدام المتزامن"),
        ("avoid coadministration", "تجنّب الاستخدام المتزامن"),
        ("contraindicated", "ممنوع الجمع"),
        ("use alternative", "استخدم بديلاً"),
        ("consider alternative", "فكّر ببديل"),
        ("use with caution", "استخدم بحذر"),
        ("monitor for", "راقب لاحتمال"),
        ("monitor", "المراقبة"),
        ("dose adjustment", "تعديل الجرعة"),
        ("reduce dose", "خفّض الجرعة"),
        ("decrease dose", "خفّض الجرعة"),
        ("increase dose", "قد يلزم زيادة الجرعة"),
        ("hold", "إيقاف مؤقت"),
        ("discontinue", "أوقف الدواء"),
        ("separate administration", "افصل وقت الإعطاء"),
        ("by at least", "لمدة لا تقل عن"),
        ("hours", "ساعات"),
        ("days", "أيام"),
        ("weeks", "أسابيع"),
        ("risk of bleeding", "خطر النزف"),
        ("bleeding risk", "خطر النزف"),
        ("QT prolongation", "إطالة فترة QT"),
        ("arrhythmia", "اضطراب نظم"),
        ("hepatic impairment", "قصور كبدي"),
        ("renal impairment", "قصور كلوي"),
        ("CNS depression", "تثبيط الجهاز العصبي المركزي"),
        ("serotonin syndrome", "متلازمة السيروتونين"),
    ]
    
    for en, ar in repl:
        t = re.sub(re.escape(en), ar, t, flags=re.IGNORECASE)

    # Pharmacology terms
    pharma = [
        ("strong", "قوي"),
        ("moderate", "متوسط"),
        ("weak", "ضعيف"),
        ("inhibitor", "مثبط"),
        ("inducer", "محفّز"),
        ("substrate", "ركيزة"),
        ("metabolism", "استقلاب"),
        ("exposure", "التعرّض الدوائي"),
        ("concentration", "التركيز"),
        ("levels", "المستويات"),
        ("increase", "يزيد"),
        ("increases", "يزيد"),
        ("decrease", "يُخفض"),
        ("decreases", "يُخفض"),
    ]
    for en, ar in pharma:
        t = re.sub(rf"\b{re.escape(en)}\b", ar, t, flags=re.IGNORECASE)

    # CYP / transporters hints
    t = re.sub(r"\bCYP\s*([0-9A-Z]+)\b", r"CYP\1", t, flags=re.IGNORECASE)
    t = re.sub(r"\bP-?gp\b", "P-gp", t, flags=re.IGNORECASE)

   
    t = t.replace(" ;", "؛").replace(";", "؛")
    return t.strip()


def format_recommendation_ar(severity: str, rec: str) -> str:
    rec = (rec or "").strip()
    # Base action line in Arabic
    base = {
        "Contraindicated": " مضاد استطباب (لا يُستخدمان معاً)",
        "Avoid": "ييُتجنّب الجمع (يوصى ببديل)",
        "Modify/Monitor": "يتطلّب تعديل الخطة العلاجية مع مراقبة ",
        "Modify": "يتطلّب تعديل الخطة العلاجية",
        "Monitor": "يُستخدمان مع مراقبة سريرية/مخبرية",
        "Info": "تداخل ذو أهمية محدودة (لا إجراء روتيني)",
    }.get(severity, "")

    if rec:
        rec_ar = translate_pharm_en_to_ar(rec)
        return (base + " " + rec_ar).strip() if base else rec_ar
    return base


def format_mechanism_ar(mech: str) -> str:
    mech = (mech or "").strip()
    return translate_pharm_en_to_ar(mech)



def _severity_label_ar(sev: str) -> str:
    return {
        "Contraindicated": " مضاد استطباب (لا يُستخدمان معاً)",
        "Avoid": "ييُتجنّب الجمع (يوصى ببديل)",
        "Modify/Monitor": "يتطلّب تعديل الخطة العلاجية مع مراقبة ",
        "Modify": "يتطلّب تعديل الخطة العلاجية",
        "Monitor": "يُستخدمان مع مراقبة سريرية/مخبرية",
        "Info": "تداخل ذو أهمية محدودة (لا إجراء روتيني)",
    }.get(sev, sev or "")


def print_results(onco_drugs: List[str], other_drugs: List[str]) -> None:
    """طباعة نتائج التداخلات  بين أدوية الأورام والأدوية الأخرى."""
    def _wrap_value(v: str, width: int = 88) -> str:
        v = (v or "").strip()
        if not v:
            return "      -"
        return textwrap.fill(v, width=width, initial_indent="      ", subsequent_indent="      ")

    if not onco_drugs:
        print("لم يتم اختيار أي دواء أورام.")
        return
    if not other_drugs:
        print("لم يتم اختيار أي دواء/دواء مزمن/غير مزمن للمقارنة.")
        return

    all_hits: List[Hit] = []
    for o in onco_drugs:
        for x in other_drugs:
            all_hits.extend(check_pair(o, x))

    if not all_hits:
        print("\n لا توجد تداخلات .")
        return

    merged = merge_hits(all_hits)
    by_onco: Dict[str, List[Hit]] = defaultdict(list)
    for h in merged:
        by_onco[h.onco].append(h)

    print("\n==============================")
    print(" نتائج التداخلات الدوائية")
    print("==============================")

    for onco in onco_drugs:
        rows = by_onco.get(onco, [])
        if not rows:
            continue
        print(f"\n دواء الأورام: {disp(onco)}")
        for h in rows:
            sev_ar = _severity_label_ar(h.severity)
            mech_ar = format_mechanism_ar(h.mechanism) if h.mechanism else ""
            rec_ar = format_recommendation_ar(h.severity, h.recommendation)

            print(f"  • مع: {disp(h.other)}")
            print("    الشدة:")
            print(_wrap_value(sev_ar))
            print("    الآلية:")
            print(_wrap_value(mech_ar))
            print("    التوصية:")
            print(_wrap_value(rec_ar))

def main() -> None:
    try:
        run_integrity_or_die()
    except Exception as e:
        print(" فشل فحص السلامة (يوجد خيار بلا قواعد أو قاعدة غير قابلة للتنفيذ)")
        print(str(e))
        sys.exit(2)

    cancer_type = prompt_choice("اختر نوع السرطان:", list(CANCER_TYPES.keys()), allow_multi=False)[0]
    onco_drugs = prompt_choice(f"اختر دواء/أدوية {cancer_type}:", CANCER_TYPES[cancer_type], allow_multi=True)

    has_chronic = prompt_yes_no("هل لديك أدوية لأمراض مزمنة؟")

    other_drugs: List[str] = []
    if has_chronic:
        diseases = prompt_choice("اختر المرض/الأمراض المزمنة:", list(CHRONIC_DISEASES.keys()), allow_multi=True)
        for d in diseases:
            meds = prompt_choice(f"اختر الدواء/الأدوية لمرض {d}:", CHRONIC_DISEASES[d], allow_multi=True)
            other_drugs.extend(meds)
    else:
        cats = prompt_choice("اختر فئة/فئات الأدوية غير المزمنة:", list(NONCHRONIC_CATEGORIES.keys()), allow_multi=True)
        for c in cats:
            meds = prompt_choice(f"اختر الدواء/الأدوية ضمن فئة {c}:", NONCHRONIC_CATEGORIES[c], allow_multi=True)
            other_drugs.extend(meds)

    seen = set()
    other_drugs = [x for x in other_drugs if not (x in seen or seen.add(x))]

    print_results(onco_drugs, other_drugs)
   


if __name__ == "__main__":
    main()

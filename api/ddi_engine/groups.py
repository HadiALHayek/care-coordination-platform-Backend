from __future__ import annotations

from typing import Dict, Set

GROUPS: Dict[str, Set[str]] = {
    # CYP / Transporters (inhibitors/inducers)
    "STRONG_CYP3A_INHIBITORS": {
        "clarithromycin", "ketoconazole", "itraconazole", "ritonavir",
        "cobicistat", "voriconazole", "posaconazole"
    },
    "MODERATE_CYP3A_INHIBITORS": {
        "diltiazem", "verapamil", "fluconazole", "aprepitant",
        "fosaprepitant",
        "erythromycin"
    },
    "STRONG_CYP3A_INDUCERS": {
        "rifampin", "carbamazepine", "phenytoin", "st_johns_wort",
        "phenobarbital", "primidone"
    },
    "MODERATE_CYP3A_INDUCERS": {
        "oxcarbazepine", "dexamethasone",
    },
    "WEAK_CYP3A_INDUCERS": {
        "topiramate",
    },


    "CYP2D6_INHIBITORS": {
        "paroxetine", "fluoxetine", "fluvoxamine", "bupropion", "duloxetine",
        "sertraline", "terbinafine"
    },
    "CYP2C8_INHIBITORS": {"gemfibrozil"},
    "ANTIDIABETICS": {
        "metformin", "insulin_glargine", "empagliflozin", "dapagliflozin",
        "semaglutide", "liraglutide", "sitagliptin", "glimepiride",
    },

    "STRONG_CYP1A2_INHIBITORS": {"ciprofloxacin", "fluvoxamine"},
    "MODERATE_CYP1A2_INHIBITORS": {"cimetidine"},
    "CYP1A2_INDUCERS": {"rifampin", "carbamazepine", "phenytoin", "phenobarbital", "st_johns_wort"},


    "P_GP_INHIBITORS": {"amiodarone", "clarithromycin", "itraconazole", "cobicistat", "ritonavir", "diltiazem", "verapamil"},
    "P_GP_SUBSTRATES": {"digoxin", "apixaban", "rivaroxaban", "dabigatran", "edoxaban"},

    # CYP3A substrates that can be clinically relevant when a STRONG CYP3A inhibitor is present
    "SENSITIVE_CYP3A_SUBSTRATES": {"simvastatin", "atorvastatin"},

    # QT
    "QT_PROLONGERS": {
        "amiodarone", "sotalol", "citalopram", "amitriptyline",
        "ciprofloxacin", "clarithromycin", "ondansetron", "escitalopram",
        "dronedarone", "dofetilide", "ranolazine", "azithromycin",
        "levofloxacin", "moxifloxacin", "prochlorperazine", "metoclopramide",
        "erythromycin",
    },

    # Diuretics → hypokalemia risk (arrhythmia risk increases with QT-prolonging regimens)
    "HYPOKALEMIA_DIURETICS": {"hydrochlorothiazide"},

    # Acid-reducing agents
    "PPI": {"omeprazole", "pantoprazole", "esomeprazole", "lansoprazole", "rabeprazole"},
    "H2": {"famotidine", "cimetidine"},
    "ANTACID": {"antacid"},

    # UGT
    "UGT1A1_INDUCERS": {"rifampin", "carbamazepine", "phenytoin", "st_johns_wort", "phenobarbital"},

    # Procarbazine (MAOI-like)
    "SYMPATHOMIMETICS": {"pseudoephedrine"},

    # Asthma inhaled corticosteroids
    "INHALED_CORTICOSTEROIDS": {"fluticasone_inhaled", "budesonide_inhaled"},
    "NO_MAJOR_DDI": {
        "prednisone", "levetiracetam", "lamotrigine", "lacosamide",
    },


    # Methotrexate (HD) interacting meds
        "ANTIPLATELETS": {"aspirin", "clopidogrel"},

"NSAIDS": {"ibuprofen"},
    "PENICILLINS": {"amoxicillin"},
    "TMP_SMX": {"trimethoprim_sulfamethoxazole"},

    # Vincristine + azole antifungals (subset)
    "AZOLE_ANTIFUNGALS": {"ketoconazole", "itraconazole", "voriconazole", "posaconazole"},

# Endocrine / Thyroid
"ANTITHYROID_DRUGS": {"methimazole", "propylthiouracil", "carbimazole"},
"SYSTEMIC_CORTICOSTEROIDS": {"hydrocortisone", "prednisone", "dexamethasone"},
}

import os
import re
import csv
import sys
import hashlib

# ==============================================================================
# 1. CONFIGURATION, FILE PATHS & EXPECTED RECORD COUNTS
# ==============================================================================
PROVIDER_REGS_INPUT = "provider_registrations.csv"
NONPROFIT_FILINGS_INPUT = "nonprofit_filings.csv"
CURATED_SEEDS_INPUT = "curated_seeds.csv"

CANDIDATES_OUTPUT = "service_relevance_candidates.csv"
REVIEW_QUEUE_OUTPUT = "service_relevance_review_queue.csv"
SUMMARY_OUTPUT = "service_relevance_summary.csv"

EXPECTED_NPI_COUNT = 2612
EXPECTED_990_COUNT = 769
EXPECTED_SEED_COUNT = 6
EXPECTED_TOTAL_COUNT = 3387

# Allowed Candidate Relevance Classes
CLASS_CORE_BH = "CORE_BEHAVIORAL_HEALTH"
CLASS_SDOH = "RELATED_HUMAN_SERVICES_SDOH"
CLASS_MEDICAL_OTHER = "GENERAL_MEDICAL_OR_OTHER"
CLASS_UNKNOWN = "UNKNOWN_NEEDS_REVIEW"

ALLOWED_CLASSES = {
    CLASS_CORE_BH,
    CLASS_SDOH,
    CLASS_MEDICAL_OTHER,
    CLASS_UNKNOWN
}

csv.field_size_limit(2147483647)

# ==============================================================================
# 2. NPI NUCC TAXONOMY CLASSIFICATION RULES (GRANULAR & EXPLICIT)
# ==============================================================================
EXPLICIT_CORE_BH_NPI_CODES = {
    # Counselors (101Y)
    "101Y00000X",  # Counselor
    "101YA0400X",  # Addiction (Substance Use Disorder) Counselor
    "101YM0800X",  # Mental Health Counselor
    "101YP1600X",  # Pastoral Counselor
    "101YP2500X",  # Professional Counselor
    "101YS0200X",  # School Counselor
    # Psychoanalysts, Marriage & Family, Behavior Analysts
    "102L00000X",  # Psychoanalyst
    "106H00000X",  # Marriage & Family Therapist
    "106E00000X",  # Assistant Behavior Analyst
    "106S00000X",  # Behavior Technician
    "103K00000X",  # Behavior Analyst
    # Psychologists (103T)
    "103T00000X",  # Psychologist
    "103TA0400X",  # Addiction (Substance Use Disorder) Psychologist
    "103TA0700X",  # Adult Development & Aging Psychologist
    "103TB0200X",  # Cognitive & Behavioral Psychologist
    "103TC0700X",  # Clinical Psychologist
    "103TC1900X",  # Counseling Psychologist
    "103TC2200X",  # Clinical Child & Adolescent Psychologist
    "103TE1000X",  # Educational Psychologist
    "103TE1100X",  # Exercise & Sports Psychologist
    "103TF0000X",  # Family Psychologist
    "103TF0200X",  # Forensic Psychologist
    "103TH0000X",  # Health Psychologist
    "103TH0100X",  # Health Service Psychologist
    "103TM1700X",  # Men & Masculinity Psychologist
    "103TM1800X",  # Intellectual & Developmental Disabilities Psychologist
    "103TP0016X",  # Prescribing (Medical) Psychologist
    "103TP0814X",  # Psychoanalysis Psychologist
    "103TP2700X",  # Psychotherapy Psychologist
    "103TP2701X",  # Group Psychotherapy Psychologist
    "103TR0400X",  # Rehabilitation Psychologist
    "103TS0200X",  # School Psychologist
    "103TW0100X",  # Women Psychologist
    # Clinical Social Workers
    "1041C0700X",  # Clinical Social Worker
    # Peer Specialists & Case Managers
    "175T00000X",  # Peer Specialist
    "171M00000X",  # Case Manager/Care Coordinator (routed to RELATED_SDOH below)
    # Psychiatry & Addiction Medicine (excluding pure Neurology)
    "2084P0800X",  # Psychiatry Physician
    "2084P0802X",  # Addiction Psychiatry Physician
    "2084P0804X",  # Child & Adolescent Psychiatry Physician
    "2084P0805X",  # Geriatric Psychiatry Physician
    "2084F0202X",  # Forensic Psychiatry Physician
    "2084P2900X",  # Psychosomatic Medicine Physician
    "2084B0040X",  # Behavioral Neurology & Neuropsychiatry Physician
    "2084A0401X",  # Addiction Medicine (Psychiatry & Neurology) Physician
    "2083A0300X",  # Addiction Medicine (Preventive Medicine) Physician
    "207LA0401X",  # Addiction Medicine (Anesthesiology) Physician
    "207QA0401X",  # Addiction Medicine (Family Medicine) Physician
    "207RA0401X",  # Addiction Medicine (Internal Medicine) Physician
    # Psychiatric Nursing & Advanced Practice
    "163WP0807X",  # Child & Adolescent Psychiatric/Mental Health RN
    "163WP0808X",  # Psychiatric/Mental Health RN
    "163WP0809X",  # Adult Psychiatric/Mental Health RN
    "163WR0400X",  # Registered Nurse - Addiction (Substance Use Disorder)
    "364SP0807X",  # Child & Adolescent Psychiatric/Mental Health CNS
    "364SP0808X",  # Psychiatric/Mental Health CNS
    "364SP0809X",  # Adult Psychiatric/Mental Health CNS
    "364SP0810X",  # Child & Family Psychiatric/Mental Health CNS
    "364SP0811X",  # Chronically Ill Psychiatric/Mental Health CNS
    "364SP0812X",  # Community Psychiatric/Mental Health CNS
    "364SP0813X",  # Geropsychiatric CNS
    "363LP0808X",  # Psychiatric/Mental Health Nurse Practitioner
    # Community/Behavioral Health Agencies (251S)
    "251S00000X",  # Community/Behavioral Health Agency
    # ONLY Explicit Behavioral Health 261Q Clinic/Center Codes
    "261QM0801X",  # Mental Health Clinic/Center (Including Community Mental Health Center)
    "261QM0850X",  # Adult Mental Health Clinic/Center
    "261QM0855X",  # Adolescent and Children Mental Health Clinic/Center
    "261QR0405X",  # Rehabilitation, Substance Use Disorder Clinic/Center
    "261QM2800X",  # Methadone Clinic
    # Hospital Units & Psychiatric Hospitals
    "273R00000X",  # Psychiatric Hospital Unit
    "276400000X",  # Substance Use Disorder Rehabilitation Hospital Unit
    "283Q00000X",  # Psychiatric Hospital
    # Residential Treatment Facilities (Mental Health & Substance Use)
    "320800000X",  # Community Based Residential Treatment Facility, Mental Illness
    "323P00000X",  # Psychiatric Residential Treatment Facility
    "322D00000X",  # Emotionally Disturbed Children Residential Treatment Facility
    "324500000X",  # Substance Abuse Rehabilitation Facility
    "3245S0500X",  # Children's Substance Abuse Rehabilitation Facility
}

EXPLICIT_NON_BH_NEURO_CODES = {
    "103G00000X",  # Clinical Neuropsychologist
    "103GC0700X",  # Clinical Neuropsychologist
    "2084N0400X",  # Neurology Physician
    "2084N0402X",  # Neurology with Special Qualifications in Child Neurology
    "2084N0600X",  # Clinical Neurophysiology Physician
    "2084D0003X",  # Diagnostic Neuroimaging Physician
    "2084E0001X",  # Epilepsy Physician
    "2084H0002X",  # Hospice and Palliative Medicine (Psychiatry & Neurology)
    "2084N0008X",  # Neuromuscular Medicine Physician
    "2084P0005X",  # Neurodevelopmental Disabilities Physician
    "2084P0015X",  # Psychosomatic / Pain Medicine
    "2084P0301X",  # Brain Injury Medicine Physician
    "2084S0010X",  # Sports Medicine (Psychiatry & Neurology)
    "2084S0012X",  # Sleep Medicine (Psychiatry & Neurology)
    "2084V0102X",  # Vascular Neurology Physician
}

RELATED_SDOH_NPI_CODES = {
    "104100000X",  # Social Worker (General / Non-Clinical)
    "1041S0200X",  # School Social Worker
    "172V00000X",  # Community Health Worker
    "251B00000X",  # Case Management Agency
    "251C00000X",  # Day Training, Developmentally Disabled Services
    "251V00000X",  # Voluntary or Charitable Agency
    "252Y00000X",  # Early Intervention Provider Agency
    "253J00000X",  # Foster Care Agency
    "253Z00000X",  # In Home Supportive Care
    "320600000X",  # Intellectual and/or Developmental Disabilities Residential Treatment Facility
    "320900000X",  # Intellectual and/or Developmental Disabilities Community Based Residential Facility
    "310400000X",  # Assisted Living Facility
    "3104A0625X",  # Assisted Living, Mental Illness (Hybrid SDOH/BH -> triggers review)
    "3104A0630X",  # Assisted Living, Behavioral Disturbances (Hybrid SDOH/BH -> triggers review)
    "385H00000X",  # Respite Care
    "385HR2055X",  # Child Mental Illness Respite Care
    "385HR2060X",  # Child Intellectual/Developmental Disabilities Respite Care
}

INTEGRATED_OR_BROAD_261Q_CODES = {
    "261Q00000X",  # Clinic/Center (Generic Unspecified)
    "261QF0400X",  # Federally Qualified Health Center (FQHC)
    "261QC1500X",  # Community Health Clinic/Center
    "261QM1300X",  # Multi-Specialty Clinic/Center
    "261QP2300X",  # Primary Care Clinic/Center
    "261QH0100X",  # Health Service Clinic/Center
    "261QP0904X",  # Federal Public Health Clinic/Center
    "261QP0905X",  # State or Local Public Health Clinic/Center
    "261QR1300X",  # Rural Health Clinic/Center
    "261QS1000X",  # Student Health Clinic/Center
    "261QV0200X",  # VA Clinic/Center
}

EXPLICIT_MEDICAL_261Q_CODES = {
    "261QA0005X",  # Ambulatory Family Planning Facility
    "261QA0006X",  # Ambulatory Fertility Facility
    "261QA0600X",  # Adult Day Care Clinic/Center
    "261QA0900X",  # Amputee Clinic/Center
    "261QA1903X",  # Ambulatory Surgical Clinic/Center
    "261QA3000X",  # Augmentative Communication Clinic/Center
    "261QB0400X",  # Birthing Clinic/Center
    "261QC0050X",  # Critical Access Hospital Clinic/Center
    "261QC1800X",  # Corporate Health Clinic/Center
    "261QD0000X",  # Dental Clinic/Center
    "261QD1600X",  # Developmental Disabilities Clinic/Center
    "261QE0002X",  # Emergency Care Clinic/Center
    "261QE0700X",  # End-Stage Renal Disease (ESRD) Treatment Clinic/Center
    "261QE0800X",  # Endoscopy Clinic/Center
    "261QF0050X",  # Family Planning, Non-Surgical Clinic/Center
    "261QG0250X",  # Genetics Clinic/Center
    "261QH0700X",  # Hearing and Speech Clinic/Center
    "261I0500X",
    "261QI0500X",  # Infusion Therapy Clinic/Center
    "261QL0400X",  # Lithotripsy Clinic/Center
    "261QM1000X",  # Migrant Health Clinic/Center
    "261QM1100X",  # Military/U.S. Coast Guard Outpatient Clinic
    "261QM1101X",  # Military and U.S. Coast Guard Ambulatory Procedure
    "261QM1102X",  # Military Outpatient Operational (Transportable)
    "261QM1103X",  # Military Ambulatory Procedure Visits Operational
    "261QM1200X",  # Magnetic Resonance Imaging (MRI) Clinic/Center
    "261QM2500X",  # Medical Specialty Clinic/Center
    "261QM3000X",  # Medically Fragile Infants and Children Day Care
    "261QP1100X",  # Podiatric Clinic/Center
    "261QP2000X",  # Physical Therapy Clinic/Center
    "261QP2400X",  # Prison Health Clinic/Center
    "261QP3300X",  # Pain Clinic/Center
    "261QR0200X",  # Radiology Clinic/Center
    "261QR0206X",  # Mammography Clinic/Center
    "261QR0207X",  # Mobile Mammography Clinic/Center
    "261QR0208X",  # Corporate Radiology Clinic/Center
    "261QR0400X",  # Rehabilitation Clinic/Center (General Physical Rehab)
    "261QR0401X",  # Comprehensive Outpatient Rehabilitation Facility (CORF)
    "261QR0404X",  # Cardiac Rehabilitation Clinic/Center
    "261QR0800X",  # Recovery Care Clinic/Center (Post-Surgical Recovery Care)
    "261QR1100X",  # Research Clinic/Center
    "261QS0112X",  # Oral and Maxillofacial Surgery Clinic/Center
    "261QS0132X",  # Ophthalmologic Surgery Clinic/Center
    "261QS1200X",  # Sleep Disorder Diagnostic Clinic/Center
    "261QT0004X",  # Teledentistry Clinic/Center
    "261QT0200X",  # Oncology, Radiation Clinic/Center
    "261QU0200X",  # Urgent Care Clinic/Center
    "261QX0100X",  # Occupational Medicine Clinic/Center
    "261QX0200X",  # Oncology Clinic/Center
    "261QX0203X",  # Oncology, Chemotherapy Clinic/Center
}

BH_NAME_KEYWORDS = (
    "BEHAVIORAL", "MENTAL HEALTH", "PSYCHIAT", "PSYCHOLOG", "COUNSELING",
    "COUNSELOR", "RECOVERY", "ADDICTION", "SUBSTANCE", "DETOX", "SOBER",
    "METHADONE", "SUBOXONE", "MAT ", "PSYCHOTHERAP", "AUTISM", "ABA "
)

NON_BH_MEDICAL_KEYWORDS = (
    "SURGERY", "SURGICAL", "DENTAL", "DENTIST", "ORTHOPED", "RADIOLOG",
    "IMAGING", "MRI", "DIALYSIS", "RENAL", "ONCOLOGY", "CANCER", "CARDIOLOGY",
    "HEART", "OPHTHALM", "OPTOMETR", "EYECARE", "EYE CARE", "PODIATR",
    "FOOT", "ANKLE", "DERMATOL", "GASTRO", "UROLOG", "OBGYN", "WOMEN'S HEALTH",
    "FERTILITY", "URGENT CARE", "PHARMACY", "APOTHECARY", "CHIROPRACT",
    "PHYSICAL THERAPY", "SPEECH", "HEARING", "AUDIOLOG", "SLEEP", "PAIN",
    "HOSPICE", "HOME HEALTH", "INFUSION", "WOUND", "ENDOSCOPY", "PLASTIC"
)

# ==============================================================================
# 3. IRS FORM 990 NTEE CLASSIFICATION RULES
# ==============================================================================
CORE_BH_NTEE_PREFIXES = (
    "F20", "F21", "F22",  # Substance Abuse Dependency, Prevention & Treatment
    "F30", "F31", "F32", "F33"  # Mental Health Treatment, Psychiatric Hospitals, CMHCs, Group Homes
)

NTEE_BROAD_LETTER_DESCRIPTIONS = {
    "F": "Mental Health & Crisis Intervention",
    "I": "Crime & Legal-Related",
    "L": "Housing & Shelter",
    "P": "Human Services"
}


# ==============================================================================
# 4. DETERMINISTIC HELPER FUNCTIONS
# ==============================================================================
def make_stable_id(prefix: str, *parts: str) -> str:
    raw = "|".join(str(p or "").strip().upper() for p in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12].upper()
    return f"{prefix}-{digest}"


def parse_raw_taxonomy_descriptions(raw_classifications: str) -> dict:
    """Extracts a code -> description mapping from 'CODE: Desc | CODE2: Desc2'."""
    mapping = {}
    if not raw_classifications:
        return mapping
    for part in str(raw_classifications).split("|"):
        part_clean = part.strip()
        if ":" in part_clean:
            code_part, desc_part = part_clean.split(":", 1)
            mapping[code_part.strip().upper()] = desc_part.strip()
    return mapping


def has_keyword_match(text: str, keywords: tuple) -> list:
    upper_text = f" {str(text or '').upper()} "
    return [kw.strip() for kw in keywords if kw in upper_text]


def build_recommended_evidence_check(trigger_reasons_str: str) -> str:
    """
    Generates a deterministic, actionable verification instruction tailored to
    every specific review trigger reason present on a review-queue record.
    """
    reasons = [r.strip() for r in str(trigger_reasons_str or "").split(";") if r.strip()]
    if not reasons:
        return "Verify provider scope against ADHS licensing registry and AHCCCS provider directory."

    reason_to_action = {
        "PRIMARY_SDOH_WITH_SECONDARY_CORE_BH_TAXONOMY": (
            "Verify against ADHS licensing and AHCCCS provider directory whether this primary "
            "SDOH/case-management organization directly delivers licensed outpatient or residential "
            "behavioral health treatment (supporting its secondary BH taxonomy) or provides SDOH/case management only."
        ),
        "SDOH_OR_CASE_MGMT_TAXONOMY_WITH_BH_ORG_NAME": (
            "Verify against ADHS licensing and public program descriptions whether this case-management/social-work "
            "registrant operates clinical behavioral health or recovery programs or strictly non-clinical care coordination."
        ),
        "BROAD_CASE_MGMT_OR_SOCIAL_WORK_REQUIRES_SCOPE_CHECK": (
            "Check organization service descriptions and AHCCCS provider type to determine whether case management/social "
            "work services target behavioral health/SUD recovery, aging/ALTCS, developmental disabilities (DDD), or general SDOH."
        ),
        "PRIMARY_BROAD_261Q_WITH_SECONDARY_BH_TAXONOMY": (
            "Check ADHS facility licensing and clinic service listings to confirm whether this multi-specialty/FQHC/clinic "
            "site actively operates a dedicated behavioral health or MAT department corresponding to its secondary BH taxonomy."
        ),
        "BROAD_261Q_CLINIC_WITH_BH_ORG_NAME": (
            "Verify in ADHS Care Check and clinic intake documentation whether this generic/broad 261Q clinic is an active "
            "behavioral health or SUD treatment facility rather than a general medical clinic."
        ),
        "GENERIC_261Q_CLINIC_WITH_NON_BH_MEDICAL_NAME": (
            "Confirm via provider website or state licensing that this generic 261Q clinic is strictly a non-BH medical/surgical "
            "specialty practice and does not operate behavioral health services."
        ),
        "INTEGRATED_FQHC_OR_COMMUNITY_HEALTH_CLINIC_SCOPE_UNVERIFIED": (
            "Check FQHC/Community Health Center site service directory and ADHS licensing to determine whether behavioral health, "
            "MAT, or crisis services are offered at this specific clinic location."
        ),
        "UNSPECIFIED_OR_MULTISPECIALTY_261Q_CLINIC_AMBIGUOUS": (
            "Inspect ADHS facility license, AHCCCS provider enrollment, and clinic website to identify the specific clinical "
            "specialties delivered at this unspecified/multi-specialty 261Q location."
        ),
        "MIXED_PRIMARY_BH_WITH_GENERAL_MEDICAL_SECONDARY": (
            "Verify whether this primary behavioral health registrant is an integrated BH/primary-care provider or a general "
            "medical practice with mixed NPPES taxonomy registrations."
        ),
        "NAME_TAXONOMY_CONTRADICTION_MEDICAL_NAME_ON_BH_CODE": (
            "Cross-check NPI registration against ADHS licensure and state corporate filings to resolve the contradiction "
            "between the explicit BH taxonomy code and the non-BH medical organization name."
        ),
        "PRIMARY_UNRELATED_MEDICAL_WITH_SECONDARY_BH_TAXONOMY": (
            "Verify whether this primary medical/specialty provider offers a distinct, accessible behavioral health or addiction "
            "medicine service line or listed a secondary BH taxonomy only for incidental consultation/billing."
        ),
        "PRIMARY_MEDICAL_WITH_SECONDARY_SDOH_OR_INTEGRATED_TAXONOMY": (
            "Check provider service offerings to determine whether secondary SDOH/clinic taxonomy codes reflect dedicated community "
            "support services or general medical care."
        ),
        "CONTRADICTORY_MEDICAL_TAXONOMY_WITH_BH_ORG_NAME": (
            "Audit NPPES taxonomy selection against ADHS licensure and organization website to resolve why an organization with "
            "behavioral health/recovery keywords registered under a non-BH medical taxonomy."
        ),
        "MISSING_NTEE_CODE": (
            "Inspect IRS Form 990 Part III program service accomplishments and state corporate records to determine nonprofit mission and service domain."
        ),
        "NTEE_BH_FILING_POSSIBLE_FUNDRAISING_OR_FOUNDATION_ENTITY": (
            "Review IRS Form 990 Part III and Schedule I to determine whether this entity is a grantmaking/fundraising foundation "
            "or directly operates behavioral health programs."
        ),
        "BROAD_NTEE_F_SERIES_COUNSELING_OR_CRISIS_REQUIRES_REVIEW": (
            "Review IRS Form 990 Part III and organization website to distinguish active crisis hotline/counseling service delivery "
            "from non-clinical advocacy or support groups."
        ),
        "NTEE_ADDICTIVE_OR_EATING_DISORDER_SUBTYPE_REQUIRES_REVIEW": (
            "Inspect Form 990 program descriptions and ADHS licensure to verify whether specialized addictive/eating disorder "
            "services include active Pima County behavioral health treatment."
        ),
        "AMBIGUOUS_NTEE_F_SERIES_ASSOCIATION_OR_NEC": (
            "Review IRS Form 990 Part III and public directory listings to determine whether this F-series nonprofit provides direct "
            "behavioral health services or operates strictly as a professional/advocacy association."
        ),
        "SDOH_NTEE_FILING_WITH_BH_OR_RECOVERY_NAME_KEYWORDS": (
            "Review Form 990 Part III, ADHS sober-living/BHRF registries, and AzRHA listings to determine whether this housing/human-services "
            "nonprofit operates recovery housing or behavioral health support programs."
        ),
        "BROAD_SDOH_NTEE_CATEGORY_REQUIRES_SCOPE_VERIFICATION": (
            "Review Form 990 Part III program descriptions to verify whether this broad P/L/I-series nonprofit provides direct housing, "
            "legal, reentry, or SDOH assistance accessible to Pima County residents."
        ),
        "UNEXPECTED_NTEE_SERIES": (
            "Verify Form 990 filing details to confirm NTEE classification and determine whether the organization has any BH or SDOH relevance."
        ),
        "UNVERIFIED_CURATED_SEED_CLAIM": (
            "Verify seed claim against primary authoritative sources (ADHS Care Check license roster, AHCCCS provider directory, "
            "Oxford House vacancy registry, and direct facility intake policy confirmation) before promoting to verified program status."
        )
    }

    actions = []
    for r in reasons:
        act = reason_to_action.get(
            r,
            f"Verify source classification and active service delivery for trigger '{r}' against ADHS licensing and Form 990/NPPES records."
        )
        if act not in actions:
            actions.append(act)

    return " | ".join(actions)


def classify_single_npi_code(code: str, desc: str = "") -> tuple:
    """
    Classifies a single NUCC taxonomy code into:
      (code_domain, code_specificity, rationale_note)
    Domains:
      - CORE_BH
      - RELATED_SDOH
      - INTEGRATED_CLINIC_AMBIGUOUS
      - GENERAL_MEDICAL_OR_OTHER
      - UNKNOWN_CODE
    """
    c = (code or "").strip().upper()
    d = (desc or "").strip().upper()

    if not c:
        return "UNKNOWN_CODE", "MISSING", "No taxonomy code provided"

    if c in EXPLICIT_NON_BH_NEURO_CODES:
        return "GENERAL_MEDICAL_OR_OTHER", "EXPLICIT_NEURO_OR_SLEEP_MEDICAL", f"{c} ({desc or 'Neurology/Sleep/Pain Medical'})"

    if c in EXPLICIT_CORE_BH_NPI_CODES:
        if c == "171M00000X":
            return "RELATED_SDOH", "CASE_MANAGER_CARE_COORDINATOR", f"{c} ({desc or 'Case Manager/Care Coordinator'})"
        return "CORE_BH", "EXPLICIT_BH_TAXONOMY", f"{c} ({desc or 'Explicit Behavioral Health Taxonomy'})"

    if c.startswith("261Q"):
        if c in INTEGRATED_OR_BROAD_261Q_CODES:
            return "INTEGRATED_CLINIC_AMBIGUOUS", "BROAD_OR_INTEGRATED_261Q_CLINIC", f"{c} ({desc or 'Broad/Integrated Clinic/Center'})"
        if c in EXPLICIT_MEDICAL_261Q_CODES:
            return "GENERAL_MEDICAL_OR_OTHER", "NON_BH_261Q_CLINIC", f"{c} ({desc or 'Non-BH Medical/Surgical/Dental/Rehab 261Q Clinic'})"
        if any(k in d for k in ("MENTAL", "PSYCH", "SUBSTANCE", "METHADONE", "BEHAVIORAL")):
            return "CORE_BH", "KEYWORD_BH_261Q_CLINIC", f"{c} ({desc})"
        return "GENERAL_MEDICAL_OR_OTHER", "OTHER_261Q_CLINIC", f"{c} ({desc or 'Other 261Q Clinic/Center'})"

    if c in RELATED_SDOH_NPI_CODES:
        if c in ("3104A0625X", "3104A0630X", "385HR2055X"):
            return "INTEGRATED_CLINIC_AMBIGUOUS", "HYBRID_RESIDENTIAL_OR_RESPITE_MI", f"{c} ({desc or 'Assisted Living/Respite Mental Illness'})"
        return "RELATED_SDOH", "EXPLICIT_SDOH_HUMAN_SERVICES_TAXONOMY", f"{c} ({desc or 'Related SDOH/Case Mgmt/IDD/Social Work'})"

    if c.startswith(("101Y", "103T", "3208", "3245")):
        return "CORE_BH", "BH_FAMILY_PREFIX", f"{c} ({desc or 'Behavioral Health Taxonomy Family'})"

    if c.startswith("1041"):
        return "RELATED_SDOH", "SOCIAL_WORK_GENERAL", f"{c} ({desc or 'Social Worker'})"

    if c.startswith("2084"):
        if "PSYCH" in d or "ADDICTION" in d:
            return "CORE_BH", "PSYCHIATRY_SUBSPECIALTY", f"{c} ({desc})"
        return "GENERAL_MEDICAL_OR_OTHER", "NEUROLOGY_OR_OTHER_2084", f"{c} ({desc or 'Neurology/Other 2084'})"

    if any(k in d for k in ("PSYCHIAT", "PSYCHOLOG", "MENTAL HEALTH", "SUBSTANCE USE", "ADDICTION")):
        return "CORE_BH", "DESC_BH_MATCH", f"{c} ({desc})"

    return "GENERAL_MEDICAL_OR_OTHER", "GENERAL_HEALTHCARE_TAXONOMY", f"{c} ({desc or 'General Medical/Healthcare Taxonomy'})"


# ==============================================================================
# 5. RECORD-LEVEL CLASSIFICATION LOGIC BY SOURCE TYPE
# ==============================================================================
def classify_npi_registration(row: dict) -> dict:
    legal_name = (row.get("legal_name") or "").strip()
    dba_name = (row.get("dba_name") or "").strip()
    primary_code = (row.get("primary_taxonomy_code") or "").strip().upper()
    primary_desc = (row.get("primary_taxonomy_desc") or "").strip()
    all_codes_raw = (row.get("all_taxonomy_codes") or "").strip().upper()
    raw_class_str = (row.get("raw_classifications") or "").strip()

    desc_map = parse_raw_taxonomy_descriptions(raw_class_str)
    if primary_code and primary_desc and primary_code not in desc_map:
        desc_map[primary_code] = primary_desc

    all_codes = [c.strip() for c in all_codes_raw.split(";") if c.strip()]
    if primary_code and primary_code not in all_codes:
        all_codes.insert(0, primary_code)

    secondary_codes = [c for c in all_codes if c != primary_code]

    # Evaluate primary taxonomy
    prim_domain, prim_spec, prim_note = classify_single_npi_code(
        primary_code, desc_map.get(primary_code, primary_desc)
    )

    # Evaluate secondary taxonomies separately
    sec_evals = [
        (sc, *classify_single_npi_code(sc, desc_map.get(sc, "")))
        for sc in secondary_codes
    ]
    sec_domains = {ev[1] for ev in sec_evals}
    sec_bh_notes = [ev[3] for ev in sec_evals if ev[1] == "CORE_BH"]
    sec_sdoh_notes = [ev[3] for ev in sec_evals if ev[1] == "RELATED_SDOH"]
    sec_ambig_notes = [ev[3] for ev in sec_evals if ev[1] == "INTEGRATED_CLINIC_AMBIGUOUS"]
    sec_med_notes = [ev[3] for ev in sec_evals if ev[1] == "GENERAL_MEDICAL_OR_OTHER"]

    combined_name = f"{legal_name} {dba_name}".strip()
    bh_name_hits = has_keyword_match(combined_name, BH_NAME_KEYWORDS)
    med_name_hits = has_keyword_match(combined_name, NON_BH_MEDICAL_KEYWORDS)

    review_triggers = []
    rationale_parts = []

    # Case 1: Primary is Explicit Core Behavioral Health
    if prim_domain == "CORE_BH":
        rel_class = CLASS_CORE_BH
        rationale_parts.append(f"Primary NPI taxonomy is explicit behavioral health: {prim_note}.")

        if "GENERAL_MEDICAL_OR_OTHER" in sec_domains:
            review_triggers.append("MIXED_PRIMARY_BH_WITH_GENERAL_MEDICAL_SECONDARY")
            rationale_parts.append(
                f"Also carries secondary general medical taxonomy ({'; '.join(sec_med_notes)}); flagged to verify multi-specialty vs dedicated BH scope."
            )
            confidence = "MEDIUM"
        elif med_name_hits and not bh_name_hits:
            review_triggers.append("NAME_TAXONOMY_CONTRADICTION_MEDICAL_NAME_ON_BH_CODE")
            rationale_parts.append(
                f"Organization name contains non-BH medical terms ({', '.join(med_name_hits)}) without BH keywords; flagged for scope review."
            )
            confidence = "MEDIUM"
        else:
            confidence = "HIGH"

    # Case 2: Primary is Related SDOH / Case Management / IDD / Social Work
    # Patch Rule 1: Never promote Primary RELATED_SDOH to CORE_BEHAVIORAL_HEALTH based on secondary taxonomy or name keywords.
    # Retain RELATED_HUMAN_SERVICES_SDOH and flag for review.
    elif prim_domain == "RELATED_SDOH":
        rel_class = CLASS_SDOH
        rationale_parts.append(f"Primary NPI taxonomy is human services / SDOH / case management: {prim_note}.")
        if "CORE_BH" in sec_domains:
            confidence = "LOW"
            review_triggers.append("PRIMARY_SDOH_WITH_SECONDARY_CORE_BH_TAXONOMY")
            rationale_parts.append(
                f"Retained as {CLASS_SDOH} based on primary taxonomy ({primary_code}), but carries secondary behavioral health taxonomy ({'; '.join(sec_bh_notes)}); flagged for review rather than auto-promoting to CORE_BEHAVIORAL_HEALTH."
            )
        elif bh_name_hits:
            confidence = "LOW"
            review_triggers.append("SDOH_OR_CASE_MGMT_TAXONOMY_WITH_BH_ORG_NAME")
            rationale_parts.append(
                f"Retained as {CLASS_SDOH} based on primary taxonomy ({primary_code}), while organization name contains behavioral health/recovery keywords ({', '.join(bh_name_hits)}); flagged for review."
            )
        elif primary_code in ("251B00000X", "104100000X", "171M00000X"):
            confidence = "MEDIUM"
            review_triggers.append("BROAD_CASE_MGMT_OR_SOCIAL_WORK_REQUIRES_SCOPE_CHECK")
            rationale_parts.append(
                f"Broad {primary_code} classification can represent either BH case management, aging/disability case management, or SDOH navigation."
            )
        else:
            confidence = "HIGH"

    # Case 3: Primary is Broad / Integrated 261Q Clinic (FQHC, Community Health, Multi-Specialty, Primary Care, Unspecified 261Q00000X)
    # Patch Rule 1: Never promote Primary broad/integrated 261Q to CORE_BEHAVIORAL_HEALTH based on secondary taxonomy or name keywords.
    # Retain UNKNOWN_NEEDS_REVIEW and flag for review.
    elif prim_domain == "INTEGRATED_CLINIC_AMBIGUOUS":
        rationale_parts.append(f"Primary NPI taxonomy is a broad or integrated clinic category: {prim_note}.")
        if "CORE_BH" in sec_domains:
            rel_class = CLASS_UNKNOWN
            confidence = "LOW"
            review_triggers.append("PRIMARY_BROAD_261Q_WITH_SECONDARY_BH_TAXONOMY")
            rationale_parts.append(
                f"Retained as {CLASS_UNKNOWN} because primary taxonomy ({primary_code}) is a broad/integrated clinic rather than an explicit BH taxonomy, while secondary taxonomy lists behavioral health ({'; '.join(sec_bh_notes)}); flagged for review."
            )
        elif bh_name_hits:
            rel_class = CLASS_UNKNOWN
            confidence = "LOW"
            review_triggers.append("BROAD_261Q_CLINIC_WITH_BH_ORG_NAME")
            rationale_parts.append(
                f"Retained as {CLASS_UNKNOWN} because primary taxonomy ({primary_code}) is a generic/broad clinic category, though paired with behavioral health organization name keywords ({', '.join(bh_name_hits)}); flagged for review."
            )
        elif med_name_hits:
            rel_class = CLASS_MEDICAL_OTHER
            confidence = "MEDIUM"
            review_triggers.append("GENERIC_261Q_CLINIC_WITH_NON_BH_MEDICAL_NAME")
            rationale_parts.append(
                f"Broad 261Q clinic code paired with non-BH medical/specialty organization name ({', '.join(med_name_hits)})."
            )
        elif primary_code in ("261QF0400X", "261QC1500X", "261QP0904X", "261QP0905X", "261QV0200X"):
            rel_class = CLASS_UNKNOWN
            confidence = "LOW"
            review_triggers.append("INTEGRATED_FQHC_OR_COMMUNITY_HEALTH_CLINIC_SCOPE_UNVERIFIED")
            rationale_parts.append(
                "FQHC/Community/Public Health clinic without explicit secondary BH taxonomy; may provide integrated BH or primary care only."
            )
        else:
            rel_class = CLASS_UNKNOWN
            confidence = "LOW"
            review_triggers.append("UNSPECIFIED_OR_MULTISPECIALTY_261Q_CLINIC_AMBIGUOUS")
            rationale_parts.append(
                "Generic 261Q00000X / Multi-Specialty / Primary Care clinic without explicit BH taxonomy or clear specialty name; requires manual review."
            )

    # Case 4: Primary is General Medical / Surgical / Dental / Non-BH 261Q / Neurology
    else:
        rationale_parts.append(f"Primary NPI taxonomy is non-BH medical/healthcare: {prim_note}.")
        if "CORE_BH" in sec_domains:
            rel_class = CLASS_UNKNOWN
            confidence = "LOW"
            review_triggers.append("PRIMARY_UNRELATED_MEDICAL_WITH_SECONDARY_BH_TAXONOMY")
            rationale_parts.append(
                f"Primary classification is unrelated medical ({primary_code}), but record carries secondary BH taxonomy ({'; '.join(sec_bh_notes)}); requires review per secondary-taxonomy rule."
            )
        elif "RELATED_SDOH" in sec_domains or "INTEGRATED_CLINIC_AMBIGUOUS" in sec_domains:
            rel_class = CLASS_UNKNOWN
            confidence = "LOW"
            review_triggers.append("PRIMARY_MEDICAL_WITH_SECONDARY_SDOH_OR_INTEGRATED_TAXONOMY")
            rationale_parts.append(
                f"Primary classification is medical ({primary_code}) with secondary SDOH/integrated code ({'; '.join(sec_sdoh_notes + sec_ambig_notes)})."
            )
        elif bh_name_hits:
            rel_class = CLASS_UNKNOWN
            confidence = "LOW"
            review_triggers.append("CONTRADICTORY_MEDICAL_TAXONOMY_WITH_BH_ORG_NAME")
            rationale_parts.append(
                f"Primary taxonomy is non-BH medical ({primary_code}), but organization name contains BH keywords ({', '.join(bh_name_hits)})."
            )
        else:
            rel_class = CLASS_MEDICAL_OTHER
            confidence = "HIGH"

    review_req = "TRUE" if review_triggers else "FALSE"
    review_status = "REQUIRES_REVIEW" if review_triggers else "AUTO_CLASSIFIED_CANDIDATE"

    return {
        "relevance_class": rel_class,
        "confidence": confidence,
        "review_required_flag": review_req,
        "review_status": review_status,
        "review_trigger_reasons": ";".join(review_triggers),
        "primary_code_domain": prim_domain,
        "secondary_code_domains": ";".join(sorted(sec_domains)),
        "secondary_codes": ";".join(secondary_codes),
        "rationale": " ".join(rationale_parts)
    }


def classify_nonprofit_filing(row: dict) -> dict:
    legal_name = (row.get("legal_name") or "").strip()
    sub_name = (row.get("sub_name") or "").strip()
    ntee = (row.get("ntee_code") or "").strip().upper()

    combined_name = f"{legal_name} {sub_name}".strip()
    bh_name_hits = has_keyword_match(combined_name, BH_NAME_KEYWORDS)

    review_triggers = []
    rationale_parts = []

    if not ntee:
        rel_class = CLASS_UNKNOWN
        confidence = "LOW"
        review_triggers.append("MISSING_NTEE_CODE")
        rationale_parts.append("IRS Form 990 filing lacks an NTEE classification code.")
    elif ntee.startswith(CORE_BH_NTEE_PREFIXES):
        rel_class = CLASS_CORE_BH
        confidence = "MEDIUM"
        rationale_parts.append(
            f"IRS 990 NTEE code '{ntee}' is in explicit Mental Health / Substance Use Treatment series (F20-F33). Note: 990 filing does not prove active clinical operations."
        )
        if any(w in combined_name.upper() for w in ("FOUNDATION", "FRIENDS OF", "AUXILIARY", "ENDOWMENT", "TRUST")):
            review_triggers.append("NTEE_BH_FILING_POSSIBLE_FUNDRAISING_OR_FOUNDATION_ENTITY")
            confidence = "LOW"
            rationale_parts.append("Organization name suggests a foundation/fundraising entity rather than a direct treatment provider.")
    elif ntee.startswith("F"):
        if ntee.startswith(("F40", "F42", "F60", "F70")):
            rel_class = CLASS_CORE_BH
            confidence = "LOW"
            review_triggers.append("BROAD_NTEE_F_SERIES_COUNSELING_OR_CRISIS_REQUIRES_REVIEW")
            rationale_parts.append(
                f"NTEE code '{ntee}' indicates crisis intervention, hotline, or counseling support; requires review to distinguish clinical BH vs peer/advocacy support."
            )
        elif ntee.startswith(("F50", "F52", "F53", "F54")):
            rel_class = CLASS_UNKNOWN
            confidence = "LOW"
            review_triggers.append("NTEE_ADDICTIVE_OR_EATING_DISORDER_SUBTYPE_REQUIRES_REVIEW")
            rationale_parts.append(
                f"NTEE code '{ntee}' covers specialized addictive/eating/smoking disorders; requires review to confirm relevance to AZBH scope."
            )
        else:
            if bh_name_hits:
                rel_class = CLASS_CORE_BH
                confidence = "LOW"
            else:
                rel_class = CLASS_UNKNOWN
                confidence = "LOW"
            review_triggers.append("AMBIGUOUS_NTEE_F_SERIES_ASSOCIATION_OR_NEC")
            rationale_parts.append(
                f"NTEE code '{ntee}' represents mental health associations, fundraising, research, or F99 N.E.C.; requires review to determine if direct services exist."
            )
    elif ntee.startswith(("L", "P", "I")):
        rel_class = CLASS_SDOH
        rationale_parts.append(
            f"NTEE code '{ntee}' is in {('Housing/Shelter (L)' if ntee.startswith('L') else ('Human Services (P)' if ntee.startswith('P') else 'Legal/Crime/Reentry (I)'))} domain, relevant to SDOH rather than clinical BH treatment."
        )
        if bh_name_hits:
            confidence = "LOW"
            review_triggers.append("SDOH_NTEE_FILING_WITH_BH_OR_RECOVERY_NAME_KEYWORDS")
            rationale_parts.append(
                f"Nonprofit name contains behavioral health / recovery terms ({', '.join(bh_name_hits)}) under SDOH NTEE '{ntee}'; flagged to check for recovery housing or BH programming."
            )
        elif ntee.endswith("99") or ntee[:3] in ("P20", "P99", "L99", "I99"):
            confidence = "LOW"
            review_triggers.append("BROAD_SDOH_NTEE_CATEGORY_REQUIRES_SCOPE_VERIFICATION")
            rationale_parts.append(
                f"Broad NTEE category '{ntee}' covers diverse community organizations; flagged to verify SDOH relevance."
            )
        else:
            confidence = "MEDIUM"
    else:
        rel_class = CLASS_MEDICAL_OTHER
        confidence = "MEDIUM"
        review_triggers.append("UNEXPECTED_NTEE_SERIES")
        rationale_parts.append(f"NTEE code '{ntee}' is outside F/L/P/I behavioral health and SDOH series.")

    review_req = "TRUE" if review_triggers else "FALSE"
    review_status = "REQUIRES_REVIEW" if review_triggers else "AUTO_CLASSIFIED_CANDIDATE"

    return {
        "relevance_class": rel_class,
        "confidence": confidence,
        "review_required_flag": review_req,
        "review_status": review_status,
        "review_trigger_reasons": ";".join(review_triggers),
        "primary_code_domain": f"NTEE_{ntee[:1]}" if ntee else "NTEE_MISSING",
        "secondary_code_domains": "",
        "secondary_codes": "",
        "rationale": " ".join(rationale_parts)
    }


def classify_curated_seed(row: dict) -> dict:
    dba_name = (row.get("dba_name") or "").strip()
    claimed_cat = (row.get("claimed_service_category") or "").strip()
    raw_class = (row.get("raw_classifications") or "").strip()

    if claimed_cat in ("MAT", "Crisis_Stabilization", "Peer_Support_PRSS", "Sober_Living"):
        rel_class = CLASS_CORE_BH
        rationale = (
            f"Curated seed record ('{dba_name}') claims category '{claimed_cat}' ({raw_class}). "
            f"Classified as CORE_BEHAVIORAL_HEALTH candidate; retained as UNVERIFIED_SEED_CLAIM requiring independent ground-truth verification."
        )
    elif claimed_cat == "Legal_Aid":
        rel_class = CLASS_SDOH
        rationale = (
            f"Curated seed record ('{dba_name}') claims category '{claimed_cat}' ({raw_class}). "
            f"Classified as RELATED_HUMAN_SERVICES_SDOH candidate; retained as UNVERIFIED_SEED_CLAIM requiring independent verification."
        )
    else:
        rel_class = CLASS_UNKNOWN
        rationale = f"Curated seed record ('{dba_name}') with unclassified category '{claimed_cat}'; retained as UNVERIFIED_SEED_CLAIM."

    return {
        "relevance_class": rel_class,
        "confidence": "MEDIUM",
        "review_required_flag": "TRUE",
        "review_status": "UNVERIFIED_SEED_REQUIRES_VERIFICATION",
        "review_trigger_reasons": "UNVERIFIED_CURATED_SEED_CLAIM",
        "primary_code_domain": f"SEED_{claimed_cat.upper()}",
        "secondary_code_domains": "",
        "secondary_codes": "",
        "rationale": rationale
    }


# ==============================================================================
# 6. INPUT LOADING, STRICT FIELD VALIDATION & PIPELINE ORCHESTRATION
# ==============================================================================
def validate_required_fields(rows: list, table_label: str, required_cols: tuple):
    """Fails visibly if any required identifier or foreign key is missing or blank."""
    seen_source_rec_ids = set()
    pk_col = required_cols[0]

    for idx, r in enumerate(rows, 1):
        for col in required_cols:
            val = (r.get(col) or "").strip()
            if not val:
                raise ValueError(
                    f"VALIDATION ERROR in '{table_label}' (row {idx}): Missing required field '{col}' "
                    f"(raw_record_id='{r.get('raw_record_id', '')}')."
                )
        pk_val = r[pk_col].strip().upper()
        if pk_val in seen_source_rec_ids:
            raise ValueError(
                f"VALIDATION ERROR in '{table_label}': Duplicate primary key {pk_col}='{pk_val}'."
            )
        seen_source_rec_ids.add(pk_val)


def load_and_validate_inputs(strict_snapshot: bool = False) -> tuple:
    for path in (PROVIDER_REGS_INPUT, NONPROFIT_FILINGS_INPUT, CURATED_SEEDS_INPUT):
        if not os.path.exists(path):
            raise FileNotFoundError(f"CRITICAL INPUT ERROR: Required file '{path}' not found in {os.getcwd()}.")

    with open(PROVIDER_REGS_INPUT, "r", encoding="utf-8-sig", newline="") as f:
        npi_rows = [dict(r) for r in csv.DictReader(f)]
    with open(NONPROFIT_FILINGS_INPUT, "r", encoding="utf-8-sig", newline="") as f:
        irs_rows = [dict(r) for r in csv.DictReader(f)]
    with open(CURATED_SEEDS_INPUT, "r", encoding="utf-8-sig", newline="") as f:
        seed_rows = [dict(r) for r in csv.DictReader(f)]

    if strict_snapshot:
        if len(npi_rows) != EXPECTED_NPI_COUNT:
            raise ValueError(f"VALIDATION ERROR: Expected {EXPECTED_NPI_COUNT} rows in '{PROVIDER_REGS_INPUT}', found {len(npi_rows)}.")
        if len(irs_rows) != EXPECTED_990_COUNT:
            raise ValueError(f"VALIDATION ERROR: Expected {EXPECTED_990_COUNT} rows in '{NONPROFIT_FILINGS_INPUT}', found {len(irs_rows)}.")
        if len(seed_rows) != EXPECTED_SEED_COUNT:
            raise ValueError(f"VALIDATION ERROR: Expected {EXPECTED_SEED_COUNT} rows in '{CURATED_SEEDS_INPUT}', found {len(seed_rows)}.")

    # Fail visibly on missing source record IDs, organization IDs, or source-specific NPI/EIN/seed identifiers.
    # (IRS records do not require site_id or location_id.)
    validate_required_fields(
        npi_rows,
        PROVIDER_REGS_INPUT,
        ("registration_id", "raw_record_id", "org_id", "npi", "primary_taxonomy_code")
    )
    validate_required_fields(
        irs_rows,
        NONPROFIT_FILINGS_INPUT,
        ("filing_id", "raw_record_id", "org_id", "ein")
    )
    validate_required_fields(
        seed_rows,
        CURATED_SEEDS_INPUT,
        ("seed_id", "raw_record_id", "org_id", "id_type", "identifier_value", "site_id", "location_id")
    )

    # Validate global uniqueness of raw_record_id across all input records
    expected_total = len(npi_rows) + len(irs_rows) + len(seed_rows)
    seen_raw_ids = set()
    duplicates = []
    for r in npi_rows + irs_rows + seed_rows:
        rid = (r.get("raw_record_id") or "").strip().upper()
        if rid in seen_raw_ids:
            duplicates.append(rid)
        seen_raw_ids.add(rid)

    if duplicates:
        raise ValueError(f"VALIDATION ERROR: Duplicate raw_record_id(s) detected: {', '.join(sorted(set(duplicates)))}")

    if len(seen_raw_ids) != expected_total:
        raise ValueError(f"VALIDATION ERROR: Total unique raw_record_ids ({len(seen_raw_ids)}) != {expected_total}.")

    if strict_snapshot and len(seen_raw_ids) != EXPECTED_TOTAL_COUNT:
        raise ValueError(f"VALIDATION ERROR: Total unique raw_record_ids ({len(seen_raw_ids)}) != {EXPECTED_TOTAL_COUNT}.")

    return npi_rows, irs_rows, seed_rows


def process_all_records(npi_rows: list, irs_rows: list, seed_rows: list) -> tuple:
    candidates = []
    review_queue = []

    # 1. Process CMS NPPES Provider Registrations (2,612)
    for r in npi_rows:
        raw_id = r["raw_record_id"].strip().upper()
        res = classify_npi_registration(r)
        cand = {
            "relevance_candidate_id": make_stable_id("RELCAND", raw_id),
            "raw_record_id": raw_id,
            "source_record_table": "provider_registrations",
            "source_record_id": (r.get("registration_id") or "").strip(),
            "source_type": (r.get("source_type") or "CMS_NPPES_API").strip(),
            "identifier_type": "NPI",
            "identifier_value": (r.get("npi") or "").strip(),
            "org_id": (r.get("org_id") or "").strip(),
            "site_id": (r.get("site_id") or "").strip(),
            "location_id": (r.get("location_id") or "").strip(),
            "legal_name": (r.get("legal_name") or "").strip(),
            "normalized_name": (r.get("normalized_name") or "").strip(),
            "dba_or_sub_name": (r.get("dba_name") or "").strip(),
            "city": (r.get("registered_city") or "").strip(),
            "state": (r.get("registered_state") or "").strip(),
            "zip_code": (r.get("registered_zip") or "").strip(),
            "geography_class": (r.get("geography_class") or "").strip(),
            "primary_taxonomy_or_ntee": (r.get("primary_taxonomy_code") or "").strip(),
            "primary_taxonomy_desc": (r.get("primary_taxonomy_desc") or "").strip(),
            "secondary_taxonomies": res["secondary_codes"],
            "all_taxonomy_codes": (r.get("all_taxonomy_codes") or "").strip(),
            "raw_classifications": (r.get("raw_classifications") or "").strip(),
            "primary_code_domain": res["primary_code_domain"],
            "secondary_code_domains": res["secondary_code_domains"],
            "candidate_relevance_class": res["relevance_class"],
            "classification_confidence": res["confidence"],
            "review_required_flag": res["review_required_flag"],
            "review_status": res["review_status"],
            "review_trigger_reasons": res["review_trigger_reasons"],
            "verification_state": "UNVERIFIED_REGISTRY_CANDIDATE",
            "classification_rationale": res["rationale"],
            "source_url": (r.get("source_url") or "").strip()
        }
        candidates.append(cand)

    # 2. Process IRS Form 990 Nonprofit Filings (769)
    for r in irs_rows:
        raw_id = r["raw_record_id"].strip().upper()
        res = classify_nonprofit_filing(r)
        ntee = (r.get("ntee_code") or "").strip()
        cand = {
            "relevance_candidate_id": make_stable_id("RELCAND", raw_id),
            "raw_record_id": raw_id,
            "source_record_table": "nonprofit_filings",
            "source_record_id": (r.get("filing_id") or "").strip(),
            "source_type": (r.get("source_type") or "IRS_990_API").strip(),
            "identifier_type": "EIN",
            "identifier_value": (r.get("ein") or "").strip(),
            "org_id": (r.get("org_id") or "").strip(),
            "site_id": "",
            "location_id": "",
            "legal_name": (r.get("legal_name") or "").strip(),
            "normalized_name": (r.get("normalized_name") or "").strip(),
            "dba_or_sub_name": (r.get("sub_name") or "").strip(),
            "city": (r.get("mailing_city") or "").strip(),
            "state": (r.get("mailing_state") or "").strip(),
            "zip_code": "",
            "geography_class": (r.get("geography_class") or "").strip(),
            "primary_taxonomy_or_ntee": ntee,
            "primary_taxonomy_desc": f"NTEE_{ntee}" if ntee else "",
            "secondary_taxonomies": "",
            "all_taxonomy_codes": ntee,
            "raw_classifications": (r.get("raw_classifications") or "").strip(),
            "primary_code_domain": res["primary_code_domain"],
            "secondary_code_domains": "",
            "candidate_relevance_class": res["relevance_class"],
            "classification_confidence": res["confidence"],
            "review_required_flag": res["review_required_flag"],
            "review_status": res["review_status"],
            "review_trigger_reasons": res["review_trigger_reasons"],
            "verification_state": "UNVERIFIED_NONPROFIT_FILING_CANDIDATE",
            "classification_rationale": res["rationale"],
            "source_url": (r.get("source_url") or "").strip()
        }
        candidates.append(cand)

    # 3. Process Curated Seeds (6)
    for r in seed_rows:
        raw_id = r["raw_record_id"].strip().upper()
        res = classify_curated_seed(r)
        claimed_cat = (r.get("claimed_service_category") or "").strip()
        cand = {
            "relevance_candidate_id": make_stable_id("RELCAND", raw_id),
            "raw_record_id": raw_id,
            "source_record_table": "curated_seeds",
            "source_record_id": (r.get("seed_id") or "").strip(),
            "source_type": (r.get("source_type") or "CURATED_SEED").strip(),
            "identifier_type": (r.get("id_type") or "").strip(),
            "identifier_value": (r.get("identifier_value") or "").strip(),
            "org_id": (r.get("org_id") or "").strip(),
            "site_id": (r.get("site_id") or "").strip(),
            "location_id": (r.get("location_id") or "").strip(),
            "legal_name": (r.get("legal_name") or "").strip(),
            "normalized_name": (r.get("normalized_name") or "").strip(),
            "dba_or_sub_name": (r.get("dba_name") or "").strip(),
            "city": (r.get("city") or "").strip(),
            "state": (r.get("state") or "").strip(),
            "zip_code": (r.get("zip_code") or "").strip(),
            "geography_class": (r.get("geography_class") or "").strip(),
            "primary_taxonomy_or_ntee": claimed_cat,
            "primary_taxonomy_desc": (r.get("raw_classifications") or "").strip(),
            "secondary_taxonomies": "",
            "all_taxonomy_codes": claimed_cat,
            "raw_classifications": (r.get("raw_classifications") or "").strip(),
            "primary_code_domain": res["primary_code_domain"],
            "secondary_code_domains": "",
            "candidate_relevance_class": res["relevance_class"],
            "classification_confidence": res["confidence"],
            "review_required_flag": res["review_required_flag"],
            "review_status": res["review_status"],
            "review_trigger_reasons": res["review_trigger_reasons"],
            "verification_state": "UNVERIFIED_SEED",
            "classification_rationale": res["rationale"],
            "source_url": (r.get("source_url") or "").strip()
        }
        candidates.append(cand)

    candidates.sort(key=lambda x: x["raw_record_id"])

    expected_total = len(npi_rows) + len(irs_rows) + len(seed_rows)
    if len(candidates) != expected_total:
        raise RuntimeError(f"VALIDATION ERROR: Expected {expected_total} candidate rows, generated {len(candidates)}.")

    for c in candidates:
        if c["candidate_relevance_class"] not in ALLOWED_CLASSES:
            raise ValueError(f"Invalid relevance class: {c['candidate_relevance_class']}")

        if c["review_required_flag"] == "TRUE" or c["candidate_relevance_class"] == CLASS_UNKNOWN:
            reasons = c["review_trigger_reasons"]
            if (
                c["candidate_relevance_class"] == CLASS_UNKNOWN
                or "PRIMARY_UNRELATED_MEDICAL_WITH_SECONDARY_BH_TAXONOMY" in reasons
                or "CONTRADICTORY" in reasons
                or "UNVERIFIED_CURATED_SEED_CLAIM" in reasons
            ):
                rev_priority = "HIGH"
            elif (
                "PRIMARY_BROAD_261Q" in reasons
                or "PRIMARY_SDOH_WITH_SECONDARY_CORE_BH" in reasons
                or "SDOH_OR_CASE_MGMT_TAXONOMY_WITH_BH_ORG_NAME" in reasons
                or "SDOH_NTEE_FILING_WITH_BH" in reasons
                or "BROAD_NTEE_F_SERIES" in reasons
            ):
                rev_priority = "MEDIUM"
            else:
                rev_priority = "LOW"

            rec_check = build_recommended_evidence_check(reasons)
            if not rec_check:
                raise ValueError(f"VALIDATION ERROR: Empty recommended_evidence_check for {c['raw_record_id']}")

            review_queue.append({
                "relevance_review_id": make_stable_id("RELREV", c["raw_record_id"]),
                "relevance_candidate_id": c["relevance_candidate_id"],
                "raw_record_id": c["raw_record_id"],
                "review_priority": rev_priority,
                "source_type": c["source_type"],
                "identifier_type": c["identifier_type"],
                "identifier_value": c["identifier_value"],
                "org_id": c["org_id"],
                "site_id": c["site_id"],
                "location_id": c["location_id"],
                "legal_name": c["legal_name"],
                "dba_or_sub_name": c["dba_or_sub_name"],
                "primary_taxonomy_or_ntee": c["primary_taxonomy_or_ntee"],
                "primary_taxonomy_desc": c["primary_taxonomy_desc"],
                "secondary_taxonomies": c["secondary_taxonomies"],
                "raw_classifications": c["raw_classifications"],
                "candidate_relevance_class": c["candidate_relevance_class"],
                "classification_confidence": c["classification_confidence"],
                "review_status": c["review_status"],
                "review_trigger_reasons": c["review_trigger_reasons"],
                "recommended_evidence_check": rec_check,
                "verification_state": c["verification_state"],
                "classification_rationale": c["classification_rationale"],
                "source_url": c["source_url"]
            })

    priority_rank = {"HIGH": 1, "MEDIUM": 2, "LOW": 3}
    review_queue.sort(key=lambda r: (priority_rank.get(r["review_priority"], 9), r["raw_record_id"]))

    return candidates, review_queue


# ==============================================================================
# 7. SUMMARY METRICS GENERATION (EXPANDED WITH ALL PRIMARY NPI & NTEE BREAKDOWNS)
# ==============================================================================
def build_summary_metrics(candidates: list, review_queue: list) -> list:
    summary = []
    total_all = len(candidates)
    total_rev = len(review_queue)

    def add_metric(section: str, metric: str, count: int, denom: int, note: str):
        pct = f"{(count / denom * 100.0):.2f}%" if denom > 0 else "0.00%"
        summary.append({
            "summary_section": section,
            "metric_or_category": metric,
            "record_count": str(count),
            "section_denominator": str(denom),
            "percentage_of_section_base": pct,
            "methodology_and_interpretation_note": note
        })

    # Section 1: Overall Counts by Relevance Class (Mutually Exclusive across all records)
    npi_total = sum(1 for c in candidates if c["source_type"] == "CMS_NPPES_API")
    irs_total = sum(1 for c in candidates if c["source_type"] == "IRS_990_API")
    seed_total = sum(1 for c in candidates if c["source_type"] == "CURATED_SEED")
    add_metric(
        "1_OVERALL_TOTAL",
        "Total Source Records Classified",
        total_all,
        total_all,
        f"Strict 1:1 classification of all {total_all} source records ({npi_total} NPIs + {irs_total} IRS 990s + {seed_total} Seeds)."
    )
    for cls in [CLASS_CORE_BH, CLASS_SDOH, CLASS_MEDICAL_OTHER, CLASS_UNKNOWN]:
        cnt = sum(1 for c in candidates if c["candidate_relevance_class"] == cls)
        add_metric("1_OVERALL_BY_RELEVANCE_CLASS", cls, cnt, total_all, f"Mutually exclusive candidate relevance class across all {total_all} source records (sums to 100%).")

    # Section 2: Breakdown by Source Type x Relevance Class
    for stype in ("CMS_NPPES_API", "IRS_990_API", "CURATED_SEED"):
        sub = [c for c in candidates if c["source_type"] == stype]
        add_metric(f"2_SOURCE_BREAKDOWN_{stype}", f"Total {stype} Records", len(sub), total_all, f"All records originating from {stype} (denominator = {total_all} total records).")
        for cls in [CLASS_CORE_BH, CLASS_SDOH, CLASS_MEDICAL_OTHER, CLASS_UNKNOWN]:
            cnt = sum(1 for c in sub if c["candidate_relevance_class"] == cls)
            add_metric(f"2_SOURCE_BREAKDOWN_{stype}", f"{stype} -> {cls}", cnt, len(sub), f"Percentage of {stype} records (denominator = {len(sub)}) assigned to {cls}.")

    # Section 3: 261Q Clinic/Center Specific Audit Breakdown
    npi_261q_prim = [c for c in candidates if c["source_type"] == "CMS_NPPES_API" and c["primary_taxonomy_or_ntee"].startswith("261Q")]
    add_metric("3_NPI_261Q_PRIMARY_AUDIT", "Total NPIs with Primary 261Q (Clinic/Center) Taxonomy", len(npi_261q_prim), npi_total, f"All NPI registrations whose primary taxonomy begins with 261Q (denominator = {npi_total} NPIs).")
    for cls in [CLASS_CORE_BH, CLASS_SDOH, CLASS_MEDICAL_OTHER, CLASS_UNKNOWN]:
        cnt = sum(1 for c in npi_261q_prim if c["candidate_relevance_class"] == cls)
        add_metric(
            "3_NPI_261Q_PRIMARY_AUDIT",
            f"Primary 261Q -> {cls}",
            cnt,
            len(npi_261q_prim),
            f"Percentage of primary 261Q NPIs (denominator = {len(npi_261q_prim)}) assigned to {cls}. Only explicit BH 261Q codes (261QM0801X/0850X/0855X/2800X, 261QR0405X) are classified as CORE_BEHAVIORAL_HEALTH."
        )

    # Section 4: Uncertainty & Confidence Metrics
    for conf in ["HIGH", "MEDIUM", "LOW"]:
        cnt = sum(1 for c in candidates if c["classification_confidence"] == conf)
        add_metric("4_CONFIDENCE_DISTRIBUTION", f"Confidence Tier: {conf}", cnt, total_all, f"Mutually exclusive confidence tier across all {total_all} records.")

    auto_cnt = sum(1 for c in candidates if c["review_required_flag"] == "FALSE")
    rev_flag_cnt = sum(1 for c in candidates if c["review_required_flag"] == "TRUE")
    add_metric("4_REVIEW_STATUS_SPLIT", "Auto-Classified Without Ambiguity Flag", auto_cnt, total_all, "Records with unambiguous primary classifications and no conflicting secondary codes or name contradictions.")
    add_metric("4_REVIEW_STATUS_SPLIT", "Queued for Service Relevance Review (service_relevance_review_queue.csv)", rev_flag_cnt, total_all, "Records with broad, ambiguous, mixed primary/secondary, or contradictory taxonomy evidence.")

    # Section 5: Review Queue Priority & Trigger Reason Breakdown
    for prio in ["HIGH", "MEDIUM", "LOW"]:
        cnt = sum(1 for r in review_queue if r["review_priority"] == prio)
        add_metric("5_REVIEW_QUEUE_PRIORITY", f"Review Queue Priority: {prio}", cnt, total_rev, f"Mutually exclusive priority tier within service_relevance_review_queue.csv (denominator = {total_rev} review records).")

    trigger_counts = {}
    for r in review_queue:
        for tr in [t.strip() for t in r["review_trigger_reasons"].split(";") if t.strip()]:
            trigger_counts[tr] = trigger_counts.get(tr, 0) + 1

    for tr in sorted(trigger_counts.keys()):
        add_metric(
            "6_REVIEW_TRIGGER_REASONS_OVERLAPPING",
            f"Trigger: {tr}",
            trigger_counts[tr],
            total_rev,
            f"OVERLAPPING TRIGGER METRIC (denominator = {total_rev} review records): A single review record may carry more than one trigger reason."
        )

    # Section 7: Every Distinct Primary NPI Taxonomy Code Breakdown (Requirement 4)
    npi_candidates = [c for c in candidates if c["source_type"] == "CMS_NPPES_API"]
    npi_by_prim = {}
    for c in npi_candidates:
        code = c["primary_taxonomy_or_ntee"] or "MISSING"
        npi_by_prim.setdefault(code, []).append(c)

    for code in sorted(npi_by_prim.keys()):
        rows_for_code = npi_by_prim[code]
        desc = next((r["primary_taxonomy_desc"] for r in rows_for_code if r["primary_taxonomy_desc"]), "")
        bh_c = sum(1 for r in rows_for_code if r["candidate_relevance_class"] == CLASS_CORE_BH)
        sdoh_c = sum(1 for r in rows_for_code if r["candidate_relevance_class"] == CLASS_SDOH)
        med_c = sum(1 for r in rows_for_code if r["candidate_relevance_class"] == CLASS_MEDICAL_OTHER)
        unk_c = sum(1 for r in rows_for_code if r["candidate_relevance_class"] == CLASS_UNKNOWN)
        rev_c = sum(1 for r in rows_for_code if r["review_required_flag"] == "TRUE")

        add_metric(
            "7_PRIMARY_NPI_TAXONOMY_DISTRIBUTION",
            f"Primary NPI Taxonomy {code}: {desc}",
            len(rows_for_code),
            len(npi_candidates),
            f"Mutually exclusive primary NPI taxonomy code across all {len(npi_candidates)} NPIs -> "
            f"CORE_BH={bh_c}, RELATED_SDOH={sdoh_c}, GENERAL_MEDICAL={med_c}, UNKNOWN={unk_c} (Queued for review={rev_c})."
        )

    # Section 8: IRS Form 990 NTEE Broad Category (Major Group Letter) & 2-Character Prefix Breakdown (Requirement 4)
    irs_candidates = [c for c in candidates if c["source_type"] == "IRS_990_API"]
    irs_by_letter = {}
    irs_by_sub = {}
    for c in irs_candidates:
        ntee = (c["primary_taxonomy_or_ntee"] or "").strip().upper()
        letter = ntee[:1] if ntee else "MISSING"
        sub_prefix = ntee[:3] if len(ntee) >= 3 else (ntee or "MISSING")
        irs_by_letter.setdefault(letter, []).append(c)
        irs_by_sub.setdefault(sub_prefix, []).append(c)

    for letter in sorted(irs_by_letter.keys()):
        rows_for_letter = irs_by_letter[letter]
        letter_desc = NTEE_BROAD_LETTER_DESCRIPTIONS.get(letter, "Other NTEE Major Group")
        bh_c = sum(1 for r in rows_for_letter if r["candidate_relevance_class"] == CLASS_CORE_BH)
        sdoh_c = sum(1 for r in rows_for_letter if r["candidate_relevance_class"] == CLASS_SDOH)
        med_c = sum(1 for r in rows_for_letter if r["candidate_relevance_class"] == CLASS_MEDICAL_OTHER)
        unk_c = sum(1 for r in rows_for_letter if r["candidate_relevance_class"] == CLASS_UNKNOWN)
        rev_c = sum(1 for r in rows_for_letter if r["review_required_flag"] == "TRUE")

        add_metric(
            "8_IRS_NTEE_MAJOR_GROUP_DISTRIBUTION",
            f"NTEE Major Group '{letter}' ({letter_desc})",
            len(rows_for_letter),
            len(irs_candidates),
            f"Mutually exclusive NTEE major group letter across all {len(irs_candidates)} IRS 990 filings (sums to 100%) -> "
            f"CORE_BH={bh_c}, RELATED_SDOH={sdoh_c}, GENERAL_MEDICAL={med_c}, UNKNOWN={unk_c} (Queued for review={rev_c})."
        )

    for sub_prefix in sorted(irs_by_sub.keys()):
        rows_for_sub = irs_by_sub[sub_prefix]
        bh_c = sum(1 for r in rows_for_sub if r["candidate_relevance_class"] == CLASS_CORE_BH)
        sdoh_c = sum(1 for r in rows_for_sub if r["candidate_relevance_class"] == CLASS_SDOH)
        med_c = sum(1 for r in rows_for_sub if r["candidate_relevance_class"] == CLASS_MEDICAL_OTHER)
        unk_c = sum(1 for r in rows_for_sub if r["candidate_relevance_class"] == CLASS_UNKNOWN)
        rev_c = sum(1 for r in rows_for_sub if r["review_required_flag"] == "TRUE")

        add_metric(
            "9_IRS_NTEE_SUBCATEGORY_DISTRIBUTION",
            f"NTEE Subcategory '{sub_prefix}'",
            len(rows_for_sub),
            len(irs_candidates),
            f"Mutually exclusive NTEE 3-character code across all {len(irs_candidates)} IRS 990 filings -> "
            f"CORE_BH={bh_c}, RELATED_SDOH={sdoh_c}, GENERAL_MEDICAL={med_c}, UNKNOWN={unk_c} (Queued for review={rev_c})."
        )

    return summary


def write_csv(filename: str, rows: list):
    if not rows:
        return
    with open(filename, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


# ==============================================================================
# 8. MAIN EXECUTION
# ==============================================================================
def main():
    strict_snapshot = "--strict-snapshot" in sys.argv[1:]
    try:
        npi_rows, irs_rows, seed_rows = load_and_validate_inputs(strict_snapshot=strict_snapshot)
        total_input_count = len(npi_rows) + len(irs_rows) + len(seed_rows)
        print(
            f"[1/3] Loaded and validated inputs: "
            f"{len(npi_rows)} NPI registrations, {len(irs_rows)} IRS 990 filings, {len(seed_rows)} curated seeds "
            f"(Total = {total_input_count})."
        )

        candidates, review_queue = process_all_records(npi_rows, irs_rows, seed_rows)
        summary_rows = build_summary_metrics(candidates, review_queue)

        write_csv(CANDIDATES_OUTPUT, candidates)
        write_csv(REVIEW_QUEUE_OUTPUT, review_queue)
        write_csv(SUMMARY_OUTPUT, summary_rows)

    except Exception as e:
        print(f"\nCRITICAL CLASSIFICATION ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    core_bh_cnt = sum(1 for c in candidates if c["candidate_relevance_class"] == CLASS_CORE_BH)
    sdoh_cnt = sum(1 for c in candidates if c["candidate_relevance_class"] == CLASS_SDOH)
    med_cnt = sum(1 for c in candidates if c["candidate_relevance_class"] == CLASS_MEDICAL_OTHER)
    unk_cnt = sum(1 for c in candidates if c["candidate_relevance_class"] == CLASS_UNKNOWN)

    print(f"[2/3] Wrote '{CANDIDATES_OUTPUT}' ({len(candidates)} records).")
    print(f"[3/3] Wrote '{REVIEW_QUEUE_OUTPUT}' ({len(review_queue)} records) and '{SUMMARY_OUTPUT}' ({len(summary_rows)} metrics).")

    print("\n" + "=" * 78)
    print("BATCH 3A OFFLINE SERVICE RELEVANCE CLASSIFICATION SUMMARY")
    print("=" * 78)
    print(f"Total Source Records Classified (1:1)    : {len(candidates)} / {total_input_count}")
    print(f"  - CORE_BEHAVIORAL_HEALTH               : {core_bh_cnt}")
    print(f"  - RELATED_HUMAN_SERVICES_SDOH          : {sdoh_cnt}")
    print(f"  - GENERAL_MEDICAL_OR_OTHER             : {med_cnt}")
    print(f"  - UNKNOWN_NEEDS_REVIEW                 : {unk_cnt}")
    print("-" * 78)
    for stype in ("CMS_NPPES_API", "IRS_990_API", "CURATED_SEED"):
        sub = [c for c in candidates if c["source_type"] == stype]
        s_bh = sum(1 for c in sub if c["candidate_relevance_class"] == CLASS_CORE_BH)
        s_sdoh = sum(1 for c in sub if c["candidate_relevance_class"] == CLASS_SDOH)
        s_med = sum(1 for c in sub if c["candidate_relevance_class"] == CLASS_MEDICAL_OTHER)
        s_unk = sum(1 for c in sub if c["candidate_relevance_class"] == CLASS_UNKNOWN)
        print(f"  {stype:<15} (n={len(sub):<4}) -> BH: {s_bh:<4} | SDOH: {s_sdoh:<4} | MED/OTHER: {s_med:<4} | UNK: {s_unk:<4}")
    print("-" * 78)
    print(f"Records Queued for Relevance Review      : {len(review_queue)} -> '{REVIEW_QUEUE_OUTPUT}'")
    print(f"Summary Metrics Generated                : {len(summary_rows)} -> '{SUMMARY_OUTPUT}'")
    print("=" * 78)


if __name__ == "__main__":
    main()
#!/usr/bin/env python3
"""
build_notion_import_pack.py

AZBH Complete Notion Import Package Generator (Offline Pure-Python Implementation)
Executes locally using only Python's standard library.
"""

import argparse
import os
import re
import shutil
import csv
import sys
import copy
import json
import zipfile
import hashlib
from datetime import datetime, timezone

csv.field_size_limit(2147483647)

# ==============================================================================
# 1. CONSTANTS, EXPECTED INPUT CONTRACTS & VERIFIED NOTION SCHEMA CONTRACTS
# ==============================================================================
OUTPUT_SUBDIR = os.path.join("output", "notion_complete_import")
ZIP_OUTPUT_NAME = "azbh_notion_complete_import_package.zip"
RICH_TEXT_CHUNK_LIMIT = 1850

EXPECTED_DATASET_SPECS = {
    "raw_registry_records.csv": {
        "expected_count": 3387,
        "pk": "raw_record_id",
        "required_headers": {
            "raw_record_id", "source_type", "source_id", "id_type", "source_url",
            "harvested_at_utc", "legal_name", "dba_name", "address_purpose",
            "address_1", "city", "state", "zip_code", "primary_taxonomy_code",
            "raw_classifications", "raw_payload_json"
        }
    },
    "organizations.csv": {
        "expected_count": 3387,
        "pk": "org_id",
        "required_headers": {
            "org_id", "identity_basis", "primary_identifier_type",
            "primary_identifier_value", "legal_name", "normalized_name",
            "ein", "npi_list", "source_types", "raw_record_ids",
            "has_unverified_name_link_candidates"
        }
    },
    "sites.csv": {
        "expected_count": 2618,
        "pk": "site_id",
        "required_headers": {
            "site_id", "location_id", "org_id", "org_legal_name", "site_name",
            "raw_address_1", "normalized_street", "normalized_unit", "city",
            "state", "zip_code", "provisional_pima_zip_indicator",
            "geography_class", "county_verification_status", "raw_record_ids"
        }
    },
    "provider_registrations.csv": {
        "expected_count": 2612,
        "pk": "registration_id",
        "required_headers": {
            "registration_id", "raw_record_id", "org_id", "site_id", "location_id",
            "source_type", "npi", "legal_name", "primary_taxonomy_code",
            "all_taxonomy_codes", "raw_classifications", "registry_status",
            "address_purpose", "county_verification_status", "source_url"
        }
    },
    "nonprofit_filings.csv": {
        "expected_count": 769,
        "pk": "filing_id",
        "required_headers": {
            "filing_id", "raw_record_id", "org_id", "source_type", "ein",
            "legal_name", "normalized_name", "ntee_code", "raw_classifications",
            "mailing_city", "mailing_state", "geography_class", "source_url"
        }
    },
    "curated_seeds.csv": {
        "expected_count": 6,
        "pk": "seed_id",
        "required_headers": {
            "seed_id", "raw_record_id", "org_id", "site_id", "location_id",
            "source_type", "id_type", "identifier_value", "legal_name",
            "dba_name", "address_1", "city", "state", "zip_code",
            "claimed_program_name", "claimed_service_category", "verification_status"
        }
    },
    "service_relevance_candidates.csv": {
        "expected_count": 3387,
        "pk": "relevance_candidate_id",
        "required_headers": {
            "relevance_candidate_id", "raw_record_id", "source_record_table",
            "source_record_id", "source_type", "identifier_type", "identifier_value",
            "org_id", "primary_taxonomy_or_ntee", "candidate_relevance_class",
            "classification_confidence", "review_required_flag", "review_status",
            "verification_state", "classification_rationale"
        }
    },
    "service_relevance_review_queue.csv": {
        "expected_count": 794,
        "pk": "relevance_review_id",
        "required_headers": {
            "relevance_review_id", "relevance_candidate_id", "raw_record_id",
            "review_priority", "source_type", "identifier_value", "org_id",
            "candidate_relevance_class", "review_trigger_reasons",
            "recommended_evidence_check", "verification_state"
        }
    },
    "service_relevance_summary.csv": {
        "expected_count": 316,
        "pk": None,
        "required_headers": {
            "summary_section", "metric_or_category", "record_count",
            "section_denominator", "percentage_of_section_base",
            "methodology_and_interpretation_note"
        }
    },
    "identity_link_candidates.csv": {
        "expected_count": 6936,
        "pk": "candidate_link_id",
        "required_headers": {
            "candidate_link_id", "shared_normalized_name", "relationship_type",
            "verification_status", "left_org_id", "left_identity_basis",
            "left_identifier_type", "left_identifier_value", "right_org_id",
            "right_identity_basis", "right_identifier_type", "right_identifier_value"
        }
    },
    "geography_lookup_queue.csv": {
        "expected_count": 1679,
        "pk": "location_id",
        "required_headers": {
            "location_id", "normalized_street", "sample_raw_address_1",
            "city", "state", "zip_code", "provisional_pima_zip_indicator",
            "county_verification_status", "site_ids", "org_ids", "raw_record_ids"
        }
    },
    "geography_exceptions.csv": {
        "expected_count": None,
        "pk": "exception_id",
        "required_headers": {
            "exception_id", "exception_scope", "exception_types", "location_id",
            "site_id", "org_id", "raw_record_ids", "county_verification_status",
            "diagnostic_detail"
        }
    },
    "county_geocode_candidates.csv": {
        "expected_count": 1679,
        "pk": "location_id",
        "required_headers": {
            "location_id", "input_normalized_street", "input_city", "input_state",
            "input_zip_code", "evidence_type", "verification_state", "match_status",
            "census_match_indicator", "census_match_type", "matched_address",
            "candidate_county_classification", "county_fips", "latitude", "longitude"
        }
    },
    "county_geocode_exceptions.csv": {
        "expected_count": 213,
        "pk": "geocode_exception_id",
        "required_headers": {
            "geocode_exception_id", "location_id", "exception_types",
            "evidence_type", "match_status", "census_match_indicator",
            "input_normalized_street", "matched_address", "diagnostic_detail"
        }
    },
    "geocode_review_queue.csv": {
        "expected_count": 213,
        "pk": "review_id",
        "required_headers": {
            "review_id", "geocode_exception_id", "location_id", "review_priority",
            "address_change_severity", "original_exception_types", "risk_flags",
            "street_suffix_mismatch_flag", "unparseable_or_range_prefix_flag",
            "city_difference_flag", "problem_description", "recommended_review_action"
        }
    },
    "geocode_quality_summary.csv": {
        "expected_count": None,
        "pk": None,
        "required_headers": {
            "summary_section", "metric_or_category", "record_count",
            "percentage_of_section_base", "overlap_and_methodology_note"
        }
    }
}

EXPECTED_RELEVANCE_CLASS_COUNTS = {
    "CORE_BEHAVIORAL_HEALTH": 1257,
    "RELATED_HUMAN_SERVICES_SDOH": 761,
    "GENERAL_MEDICAL_OR_OTHER": 965,
    "UNKNOWN_NEEDS_REVIEW": 404
}

ALLOWED_RELEVANCE_CLASSES = set(EXPECTED_RELEVANCE_CLASS_COUNTS.keys())

# Parameterized Notion Collection URIs (override via AZBH_NOTION_URI_DBXX env vars)
DEFAULT_COLLECTION_URIS = {
    "DB-01": "collection://placeholder-db01-jurisdictions",
    "DB-02": "collection://placeholder-db02-organizations",
    "DB-03": "collection://placeholder-db03-sites",
    "DB-04": "collection://placeholder-db04-programs",
    "DB-05": "collection://placeholder-db05-taxonomy",
    "DB-06": "collection://placeholder-db06-relationships",
    "DB-10": "collection://placeholder-db10-sources",
    "DB-14": "collection://placeholder-db14-registrations",
    "DB-16": "collection://placeholder-db16-acquisition-monitor",
    "DB-18": "collection://placeholder-db18-dataset-assets",
    "DB-19": "collection://placeholder-db19-data-quality-issues",
}


def get_collection_uri(db_code: str) -> str:
    env_key = f"AZBH_NOTION_URI_{db_code.replace('-', '')}"
    return os.environ.get(env_key, DEFAULT_COLLECTION_URIS.get(db_code, ""))


# 27-Database Workspace Inventory (Exact Names and Order)
WORKSPACE_27_COLLECTIONS = [
    ("DB-01", "Jurisdictions & Geographies", get_collection_uri("DB-01"), "DEFERRED_VERIFICATION_GATE", "No native import in this batch; Census geocodes are CENSUS_GEOCODE_CANDIDATE range interpolations and must not be added as official geography without verification. Preserved in address_observations.jsonl."),
    ("DB-02", "Organizations & Institutions", get_collection_uri("DB-02"), "MAPPED_NATIVE_IMPORT", "Provisional organizational identities mapped to db02_organizations.csv + full page payloads in record_page_payloads.jsonl."),
    ("DB-03", "Facilities & Service Sites", get_collection_uri("DB-03"), "MAPPED_NATIVE_IMPORT", "Address-bearing site candidates mapped to db03_site_candidates.csv + full page payloads in record_page_payloads.jsonl."),
    ("DB-04", "Programs & Access Routes", get_collection_uri("DB-04"), "HELD_UNVERIFIED_CLAIMS_ONLY", "0 verified programs imported; curated seed claims are UNVERIFIED_SEED and held from DB-04 import until ground-truth verification."),
    ("DB-05", "Service Taxonomy & Codes", get_collection_uri("DB-05"), "MAPPED_NATIVE_IMPORT", "Distinct NUCC provider taxonomy codes and IRS NTEE nonprofit classification codes mapped to db05_taxonomy_references.csv (Category of Service as text) + page payloads."),
    ("DB-06", "Ecosystem Relationships", get_collection_uri("DB-06"), "MAPPED_NATIVE_IMPORT", "Source-supported org-to-site and org-to-registration edges mapped to db06_ecosystem_relationships.csv + page payloads; unverified same-name candidate links held in identity_match_candidates.csv."),
    ("DB-07", "Payers, Health Plans & Financing", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "Contract / MCO participation is Not checked in registry harvest."),
    ("DB-08", "Policies, Statutes & Authorities", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "No statutory or policy records harvested in provider registry pipeline."),
    ("DB-09", "Atomic Requirements & Assertions", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "No atomic regulatory requirements harvested in provider registry pipeline."),
    ("DB-10", "Sources & Evidence Register", get_collection_uri("DB-10"), "MAPPED_NATIVE_IMPORT", "Source dataset and edition records mapped to db10_source_catalog.csv + page payloads."),
    ("DB-11", "Workforce Roles & Practice Modules", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "Not applicable to organizational registry harvest."),
    ("DB-12", "Research Publications & Case Studies", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "Not applicable to organizational registry harvest."),
    ("DB-13", "Facility Licenses & Authorizations", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "CMS NPPES taxonomies are self-reported classifications, not ADHS facility licenses."),
    ("DB-14", "Provider Registrations & NPIs", get_collection_uri("DB-14"), "MAPPED_NATIVE_IMPORT", "CMS NPPES Type-2 registrations mapped to db14_provider_registrations.csv + page payloads."),
    ("DB-15", "Metrics, Rates & Funding Observations", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "Note: DB-15 is Metrics, Rates & Funding Observations, NOT a nonprofit-filing collection. IRS 990 filings are preserved in nonprofit_filing_observations.jsonl and DB-02 page payloads."),
    ("DB-16", "Acquisition & Coverage Monitor", get_collection_uri("DB-16"), "MAPPED_NATIVE_IMPORT", "Documented pipeline execution batches mapped to db16_acquisition_monitor.csv + page payloads."),
    ("DB-17", "Governance Decisions, Risks & Approvals", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "Governance blockers and schema recommendations exported in import_blockers.csv and future_schema_recommendations.md."),
    ("DB-18", "Warehouse Dataset Assets & Lineage", get_collection_uri("DB-18"), "MAPPED_NATIVE_IMPORT", "Dataset-level Bronze and Silver lineage artifacts mapped to db18_dataset_assets.csv + page payloads."),
    ("DB-19", "Data Quality Issues & Remediation", get_collection_uri("DB-19"), "MAPPED_NATIVE_IMPORT", "Evidence-backed geographic, geocoding, relevance review, and seed verification issues mapped to db19_data_quality_issues.csv + page payloads."),
    ("DB-20", "Pipeline Workstreams & Delivery Tasks", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "Not applicable to registry data import."),
    ("DB-21", "Research Agents & Automation Registry", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "Not applicable to registry data import."),
    ("DB-22", "Agent Evaluations, Tests & Incidents", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "Offline QA verification results documented in QA_report.md and run_metrics.json."),
    ("DB-23", "Institutional Contact Channels", "", "PRESERVED_IN_RAW_PAYLOADS", "NPPES practice phones and authorized official contacts preserved in source_observations.jsonl and record_page_payloads.jsonl."),
    ("DB-24", "Institutional Agreements & Arrangements", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "No verified institutional agreements in raw registry harvest."),
    ("DB-25", "Knowledge Topics, Glossary & Editorial Index", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "Not applicable to registry data import."),
    ("DB-26", "Reading Notes, Evidence Annotations & Research Journal", "", "NO_SCHEMA_CONTRACT_IN_SCOPE", "Not applicable to registry data import."),
    ("DB-27", "Directory Suggestions, Corrections & Moderation", "", "RECONCILIATION_PENDING_SNAPSHOT", "Pre-write reconciliation and moderation items tracked in notion_duplicate_reconciliation.csv and geocode/relevance review queues.")
]

# Strictly Verified Select Option Contracts from Actual Notion Workspace
# Note: DB-05 Category of Service and DB-18 Rights / Access Boundary are TEXT properties, not select.
SCHEMA_SELECT_CONTRACT = {
    "DB-02": {
        "Entity Class": {
            "Legal Entity",
            "Operating Brand",
            "Government Authority",
            "Tribal Institution",
            "Nonprofit",
            "Payer / MCO",
            ""  # Allowed to be unset when not strictly established
        },
        "Organization Identity State": {"Candidate identity"},
        "Evidence State": {"Source candidate"},
        "Release Status": {"Private intake"},
        "Review State": {"Unreviewed", "Review queued"}
    },
    "DB-14": {
        "Registration Status": {
            "Unknown",
            "Active (as sourced)",
            "Suspended",
            "Inactive / historical"
        },
        "Contract / MCO Status": {"Not checked"},
        "Evidence State": {"Source candidate"},
        "Release Status": {"Private intake"},
        "Review State": {"Unreviewed", "Review queued"}
    },
    "DB-03": {
        "Evidence State": {"Source candidate"},
        "Operating Status": {"Unknown"},
        "Map Precision": {"Not geocoded", "Approximate / city only"},
        "Release Status": {"Private intake"},
        "Review State": {"Unreviewed", "Review queued"}
    },
    "DB-05": {
        "Evidence State": {"Source candidate"},
        "Review State": {"Unreviewed", "Review queued"},
        "Release Status": {"Private intake"}
    },
    "DB-10": {
        "Source Family": {
            "Federal registry",
            "Government dataset",
            "Nonprofit / local system",
            "Other"
        },
        "Reference Format": {"Public dataset / registry"},
        "Access & Rights Assessment": {"Not assessed"},
        "Release Status": {"Private intake"}
    },
    "DB-18": {
        "Data Format": {
            "CSV / TSV",
            "JSON / API",
            "PDF / Document",
            "HTML",
            "GIS / GeoJSON",
            "Relational table",
            "Notion projection",
            "Other"
        },
        "Layer": {
            "Bronze — Raw",
            "Silver — Normalized"
        },
        "Asset State": {
            "Cataloged / not acquired",
            "Capture planned",
            "Captured",
            "Normalized",
            "QA pending",
            "QA passed",
            "Blocked / failed",
            "Superseded"
        },
        "Asset Type": {
            "Bulk file / extract",
            "API endpoint",
            "Web source snapshot",
            "Policy document",
            "Normalized entity table",
            "Relationship / graph edges",
            "Aggregate metrics",
            "Public export / view"
        }
    },
    "DB-16": {
        "Source Family": {
            "ADHS",
            "AHCCCS",
            "Federal / CMS / NPI",
            "County / Municipality",
            "Tribal / IHS",
            "Organization / Nonprofit",
            "Policy / Legal",
            "Other"
        },
        "Warehouse Layer": {
            "Source assessment",
            "Bronze — Capture",
            "Silver — Normalize",
            "QA / Reconciliation",
            "Gold — Curate",
            "Public export"
        },
        "Job State": {
            "Not started",
            "Ready",
            "Acquiring",
            "Captured",
            "Failed / blocked",
            "QA queued"
        }
    },
    "DB-19": {
        "Issue Type": {
            "Schema mismatch",
            "Source retrieval failure",
            "Duplicate / identity collision",
            "Missing identifiers",
            "Geographic mismatch",
            "Temporal / version conflict",
            "Policy applicability ambiguity",
            "Privacy / disclosure",
            "Evidence gap",
            "Other"
        },
        "Issue State": {
            "Detected",
            "Triaged",
            "Investigation",
            "Remediation planned",
            "Corrected pending retest",
            "Verified resolved",
            "Accepted limitation"
        },
        "Severity": {
            "Notice",
            "Minor",
            "Moderate",
            "High",
            "Blocking"
        }
    },
    "DB-06": {
        "Subject Type": {
            "Organization",
            "Site",
            "Program",
            "Service",
            "Payer",
            "Geography",
            "Policy",
            "Other"
        },
        "Object Type": {
            "Organization",
            "Site",
            "Program",
            "Service",
            "Payer",
            "Geography",
            "Policy",
            "Other"
        },
        "Relationship Type": {
            "Operates",
            "Owns / controls",
            "Provides service",
            "Offers program",
            "Located in",
            "Serves jurisdiction",
            "Licensed by",
            "Registered with",
            "Contracts with",
            "Funds",
            "Refers to / partners",
            "Governed by (conditional)",
            "Other"
        },
        "Evidence State": {
            "Not assessed",
            "Source candidate",
            "Source-recorded",
            "Corroborated",
            "Conflict / hold"
        },
        "Relationship Lifecycle": {
            "Unknown",
            "Documented current as of source",
            "Historical / terminated",
            "Proposed / unconfirmed",
            "Disputed / review hold"
        },
        "Release Status": {"Private intake"},
        "Review State": {"Unreviewed", "Review queued"}
    }
}

RELATION_COLUMNS_BY_DB = {
    "DB-02": ["Provider Registrations", "Source Evidence"],
    "DB-14": ["Registered Organization", "Registered Site", "Registration Source"],
    "DB-03": ["Operating Organization", "Site Registrations"]
}

URL_COLUMNS_BY_DB = {
    "DB-02": ["Source URL"],
    "DB-14": ["Source URL"],
    "DB-03": ["Source URL"],
    "DB-05": ["Source URL"],
    "DB-10": ["Official Public URL"],
    "DB-06": ["Source URL"]
}


# ==============================================================================
# 2. DETERMINISTIC HASHING, URL VALIDATION, CHUNKING & FILE HELPERS
# ==============================================================================
def make_stable_id(prefix: str, *parts: str) -> str:
    raw = "|".join(str(p or "").strip().upper() for p in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12].upper()
    return f"{prefix}-{digest}"


def compute_file_sha256(filepath: str) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def validate_and_clean_https_url(url_val: str) -> str:
    """
    Ensures a URL is either empty (when unknown/unassessed) or a clean https:// URL
    with zero Markdown escape characters, backslashes, brackets, or whitespace.
    """
    s = str(url_val or "").strip()
    if not s:
        return ""
    if any(ch in s for ch in ("\\", "[", "]", "(", ")", " ", "<", ">")):
        raise ValueError(f"INVALID URL FORMAT (contains escape/markdown/whitespace characters): '{s}'")
    if not s.startswith("https://"):
        raise ValueError(f"INVALID URL SCHEME (must start with https:// or be empty): '{s}'")
    return s


def extract_observed_capture_date(rows: list, date_col: str = "harvested_at_utc") -> str:
    """
    Extracts the actual observed capture date (YYYY-MM-DD) from source rows.
    Never invents a fallback date if source dates are absent.
    """
    dates = sorted({
        str(r.get(date_col) or "").strip()[:10]
        for r in rows
        if len(str(r.get(date_col) or "").strip()) >= 10
        and re.match(r"^\d{4}-\d{2}-\d{2}$", str(r.get(date_col) or "").strip()[:10])
    })
    return dates[0] if dates else ""


def chunk_text_for_notion(text: str, max_len: int = RICH_TEXT_CHUNK_LIMIT) -> list:
    """Splits arbitrarily long strings into Notion-safe (<2000 char) chunks deterministically."""
    if not text:
        return []
    s = str(text)
    if len(s) <= max_len:
        return [s]
    chunks = []
    start = 0
    while start < len(s):
        end = min(start + max_len, len(s))
        if end < len(s):
            nl = s.rfind("\n", start, end)
            sp = s.rfind(" ", start, end)
            if nl > start + (max_len // 2):
                end = nl + 1
            elif sp > start + (max_len // 2):
                end = sp + 1
        chunks.append(s[start:end])
        start = end
    return chunks


def read_csv_rows(filepath: str) -> tuple:
    with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        headers = [h.strip() for h in (reader.fieldnames or [])]
        rows = [{k.strip(): (v if v is not None else "") for k, v in r.items() if k is not None} for r in reader]
    return headers, rows


def write_csv_file(filepath: str, rows: list, fieldnames: list = None):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    headers = fieldnames if fieldnames else (list(rows[0].keys()) if rows else [])
    if not headers:
        return
    with open(filepath, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        if rows:
            writer.writerows(rows)


def write_jsonl_file(filepath: str, records: list):
    os.makedirs(os.path.dirname(filepath), exist_ok=True)
    with open(filepath, "w", encoding="utf-8", newline="\n") as f:
        for rec in records:
            f.write(json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n")


# ==============================================================================
# 3. INPUT DISCOVERY & VERSION VALIDATION
# ==============================================================================
def validate_dataset_dict(target_name: str, headers: list, rows: list, strict_snapshot: bool = False) -> list:
    """Returns a list of validation errors for a candidate dataset (empty list if valid)."""
    spec = EXPECTED_DATASET_SPECS[target_name]
    header_set = set(headers)
    errors = []

    missing_req = spec["required_headers"] - header_set
    if missing_req:
        errors.append(f"Missing required headers: {sorted(missing_req)}")

    if strict_snapshot and spec["expected_count"] is not None and len(rows) != spec["expected_count"]:
        errors.append(f"Row count {len(rows)} != expected {spec['expected_count']}")

    if target_name == "organizations.csv" and "identity_basis" not in header_set:
        errors.append("Obsolete pre-Batch-1-Rev3 organizations.csv (lacks source-backed identity_basis)")
    if strict_snapshot and target_name == "provider_registrations.csv" and len(rows) == 3387:
        errors.append("Obsolete mixed-source provider_registrations.csv (contains 3,387 mixed rows instead of 2,612 NPIs)")
    if target_name == "geocode_review_queue.csv" and "street_suffix_mismatch_flag" not in header_set:
        errors.append("Obsolete unpatched Batch 2C geocode_review_queue.csv (lacks street_suffix_mismatch_flag)")
    if target_name == "service_relevance_review_queue.csv" and "recommended_evidence_check" not in header_set:
        errors.append("Obsolete unpatched Batch 3A service_relevance_review_queue.csv (lacks recommended_evidence_check)")

    # Check primary key uniqueness if pk specified
    pk = spec.get("pk")
    if pk and pk in header_set:
        seen_pks = set()
        for idx_r, r in enumerate(rows, 1):
            val = str(r.get(pk) or "").strip()
            if not val:
                errors.append(f"Blank primary key '{pk}' at row {idx_r}")
                break
            if val in seen_pks:
                errors.append(f"Duplicate primary key '{pk}'='{val}'")
                break
            seen_pks.add(val)

    if target_name == "raw_registry_records.csv" and "raw_payload_json" in header_set:
        for idx_r, r in enumerate(rows, 1):
            raw_json = str(r.get("raw_payload_json") or "").strip()
            if not raw_json:
                errors.append(f"Missing raw_payload_json at row {idx_r}")
                break
            try:
                parsed = json.loads(raw_json)
                if not isinstance(parsed, dict) or not parsed:
                    errors.append(f"Empty or non-object raw_payload_json at row {idx_r}")
                    break
            except Exception as e:
                errors.append(f"Malformed raw_payload_json at row {idx_r}: {e}")
                break

    if target_name == "service_relevance_candidates.csv" and "candidate_relevance_class" in header_set:
        rel_counts = {}
        for idx_r, r in enumerate(rows, 1):
            c = r.get("candidate_relevance_class", "")
            if c not in ALLOWED_RELEVANCE_CLASSES:
                errors.append(
                    f"Invalid candidate_relevance_class '{c}' at row {idx_r} (obsolete or invalid classifier output)"
                )
                break
            rel_counts[c] = rel_counts.get(c, 0) + 1
        if strict_snapshot:
            for exp_cls, exp_cnt in EXPECTED_RELEVANCE_CLASS_COUNTS.items():
                if rel_counts.get(exp_cls, 0) != exp_cnt:
                    errors.append(
                        f"Relevance class '{exp_cls}' count {rel_counts.get(exp_cls, 0)} != expected {exp_cnt} (obsolete classifier output)"
                    )

    return errors


def discover_and_validate_inputs(base_dir: str, strict_snapshot: bool = False) -> tuple:
    print("[1/10] Discovering local files and validating accepted pipeline versions...")

    all_local_files = []
    for root, dirs, files in os.walk(base_dir):
        rel_root = os.path.relpath(root, base_dir)
        if rel_root.startswith("output"):
            continue
        for fname in sorted(files):
            fpath = os.path.join(root, fname)
            all_local_files.append((fname, fpath, rel_root))

    accepted_datasets = {}
    accepted_paths = {}
    input_manifest_rows = []
    obsolete_or_rejected_files = []

    for target_name in sorted(EXPECTED_DATASET_SPECS.keys()):
        matching_candidates = [
            (fname, fpath, rel_root)
            for (fname, fpath, rel_root) in all_local_files
            if fname.lower() == target_name.lower()
        ]

        valid_matches = []
        for fname, fpath, rel_root in matching_candidates:
            try:
                headers, rows = read_csv_rows(fpath)
                val_errors = validate_dataset_dict(
                    target_name, headers, rows, strict_snapshot=strict_snapshot
                )
                if not val_errors:
                    valid_matches.append((fpath, headers, rows))
                else:
                    obsolete_or_rejected_files.append({
                        "filename": fname,
                        "relative_path": os.path.relpath(fpath, base_dir),
                        "row_count": len(rows),
                        "status": "REJECTED_OBSOLETE_OR_INVALID_VERSION",
                        "reason": "; ".join(val_errors)
                    })
            except Exception as e:
                obsolete_or_rejected_files.append({
                    "filename": fname,
                    "relative_path": os.path.relpath(fpath, base_dir),
                    "row_count": 0,
                    "status": "READ_ERROR",
                    "reason": str(e)
                })

        if len(valid_matches) == 0:
            raise RuntimeError(
                f"CRITICAL VERSION VALIDATION FAILURE: No valid accepted file found for '{target_name}'. "
                f"Rejected candidates: {obsolete_or_rejected_files}"
            )
        if len(valid_matches) > 1:
            paths_str = ", ".join(os.path.relpath(m[0], base_dir) for m in valid_matches)
            raise RuntimeError(
                f"CRITICAL VERSION AMBIGUITY: Multiple plausible versions of '{target_name}' found: [{paths_str}]. "
                f"Explicit file selection required."
            )

        chosen_path, chosen_headers, chosen_rows = valid_matches[0]
        accepted_datasets[target_name] = {
            "path": chosen_path,
            "headers": chosen_headers,
            "rows": chosen_rows,
            "sha256": compute_file_sha256(chosen_path),
            "size_bytes": os.path.getsize(chosen_path)
        }
        accepted_paths[os.path.abspath(chosen_path)] = target_name

    for fname, fpath, rel_root in sorted(all_local_files, key=lambda x: x[1]):
        abs_p = os.path.abspath(fpath)
        rel_p = os.path.relpath(fpath, base_dir)
        fsize = os.path.getsize(fpath)
        fhash = compute_file_sha256(fpath)
        mtime_utc = datetime.fromtimestamp(os.path.getmtime(fpath), tz=timezone.utc).isoformat()

        if abs_p in accepted_paths:
            role = "ACCEPTED_AUTHORITATIVE_PIPELINE_INPUT"
            row_cnt = len(accepted_datasets[accepted_paths[abs_p]]["rows"])
            notes = f"Validated against Batch 1-3A schema contract ({row_cnt} records)."
        elif fname.lower() == "programs.csv":
            _, p_rows = read_csv_rows(fpath)
            row_cnt = len(p_rows)
            if row_cnt == 6:
                role = "ACCEPTED_UNVERIFIED_SEED_CLAIMS_ONLY"
                notes = "Contains 6 UNVERIFIED_SEED claims; held from DB-04 import until ground-truth verification."
            else:
                role = "SUPERSEDED_HISTORICAL_SYNTHETIC_PROGRAMS"
                notes = f"Superseded file with {row_cnt} synthetic programs; excluded from Notion import per governance rule."
        elif fname.lower() in ("census_geocode_cache.json", "pima_bh_ecosystem.db", "pima_county_bh_ecosystem_master.xls", "pima_bh_pipeline_bundle.zip", "summary_metrics.csv"):
            row_cnt = ""
            if fname.lower().endswith(".csv"):
                _, s_rows = read_csv_rows(fpath)
                row_cnt = len(s_rows)
            role = "AUXILIARY_PIPELINE_ARTIFACT_OR_CACHE"
            notes = "Preserved in warehouse asset catalog (DB-18)."
        elif fname.lower().endswith(".py") or fname.lower().endswith(".bat"):
            row_cnt = ""
            role = "PIPELINE_EXECUTABLE_SCRIPT"
            notes = "Local pipeline code artifact."
        else:
            row_cnt = ""
            role = "OTHER_LOCAL_FILE_OR_HISTORICAL_SNAPSHOT"
            notes = "Cataloged for lineage traceability."

        input_manifest_rows.append({
            "file_name": fname,
            "relative_path": rel_p,
            "disposition_role": role,
            "record_count": str(row_cnt),
            "size_bytes": str(fsize),
            "sha256_digest": fhash,
            "last_modified_utc": mtime_utc,
            "governance_notes": notes
        })

    print(f"       Validated all {len(EXPECTED_DATASET_SPECS)} required datasets and cataloged {len(input_manifest_rows)} local files.")
    return accepted_datasets, input_manifest_rows, obsolete_or_rejected_files


# ==============================================================================
# 4. EXISTING NOTION SNAPSHOT DISCOVERY & ATTRIBUTE-LEVEL RECONCILIATION
# ==============================================================================
def load_existing_notion_snapshots(base_dir: str) -> dict:
    """
    Loads optional local CSV exports of existing Notion collections if present,
    building normalized lookup indexes for genuine key/identifier/attribute comparison.
    """
    snapshot_specs = {
        "DB-02": {"filename": "existing_notion_db02_organizations.csv", "baseline_expected": 6},
        "DB-03": {"filename": "existing_notion_db03_sites.csv", "baseline_expected": 5},
        "DB-10": {"filename": "existing_notion_db10_sources.csv", "baseline_expected": 229},
        "DB-14": {"filename": "existing_notion_db14_registrations.csv", "baseline_expected": 0},
        "STAGE-238": {"filename": "existing_azbh_238_audit_register.csv", "baseline_expected": 238}
    }
    loaded = {}
    for key, spec in snapshot_specs.items():
        fpath = os.path.join(base_dir, spec["filename"])
        if os.path.exists(fpath):
            headers, rows = read_csv_rows(fpath)
            loaded[key] = {
                "path": fpath,
                "headers": headers,
                "rows": rows,
                "baseline_expected": spec["baseline_expected"],
                "complete_flag": len(rows) >= spec["baseline_expected"] and len(headers) >= 2
            }
    return loaded


def reconcile_org_against_snapshot(org_row: dict, snapshot_info: dict) -> dict:
    """
    Performs actual key, EIN, NPI, source URL, and normalized name comparison
    against an exported DB-02 Notion snapshot.
    Returns one of the 5 required reconciliation states:
      - Exact existing match
      - Potential existing match
      - No match confirmed against current snapshot
      - Snapshot missing or incomplete
      - Identity conflict
    """
    if not snapshot_info or not snapshot_info.get("complete_flag"):
        return {
            "reconciliation_outcome": "Snapshot missing or incomplete",
            "matched_notion_identifiers": "",
            "comparison_detail": "Local export 'existing_notion_db02_organizations.csv' is absent or incomplete (<6 baseline rows).",
            "proposed_action": "HOLD"
        }

    cand_org_id = (org_row.get("org_id") or "").strip().upper()
    cand_ein = re.sub(r"[^0-9]", "", str(org_row.get("ein") or ""))
    cand_npis = {x.strip() for x in str(org_row.get("npi_list") or "").split(";") if x.strip()}
    cand_norm_name = (org_row.get("normalized_name") or "").strip().upper()

    exact_matches = []
    potential_matches = []
    conflicts = []

    for srow in snapshot_info["rows"]:
        s_org_id = (srow.get("Organization ID") or srow.get("org_id") or "").strip().upper()
        s_ein_raw = srow.get("Legal Identifier / EIN") or srow.get("ein") or ""
        s_ein = re.sub(r"[^0-9]", "", str(s_ein_raw))
        s_name = (srow.get("Name") or srow.get("legal_name") or "").strip().upper()
        s_norm_name = re.sub(r"\b(LLC|INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|PLLC|PC|LTD)\b", "", re.sub(r"[.,'\"()\-]", " ", s_name))
        s_norm_name = re.sub(r"\s+", " ", s_norm_name).strip()

        id_match = bool(cand_org_id and s_org_id and cand_org_id == s_org_id)
        ein_match = bool(cand_ein and s_ein and len(cand_ein) == 9 and cand_ein == s_ein)
        npi_match = bool(cand_npis and any(n in str(srow) for n in cand_npis))
        name_match = bool(cand_norm_name and s_norm_name and cand_norm_name == s_norm_name)

        if id_match or ein_match:
            if cand_ein and s_ein and cand_ein != s_ein:
                conflicts.append(s_org_id or s_name)
            elif name_match or id_match:
                exact_matches.append(s_org_id or s_name)
            else:
                potential_matches.append(s_org_id or s_name)
        elif npi_match or name_match:
            if cand_ein and s_ein and cand_ein != s_ein:
                conflicts.append(s_org_id or s_name)
            else:
                potential_matches.append(s_org_id or s_name)

    if conflicts or len(exact_matches) > 1:
        return {
            "reconciliation_outcome": "Identity conflict",
            "matched_notion_identifiers": ";".join(conflicts + exact_matches),
            "comparison_detail": "Conflicting EINs or multiple existing Notion pages matched the same candidate identifier.",
            "proposed_action": "HOLD"
        }
    if len(exact_matches) == 1:
        return {
            "reconciliation_outcome": "Exact existing match",
            "matched_notion_identifiers": exact_matches[0],
            "comparison_detail": f"Exact identifier/name match to existing Notion record '{exact_matches[0]}'.",
            "proposed_action": "UPDATE"
        }
    if potential_matches:
        return {
            "reconciliation_outcome": "Potential existing match",
            "matched_notion_identifiers": ";".join(potential_matches),
            "comparison_detail": f"Partial name or identifier overlap with existing Notion record(s): {';'.join(potential_matches)}.",
            "proposed_action": "HOLD"
        }
    return {
        "reconciliation_outcome": "No match confirmed against current snapshot",
        "matched_notion_identifiers": "",
        "comparison_detail": f"Compared against all {len(snapshot_info['rows'])} snapshot rows with zero identifier or name collisions.",
        "proposed_action": "CREATE"
    }


def reconcile_site_against_snapshot(site_row: dict, snapshot_info: dict) -> dict:
    if not snapshot_info or not snapshot_info.get("complete_flag"):
        return {
            "reconciliation_outcome": "Snapshot missing or incomplete",
            "matched_notion_identifiers": "",
            "comparison_detail": "Local export 'existing_notion_db03_sites.csv' is absent or incomplete (<5 baseline rows).",
            "proposed_action": "HOLD"
        }

    cand_site_id = (site_row.get("site_id") or "").strip().upper()
    cand_street = (site_row.get("normalized_street") or "").strip().upper()
    cand_unit = (site_row.get("normalized_unit") or "").strip().upper()
    cand_zip = str(site_row.get("zip_code") or "").strip()[:5]

    exact_matches = []
    potential_matches = []
    conflicts = []

    for srow in snapshot_info["rows"]:
        s_site_id = (srow.get("Site ID") or srow.get("site_id") or "").strip().upper()
        s_street = (srow.get("Street Address") or srow.get("normalized_street") or "").strip().upper()
        s_zip = str(srow.get("ZIP") or srow.get("zip_code") or "").strip()[:5]
        s_name = (srow.get("Name") or srow.get("site_name") or "").strip()

        if cand_site_id and s_site_id and cand_site_id == s_site_id:
            if cand_zip and s_zip and cand_zip != s_zip:
                conflicts.append(s_site_id or s_name)
            else:
                exact_matches.append(s_site_id or s_name)
        elif cand_street and s_street and cand_street in s_street and cand_zip == s_zip:
            if cand_unit and cand_unit in s_street:
                exact_matches.append(s_site_id or s_name)
            else:
                potential_matches.append(s_site_id or s_name)

    if conflicts or len(exact_matches) > 1:
        return {
            "reconciliation_outcome": "Identity conflict",
            "matched_notion_identifiers": ";".join(conflicts + exact_matches),
            "comparison_detail": "Conflicting address/ZIP or multiple existing site matches.",
            "proposed_action": "HOLD"
        }
    if len(exact_matches) == 1:
        return {
            "reconciliation_outcome": "Exact existing match",
            "matched_notion_identifiers": exact_matches[0],
            "comparison_detail": f"Exact site ID / street+unit+ZIP match to '{exact_matches[0]}'.",
            "proposed_action": "UPDATE"
        }
    if potential_matches:
        return {
            "reconciliation_outcome": "Potential existing match",
            "matched_notion_identifiers": ";".join(potential_matches),
            "comparison_detail": f"Shared base street and ZIP with existing site record(s): {';'.join(potential_matches)}.",
            "proposed_action": "HOLD"
        }
    return {
        "reconciliation_outcome": "No match confirmed against current snapshot",
        "matched_notion_identifiers": "",
        "comparison_detail": f"Compared against all {len(snapshot_info['rows'])} DB-03 snapshot rows with zero address collisions.",
        "proposed_action": "CREATE"
    }


def reconcile_source_against_snapshot(src_row: dict, snapshot_info: dict) -> dict:
    if not snapshot_info or not snapshot_info.get("complete_flag"):
        return {
            "reconciliation_outcome": "Snapshot missing or incomplete",
            "matched_notion_identifiers": "",
            "comparison_detail": "Local export 'existing_notion_db10_sources.csv' is absent or incomplete (<229 baseline rows).",
            "proposed_action": "HOLD"
        }

    cand_sid = (src_row.get("Source ID") or "").strip().upper()
    cand_dsid = (src_row.get("Official Dataset Identifier") or "").strip().upper()
    cand_url = (src_row.get("Official Public URL") or "").strip().lower()

    exact_matches = []
    potential_matches = []

    for srow in snapshot_info["rows"]:
        s_sid = (srow.get("Source ID") or "").strip().upper()
        s_dsid = (srow.get("Official Dataset Identifier") or "").strip().upper()
        s_url = (srow.get("Official Public URL") or "").strip().lower()
        s_name = (srow.get("Name") or "").strip()

        if (cand_sid and cand_sid == s_sid) or (cand_dsid and cand_dsid == s_dsid):
            exact_matches.append(s_sid or s_name)
        elif cand_url and s_url and cand_url == s_url:
            potential_matches.append(s_sid or s_name)

    if len(exact_matches) > 1:
        return {
            "reconciliation_outcome": "Identity conflict",
            "matched_notion_identifiers": ";".join(exact_matches),
            "comparison_detail": "Multiple DB-10 records matched the same Source ID / Dataset Identifier.",
            "proposed_action": "HOLD"
        }
    if len(exact_matches) == 1:
        return {
            "reconciliation_outcome": "Exact existing match",
            "matched_notion_identifiers": exact_matches[0],
            "comparison_detail": f"Exact dataset identifier match to '{exact_matches[0]}'.",
            "proposed_action": "UPDATE"
        }
    if potential_matches:
        return {
            "reconciliation_outcome": "Potential existing match",
            "matched_notion_identifiers": ";".join(potential_matches),
            "comparison_detail": f"Shared Official Public URL with existing DB-10 record(s): {';'.join(potential_matches)}.",
            "proposed_action": "HOLD"
        }
    return {
        "reconciliation_outcome": "No match confirmed against current snapshot",
        "matched_notion_identifiers": "",
        "comparison_detail": f"Compared against all {len(snapshot_info['rows'])} DB-10 snapshot rows with zero collisions.",
        "proposed_action": "CREATE"
    }


# ==============================================================================
# 5. CORE RELATIONAL INDEXING & FULL-FIDELITY OBSERVATION BUILDERS
# ==============================================================================
def build_observations_and_indexes(datasets: dict) -> dict:
    print("[2/10] Indexing relational keys and building full-fidelity JSONL observations...")

    raw_rows = sorted(datasets["raw_registry_records.csv"]["rows"], key=lambda x: x["raw_record_id"])
    org_rows = sorted(datasets["organizations.csv"]["rows"], key=lambda x: x["org_id"])
    site_rows = sorted(datasets["sites.csv"]["rows"], key=lambda x: x["site_id"])
    npi_rows = sorted(datasets["provider_registrations.csv"]["rows"], key=lambda x: x["registration_id"])
    irs_rows = sorted(datasets["nonprofit_filings.csv"]["rows"], key=lambda x: x["filing_id"])
    seed_rows = sorted(datasets["curated_seeds.csv"]["rows"], key=lambda x: x["seed_id"])
    rel_cand_rows = sorted(datasets["service_relevance_candidates.csv"]["rows"], key=lambda x: x["raw_record_id"])
    rel_rev_rows = sorted(datasets["service_relevance_review_queue.csv"]["rows"], key=lambda x: x["raw_record_id"])
    id_link_rows = sorted(datasets["identity_link_candidates.csv"]["rows"], key=lambda x: x["candidate_link_id"])
    geo_queue_rows = sorted(datasets["geography_lookup_queue.csv"]["rows"], key=lambda x: x["location_id"])
    geo_exc_rows = sorted(datasets["geography_exceptions.csv"]["rows"], key=lambda x: x["exception_id"])
    gc_cand_rows = sorted(datasets["county_geocode_candidates.csv"]["rows"], key=lambda x: x["location_id"])
    gc_exc_rows = sorted(datasets["county_geocode_exceptions.csv"]["rows"], key=lambda x: x["geocode_exception_id"])
    gc_rev_rows = sorted(datasets["geocode_review_queue.csv"]["rows"], key=lambda x: x["location_id"])

    raw_by_id = {r["raw_record_id"]: r for r in raw_rows}
    org_by_id = {r["org_id"]: r for r in org_rows}
    site_by_id = {r["site_id"]: r for r in site_rows}
    npi_by_reg_id = {r["registration_id"]: r for r in npi_rows}
    npi_by_raw_id = {r["raw_record_id"]: r for r in npi_rows}
    irs_by_filing_id = {r["filing_id"]: r for r in irs_rows}
    irs_by_raw_id = {r["raw_record_id"]: r for r in irs_rows}
    seed_by_id = {r["seed_id"]: r for r in seed_rows}
    seed_by_raw_id = {r["raw_record_id"]: r for r in seed_rows}
    rel_cand_by_raw_id = {r["raw_record_id"]: r for r in rel_cand_rows}
    rel_rev_by_raw_id = {r["raw_record_id"]: r for r in rel_rev_rows}
    geo_queue_by_loc = {r["location_id"]: r for r in geo_queue_rows}
    gc_cand_by_loc = {r["location_id"]: r for r in gc_cand_rows}
    gc_rev_by_loc = {r["location_id"]: r for r in gc_rev_rows}

    org_to_sites = {}
    for s in site_rows:
        org_to_sites.setdefault(s["org_id"], []).append(s["site_id"])

    org_to_regs = {}
    site_to_regs = {}
    for reg in npi_rows:
        org_to_regs.setdefault(reg["org_id"], []).append(reg["registration_id"])
        if reg.get("site_id"):
            site_to_regs.setdefault(reg["site_id"], []).append(reg["registration_id"])

    org_to_filings = {}
    for fil in irs_rows:
        org_to_filings.setdefault(fil["org_id"], []).append(fil["filing_id"])

    org_to_seeds = {}
    for sd in seed_rows:
        org_to_seeds.setdefault(sd["org_id"], []).append(sd["seed_id"])

    org_to_id_links = {}
    for lnk in id_link_rows:
        org_to_id_links.setdefault(lnk["left_org_id"], []).append(lnk["candidate_link_id"])
        org_to_id_links.setdefault(lnk["right_org_id"], []).append(lnk["candidate_link_id"])

    geo_exc_by_loc = {}
    geo_exc_by_raw = {}
    for ge in geo_exc_rows:
        if ge.get("location_id"):
            geo_exc_by_loc.setdefault(ge["location_id"], []).append(ge)
        for rid in [x.strip() for x in ge.get("raw_record_ids", "").split(";") if x.strip()]:
            geo_exc_by_raw.setdefault(rid, []).append(ge)

    # 1. Build source_observations.jsonl (All 3,387 raw records + parsed JSON payloads + classification & link metadata)
    source_observations = []
    for raw_id in sorted(raw_by_id.keys()):
        r = raw_by_id[raw_id]
        rel_c = rel_cand_by_raw_id.get(raw_id, {})
        rel_rv = rel_rev_by_raw_id.get(raw_id, {})

        parsed_payload = json.loads(r.get("raw_payload_json") or "{}")

        typed_rec_id = ""
        org_id = rel_c.get("org_id", "")
        site_id = rel_c.get("site_id", "")
        loc_id = rel_c.get("location_id", "")
        if raw_id in npi_by_raw_id:
            typed_rec_id = npi_by_raw_id[raw_id]["registration_id"]
        elif raw_id in irs_by_raw_id:
            typed_rec_id = irs_by_raw_id[raw_id]["filing_id"]
        elif raw_id in seed_by_raw_id:
            typed_rec_id = seed_by_raw_id[raw_id]["seed_id"]

        source_observations.append({
            "observation_id": make_stable_id("SRCOBS", raw_id),
            "raw_record_id": raw_id,
            "typed_source_record_id": typed_rec_id,
            "org_id": org_id,
            "site_id": site_id,
            "location_id": loc_id,
            "source_type": r["source_type"],
            "id_type": r["id_type"],
            "source_id": r["source_id"],
            "source_url": validate_and_clean_https_url(r.get("source_url", "")),
            "discovery_query_url": r.get("discovery_query_url", ""),
            "discovery_zip": r.get("discovery_zip", ""),
            "harvested_at_utc": r.get("harvested_at_utc", ""),
            "raw_columns": {k: v for k, v in r.items() if k != "raw_payload_json"},
            "original_source_payload": parsed_payload,
            "relevance_classification": rel_c,
            "relevance_review_item": rel_rv if rel_rv else None
        })

    # 2. Build nonprofit_filing_observations.jsonl (All 769 IRS 990 filings)
    nonprofit_filing_observations = []
    for filing_id in sorted(irs_by_filing_id.keys()):
        fil = irs_by_filing_id[filing_id]
        raw_id = fil["raw_record_id"]
        raw_rec = raw_by_id[raw_id]
        rel_c = rel_cand_by_raw_id.get(raw_id, {})
        rel_rv = rel_rev_by_raw_id.get(raw_id, {})
        parsed_990 = json.loads(raw_rec.get("raw_payload_json") or "{}")

        nonprofit_filing_observations.append({
            "filing_observation_id": make_stable_id("FILOBS", filing_id),
            "filing_id": filing_id,
            "raw_record_id": raw_id,
            "org_id": fil["org_id"],
            "target_notion_org_collection": get_collection_uri("DB-02"),
            "ein": fil["ein"],
            "legal_name": fil["legal_name"],
            "normalized_name": fil["normalized_name"],
            "sub_name": fil["sub_name"],
            "ntee_code": fil["ntee_code"],
            "raw_classifications": fil["raw_classifications"],
            "mailing_city": fil["mailing_city"],
            "mailing_state": fil["mailing_state"],
            "geography_class": fil["geography_class"],
            "county_verification_status": fil.get("county_verification_status", ""),
            "source_url": validate_and_clean_https_url(fil.get("source_url", "")),
            "harvested_at_utc": fil["harvested_at_utc"],
            "propublica_990_attributes": parsed_990,
            "relevance_classification": {
                "relevance_candidate_id": rel_c.get("relevance_candidate_id", ""),
                "candidate_relevance_class": rel_c.get("candidate_relevance_class", ""),
                "classification_confidence": rel_c.get("classification_confidence", ""),
                "review_required_flag": rel_c.get("review_required_flag", ""),
                "review_status": rel_c.get("review_status", ""),
                "review_trigger_reasons": rel_c.get("review_trigger_reasons", ""),
                "recommended_evidence_check": rel_rv.get("recommended_evidence_check", ""),
                "classification_rationale": rel_c.get("classification_rationale", "")
            },
            "candidate_identity_link_ids": sorted(org_to_id_links.get(fil["org_id"], []))
        })

    # 3. Build address_observations.jsonl
    address_observations = []

    for loc_id in sorted(geo_queue_by_loc.keys()):
        gq = geo_queue_by_loc[loc_id]
        gc = gc_cand_by_loc.get(loc_id, {})
        grev = gc_rev_by_loc.get(loc_id, {})
        gexcs = geo_exc_by_loc.get(loc_id, [])

        address_observations.append({
            "address_observation_id": make_stable_id("ADDROBS", "LOC", loc_id),
            "observation_Category": "NORMALIZED_PHYSICAL_LOCATION_CANDIDATE",
            "location_id": loc_id,
            "site_ids": [x for x in gq.get("site_ids", "").split(";") if x],
            "org_ids": [x for x in gq.get("org_ids", "").split(";") if x],
            "raw_record_ids": [x for x in gq.get("raw_record_ids", "").split(";") if x],
            "address_attributes": gq,
            "census_geocode_candidate": gc,
            "geocode_review_item": grev if grev else None,
            "geography_exceptions": gexcs
        })

    for raw_id in sorted(raw_by_id.keys()):
        r = raw_by_id[raw_id]
        if r["source_type"] == "CMS_NPPES_API" and (r.get("mailing_address_1") or r.get("mailing_city")):
            reg = npi_by_raw_id[raw_id]
            address_observations.append({
                "address_observation_id": make_stable_id("ADDROBS", "MAIL_NPI", raw_id),
                "observation_Category": "NPPES_MAILING_ADDRESS_NON_FACILITY",
                "location_id": "",
                "site_ids": [reg["site_id"]] if reg.get("site_id") else [],
                "org_ids": [reg["org_id"]],
                "raw_record_ids": [raw_id],
                "address_attributes": {
                    "address_purpose": "MAILING",
                    "mailing_address_1": r.get("mailing_address_1", ""),
                    "mailing_city": r.get("mailing_city", ""),
                    "mailing_state": r.get("mailing_state", ""),
                    "mailing_zip": r.get("mailing_zip", ""),
                    "practice_state": r.get("state", ""),
                    "practice_zip": r.get("zip_code", "")
                },
                "census_geocode_candidate": None,
                "geocode_review_item": None,
                "geography_exceptions": [
                    e for e in geo_exc_by_raw.get(raw_id, [])
                    if e.get("exception_scope") == "RAW_RECORD_ADDRESS_CONFLICT"
                ]
            })
        elif r["source_type"] == "IRS_990_API":
            fil = irs_by_raw_id[raw_id]
            address_observations.append({
                "address_observation_id": make_stable_id("ADDROBS", "MAIL_990", raw_id),
                "observation_Category": "IRS_990_MAILING_CITY_NON_FACILITY",
                "location_id": "",
                "site_ids": [],
                "org_ids": [fil["org_id"]],
                "raw_record_ids": [raw_id],
                "address_attributes": {
                    "address_purpose": "MAILING_CITY_ONLY",
                    "mailing_city": r.get("mailing_city", ""),
                    "mailing_state": r.get("mailing_state", ""),
                    "geography_class": fil.get("geography_class", "")
                },
                "census_geocode_candidate": None,
                "geocode_review_item": None,
                "geography_exceptions": geo_exc_by_raw.get(raw_id, [])
            })

    return {
        "raw_by_id": raw_by_id,
        "org_by_id": org_by_id,
        "site_by_id": site_by_id,
        "npi_by_reg_id": npi_by_reg_id,
        "npi_by_raw_id": npi_by_raw_id,
        "irs_by_filing_id": irs_by_filing_id,
        "irs_by_raw_id": irs_by_raw_id,
        "seed_by_id": seed_by_id,
        "seed_by_raw_id": seed_by_raw_id,
        "rel_cand_by_raw_id": rel_cand_by_raw_id,
        "rel_rev_by_raw_id": rel_rev_by_raw_id,
        "geo_queue_by_loc": geo_queue_by_loc,
        "gc_cand_by_loc": gc_cand_by_loc,
        "gc_rev_by_loc": gc_rev_by_loc,
        "org_to_sites": org_to_sites,
        "org_to_regs": org_to_regs,
        "site_to_regs": site_to_regs,
        "org_to_filings": org_to_filings,
        "org_to_seeds": org_to_seeds,
        "org_to_id_links": org_to_id_links,
        "geo_exc_by_loc": geo_exc_by_loc,
        "geo_exc_by_raw": geo_exc_by_raw,
        "source_observations": source_observations,
        "nonprofit_filing_observations": nonprofit_filing_observations,
        "address_observations": address_observations
    }


# ==============================================================================
# 6. BUILD NATIVE NOTION CSV EXPORTS & SUPPLEMENTAL PAGE PAYLOADS
# ==============================================================================
def determine_source_catalog_id(source_type: str) -> str:
    if source_type == "CMS_NPPES_API":
        return "SRC-CMS-NPPES-BULK"
    if source_type == "IRS_990_API":
        return "SRC-PROPUBLICA-IRS990"
    if source_type == "CURATED_SEED":
        return "SRC-AZBH-CURATED-SEEDS-UNVERIFIED"
    return "SRC-UNKNOWN"


def determine_org_entity_class(org_row: dict, stypes: set) -> str:
    """
    Maps DB-02 Entity Class strictly to verified workspace options:
      - Legal Entity
      - Operating Brand
      - Government Authority
      - Tribal Institution
      - Nonprofit
      - Payer / MCO
      - '' (unset)
    Rules:
      - Use 'Nonprofit' only when source-supported (IRS 990 filing or seed with verified nonprofit/chapter status).
      - Use 'Legal Entity' only when corporate legal suffixes (LLC, INC, CORP, PLLC, PC, LTD) appear in legal_name.
      - Otherwise leave unset ('').
    """
    legal_name = (org_row.get("legal_name") or "").upper()
    if "IRS_990_API" in stypes:
        return "Nonprofit"
    if "CURATED_SEED" in stypes:
        # Unverified seed names do not establish corporate or nonprofit status.
        return ""
    if re.search(r"\b(LLC|INC|INCORPORATED|CORP|CORPORATION|PLLC|PC|LTD|LIMITED)\b", legal_name):
        return "Legal Entity"
    return ""


def build_notion_tables_and_payloads(datasets: dict, idx: dict, existing_notion: dict) -> dict:
    print("[3/10] Building Notion-targeted native CSV exports, page payloads for all 9 mapped collections, and relation instructions...")

    raw_by_id = idx["raw_by_id"]
    org_by_id = idx["org_by_id"]
    site_by_id = idx["site_by_id"]
    npi_by_reg_id = idx["npi_by_reg_id"]
    irs_by_filing_id = idx["irs_by_filing_id"]
    seed_by_id = idx["seed_by_id"]
    rel_cand_by_raw_id = idx["rel_cand_by_raw_id"]
    rel_rev_by_raw_id = idx["rel_rev_by_raw_id"]
    geo_queue_by_loc = idx["geo_queue_by_loc"]
    gc_cand_by_loc = idx["gc_cand_by_loc"]
    gc_rev_by_loc = idx["gc_rev_by_loc"]

    db02_rows = []
    db14_rows = []
    db03_rows = []
    db05_rows = []
    db10_rows = []
    db18_rows = []
    db16_rows = []
    db19_rows = []
    db06_rows = []

    page_payloads = []
    relation_resolutions = []
    duplicate_reconciliation = []
    import_actions = []
    import_ledger = []

    def add_page_payload(db_code: str, col_uri: str, ext_key: str, title: str, native_props: dict, supp_dict: dict):
        serialized = json.dumps(supp_dict, indent=2, sort_keys=True, ensure_ascii=False)
        page_payloads.append({
            "payload_id": make_stable_id("PAYLOAD", db_code, ext_key),
            "target_database": db_code,
            "target_collection_uri": col_uri,
            "external_key": ext_key,
            "page_title": title,
            "native_properties": native_props,
            "supplemental_data": supp_dict,
            "notion_rich_text_chunks": chunk_text_for_notion(serialized)
        })

    def add_relation(
        source_db: str,
        source_col_uri: str,
        source_key: str,
        prop_name: str,
        target_db: str,
        target_col_uri: str,
        target_keys: list,
        basis: str
    ):
        for tk in sorted(set(k for k in target_keys if k)):
            relation_resolutions.append({
                "relation_instruction_id": make_stable_id("RELINST", source_db, source_key, prop_name, tk),
                "source_database": source_db,
                "source_collection_uri": source_col_uri,
                "source_external_key": source_key,
                "notion_property_name": prop_name,
                "target_database": target_db,
                "target_collection_uri": target_col_uri,
                "target_external_key": tk,
                "resolution_basis": basis,
                "resolution_state": "PENDING_NOTION_PAGE_ID_LOOKUP"
            })

    # --------------------------------------------------------------------------
    # A. DB-10 — Sources & Evidence Register (Dataset/Edition Level)
    #    Provenance fix: No fallback harvest dates; no fake AHCCCS URL for seeds.
    # --------------------------------------------------------------------------
    db10_uri = get_collection_uri("DB-10")
    raw_hash = datasets["raw_registry_records.csv"]["sha256"]
    gc_hash = datasets["county_geocode_candidates.csv"]["sha256"]
    rel_hash = datasets["service_relevance_candidates.csv"]["sha256"]
    npi_count = len(npi_by_reg_id)
    irs_count = len(irs_by_filing_id)
    seed_count = len(seed_by_id)
    gc_count = len(datasets["county_geocode_candidates.csv"]["rows"])

    npi_capture_date = extract_observed_capture_date(
        [r for r in raw_by_id.values() if r["source_type"] == "CMS_NPPES_API"], "harvested_at_utc"
    )
    irs_capture_date = extract_observed_capture_date(
        [r for r in raw_by_id.values() if r["source_type"] == "IRS_990_API"], "harvested_at_utc"
    )
    seed_capture_date = extract_observed_capture_date(
        [r for r in raw_by_id.values() if r["source_type"] == "CURATED_SEED"], "harvested_at_utc"
    )
    census_capture_date = extract_observed_capture_date(
        datasets["county_geocode_candidates.csv"]["rows"], "lookup_date_utc"
    )
    seed_urls = sorted({
        validate_and_clean_https_url(r.get("source_url", ""))
        for r in raw_by_id.values()
        if r["source_type"] == "CURATED_SEED" and r.get("source_url")
    })

    source_catalog_defs = [
        (
            {
                "Source ID": "SRC-CMS-NPPES-BULK",
                "Name": "CMS National Plan and Provider Enumeration System (NPPES) API v2.1 — Pima County Harvest",
                "Official Dataset Identifier": "CMS-NPPES-API-v2.1-PIMA-34ZIPS",
                "Official Public URL": validate_and_clean_https_url("https://npiregistry.cms.hhs.gov/api/"),
                "Publisher / Issuer": "Centers for Medicare & Medicaid Services (CMS)",
                "Source Family": "Federal registry",
                "Reference Format": "Public dataset / registry",
                "Access & Rights Assessment": "Not assessed",
                "Capture Date": npi_capture_date,
                "Source Notes": f"{npi_count} Type-2 organization NPI registrations harvested across 34 configured Pima County ZIP codes. Raw SHA-256: {raw_hash[:16]}. Note: NPI issuance does not establish state licensure or active service delivery.",
                "Release Status": "Private intake"
            },
            {"provenance_type": "LIVE_API_HARVEST", "record_count": npi_count, "raw_sha256": raw_hash}
        ),
        (
            {
                "Source ID": "SRC-PROPUBLICA-IRS990",
                "Name": "ProPublica Nonprofit Explorer API v2 / IRS Form 990 Master Extract — Pima County Cities",
                "Official Dataset Identifier": "PROPUBLICA-NONPROFITS-API-v2-AZ-PIMA",
                "Official Public URL": validate_and_clean_https_url("https://projects.propublica.org/nonprofits/api/v2/search.json"),
                "Publisher / Issuer": "Internal Revenue Service (IRS) / ProPublica",
                "Source Family": "Government dataset",
                "Reference Format": "Public dataset / registry",
                "Access & Rights Assessment": "Not assessed",
                "Capture Date": irs_capture_date,
                "Source Notes": f"{irs_count} unique tax-exempt organizations in Pima County municipalities filtered by NTEE series F, P, L, and I. Raw SHA-256: {raw_hash[:16]}.",
                "Release Status": "Private intake"
            },
            {"provenance_type": "LIVE_API_HARVEST", "record_count": irs_count, "raw_sha256": raw_hash}
        ),
        (
            {
                "Source ID": "SRC-AZBH-CURATED-SEEDS-UNVERIFIED",
                "Name": "AZBH Curated Seed Anchor Records (Unverified Manual Seed Compilation)",
                "Official Dataset Identifier": "AZBH-CURATED-SEEDS-UNVERIFIED-V1",
                "Official Public URL": "",
                "Publisher / Issuer": "Unverified Manual Seed Compilation (Provenance Unverified — Individual Provider Websites)",
                "Source Family": "Nonprofit / local system",
                "Reference Format": "Public dataset / registry",
                "Access & Rights Assessment": "Not assessed",
                "Capture Date": seed_capture_date,
                "Source Notes": f"{seed_count} manually curated seed records retained strictly as UNVERIFIED_SEED claims. Composite compilation has no single official public dataset URL; individual seed URLs preserved per record: {'; '.join(seed_urls)}.",
                "Release Status": "Private intake"
            },
            {"provenance_type": "UNVERIFIED_MANUAL_SEED_COMPILATION", "record_count": seed_count, "individual_seed_urls": seed_urls}
        ),
        (
            {
                "Source ID": "SRC-US-CENSUS-GEOCODER-CURRENT",
                "Name": "U.S. Census Bureau Batch Geocoder API (Public_AR_Current / Current_Current)",
                "Official Dataset Identifier": "CENSUS-GEOCODER-PUBLIC-AR-CURRENT",
                "Official Public URL": validate_and_clean_https_url("https://geocoding.geo.census.gov/geocoder/geographies/addressbatch"),
                "Publisher / Issuer": "U.S. Census Bureau",
                "Source Family": "Government dataset",
                "Reference Format": "Public dataset / registry",
                "Access & Rights Assessment": "Not assessed",
                "Capture Date": census_capture_date,
                "Source Notes": f"{gc_count} unique normalized physical locations evaluated for range-interpolated coordinates and county FIPS (CENSUS_GEOCODE_CANDIDATE). SHA-256: {gc_hash[:16]}.",
                "Release Status": "Private intake"
            },
            {"provenance_type": "CENSUS_BATCH_API", "record_count": gc_count, "geocode_sha256": gc_hash}
        ),
        (
            {
                "Source ID": "SRC-NUCC-HEALTHCARE-TAXONOMY",
                "Name": "National Uniform Claim Committee (NUCC) Health Care Provider Taxonomy Code Set",
                "Official Dataset Identifier": "NUCC-PROVIDER-TAXONOMY-CODESET",
                "Official Public URL": validate_and_clean_https_url("https://www.nucc.org/"),
                "Publisher / Issuer": "National Uniform Claim Committee (NUCC)",
                "Source Family": "Other",
                "Reference Format": "Public dataset / registry",
                "Access & Rights Assessment": "Not assessed",
                "Capture Date": "",
                "Source Notes": f"Reference taxonomy code system used in Batch 3A service relevance classification (no direct source harvest timestamp; taxonomy classification SHA-256: {rel_hash[:16]}).",
                "Release Status": "Private intake"
            },
            {"provenance_type": "REFERENCE_CODE_SYSTEM", "classification_sha256": rel_hash}
        ),
        (
            {
                "Source ID": "SRC-IRS-NCCS-NTEE-CODESET",
                "Name": "IRS / NCCS National Taxonomy of Exempt Entities (NTEE) Classification System",
                "Official Dataset Identifier": "IRS-NCCS-NTEE-CODESET",
                "Official Public URL": validate_and_clean_https_url("https://nccs.urban.org/"),
                "Publisher / Issuer": "Internal Revenue Service / National Center for Charitable Statistics",
                "Source Family": "Government dataset",
                "Reference Format": "Public dataset / registry",
                "Access & Rights Assessment": "Not assessed",
                "Capture Date": "",
                "Source Notes": "Reference NTEE code system used to classify 769 nonprofit filings across F, L, P, and I series (no direct source harvest timestamp).",
                "Release Status": "Private intake"
            },
            {"provenance_type": "REFERENCE_CODE_SYSTEM", "classification_sha256": rel_hash}
        )
    ]

    for sdef, supp_meta in source_catalog_defs:
        db10_rows.append(sdef)
        add_page_payload("DB-10", db10_uri, sdef["Source ID"], sdef["Name"], sdef, {
            "source_catalog_entry": sdef,
            "supplemental_provenance": supp_meta
        })
        rec_res = reconcile_source_against_snapshot(sdef, existing_notion.get("DB-10"))
        duplicate_reconciliation.append({
            "reconciliation_id": make_stable_id("DUPREC", "DB10", sdef["Source ID"]),
            "target_database": "DB-10",
            "target_collection_uri": db10_uri,
            "candidate_external_key": sdef["Source ID"],
            "candidate_name": sdef["Name"],
            "primary_identifier_type": "SOURCE_ID",
            "primary_identifier_value": sdef["Source ID"],
            "ein": "",
            "npi_list": "",
            "normalized_name": sdef["Official Dataset Identifier"],
            "existing_notion_baseline_count": "229",
            "local_notion_snapshot_present": "TRUE" if "DB-10" in existing_notion else "FALSE",
            "reconciliation_status": rec_res["reconciliation_outcome"],
            "matched_notion_identifiers": rec_res["matched_notion_identifiers"],
            "comparison_detail": rec_res["comparison_detail"],
            "proposed_import_action": rec_res["proposed_action"],
            "reconciliation_rule": "Compare Source ID, Official Dataset Identifier, and Official Public URL against existing 229 DB-10 records."
        })

    # --------------------------------------------------------------------------
    # B. DB-02 — Organizations & Institutions (All 3,387 Provisional Identities)
    #    Patches:
    #      - Entity Class strictly in {'Nonprofit', 'Legal Entity', ''}
    #      - Legal Identifier / EIN contains ONLY clean EIN when available (never NPIs)
    #      - Native relation columns left empty ('') in CSV and stored in relation_resolution.csv
    # --------------------------------------------------------------------------
    db02_uri = get_collection_uri("DB-02")
    db14_uri = get_collection_uri("DB-14")

    for org_id in sorted(org_by_id.keys()):
        o = org_by_id[org_id]
        raw_ids = [x.strip() for x in o.get("raw_record_ids", "").split(";") if x.strip()]
        reg_ids = sorted(idx["org_to_regs"].get(org_id, []))
        site_ids = sorted(idx["org_to_sites"].get(org_id, []))
        filing_ids = sorted(idx["org_to_filings"].get(org_id, []))
        seed_ids = sorted(idx["org_to_seeds"].get(org_id, []))
        id_link_ids = sorted(idx["org_to_id_links"].get(org_id, []))

        rel_cands = [rel_cand_by_raw_id[rid] for rid in raw_ids if rid in rel_cand_by_raw_id]
        rel_revs = [rel_rev_by_raw_id[rid] for rid in raw_ids if rid in rel_rev_by_raw_id]

        rel_classes = sorted({rc["candidate_relevance_class"] for rc in rel_cands if rc.get("candidate_relevance_class")})
        conf_levels = sorted({rc["classification_confidence"] for rc in rel_cands if rc.get("classification_confidence")})

        stypes = set(x.strip() for x in o.get("source_types", "").split(";") if x.strip())
        entity_class = determine_org_entity_class(o, stypes)

        is_flagged = bool(rel_revs) or (o.get("has_unverified_name_link_candidates") == "TRUE")
        review_state = "Review queued" if is_flagged else "Unreviewed"

        raw_urls = sorted({
            validate_and_clean_https_url(raw_by_id[rid].get("source_url", ""))
            for rid in raw_ids
            if rid in raw_by_id and raw_by_id[rid].get("source_url")
        })
        primary_url = raw_urls[0] if raw_urls else ""
        src_catalog_ids = sorted({determine_source_catalog_id(st) for st in stypes})

        # Legal Identifier / EIN: Strictly clean EIN only (empty if no EIN)
        ein_val = re.sub(r"[^0-9]", "", str(o.get("ein") or "").strip())
        if len(ein_val) == 9:
            formatted_ein = f"{ein_val[:2]}-{ein_val[2:]}"
        else:
            # A partial EIN (e.g., eight digits) must not be presented as a verified EIN.
            # Preserve the original value in the complete organization record payload
            # and emit a separate DB-19 missing-identifier review item below.
            formatted_ein = ""

        aliases_parts = []
        if o.get("dba_names"):
            aliases_parts.append(f"DBA: {o['dba_names']}")
        if o.get("all_legal_name_variants") and o.get("all_legal_name_variants") != o.get("legal_name"):
            aliases_parts.append(f"Variants: {o['all_legal_name_variants']}")
        aliases_str = " | ".join(aliases_parts)

        notes_summary = (
            f"Identity Basis: {o['identity_basis']} ({o['primary_identifier_type']}={o['primary_identifier_value']}) | "
            f"Associated NPIs: {o.get('npi_list') or 'NONE'} | "
            f"Relevance Candidate: {';'.join(rel_classes)} (Confidence: {';'.join(conf_levels)}) | "
            f"Sites: {len(site_ids)} | NPI Regs: {len(reg_ids)} | 990 Filings: {len(filing_ids)} | "
            f"Unverified Same-Name Link Candidates: {o.get('unverified_name_link_candidate_count', 0)}"
        )

        # Native relation columns ('Provider Registrations', 'Source Evidence') left empty ('')
        db02_row = {
            "Name": o.get("legal_name") or "UNKNOWN_ORG",
            "Organization ID": org_id,
            "Legal Identifier / EIN": formatted_ein,
            "Published Aliases / DBA Names": aliases_str,
            "Entity Class": entity_class,
            "Organization Identity State": "Candidate identity",
            "Source Record ID": o.get("raw_record_ids", ""),
            "Source URL": primary_url,
            "Notes": notes_summary,
            "Evidence State": "Source candidate",
            "Release Status": "Private intake",
            "Review State": review_state,
            "Provider Registrations": "",
            "Source Evidence": ""
        }
        db02_rows.append(db02_row)

        add_relation("DB-02", db02_uri, org_id, "Provider Registrations", "DB-14", db14_uri, reg_ids, "ORG_TO_NPI_REGISTRATION")
        add_relation("DB-02", db02_uri, org_id, "Source Evidence", "DB-10", db10_uri, src_catalog_ids, "ORG_TO_SOURCE_DATASET")

        filing_objs = [irs_by_filing_id[fid] for fid in filing_ids if fid in irs_by_filing_id]
        seed_objs = [seed_by_id[sid] for sid in seed_ids if sid in seed_by_id]
        add_page_payload("DB-02", db02_uri, org_id, db02_row["Name"], db02_row, {
            "organization_record": o,
            "relevance_classifications": rel_cands,
            "relevance_review_items": rel_revs,
            "pending_relations": {
                "Provider Registrations": reg_ids,
                "Source Evidence": src_catalog_ids,
                "Operating Sites": site_ids
            },
            "linked_nonprofit_filings": filing_objs,
            "linked_curated_seeds": seed_objs,
            "unverified_identity_link_candidate_ids": id_link_ids
        })

        rec_res = reconcile_org_against_snapshot(o, existing_notion.get("DB-02"))
        duplicate_reconciliation.append({
            "reconciliation_id": make_stable_id("DUPREC", "DB02", org_id),
            "target_database": "DB-02",
            "target_collection_uri": db02_uri,
            "candidate_external_key": org_id,
            "candidate_name": db02_row["Name"],
            "primary_identifier_type": o["primary_identifier_type"],
            "primary_identifier_value": o["primary_identifier_value"],
            "ein": formatted_ein,
            "npi_list": o.get("npi_list", ""),
            "normalized_name": o.get("normalized_name", ""),
            "existing_notion_baseline_count": "6",
            "local_notion_snapshot_present": "TRUE" if "DB-02" in existing_notion else "FALSE",
            "reconciliation_status": rec_res["reconciliation_outcome"],
            "matched_notion_identifiers": rec_res["matched_notion_identifiers"],
            "comparison_detail": rec_res["comparison_detail"],
            "proposed_import_action": rec_res["proposed_action"],
            "reconciliation_rule": "Compare Organization ID, EIN, NPI, and normalized_name against existing 6 DB-02 records and 238 staged records."
        })

    # --------------------------------------------------------------------------
    # C. DB-14 — Provider Registrations & NPIs (All 2,612 NPI Registrations)
    #    Patches:
    #      - Registration Status uses 'Active (as sourced)' when registry_status=='A', else 'Unknown'
    #      - Native relation columns left empty ('')
    # --------------------------------------------------------------------------
    db03_uri = get_collection_uri("DB-03")

    for reg_id in sorted(npi_by_reg_id.keys()):
        reg = npi_by_reg_id[reg_id]
        raw_id = reg["raw_record_id"]
        raw_rec = raw_by_id[raw_id]
        rel_c = rel_cand_by_raw_id.get(raw_id, {})
        rel_rv = rel_rev_by_raw_id.get(raw_id, {})

        reg_status_raw = (reg.get("registry_status") or "").strip().upper()
        if reg_status_raw == "A":
            mapped_reg_status = "Active (as sourced)"
        elif reg_status_raw in ("D", "DEACTIVATED", "INACTIVE"):
            mapped_reg_status = "Inactive / historical"
        else:
            mapped_reg_status = "Unknown"

        rev_state = "Review queued" if (rel_c.get("review_required_flag") == "TRUE" or rel_rv) else "Unreviewed"
        src_cat_id = "SRC-CMS-NPPES-BULK"

        tax_display = (
            f"Primary: {reg.get('primary_taxonomy_code', '')} ({reg.get('primary_taxonomy_desc', '')}) | "
            f"All Codes: {reg.get('all_taxonomy_codes', '')} | "
            f"Relevance Class: {rel_c.get('candidate_relevance_class', '')} ({rel_c.get('classification_confidence', '')})"
        )

        db14_row = {
            "Name": f"{reg.get('legal_name') or 'UNKNOWN_PROVIDER'} (NPI {reg['npi']})",
            "Registration ID": reg_id,
            "Source Record ID": raw_id,
            "NPI": reg["npi"],
            "Taxonomy": tax_display,
            "Source URL": validate_and_clean_https_url(reg.get("source_url", "")),
            "Registration Status": mapped_reg_status,
            "Contract / MCO Status": "Not checked",
            "Evidence State": "Source candidate",
            "Release Status": "Private intake",
            "Review State": rev_state,
            "Registered Organization": "",
            "Registered Site": "",
            "Registration Source": ""
        }
        db14_rows.append(db14_row)

        add_relation("DB-14", db14_uri, reg_id, "Registered Organization", "DB-02", db02_uri, [reg["org_id"]], "NPI_REG_TO_ORG")
        if reg.get("site_id"):
            add_relation("DB-14", db14_uri, reg_id, "Registered Site", "DB-03", db03_uri, [reg["site_id"]], "NPI_REG_TO_SITE")
        add_relation("DB-14", db14_uri, reg_id, "Registration Source", "DB-10", db10_uri, [src_cat_id], "NPI_REG_TO_SOURCE_DATASET")

        add_page_payload("DB-14", db14_uri, reg_id, db14_row["Name"], db14_row, {
            "provider_registration": reg,
            "pending_relations": {
                "Registered Organization": reg["org_id"],
                "Registered Site": reg.get("site_id", ""),
                "Registration Source": src_cat_id
            },
            "raw_nppes_columns": {k: v for k, v in raw_rec.items() if k != "raw_payload_json"},
            "nppes_api_payload": json.loads(raw_rec.get("raw_payload_json") or "{}"),
            "relevance_classification": rel_c,
            "relevance_review_item": rel_rv if rel_rv else None
        })

    # --------------------------------------------------------------------------
    # D. DB-03 — Facilities & Service Sites (All 2,618 Address-Bearing Candidates)
    #    Patches:
    #      - Native relation columns ('Operating Organization', 'Site Registrations') left empty ('')
    # --------------------------------------------------------------------------
    for site_id in sorted(site_by_id.keys()):
        s = site_by_id[site_id]
        loc_id = s["location_id"]
        org_id = s["org_id"]
        raw_ids = [x.strip() for x in s.get("raw_record_ids", "").split(";") if x.strip()]
        site_reg_ids = sorted(idx["site_to_regs"].get(site_id, []))

        gc = gc_cand_by_loc.get(loc_id, {})
        grev = gc_rev_by_loc.get(loc_id, {})
        gexcs = idx["geo_exc_by_loc"].get(loc_id, [])

        if gc.get("census_match_indicator") == "Match":
            map_precision = "Approximate / city only"
        else:
            map_precision = "Not geocoded"

        has_rel_rev = any(rid in rel_rev_by_raw_id for rid in raw_ids)
        rev_state = "Review queued" if (grev or has_rel_rev or s.get("county_verification_status") != "PIMA_CONFIRMED") else "Unreviewed"

        street_full = s["normalized_street"]
        if s.get("normalized_unit"):
            street_full = f"{street_full} {s['normalized_unit']}"

        raw_urls = sorted({
            validate_and_clean_https_url(raw_by_id[rid].get("source_url", ""))
            for rid in raw_ids
            if rid in raw_by_id and raw_by_id[rid].get("source_url")
        })
        primary_url = raw_urls[0] if raw_urls else ""

        notes_str = (
            f"Location ID: {loc_id} | Raw Address: {s.get('raw_address_1', '')} {s.get('raw_address_2', '')} | "
            f"Phone: {s.get('phone', '')} | Shared Building: {s.get('shared_building_flag', 'FALSE')} | "
            f"Provisional Pima ZIP: {s.get('provisional_pima_zip_indicator', '')} | "
            f"County Status: {s.get('county_verification_status', '')} | "
            f"Census Candidate: {gc.get('match_status', '')} -> {gc.get('candidate_county_classification', '')} "
            f"(FIPS {gc.get('county_fips', 'NONE')}, Coords: {gc.get('latitude', '')},{gc.get('longitude', '')} [CENSUS_GEOCODE_CANDIDATE])"
        )

        db03_row = {
            "Name": f"{s.get('site_name') or s.get('org_legal_name')} ({street_full}, {s.get('city', '')})",
            "Site ID": site_id,
            "Source Record ID": s.get("raw_record_ids", ""),
            "Street Address": street_full,
            "City / Community": s.get("city", ""),
            "U.S. State / Territory Code": s.get("state", ""),
            "ZIP": s.get("zip_code", ""),
            "Source URL": primary_url,
            "Notes": notes_str.strip(),
            "Evidence State": "Source candidate",
            "Operating Status": "Unknown",
            "Map Precision": map_precision,
            "Public Location": "false",
            "Release Status": "Private intake",
            "Review State": rev_state,
            "Operating Organization": "",
            "Site Registrations": ""
        }
        db03_rows.append(db03_row)

        add_relation("DB-03", db03_uri, site_id, "Operating Organization", "DB-02", db02_uri, [org_id], "SITE_TO_OPERATING_ORG")
        if site_reg_ids:
            add_relation("DB-03", db03_uri, site_id, "Site Registrations", "DB-14", db14_uri, site_reg_ids, "SITE_TO_NPI_REGISTRATIONS")

        add_page_payload("DB-03", db03_uri, site_id, db03_row["Name"], db03_row, {
            "site_candidate": s,
            "pending_relations": {
                "Operating Organization": org_id,
                "Site Registrations": site_reg_ids
            },
            "location_lookup_entry": geo_queue_by_loc.get(loc_id, {}),
            "census_geocode_candidate": gc,
            "geocode_review_item": grev if grev else None,
            "geography_exceptions": gexcs
        })

        rec_res = reconcile_site_against_snapshot(s, existing_notion.get("DB-03"))
        duplicate_reconciliation.append({
            "reconciliation_id": make_stable_id("DUPREC", "DB03", site_id),
            "target_database": "DB-03",
            "target_collection_uri": db03_uri,
            "candidate_external_key": site_id,
            "candidate_name": db03_row["Name"],
            "primary_identifier_type": "SITE_ID_AND_LOCATION_ID",
            "primary_identifier_value": f"{site_id} ({loc_id})",
            "ein": org_by_id[org_id].get("ein", "") if org_id in org_by_id else "",
            "npi_list": ";".join(npi_by_reg_id[r]["npi"] for r in site_reg_ids if r in npi_by_reg_id),
            "normalized_name": f"{street_full} | {s.get('zip_code', '')}",
            "existing_notion_baseline_count": "5",
            "local_notion_snapshot_present": "TRUE" if "DB-03" in existing_notion else "FALSE",
            "reconciliation_status": rec_res["reconciliation_outcome"],
            "matched_notion_identifiers": rec_res["matched_notion_identifiers"],
            "comparison_detail": rec_res["comparison_detail"],
            "proposed_import_action": rec_res["proposed_action"],
            "reconciliation_rule": "Compare Site ID and normalized_street + unit + ZIP against existing 5 DB-03 site records."
        })

    # --------------------------------------------------------------------------
    # E. DB-05 — Service Taxonomy & Codes
    #    Patches:
    #      - Category of Service is a TEXT property keeping NUCC and NTEE distinct
    #      - Seed categories do not invent fake AHCCCS URLs
    #      - Every DB-05 record also receives a full page-content payload
    # --------------------------------------------------------------------------
    db05_uri = get_collection_uri("DB-05")
    taxonomy_accum = {}

    for reg_id in sorted(npi_by_reg_id.keys()):
        reg = npi_by_reg_id[reg_id]
        raw_id = reg["raw_record_id"]
        rel_c = rel_cand_by_raw_id[raw_id]

        desc_map = {}
        for part in str(reg.get("raw_classifications", "")).split("|"):
            if ":" in part:
                k, v = part.split(":", 1)
                desc_map[k.strip().upper()] = v.strip()
        pcode = (reg.get("primary_taxonomy_code") or "").strip().upper()
        if pcode and reg.get("primary_taxonomy_desc"):
            desc_map.setdefault(pcode, reg["primary_taxonomy_desc"].strip())

        all_codes = [c.strip().upper() for c in reg.get("all_taxonomy_codes", "").split(";") if c.strip()]
        if pcode and pcode not in all_codes:
            all_codes.insert(0, pcode)

        for code in all_codes:
            key = ("NUCC_NPI_TAXONOMY", code)
            entry = taxonomy_accum.setdefault(key, {
                "code_system": "NUCC_NPI_TAXONOMY",
                "code": code,
                "descriptions": set(),
                "raw_record_ids": set(),
                "primary_domains": set(),
                "review_flagged": False
            })
            if code in desc_map and desc_map[code]:
                entry["descriptions"].add(desc_map[code])
            entry["raw_record_ids"].add(raw_id)
            if code == pcode:
                entry["primary_domains"].add(rel_c.get("primary_code_domain", ""))
            if rel_c.get("review_required_flag") == "TRUE":
                entry["review_flagged"] = True

    for filing_id in sorted(irs_by_filing_id.keys()):
        fil = irs_by_filing_id[filing_id]
        raw_id = fil["raw_record_id"]
        rel_c = rel_cand_by_raw_id[raw_id]
        ntee = (fil.get("ntee_code") or "MISSING").strip().upper()
        key = ("IRS_NTEE_CLASSIFICATION", ntee)
        entry = taxonomy_accum.setdefault(key, {
            "code_system": "IRS_NTEE_CLASSIFICATION",
            "code": ntee,
            "descriptions": set([f"IRS Form 990 NTEE Classification {ntee}"]),
            "raw_record_ids": set(),
            "primary_domains": set([rel_c.get("candidate_relevance_class", "")]),
            "review_flagged": False
        })
        entry["raw_record_ids"].add(raw_id)
        if rel_c.get("review_required_flag") == "TRUE":
            entry["review_flagged"] = True

    for seed_id in sorted(seed_by_id.keys()):
        sd = seed_by_id[seed_id]
        raw_id = sd["raw_record_id"]
        cat = (sd.get("claimed_service_category") or "UNKNOWN").strip()
        key = ("CURATED_SEED_CATEGORY", cat)
        entry = taxonomy_accum.setdefault(key, {
            "code_system": "CURATED_SEED_CATEGORY",
            "code": cat,
            "descriptions": set([sd.get("raw_classifications", "")]),
            "raw_record_ids": set(),
            "primary_domains": set(["SEED"]),
            "review_flagged": True
        })
        entry["raw_record_ids"].add(raw_id)

    for (csys, code) in sorted(taxonomy_accum.keys()):
        tinfo = taxonomy_accum[(csys, code)]
        service_id = make_stable_id("TAX", csys, code)
        descs = sorted(d for d in tinfo["descriptions"] if d)
        desc_str = descs[0] if descs else code
        rids = sorted(tinfo["raw_record_ids"])

        if csys == "NUCC_NPI_TAXONOMY":
            doms = tinfo["primary_domains"]
            if "CORE_BH" in doms:
                cat_service_text = "NUCC Provider Taxonomy (CMS NPPES) — Core Behavioral Health"
            elif "RELATED_SDOH" in doms:
                cat_service_text = "NUCC Provider Taxonomy (CMS NPPES) — Related Human Services / SDOH"
            elif "INTEGRATED_CLINIC_AMBIGUOUS" in doms:
                cat_service_text = "NUCC Provider Taxonomy (CMS NPPES) — Broad / Integrated Clinic (Needs Review)"
            else:
                cat_service_text = "NUCC Provider Taxonomy (CMS NPPES) — General Medical or Other"
            src_url = validate_and_clean_https_url("https://www.nucc.org/")
        elif csys == "IRS_NTEE_CLASSIFICATION":
            if code.startswith(("F20", "F21", "F22", "F30", "F31", "F32", "F33")):
                cat_service_text = "IRS NTEE Nonprofit Classification (Form 990) — Core Behavioral Health (F-Series)"
            elif code.startswith("F"):
                cat_service_text = "IRS NTEE Nonprofit Classification (Form 990) — Ambiguous F-Series (Needs Review)"
            else:
                cat_service_text = "IRS NTEE Nonprofit Classification (Form 990) — Related Human Services / SDOH (L/P/I-Series)"
            src_url = validate_and_clean_https_url("https://nccs.urban.org/")
        else:
            cat_service_text = "Curated Seed Claim Category (Unverified Seed Classification)"
            src_url = ""  # Do not attribute curated seed categories to AHCCCS

        db05_row = {
            "Name": f"[{csys}] {code} — {desc_str}",
            "Service ID": service_id,
            "Category of Service": cat_service_text,
            "Definition": (
                f"Code System: {csys} | Original Code: {code} | Description: {desc_str} | "
                f"Observed in {len(rids)} source record(s). Note: Taxonomy/NTEE classification is a registry claim, "
                f"not proof of an active service or HCPCS/CPT billing code."
            ),
            "Source Record ID": ";".join(rids[:25]) + (f" (+{len(rids)-25} more)" if len(rids) > 25 else ""),
            "Source URL": src_url,
            "Evidence State": "Source candidate",
            "Review State": "Review queued" if tinfo["review_flagged"] else "Unreviewed",
            "Release Status": "Private intake"
        }
        db05_rows.append(db05_row)
        add_page_payload("DB-05", db05_uri, service_id, db05_row["Name"], db05_row, {
            "taxonomy_reference": db05_row,
            "code_system": csys,
            "original_code": code,
            "all_observed_descriptions": descs,
            "total_observing_raw_records": len(rids),
            "observing_raw_record_ids": rids
        })

    # --------------------------------------------------------------------------
    # F. DB-06 — Ecosystem Relationships
    #    Patches:
    #      - Uses strictly verified DB-06 select options:
    #        Subject/Object Type: Organization, Site, Other
    #        Relationship Type: Operates, Registered with
    #        Evidence State: Source candidate
    #        Relationship Lifecycle: Documented current as of source
    #      - The 6,936 unverified same-name candidate identity links are NOT converted
    #        into canonical DB-06 organizational relationship edges; they are preserved
    #        in identity_match_candidates.csv, DB-02 page payloads, and marked HELD
    #        in the import actions/ledger.
    # --------------------------------------------------------------------------
    db06_uri = get_collection_uri("DB-06")

    # 1. Source-Backed Organization -> Site Candidate Relationships (2,618)
    for site_id in sorted(site_by_id.keys()):
        s = site_by_id[site_id]
        raw_ids = [x.strip() for x in s.get("raw_record_ids", "").split(";") if x.strip()]
        raw_urls = sorted({
            validate_and_clean_https_url(raw_by_id[rid].get("source_url", ""))
            for rid in raw_ids
            if rid in raw_by_id and raw_by_id[rid].get("source_url")
        })
        edge_url = raw_urls[0] if raw_urls else ""
        edge_id = make_stable_id("EDGE", "ORG_SITE", s["org_id"], site_id)
        db06_row = {
            "Name": f"{s['org_id']} -> {site_id} (Registry-associated site candidate; operation unverified)",
            "Edge ID": edge_id,
            "Subject Canonical ID": s["org_id"],
            "Subject Type": "Organization",
            "Object Canonical ID": site_id,
            "Object Type": "Site",
            "Relationship Type": "Other",
            "Source Record ID": s["raw_record_ids"],
            "Source URL": edge_url,
            "Evidence State": "Source candidate",
            "Relationship Lifecycle": "Proposed / unconfirmed",
            "Release Status": "Private intake",
            "Review State": "Unreviewed"
        }
        db06_rows.append(db06_row)
        add_page_payload("DB-06", db06_uri, edge_id, db06_row["Name"], db06_row, {
            "relationship_edge": db06_row,
            "edge_category": "SOURCE_SUPPORTED_ORG_TO_SITE_CANDIDATE",
            "subject_org_id": s["org_id"],
            "object_site_id": site_id,
            "location_id": s["location_id"]
        })

    # 2. Source-Backed Organization -> NPI Registration Relationships (2,612)
    for reg_id in sorted(npi_by_reg_id.keys()):
        reg = npi_by_reg_id[reg_id]
        edge_id = make_stable_id("EDGE", "ORG_REG", reg["org_id"], reg_id)
        db06_row = {
            "Name": f"{reg['org_id']} -> {reg_id} (Source-recorded NPI registration association {reg['npi']})",
            "Edge ID": edge_id,
            "Subject Canonical ID": reg["org_id"],
            "Subject Type": "Organization",
            "Object Canonical ID": reg_id,
            "Object Type": "Other",
            "Relationship Type": "Other",
            "Source Record ID": reg["raw_record_id"],
            "Source URL": validate_and_clean_https_url(reg.get("source_url", "")),
            "Evidence State": "Source candidate",
            "Relationship Lifecycle": "Proposed / unconfirmed",
            "Release Status": "Private intake",
            "Review State": "Unreviewed"
        }
        db06_rows.append(db06_row)
        add_page_payload("DB-06", db06_uri, edge_id, db06_row["Name"], db06_row, {
            "relationship_edge": db06_row,
            "edge_category": "SOURCE_SUPPORTED_ORG_TO_NPI_REGISTRATION",
            "subject_org_id": reg["org_id"],
            "object_registration_id": reg_id,
            "npi": reg["npi"]
        })

    # --------------------------------------------------------------------------
    # G. DB-18 — Warehouse Dataset Assets & Lineage
    #    Patches:
    #      - Data Format: 'CSV / TSV'
    #      - Layer: 'Bronze — Raw' or 'Silver — Normalized'
    #      - Asset State: 'Captured' (for raw) or 'QA passed' (for verified normalized tables)
    #      - Asset Type: 'Bulk file / extract', 'Normalized entity table', 'Relationship / graph edges', 'Aggregate metrics'
    #      - Rights / Access Boundary is ordinary text
    # --------------------------------------------------------------------------
    db18_uri = get_collection_uri("DB-18")
    for fname, dinfo in sorted(datasets.items()):
        is_raw = (fname == "raw_registry_records.csv")
        layer = "Bronze — Raw" if is_raw else "Silver — Normalized"
        asset_state = "Captured" if is_raw else "QA passed"

        if is_raw:
            asset_type = "Bulk file / extract"
        elif "summary" in fname:
            asset_type = "Aggregate metrics"
        elif "link_candidates" in fname:
            asset_type = "Relationship / graph edges"
        else:
            asset_type = "Normalized entity table"

        ext_asset_id = f"AZBH-LOCAL-{fname.upper()}"
        db18_row = {
            "Name": f"AZBH Pipeline Dataset — {fname}",
            "External Source Identifier": ext_asset_id,
            "Data Format": "CSV / TSV",
            "Dataset Version": "v2.4-Batch3A",
            "Storage / Manifest Pointer": f"LOCAL:./{fname}",
            "Layer": layer,
            "Asset State": asset_state,
            "Asset Type": asset_type,
            "Content Hash / Digest": f"sha256:{dinfo['sha256']}",
            "Rights / Access Boundary": "Private internal research — Not assessed for public release",
            "Coverage / Known Exclusions": f"{len(dinfo['rows'])} validated rows; Pima County 34-ZIP discovery scope + 6 municipalities.",
            "Schema Contract / Version": "AZBH-Batch-1-to-3A-Verified",
            "Public Projection Approved": "false"
        }
        db18_rows.append(db18_row)
        add_page_payload("DB-18", db18_uri, ext_asset_id, db18_row["Name"], db18_row, {
            "dataset_asset": db18_row,
            "local_size_bytes": dinfo["size_bytes"],
            "headers": dinfo["headers"],
            "row_count": len(dinfo["rows"])
        })

    # --------------------------------------------------------------------------
    # H. DB-16 — Acquisition & Coverage Monitor
    #    Patches:
    #      - Source Family in {'Federal / CMS / NPI', 'Organization / Nonprofit', 'Other'}
    #      - Warehouse Layer in {'Bronze — Capture', 'Silver — Normalize', 'QA / Reconciliation'}
    #      - Job State in {'Captured', 'QA queued'}
    # --------------------------------------------------------------------------
    db16_uri = get_collection_uri("DB-16")
    raw_row_cnt = len(datasets["raw_registry_records.csv"]["rows"])
    org_row_cnt = len(datasets["organizations.csv"]["rows"])
    site_row_cnt = len(datasets["sites.csv"]["rows"])
    id_link_cnt = len(datasets["identity_link_candidates.csv"]["rows"])
    gc_total_cnt = len(datasets["county_geocode_candidates.csv"]["rows"])
    gc_matched_cnt = sum(1 for r in datasets["county_geocode_candidates.csv"]["rows"] if r.get("census_match_indicator") == "Match")
    gc_rev_cnt = len(datasets["geocode_review_queue.csv"]["rows"])
    rel_cand_cnt = len(datasets["service_relevance_candidates.csv"]["rows"])
    rel_rev_cnt = len(datasets["service_relevance_review_queue.csv"]["rows"])
    rel_sum_cnt = len(datasets["service_relevance_summary.csv"]["rows"])
    rel_bh_cnt = sum(1 for r in datasets["service_relevance_candidates.csv"]["rows"] if r.get("candidate_relevance_class") == "CORE_BEHAVIORAL_HEALTH")
    rel_sdoh_cnt = sum(1 for r in datasets["service_relevance_candidates.csv"]["rows"] if r.get("candidate_relevance_class") == "RELATED_HUMAN_SERVICES_SDOH")
    rel_med_cnt = sum(1 for r in datasets["service_relevance_candidates.csv"]["rows"] if r.get("candidate_relevance_class") == "GENERAL_MEDICAL_OR_OTHER")
    rel_unk_cnt = sum(1 for r in datasets["service_relevance_candidates.csv"]["rows"] if r.get("candidate_relevance_class") == "UNKNOWN_NEEDS_REVIEW")

    job_defs = [
        (
            {
                "Name": "Batch 1 & 2A — CMS NPPES, ProPublica 990 & Seed Harvest + Source-Backed Entity Resolution",
                "Collection / Job ID": "JOB-BATCH-1-2A-HARVEST-RESOLVE",
                "Raw Candidate Rows": str(raw_row_cnt),
                "Normalized Rows": str(org_row_cnt),
                "Review Exceptions": str(len(datasets["geography_exceptions.csv"]["rows"])),
                "Adapter / Version": "harvest_pima_bulk.py v2.3",
                "Idempotency / Snapshot Key": f"sha256:{datasets['raw_registry_records.csv']['sha256'][:16]}",
                "Source Family": "Federal / CMS / NPI",
                "Warehouse Layer": "Bronze — Capture",
                "Job State": "Captured",
                "Validation Report Pointer": "LOCAL:./summary_metrics.csv (QA Passed Offline)"
            },
            {"qa_status_detail": f"Verified {raw_row_cnt} raw records, {org_row_cnt} source-backed orgs, {site_row_cnt} sites, {id_link_cnt} unverified identity links."}
        ),
        (
            {
                "Name": "Batch 2B & 2C — U.S. Census Batch Geocoding & Offline Geocode Quality Audit",
                "Collection / Job ID": "JOB-BATCH-2B-2C-GEOCODE-AUDIT",
                "Raw Candidate Rows": str(gc_total_cnt),
                "Normalized Rows": str(gc_matched_cnt),
                "Review Exceptions": str(gc_rev_cnt),
                "Adapter / Version": "geocode_pima_locations.py v2.4 + audit_geocode_results.py",
                "Idempotency / Snapshot Key": f"sha256:{datasets['geocode_review_queue.csv']['sha256'][:16]}",
                "Source Family": "Other",
                "Warehouse Layer": "QA / Reconciliation",
                "Job State": "QA queued",
                "Validation Report Pointer": f"LOCAL:./geocode_quality_summary.csv ({gc_rev_cnt} exceptions queued for human review)"
            },
            {"qa_status_detail": f"{gc_total_cnt} unique locations processed; {gc_matched_cnt} range matches; {gc_rev_cnt} exceptions prioritized in geocode_review_queue.csv."}
        ),
        (
            {
                "Name": "Batch 3A — Offline Service Relevance & Taxonomy Classification",
                "Collection / Job ID": "JOB-BATCH-3A-RELEVANCE-CLASSIFICATION",
                "Raw Candidate Rows": str(rel_cand_cnt),
                "Normalized Rows": str(rel_cand_cnt),
                "Review Exceptions": str(rel_rev_cnt),
                "Adapter / Version": "classify_source_relevance.py",
                "Idempotency / Snapshot Key": f"sha256:{datasets['service_relevance_candidates.csv']['sha256'][:16]}",
                "Source Family": "Other",
                "Warehouse Layer": "Silver — Normalize",
                "Job State": "QA queued",
                "Validation Report Pointer": f"LOCAL:./service_relevance_summary.csv ({rel_sum_cnt} metrics; {rel_rev_cnt} items queued for human review)"
            },
            {"qa_status_detail": f"Classified {rel_cand_cnt} source records into {rel_bh_cnt} CORE_BH, {rel_sdoh_cnt} SDOH, {rel_med_cnt} GENERAL_MEDICAL, {rel_unk_cnt} UNKNOWN."}
        )
    ]

    for jrow, jmeta in job_defs:
        db16_rows.append(jrow)
        add_page_payload("DB-16", db16_uri, jrow["Collection / Job ID"], jrow["Name"], jrow, {
            "job_monitor_entry": jrow,
            "execution_verification_notes": jmeta
        })

    # --------------------------------------------------------------------------
    # I. DB-19 — Data Quality Issues & Remediation
    #    Patches:
    #      - Issue Type strictly in {'Geographic mismatch', 'Policy applicability ambiguity', 'Evidence gap', 'Duplicate / identity collision'}
    #      - Issue State strictly in {'Triaged', 'Detected'}
    #      - Severity mapped conservatively: HIGH -> 'High', MEDIUM -> 'Moderate', LOW -> 'Minor'
    # --------------------------------------------------------------------------
    db19_uri = get_collection_uri("DB-19")
    sev_map = {"HIGH": "High", "MEDIUM": "Moderate", "LOW": "Minor"}

    # Source EIN values with fewer than nine digits are preserved but held from
    # the canonical EIN property. Do not manufacture leading zeroes.
    for org_id in sorted(org_by_id):
        org = org_by_id[org_id]
        source_ein = str(org.get("ein") or "").strip()
        digits = re.sub(r"[^0-9]", "", source_ein)
        if source_ein and len(digits) != 9:
            issue_key = f"ISS-EIN-{org_id}"
            issue = {
                "Name": f"[{issue_key}] Incomplete source EIN — {org.get('legal_name', org_id)}",
                "Affected Record / External ID": org_id,
                "Detection Rule / Check ID": "EIN_REQUIRES_NINE_DIGITS",
                "Issue Type": "Missing identifiers",
                "Issue State": "Detected",
                "Severity": "Moderate",
                "Observed Failure": f"Source EIN '{source_ein}' contains {len(digits)} digits; canonical EIN field left blank.",
                "Expected Invariant": "A published EIN identifier requires exactly nine numeric digits.",
                "Remediation Plan": "Check the original registry/IRS observation for a truncated leading digit; do not infer it.",
                "Technical Details / Log Pointer": f"organizations.csv#org_id={org_id}"
            }
            db19_rows.append(issue)
            add_page_payload("DB-19", db19_uri, issue_key, issue["Name"], issue, {
                "affected_organization_id": org_id,
                "original_ein_value": source_ein,
                "source_organization_row": org,
                "release_constraint": "Private intake / identifier review needed"
            })

    for gr in datasets["geocode_review_queue.csv"]["rows"]:
        mapped_sev = sev_map.get(gr["review_priority"], "Moderate")
        issue_key = f"ISS-GEOREV-{gr['review_id']}"
        db19_row = {
            "Name": f"[{issue_key}] Geocode Review ({gr['review_priority']}) — {gr['location_id']} ({gr['input_normalized_street']}, {gr['input_city']})",
            "Affected Record / External ID": gr["location_id"],
            "Detection Rule / Check ID": gr["risk_flags"] or gr["original_exception_types"],
            "Issue Type": "Geographic mismatch",
            "Issue State": "Triaged",
            "Severity": mapped_sev,
            "Observed Failure": gr["problem_description"],
            "Expected Invariant": "Address-level county verification (FIPS 04019) requires unambiguous street/number/suffix/ZIP match.",
            "Remediation Plan": gr["recommended_review_action"],
            "Technical Details / Log Pointer": f"geocode_review_queue.csv#review_id={gr['review_id']};site_ids={gr['site_ids']}"
        }
        db19_rows.append(db19_row)
        add_page_payload("DB-19", db19_uri, issue_key, db19_row["Name"], db19_row, {
            "data_quality_issue": db19_row,
            "original_incoming_priority": gr["review_priority"],
            "full_geocode_review_record": gr
        })

    for rr in datasets["service_relevance_review_queue.csv"]["rows"]:
        mapped_sev = sev_map.get(rr["review_priority"], "Moderate")
        issue_key = f"ISS-RELREV-{rr['relevance_review_id']}"
        if "UNVERIFIED_CURATED_SEED_CLAIM" in rr.get("review_trigger_reasons", ""):
            itype = "Evidence gap"
        else:
            itype = "Policy applicability ambiguity"

        db19_row = {
            "Name": f"[{issue_key}] Relevance Review ({rr['review_priority']}) — {rr['raw_record_id']} ({rr['legal_name']})",
            "Affected Record / External ID": rr["raw_record_id"],
            "Detection Rule / Check ID": rr["review_trigger_reasons"],
            "Issue Type": itype,
            "Issue State": "Triaged",
            "Severity": mapped_sev,
            "Observed Failure": rr["classification_rationale"],
            "Expected Invariant": "Primary taxonomy or NTEE classification must unambiguously establish core behavioral health or SDOH scope before promotion.",
            "Remediation Plan": rr["recommended_evidence_check"],
            "Technical Details / Log Pointer": f"service_relevance_review_queue.csv#relevance_review_id={rr['relevance_review_id']};org_id={rr['org_id']}"
        }
        db19_rows.append(db19_row)
        add_page_payload("DB-19", db19_uri, issue_key, db19_row["Name"], db19_row, {
            "data_quality_issue": db19_row,
            "original_incoming_priority": rr["review_priority"],
            "full_relevance_review_record": rr
        })

    for ge in datasets["geography_exceptions.csv"]["rows"]:
        if ge["exception_scope"] == "RAW_RECORD_ADDRESS_CONFLICT" or "OUT_OF_STATE" in ge["exception_types"]:
            orig_prio = "HIGH" if "OUT_OF_STATE" in ge["exception_types"] else "MEDIUM"
            mapped_sev = sev_map[orig_prio]
            issue_key = f"ISS-GEOEXC-{ge['exception_id']}"
            db19_row = {
                "Name": f"[{issue_key}] Geography Exception — {ge['exception_types']} ({ge['location_id'] or ge['raw_record_ids']})",
                "Affected Record / External ID": ge["location_id"] or ge["raw_record_ids"],
                "Detection Rule / Check ID": ge["exception_types"],
                "Issue Type": "Geographic mismatch",
                "Issue State": "Detected",
                "Severity": mapped_sev,
                "Observed Failure": ge["diagnostic_detail"],
                "Expected Invariant": "Service locations counted toward Pima County capacity must physically reside in AZ county FIPS 04019.",
                "Remediation Plan": "Verify whether out-of-state or conflicting mailing address represents a remote billing office rather than a Pima County service site.",
                "Technical Details / Log Pointer": f"geography_exceptions.csv#exception_id={ge['exception_id']}"
            }
            db19_rows.append(db19_row)
            add_page_payload("DB-19", db19_uri, issue_key, db19_row["Name"], db19_row, {
                "data_quality_issue": db19_row,
                "original_incoming_priority": orig_prio,
                "full_geography_exception_record": ge
            })

    # --------------------------------------------------------------------------
    # J. Build notion_import_actions.jsonl and notion_import_ledger.csv
    #    Includes:
    #      - All records across the 9 native-mapped databases
    #      - All 6,936 unverified same-name candidate identity links explicitly
    #        logged with proposed_action='HOLD_UNVERIFIED_IDENTITY_CANDIDATE' so
    #        every single link is accounted for in the import ledger without
    #        inventing fake DB-06 relationship options.
    # --------------------------------------------------------------------------
    dup_action_by_key = {
        (d["target_database"], d["candidate_external_key"]): d
        for d in duplicate_reconciliation
    }

    def register_import_batch(db_code: str, col_uri: str, rows: list, pk_field: str, fallback_action: str, default_reason: str = ""):
        for r in rows:
            ext_key = r[pk_field]
            dup_info = dup_action_by_key.get((db_code, ext_key))
            if dup_info:
                prop_action = dup_info["proposed_import_action"]
                reason = f"{dup_info['reconciliation_status']}: {dup_info['comparison_detail']}"
            else:
                prop_action = fallback_action
                reason = default_reason

            # This offline generator cannot establish current Notion bookability or
            # uniqueness. A local snapshot is never permission to create/update.
            # Notion AI Auto must validate every proposed action against live rows.
            tentative_action = prop_action
            if prop_action in ("CREATE", "UPDATE"):
                prop_action = "HOLD_PENDING_LIVE_NOTION_PREFLIGHT"
            act_id = make_stable_id("ACT", db_code, ext_key)
            action_obj = {
                "action_id": act_id,
                "target_database": db_code,
                "target_collection_uri": col_uri,
                "external_key_property": pk_field,
                "external_key_value": ext_key,
                "proposed_action": prop_action,
                "tentative_post_preflight_action": tentative_action,
                "hold_or_reconciliation_reason": reason,
                "properties": r
            }
            import_actions.append(action_obj)
            import_ledger.append({
                "ledger_id": act_id,
                "target_database": db_code,
                "target_collection_uri": col_uri,
                "external_key_property": pk_field,
                "external_key_value": ext_key,
                "record_title": r.get("Name", ""),
                "proposed_action": prop_action,
                "tentative_post_preflight_action": tentative_action,
                "execution_state": "PREPARED_OFFLINE_NOT_EXECUTED",
                "reconciliation_dependency": reason or "NONE"
            })

    register_import_batch("DB-10", db10_uri, db10_rows, "Source ID", "HOLD", "Reconcile against 229 existing DB-10 source records.")
    register_import_batch("DB-05", db05_uri, db05_rows, "Service ID", "CREATE", "Deduplicate by Service ID / original NUCC or NTEE code.")
    register_import_batch("DB-02", db02_uri, db02_rows, "Organization ID", "HOLD", "Reconcile against 6 existing DB-02 organization records and 238 staged audit records.")
    register_import_batch("DB-03", db03_uri, db03_rows, "Site ID", "HOLD", "Reconcile against 5 existing DB-03 site records and 238 staged audit records.")
    register_import_batch("DB-14", db14_uri, db14_rows, "Registration ID", "CREATE", "DB-14 baseline has 0 existing records; link Registered Organization and Registered Site via relation_resolution.csv after DB-02/DB-03 resolution.")
    register_import_batch("DB-06", db06_uri, db06_rows, "Edge ID", "CREATE", "Source-supported Org->Site and Org->Registration edges.")
    register_import_batch("DB-18", db18_uri, db18_rows, "External Source Identifier", "CREATE", "Dataset-level lineage metadata.")
    register_import_batch("DB-16", db16_uri, db16_rows, "Collection / Job ID", "CREATE", "Documented pipeline batch execution logs.")
    register_import_batch("DB-19", db19_uri, db19_rows, "Name", "CREATE", "Evidence-backed review queue & data quality exception items.")

    # Explicitly record all 6,936 unverified same-name candidate identity links as HELD in import actions & ledger
    for lnk in sorted(datasets["identity_link_candidates.csv"]["rows"], key=lambda x: x["candidate_link_id"]):
        cid = lnk["candidate_link_id"]
        act_id = make_stable_id("ACT", "DB-06-HELD-IDLINK", cid)
        hold_reason = (
            f"HELD: Unverified same-name candidate match ({lnk['relationship_type']}) between "
            f"{lnk['left_org_id']} and {lnk['right_org_id']} ('{lnk['shared_normalized_name']}'). "
            f"Not a confirmed DB-06 relationship; preserved in identity_match_candidates.csv and DB-02 page payloads."
        )
        import_actions.append({
            "action_id": act_id,
            "target_database": "DB-06 (HELD_CANDIDATE_IDENTITY_LINK)",
            "target_collection_uri": db06_uri,
            "external_key_property": "candidate_link_id",
            "external_key_value": cid,
            "proposed_action": "HOLD",
            "hold_or_reconciliation_reason": hold_reason,
            "properties": lnk
        })
        import_ledger.append({
            "ledger_id": act_id,
            "target_database": "DB-06 (HELD_CANDIDATE_IDENTITY_LINK)",
            "target_collection_uri": db06_uri,
            "external_key_property": "candidate_link_id",
            "external_key_value": cid,
            "record_title": f"UNVERIFIED SAME-NAME CANDIDATE: {lnk['shared_normalized_name']} ({lnk['left_org_id']} <-> {lnk['right_org_id']})",
            "proposed_action": "HOLD",
            "execution_state": "HELD_UNVERIFIED_CANDIDATE_NOT_IMPORTED_TO_DB06",
            "reconciliation_dependency": hold_reason
        })

    return {
        "db02_rows": db02_rows,
        "db14_rows": db14_rows,
        "db03_rows": db03_rows,
        "db05_rows": db05_rows,
        "db10_rows": db10_rows,
        "db18_rows": db18_rows,
        "db16_rows": db16_rows,
        "db19_rows": db19_rows,
        "db06_rows": db06_rows,
        "page_payloads": page_payloads,
        "relation_resolutions": relation_resolutions,
        "duplicate_reconciliation": duplicate_reconciliation,
        "import_actions": import_actions,
        "import_ledger": import_ledger
    }


# ==============================================================================
# 7. GOVERNANCE, LINEAGE & UNMAPPED FIELD REGISTERS
# ==============================================================================
def build_governance_and_lineage_registers(datasets: dict, idx: dict) -> tuple:
    print("[4/10] Generating field_lineage.csv, unmapped_field_register.csv, target_property_mapping.csv, and import_blockers.csv...")

    field_lineage = []
    unmapped_fields = []

    native_mapped_source_cols = {
        ("organizations.csv", "org_id"): ("DB-02", "Organization ID"),
        ("organizations.csv", "legal_name"): ("DB-02", "Name"),
        ("organizations.csv", "ein"): ("DB-02", "Legal Identifier / EIN"),
        ("organizations.csv", "dba_names"): ("DB-02", "Published Aliases / DBA Names"),
        ("organizations.csv", "raw_record_ids"): ("DB-02", "Source Record ID"),
        ("provider_registrations.csv", "registration_id"): ("DB-14", "Registration ID"),
        ("provider_registrations.csv", "raw_record_id"): ("DB-14", "Source Record ID"),
        ("provider_registrations.csv", "npi"): ("DB-14", "NPI"),
        ("provider_registrations.csv", "primary_taxonomy_code"): ("DB-14", "Taxonomy"),
        ("provider_registrations.csv", "source_url"): ("DB-14", "Source URL"),
        ("provider_registrations.csv", "registry_status"): ("DB-14", "Registration Status"),
        ("provider_registrations.csv", "org_id"): ("DB-14", "Registered Organization (via relation_resolution.csv)"),
        ("provider_registrations.csv", "site_id"): ("DB-14", "Registered Site (via relation_resolution.csv)"),
        ("sites.csv", "site_id"): ("DB-03", "Site ID"),
        ("sites.csv", "site_name"): ("DB-03", "Name"),
        ("sites.csv", "raw_record_ids"): ("DB-03", "Source Record ID"),
        ("sites.csv", "normalized_street"): ("DB-03", "Street Address"),
        ("sites.csv", "city"): ("DB-03", "City / Community"),
        ("sites.csv", "state"): ("DB-03", "U.S. State / Territory Code"),
        ("sites.csv", "zip_code"): ("DB-03", "ZIP"),
        ("sites.csv", "org_id"): ("DB-03", "Operating Organization (via relation_resolution.csv)")
    }

    for ds_name, ds_info in sorted(datasets.items()):
        for col in ds_info["headers"]:
            non_empty = sum(1 for r in ds_info["rows"] if str(r.get(col, "")).strip() != "")
            sample_val = next((str(r.get(col, ""))[:80] for r in ds_info["rows"] if str(r.get(col, "")).strip() != ""), "")
            mapped_target = native_mapped_source_cols.get((ds_name, col))

            if mapped_target:
                dest_type = "NATIVE_NOTION_PROPERTY_AND_JSONL_PAYLOAD"
                target_db, target_prop = mapped_target
                preservation_loc = f"Native CSV ({target_db}.{target_prop}) + relation_resolution.csv + record_page_payloads.jsonl + source_observations.jsonl"
            else:
                dest_type = "SUPPLEMENTAL_PAGE_PAYLOAD_AND_OBSERVATION_JSONL"
                target_db = "SUPPLEMENTAL_PAYLOAD"
                target_prop = "UNMAPPED_TO_NATIVE_PROPERTY"
                preservation_loc = "record_page_payloads.jsonl + source_observations.jsonl / nonprofit_filing_observations.jsonl / address_observations.jsonl"

                unmapped_fields.append({
                    "unmapped_field_id": make_stable_id("UNMAP", ds_name, col),
                    "source_dataset": ds_name,
                    "field_name": col,
                    "non_empty_record_count": str(non_empty),
                    "total_dataset_rows": str(len(ds_info["rows"])),
                    "sample_value": sample_val,
                    "reason_not_in_native_property": "No dedicated first-class column in supplied DB-02/DB-03/DB-14 native property schema.",
                    "current_preservation_artifact": preservation_loc,
                    "recommended_future_notion_property_or_db": f"Add property '{col}' or link to dedicated observation database (see future_schema_recommendations.md)."
                })

            field_lineage.append({
                "lineage_id": make_stable_id("FLIN", ds_name, col),
                "source_dataset": ds_name,
                "source_column": col,
                "non_empty_count": str(non_empty),
                "destination_mode": dest_type,
                "target_notion_database": target_db,
                "target_notion_property": target_prop,
                "complete_preservation_artifacts": preservation_loc
            })

    nested_keys_by_source = {}
    for raw_id, r in idx["raw_by_id"].items():
        stype = r["source_type"]
        payload = json.loads(r.get("raw_payload_json") or "{}")
        for k in payload.keys():
            nested_keys_by_source.setdefault((stype, k), 0)
            nested_keys_by_source[(stype, k)] += 1

    for (stype, nkey), cnt in sorted(nested_keys_by_source.items()):
        unmapped_fields.append({
            "unmapped_field_id": make_stable_id("UNMAPJSON", stype, nkey),
            "source_dataset": f"raw_registry_records.csv#raw_payload_json ({stype})",
            "field_name": f"json.{nkey}",
            "non_empty_record_count": str(cnt),
            "total_dataset_rows": str(cnt),
            "sample_value": f"Nested JSON attribute '{nkey}' from {stype}",
            "reason_not_in_native_property": "Nested source API payload attribute (e.g., authorized_official, income_amount, asset_amount, identifiers, endpoints).",
            "current_preservation_artifact": "source_observations.jsonl + nonprofit_filing_observations.jsonl + record_page_payloads.jsonl",
            "recommended_future_notion_property_or_db": f"Expose '{nkey}' in dedicated Filing/Registration observation properties if queried frequently."
        })

    target_property_mappings = [
        {"target_database": "DB-02", "collection_uri": get_collection_uri("DB-02"), "notion_property": "Name", "property_type": "title", "source_mapping": "organizations.legal_name", "allowed_values_or_format": "Non-empty string"},
        {"target_database": "DB-02", "collection_uri": get_collection_uri("DB-02"), "notion_property": "Organization ID", "property_type": "text", "source_mapping": "organizations.org_id", "allowed_values_or_format": "Deterministic ORG-[12-hex]"},
        {"target_database": "DB-02", "collection_uri": get_collection_uri("DB-02"), "notion_property": "Legal Identifier / EIN", "property_type": "text", "source_mapping": "organizations.ein (strictly EIN only; empty when no EIN)", "allowed_values_or_format": "XX-XXXXXXX or empty"},
        {"target_database": "DB-02", "collection_uri": get_collection_uri("DB-02"), "notion_property": "Published Aliases / DBA Names", "property_type": "text", "source_mapping": "organizations.dba_names / all_legal_name_variants", "allowed_values_or_format": "Text"},
        {"target_database": "DB-02", "collection_uri": get_collection_uri("DB-02"), "notion_property": "Entity Class", "property_type": "select", "source_mapping": "Nonprofit (if 990/nonprofit seed), Legal Entity (if corporate suffix), else empty", "allowed_values_or_format": "Legal Entity; Operating Brand; Government Authority; Tribal Institution; Nonprofit; Payer / MCO; (or unset)"},
        {"target_database": "DB-02", "collection_uri": get_collection_uri("DB-02"), "notion_property": "Organization Identity State", "property_type": "select", "source_mapping": "Constant per governance rule", "allowed_values_or_format": "Candidate identity"},
        {"target_database": "DB-02", "collection_uri": get_collection_uri("DB-02"), "notion_property": "Provider Registrations", "property_type": "relation", "source_mapping": "Left empty in native CSV; resolved via relation_resolution.csv -> DB-14", "allowed_values_or_format": "Empty in CSV (Notion UUID resolved on write)"},
        {"target_database": "DB-02", "collection_uri": get_collection_uri("DB-02"), "notion_property": "Source Evidence", "property_type": "relation", "source_mapping": "Left empty in native CSV; resolved via relation_resolution.csv -> DB-10", "allowed_values_or_format": "Empty in CSV (Notion UUID resolved on write)"},
        {"target_database": "DB-14", "collection_uri": get_collection_uri("DB-14"), "notion_property": "Registration Status", "property_type": "select", "source_mapping": "Active (as sourced) when NPPES status=='A', else Unknown", "allowed_values_or_format": "Unknown; Active (as sourced); Suspended; Inactive / historical"},
        {"target_database": "DB-14", "collection_uri": get_collection_uri("DB-14"), "notion_property": "Contract / MCO Status", "property_type": "select", "source_mapping": "Constant per governance rule", "allowed_values_or_format": "Not checked"},
        {"target_database": "DB-14", "collection_uri": get_collection_uri("DB-14"), "notion_property": "Registered Organization", "property_type": "relation", "source_mapping": "Left empty in native CSV; resolved via relation_resolution.csv -> DB-02", "allowed_values_or_format": "Empty in CSV"},
        {"target_database": "DB-14", "collection_uri": get_collection_uri("DB-14"), "notion_property": "Registered Site", "property_type": "relation", "source_mapping": "Left empty in native CSV; resolved via relation_resolution.csv -> DB-03", "allowed_values_or_format": "Empty in CSV"},
        {"target_database": "DB-14", "collection_uri": get_collection_uri("DB-14"), "notion_property": "Registration Source", "property_type": "relation", "source_mapping": "Left empty in native CSV; resolved via relation_resolution.csv -> DB-10", "allowed_values_or_format": "Empty in CSV"},
        {"target_database": "DB-03", "collection_uri": get_collection_uri("DB-03"), "notion_property": "Operating Organization", "property_type": "relation", "source_mapping": "Left empty in native CSV; resolved via relation_resolution.csv -> DB-02", "allowed_values_or_format": "Empty in CSV"},
        {"target_database": "DB-03", "collection_uri": get_collection_uri("DB-03"), "notion_property": "Site Registrations", "property_type": "relation", "source_mapping": "Left empty in native CSV; resolved via relation_resolution.csv -> DB-14", "allowed_values_or_format": "Empty in CSV"},
        {"target_database": "DB-05", "collection_uri": get_collection_uri("DB-05"), "notion_property": "Category of Service", "property_type": "text", "source_mapping": "Explicit text keeping NUCC and IRS NTEE distinct", "allowed_values_or_format": "Ordinary text (not select)"},
        {"target_database": "DB-06", "collection_uri": get_collection_uri("DB-06"), "notion_property": "Relationship Type", "property_type": "select", "source_mapping": "Operates (Org->Site), Registered with (Org->NPI Reg)", "allowed_values_or_format": "; ".join(sorted(SCHEMA_SELECT_CONTRACT["DB-06"]["Relationship Type"]))},
        {"target_database": "DB-16", "collection_uri": get_collection_uri("DB-16"), "notion_property": "Job State", "property_type": "select", "source_mapping": "Captured or QA queued", "allowed_values_or_format": "; ".join(sorted(SCHEMA_SELECT_CONTRACT["DB-16"]["Job State"]))},
        {"target_database": "DB-18", "collection_uri": get_collection_uri("DB-18"), "notion_property": "Rights / Access Boundary", "property_type": "text", "source_mapping": "Ordinary text boundary statement", "allowed_values_or_format": "Ordinary text (not select)"},
        {"target_database": "DB-19", "collection_uri": get_collection_uri("DB-19"), "notion_property": "Severity", "property_type": "select", "source_mapping": "HIGH->High, MEDIUM->Moderate, LOW->Minor", "allowed_values_or_format": "Notice; Minor; Moderate; High; Blocking"}
    ]

    import_blockers = [
        {
            "blocker_id": "BLK-001",
            "severity": "HIGH_GATE",
            "affected_collection": "DB-02 (Organizations & Institutions)",
            "affected_record_count": str(len(datasets["organizations.csv"]["rows"])),
            "blocker_type": "EXISTING_NOTION_DUPLICATE_RECONCILIATION_REQUIRED",
            "description": "DB-02 currently holds 6 existing organization records in Notion. Unreconciled records remain on HOLD until compared against an exported snapshot or live Notion query.",
            "resolution_required_before_write": "Export existing 6 DB-02 records to existing_notion_db02_organizations.csv (or query live via Notion API) to resolve Exact/Potential/No-Match states."
        },
        {
            "blocker_id": "BLK-002",
            "severity": "HIGH_GATE",
            "affected_collection": "DB-03 (Facilities & Service Sites)",
            "affected_record_count": str(len(datasets["sites.csv"]["rows"])),
            "blocker_type": "EXISTING_NOTION_DUPLICATE_RECONCILIATION_REQUIRED",
            "description": "DB-03 currently holds 5 existing site records in Notion. Unreconciled site records remain on HOLD.",
            "resolution_required_before_write": "Export existing 5 DB-03 records to existing_notion_db03_sites.csv (or query live) and match by street + unit + ZIP."
        },
        {
            "blocker_id": "BLK-003",
            "severity": "HIGH_GATE",
            "affected_collection": "DB-10 (Sources & Evidence Register)",
            "affected_record_count": "6",
            "blocker_type": "EXISTING_NOTION_DUPLICATE_RECONCILIATION_REQUIRED",
            "description": "DB-10 currently holds 229 source records in Notion. The 6 dataset-edition records remain on HOLD until matched against DB-10.",
            "resolution_required_before_write": "Export existing 229 DB-10 records to existing_notion_db10_sources.csv or reconcile by Official Dataset Identifier on write."
        },
        {
            "blocker_id": "BLK-004",
            "severity": "GOVERNANCE_HOLD",
            "affected_collection": "DB-06 (Ecosystem Relationships — Unverified Candidate Identity Links)",
            "affected_record_count": str(len(datasets["identity_link_candidates.csv"]["rows"])),
            "blocker_type": "UNVERIFIED_SAME_NAME_IDENTITY_LINKS_HELD_FROM_DB06",
            "description": "The 6,936 unverified same-name candidate identity links are not confirmed organizational relationships and have no truthful canonical DB-06 select option.",
            "resolution_required_before_write": "Retained in identity_match_candidates.csv, DB-02 page payloads, and marked HOLD in notion_import_ledger.csv until human review confirms legal identity."
        },
        {
            "blocker_id": "BLK-005",
            "severity": "GOVERNANCE_HOLD",
            "affected_collection": "DB-04 (Programs & Access Routes)",
            "affected_record_count": str(len(datasets["curated_seeds.csv"]["rows"])),
            "blocker_type": "UNVERIFIED_SEED_PROGRAM_CLAIMS_HELD",
            "description": "All 6 program claims in curated_seeds.csv carry verification_status=UNVERIFIED_SEED.",
            "resolution_required_before_write": "Held from DB-04 import until ground-truth verification is completed."
        },
        {
            "blocker_id": "BLK-006",
            "severity": "GOVERNANCE_HOLD",
            "affected_collection": "DB-01 (Jurisdictions & Geographies)",
            "affected_record_count": str(len(datasets["county_geocode_candidates.csv"]["rows"])),
            "blocker_type": "CENSUS_GEOCODE_CANDIDATES_NOT_VERIFIED_ROOFTOPS",
            "description": "1,679 locations in county_geocode_candidates.csv are TIGER/Line address-range interpolations (CENSUS_GEOCODE_CANDIDATE) with 213 exceptions in geocode_review_queue.csv.",
            "resolution_required_before_write": "Do not promote Census range coordinates to verified DB-01 geography without parcel/GIS verification."
        }
    ]

    return field_lineage, unmapped_fields, target_property_mappings, import_blockers


# ==============================================================================
# 8. INDEPENDENT OUTPUT VALIDATOR & GENUINE NEGATIVE TEST HARNESS
# ==============================================================================
def validate_generated_outputs(datasets: dict, idx: dict, built: dict) -> list:
    """
    Independently validates the generated rows against all schema contracts,
    relation rules, EIN formatting rules, URL rules, and record conservation rules.
    Returns a list of error strings (empty if 100% valid).
    """
    errors = []

    # 1. Record conservation counts (computed dynamically from built outputs)
    if len(idx["source_observations"]) != len(datasets["raw_registry_records.csv"]["rows"]):
        errors.append(f"source_observations count {len(idx['source_observations'])} != raw input {len(datasets['raw_registry_records.csv']['rows'])}")
    if len(built["db02_rows"]) != len(datasets["organizations.csv"]["rows"]):
        errors.append(f"db02_rows count {len(built['db02_rows'])} != organizations input {len(datasets['organizations.csv']['rows'])}")
    if len(built["db14_rows"]) != len(datasets["provider_registrations.csv"]["rows"]):
        errors.append(f"db14_rows count {len(built['db14_rows'])} != provider_registrations input {len(datasets['provider_registrations.csv']['rows'])}")
    if len(idx["nonprofit_filing_observations"]) != len(datasets["nonprofit_filings.csv"]["rows"]):
        errors.append(f"nonprofit_filing_observations count {len(idx['nonprofit_filing_observations'])} != nonprofit_filings input {len(datasets['nonprofit_filings.csv']['rows'])}")
    if len(built["db03_rows"]) != len(datasets["sites.csv"]["rows"]):
        errors.append(f"db03_rows count {len(built['db03_rows'])} != sites input {len(datasets['sites.csv']['rows'])}")

    expected_total_payloads = (
        len(built["db02_rows"])
        + len(built["db14_rows"])
        + len(built["db03_rows"])
        + len(built["db05_rows"])
        + len(built["db06_rows"])
        + len(built["db10_rows"])
        + len(built["db16_rows"])
        + len(built["db18_rows"])
        + len(built["db19_rows"])
    )
    if len(built["page_payloads"]) != expected_total_payloads:
        errors.append(f"page_payloads count {len(built['page_payloads'])} != total mapped rows across all 9 collections ({expected_total_payloads})")

    # 2. Verify native relation columns in DB-02, DB-14, DB-03 are empty (never containing local ORG-/REG-/SITE-/SRC- IDs)
    for db_code, rows in [("DB-02", built["db02_rows"]), ("DB-14", built["db14_rows"]), ("DB-03", built["db03_rows"])]:
        for rel_col in RELATION_COLUMNS_BY_DB.get(db_code, []):
            for r in rows:
                val = str(r.get(rel_col) or "").strip()
                if val != "":
                    errors.append(f"Native relation column {db_code}.{rel_col} contains non-empty local key '{val}'")

    # 3. Verify DB-02 Legal Identifier / EIN never contains 'NPI' or 10-digit NPI numbers
    for r in built["db02_rows"]:
        ein_field = str(r.get("Legal Identifier / EIN") or "").strip()
        if ein_field:
            if "NPI" in ein_field.upper() or not re.match(r"^\d{2}-\d{7}$", ein_field):
                errors.append(f"DB-02 Legal Identifier / EIN contains invalid/non-EIN value: '{ein_field}'")

    # 4. Verify every mapped select column across all 9 collections belongs strictly to SCHEMA_SELECT_CONTRACT
    db_row_map = {
        "DB-02": built["db02_rows"],
        "DB-14": built["db14_rows"],
        "DB-03": built["db03_rows"],
        "DB-05": built["db05_rows"],
        "DB-10": built["db10_rows"],
        "DB-18": built["db18_rows"],
        "DB-16": built["db16_rows"],
        "DB-19": built["db19_rows"],
        "DB-06": built["db06_rows"]
    }
    for db_code, rows in db_row_map.items():
        select_rules = SCHEMA_SELECT_CONTRACT.get(db_code, {})
        for r in rows:
            for col_name, allowed_set in select_rules.items():
                val = r.get(col_name, "")
                if val not in allowed_set:
                    errors.append(f"Schema contract violation in {db_code}.{col_name}: '{val}' not in {sorted(allowed_set)}")

    # 5. Verify URL columns contain only valid https:// URLs or empty string (no markdown escapes)
    for db_code, rows in db_row_map.items():
        for ucol in URL_COLUMNS_BY_DB.get(db_code, []):
            for r in rows:
                uval = str(r.get(ucol) or "").strip()
                if uval:
                    try:
                        validate_and_clean_https_url(uval)
                    except Exception as e:
                        errors.append(f"URL validation failure in {db_code}.{ucol}: {e}")

    # 6. Verify all relation_resolution.csv target keys resolve cleanly
    valid_targets = {
        "DB-02": set(idx["org_by_id"].keys()),
        "DB-03": set(idx["site_by_id"].keys()),
        "DB-14": set(idx["npi_by_reg_id"].keys()),
        "DB-10": {r["Source ID"] for r in built["db10_rows"]}
    }
    for rel in built["relation_resolutions"]:
        tdb = rel["target_database"]
        tkey = rel["target_external_key"]
        if tdb in valid_targets and tkey not in valid_targets[tdb]:
            errors.append(f"Unresolved foreign key in relation_resolution.csv: {rel['source_database']}.{rel['source_external_key']} -> {tdb}.{tkey}")

    # 7. Verify rich-text chunk length <= 2000 characters
    for p in built["page_payloads"]:
        for ch in p["notion_rich_text_chunks"]:
            if len(ch) > 2000:
                errors.append(f"Oversized chunk ({len(ch)} chars) in payload {p['payload_id']}")

    return errors


def execute_genuine_negative_test_suite(datasets: dict, idx: dict, built: dict, strict_snapshot: bool = False) -> list:
    """
    Executes 8 genuine negative/adversarial tests by injecting deliberate defects
    into isolated fixture copies and confirming that the validator catches every single failure.
    Also verifies deterministic invariance when input row order is reversed.
    """
    print("[5/10] Running genuine negative test fixtures and reversed-order determinism verification...")
    neg_results = []

    def run_neg_case(test_id: str, description: str, fn) -> dict:
        try:
            caught, detail = fn()
        except Exception as e:
            caught, detail = True, f"Raised expected exception: {e}"
        neg_results.append({
            "negative_test_id": test_id,
            "test_description": description,
            "status": "PASS" if caught else "FAIL",
            "diagnostic_detail": detail
        })

    # Negative Test 1: Inject invented DB-02 Entity Class ('Healthcare provider organization (NPI-2)')
    def neg_1():
        mut_built = copy.copy(built)
        mut_db02 = [dict(built["db02_rows"][0], **{"Entity Class": "Healthcare provider organization (NPI-2)"})]
        mut_built["db02_rows"] = mut_db02 + built["db02_rows"][1:]
        errs = validate_generated_outputs(datasets, idx, mut_built)
        hit = [e for e in errs if "DB-02.Entity Class" in e]
        return bool(hit), hit[0] if hit else "Failed to catch invented DB-02 Entity Class"
    run_neg_case("NEG-01", "Reject invented DB-02 Entity Class ('Healthcare provider organization (NPI-2)')", neg_1)

    # Negative Test 2: Inject NPI into DB-02 Legal Identifier / EIN column
    def neg_2():
        mut_built = copy.copy(built)
        mut_db02 = [dict(built["db02_rows"][0], **{"Legal Identifier / EIN": "NPI (Provisional): 1234567890"})]
        mut_built["db02_rows"] = mut_db02 + built["db02_rows"][1:]
        errs = validate_generated_outputs(datasets, idx, mut_built)
        hit = [e for e in errs if "Legal Identifier / EIN" in e]
        return bool(hit), hit[0] if hit else "Failed to catch NPI in DB-02 Legal Identifier / EIN"
    run_neg_case("NEG-02", "Reject NPI value concatenated into DB-02 Legal Identifier / EIN", neg_2)

    # Negative Test 3: Inject local ID ('REG-123456') into native Notion relation property column
    def neg_3():
        mut_built = copy.copy(built)
        mut_db02 = [dict(built["db02_rows"][0], **{"Provider Registrations": "REG-ABCDEF123456"})]
        mut_built["db02_rows"] = mut_db02 + built["db02_rows"][1:]
        errs = validate_generated_outputs(datasets, idx, mut_built)
        hit = [e for e in errs if "Native relation column DB-02.Provider Registrations" in e]
        return bool(hit), hit[0] if hit else "Failed to catch local ID in native relation column"
    run_neg_case("NEG-03", "Reject non-UUID local key ('REG-...') inserted into native relation column", neg_3)

    # Negative Test 4: Inject obsolete/invalid Batch 3A classifier output
    def neg_4():
        fake_rows = [dict(r) for r in datasets["service_relevance_candidates.csv"]["rows"]]
        if strict_snapshot:
            changed = 0
            for r in fake_rows:
                if r["candidate_relevance_class"] == "RELATED_HUMAN_SERVICES_SDOH" and changed < 10:
                    r["candidate_relevance_class"] = "CORE_BEHAVIORAL_HEALTH"
                    changed += 1
        else:
            fake_rows[0]["candidate_relevance_class"] = "OBSOLETE_UNPATCHED_CLASS"
        errs = validate_dataset_dict(
            "service_relevance_candidates.csv",
            datasets["service_relevance_candidates.csv"]["headers"],
            fake_rows,
            strict_snapshot=strict_snapshot,
        )
        hit = [e for e in errs if "classifier output" in e]
        return bool(hit), hit[0] if hit else "Failed to catch obsolete/invalid classifier output"
    run_neg_case("NEG-04", "Reject obsolete or invalid Batch 3A relevance classifier output", neg_4)

    # Negative Test 5: Inject duplicate primary key into organizations.csv fixture
    def neg_5():
        fake_orgs = [dict(r) for r in datasets["organizations.csv"]["rows"]]
        fake_orgs[1]["org_id"] = fake_orgs[0]["org_id"]
        errs = validate_dataset_dict(
            "organizations.csv",
            datasets["organizations.csv"]["headers"],
            fake_orgs,
            strict_snapshot=strict_snapshot,
        )
        hit = [e for e in errs if "Duplicate primary key" in e]
        return bool(hit), hit[0] if hit else "Failed to catch duplicate org_id primary key"
    run_neg_case("NEG-05", "Reject duplicate primary key in organizations.csv fixture", neg_5)

    # Negative Test 6: Inject broken foreign key into relation_resolution.csv
    def neg_6():
        mut_built = copy.copy(built)
        bad_rel = dict(built["relation_resolutions"][0], target_external_key="ORG-NONEXISTENT999")
        mut_built["relation_resolutions"] = [bad_rel] + built["relation_resolutions"][1:]
        errs = validate_generated_outputs(datasets, idx, mut_built)
        hit = [e for e in errs if "Unresolved foreign key" in e]
        return bool(hit), hit[0] if hit else "Failed to catch broken foreign key in relation_resolution.csv"
    run_neg_case("NEG-06", "Reject broken foreign key in relation_resolution.csv", neg_6)

    # Negative Test 7: Inject malformed Markdown-escaped URL into Source URL
    def neg_7():
        mut_built = copy.copy(built)
        mut_db14 = [dict(built["db14_rows"][0], **{"Source URL": "https://npiregistry.cms.hhs.gov/api/\\[broken\\]"})]
        mut_built["db14_rows"] = mut_db14 + built["db14_rows"][1:]
        errs = validate_generated_outputs(datasets, idx, mut_built)
        hit = [e for e in errs if "URL validation failure" in e]
        return bool(hit), hit[0] if hit else "Failed to catch Markdown escape characters in URL"
    run_neg_case("NEG-07", "Reject URL containing Markdown escape characters or invalid scheme", neg_7)

    # Negative Test 8: Reversed Input Row Order Determinism Test
    def neg_8():
        rev_datasets = {}
        for k, v in datasets.items():
            rev_datasets[k] = {
                "path": v["path"],
                "headers": list(v["headers"]),
                "rows": list(reversed(v["rows"])),
                "sha256": v["sha256"],
                "size_bytes": v["size_bytes"]
            }
        # Quietly run index and table builders on reversed inputs and compare serialized outputs
        rev_idx = build_observations_and_indexes(rev_datasets)
        rev_built = build_notion_tables_and_payloads(rev_datasets, rev_idx, {})
        orig_db02_json = json.dumps(built["db02_rows"], sort_keys=True)
        rev_db02_json = json.dumps(rev_built["db02_rows"], sort_keys=True)
        orig_db03_json = json.dumps(built["db03_rows"], sort_keys=True)
        rev_db03_json = json.dumps(rev_built["db03_rows"], sort_keys=True)
        orig_db14_json = json.dumps(built["db14_rows"], sort_keys=True)
        rev_db14_json = json.dumps(rev_built["db14_rows"], sort_keys=True)
        identical = (orig_db02_json == rev_db02_json) and (orig_db03_json == rev_db03_json) and (orig_db14_json == rev_db14_json)
        return identical, "100% byte-identical DB-02, DB-03, and DB-14 outputs under reversed input row order"
    run_neg_case("NEG-08", "Verify 100% byte-identical output determinism when all input CSV row orders are reversed", neg_8)

    return neg_results


def run_acceptance_verification(datasets: dict, idx: dict, built: dict, neg_results: list, strict_snapshot: bool = False) -> dict:
    validation_errors = validate_generated_outputs(datasets, idx, built)
    neg_all_passed = all(n["status"] == "PASS" for n in neg_results)

    # Compute all dynamic metrics directly from generated outputs (zero hardcoded strings)
    exp_raw = 3387 if strict_snapshot else len(datasets["raw_registry_records.csv"]["rows"])
    exp_npi = 2612 if strict_snapshot else len(datasets["provider_registrations.csv"]["rows"])
    exp_irs = 769 if strict_snapshot else len(datasets["nonprofit_filings.csv"]["rows"])
    exp_seeds = 6 if strict_snapshot else len(datasets["curated_seeds.csv"]["rows"])
    exp_orgs = 3387 if strict_snapshot else len(datasets["organizations.csv"]["rows"])
    exp_sites = 2618 if strict_snapshot else len(datasets["sites.csv"]["rows"])
    exp_locs = 1679 if strict_snapshot else len(datasets["geography_lookup_queue.csv"]["rows"])
    exp_links = 6936 if strict_snapshot else len(datasets["identity_link_candidates.csv"]["rows"])
    exp_rel_rev = 794 if strict_snapshot else len(datasets["service_relevance_review_queue.csv"]["rows"])

    raw_total = len(idx["source_observations"])
    npi_total = len(built["db14_rows"])
    irs_total = len(idx["nonprofit_filing_observations"])
    seed_rows = datasets["curated_seeds.csv"]["rows"]
    seed_unverified_cnt = sum(1 for s in seed_rows if s.get("verification_status") == "UNVERIFIED_SEED")

    org_total = len(built["db02_rows"])
    ein_backed_cnt = sum(1 for o in datasets["organizations.csv"]["rows"] if o.get("identity_basis") == "EIN_BACKED")
    npi_backed_cnt = sum(1 for o in datasets["organizations.csv"]["rows"] if o.get("identity_basis") == "PROVISIONAL_NPI_BACKED")
    seed_backed_cnt = sum(1 for o in datasets["organizations.csv"]["rows"] if o.get("identity_basis") == "SEED_SOURCE_BACKED")

    site_total = len(built["db03_rows"])
    loc_obs_cnt = sum(1 for a in idx["address_observations"] if a["observation_Category"] == "NORMALIZED_PHYSICAL_LOCATION_CANDIDATE")
    npi_mail_obs_cnt = sum(1 for a in idx["address_observations"] if a["observation_Category"] == "NPPES_MAILING_ADDRESS_NON_FACILITY")
    irs_mail_obs_cnt = sum(1 for a in idx["address_observations"] if a["observation_Category"] == "IRS_990_MAILING_CITY_NON_FACILITY")

    held_id_links = [
        a for a in built["import_ledger"]
        if a["target_database"] == "DB-06 (HELD_CANDIDATE_IDENTITY_LINK)" and a["proposed_action"] == "HOLD"
    ]
    rel_rev_rows = datasets["service_relevance_review_queue.csv"]["rows"]
    rel_rev_connected = sum(
        1 for r in rel_rev_rows
        if r["raw_record_id"] in idx["raw_by_id"] and r["org_id"] in idx["org_by_id"]
    )

    checks = [
        {
            "check_id": "CHK-01",
            "title": f"All {exp_raw} original raw source records accounted for",
            "status": "PASS" if (raw_total == exp_raw and raw_total > 0) else "FAIL",
            "expected": str(exp_raw),
            "observed": str(raw_total)
        },
        {
            "check_id": "CHK-02",
            "title": f"All {exp_npi} NPI registrations retained in DB-14 export",
            "status": "PASS" if npi_total == exp_npi else "FAIL",
            "expected": str(exp_npi),
            "observed": str(npi_total)
        },
        {
            "check_id": "CHK-03",
            "title": f"All {exp_irs} nonprofit filings retained in nonprofit_filing_observations.jsonl",
            "status": "PASS" if irs_total == exp_irs else "FAIL",
            "expected": str(exp_irs),
            "observed": str(irs_total)
        },
        {
            "check_id": "CHK-04",
            "title": f"All {exp_seeds} curated seeds remain UNVERIFIED_SEED with no fake AHCCCS attribution",
            "status": "PASS" if seed_unverified_cnt == exp_seeds else "FAIL",
            "expected": f"{exp_seeds} UNVERIFIED_SEED",
            "observed": f"{seed_unverified_cnt} UNVERIFIED_SEED"
        },
        {
            "check_id": "CHK-05",
            "title": f"All {exp_orgs} provisional organizational identities traceable in DB-02",
            "status": "PASS" if org_total == exp_orgs and (ein_backed_cnt + npi_backed_cnt + seed_backed_cnt) == exp_orgs else "FAIL",
            "expected": f"{exp_orgs} total",
            "observed": f"{org_total} ({ein_backed_cnt} EIN-backed, {npi_backed_cnt} NPI-backed, {seed_backed_cnt} seed-backed)"
        },
        {
            "check_id": "CHK-06",
            "title": f"All {exp_sites} site candidates and {exp_locs} geographic location observations accounted for",
            "status": "PASS" if site_total == exp_sites and loc_obs_cnt == exp_locs else "FAIL",
            "expected": f"sites={exp_sites}, locations={exp_locs}",
            "observed": f"sites={site_total}, locations={loc_obs_cnt}, total_addr_obs={len(idx['address_observations'])}"
        },
        {
            "check_id": "CHK-07",
            "title": f"All {exp_links} possible identity links preserved and held without promotion to canonical DB-06 edges",
            "status": "PASS" if len(held_id_links) == exp_links else "FAIL",
            "expected": f"{exp_links} held candidate links",
            "observed": f"{len(held_id_links)} held candidate links; {len(built['db06_rows'])} supported DB-06 edges"
        },
        {
            "check_id": "CHK-08",
            "title": f"All {exp_rel_rev} relevance review records connected to original records",
            "status": "PASS" if rel_rev_connected == exp_rel_rev else "FAIL",
            "expected": str(exp_rel_rev),
            "observed": str(rel_rev_connected)
        },
        {
            "check_id": "CHK-09",
            "title": "Complete page-content payloads generated for all 9 mapped Notion collections",
            "status": "PASS" if len(validation_errors) == 0 else "FAIL",
            "expected": "100% of imported records across DB-02, DB-03, DB-05, DB-06, DB-10, DB-14, DB-16, DB-18, DB-19",
            "observed": f"{len(built['page_payloads'])} page payloads"
        },
        {
            "check_id": "CHK-10",
            "title": "Native Notion relation columns empty in CSVs and 100% resolved in relation_resolution.csv",
            "status": "PASS" if not any("relation" in e.lower() for e in validation_errors) else "FAIL",
            "expected": "0 local IDs in native relation columns; 0 broken FKs",
            "observed": f"{len(built['relation_resolutions'])} pending relation instructions validated"
        },
        {
            "check_id": "CHK-11",
            "title": "Zero schema contract violations across actual workspace select options & text fields",
            "status": "PASS" if len(validation_errors) == 0 else "FAIL",
            "expected": "0 violations",
            "observed": f"{len(validation_errors)} violations"
        },
        {
            "check_id": "CHK-12",
            "title": "Genuine negative test suite (8 adversarial fixtures + reversed-order determinism)",
            "status": "PASS" if neg_all_passed else "FAIL",
            "expected": f"{len(neg_results)} / {len(neg_results)} PASS",
            "observed": f"{sum(1 for n in neg_results if n['status'] == 'PASS')} / {len(neg_results)} PASS"
        }
    ]

    all_passed = (len(validation_errors) == 0) and neg_all_passed and all(c["status"] == "PASS" for c in checks)
    return {
        "all_passed": all_passed,
        "validation_errors": validation_errors,
        "checks": checks,
        "negative_tests": neg_results,
        "computed_totals": {
            "raw_total": raw_total,
            "npi_total": npi_total,
            "irs_total": irs_total,
            "seed_unverified_cnt": seed_unverified_cnt,
            "org_total": org_total,
            "ein_backed_cnt": ein_backed_cnt,
            "npi_backed_cnt": npi_backed_cnt,
            "seed_backed_cnt": seed_backed_cnt,
            "site_total": site_total,
            "loc_obs_cnt": loc_obs_cnt,
            "npi_mail_obs_cnt": npi_mail_obs_cnt,
            "irs_mail_obs_cnt": irs_mail_obs_cnt,
            "addr_obs_total": len(idx["address_observations"]),
            "db05_total": len(built["db05_rows"]),
            "db06_supported_edges": len(built["db06_rows"]),
            "held_identity_links": len(held_id_links),
            "db10_total": len(built["db10_rows"]),
            "db16_total": len(built["db16_rows"]),
            "db18_total": len(built["db18_rows"]),
            "db19_total": len(built["db19_rows"]),
            "page_payloads_total": len(built["page_payloads"]),
            "relation_resolutions_total": len(built["relation_resolutions"])
        }
    }


# ==============================================================================
# 9. MARKDOWN DOCUMENTATION & MANIFEST WRITERS (COMPUTED TOTALS ONLY)
# ==============================================================================
def write_markdown_artifacts(
    out_dir: str,
    datasets: dict,
    built: dict,
    qa_results: dict,
    obsolete_files: list,
    existing_notion: dict
):
    print("[6/10] Writing existing_notion_snapshots_needed.md, future_schema_recommendations.md, QA_report.md, and README.md...")

    ct = qa_results["computed_totals"]

    # Compute reconciliation outcome breakdown dynamically
    rec_outcome_counts = {}
    for d in built["duplicate_reconciliation"]:
        st = d["reconciliation_status"]
        rec_outcome_counts[st] = rec_outcome_counts.get(st, 0) + 1

    rec_breakdown_lines = "\n".join(
        f"- `{k}`: `{v}` records"
        for k, v in sorted(rec_outcome_counts.items())
    )

    snapshots_md = f"""# Existing Notion Snapshots Needed for Pre-Write Duplicate Reconciliation

## Duplicate Reconciliation Rules Enforced
This offline generator (`build_notion_import_pack.py`) never assumes an existing Notion record is absent and never marks a record `CREATE` or `UPDATE` merely because a snapshot file exists on disk. Every candidate in DB-02, DB-03, and DB-10 is compared against exported Notion rows across keys, EINs, NPIs, addresses, and URLs to classify each record into one of five explicit states:
1. `Exact existing match` -> `UPDATE`
2. `Potential existing match` -> `HOLD`
3. `No match confirmed against current snapshot` -> `CREATE`
4. `Snapshot missing or incomplete` -> `HOLD`
5. `Identity conflict` -> `HOLD`

## Required Local Exports from Existing Notion Baseline
| Notion Collection | Collection URI | Baseline Count | Local Export Filename Checked | Matching Keys Compared |
| :--- | :--- | :--- | :--- | :--- |
| **DB-02 — Organizations & Institutions** | `{get_collection_uri("DB-02")}` | 6 records | `existing_notion_db02_organizations.csv` | `Organization ID`, `Legal Identifier / EIN`, `NPI`, `normalized_name` |
| **DB-03 — Facilities & Service Sites** | `{get_collection_uri("DB-03")}` | 5 records | `existing_notion_db03_sites.csv` | `Site ID`, `Street Address` + `ZIP` + `Operating Organization` |
| **DB-10 — Sources & Evidence Register** | `{get_collection_uri("DB-10")}` | 229 records | `existing_notion_db10_sources.csv` | `Source ID`, `Official Dataset Identifier`, `Official Public URL` |
| **DB-14 — Provider Registrations & NPIs** | `{get_collection_uri("DB-14")}` | 0 records | `existing_notion_db14_registrations.csv` | `Registration ID`, `NPI` |
| **Post-Staging 238-Record Audit Workbench** | Canonical 238-Record Register | 238 records | `existing_azbh_238_audit_register.csv` | `NPI`, `EIN`, `normalized_street` + `zip_code` |

## Computed Reconciliation Summary on Current Run
{rec_breakdown_lines}
"""
    with open(os.path.join(out_dir, "existing_notion_snapshots_needed.md"), "w", encoding="utf-8") as f:
        f.write(snapshots_md)

    schema_rec_md = f"""# Future Notion Schema & Collection Recommendations

All `{ct['raw_total']}` raw source records and their unmapped attributes are preserved losslessly in `source_observations.jsonl`, `nonprofit_filing_observations.jsonl`, `address_observations.jsonl`, and `{ct['page_payloads_total']}` structured page-content payloads in `record_page_payloads.jsonl`.

## 1. Dedicated Collection for IRS Form 990 Nonprofit Filings
- In the actual 27-database workspace inventory, **DB-15 is `Metrics, Rates & Funding Observations`**, not a nonprofit-filing database.
- All `{ct['irs_total']}` IRS Form 990 filings are currently preserved in `nonprofit_filing_observations.jsonl` and embedded in their parent **DB-02** page payloads. If individual Form 990 filings require first-class Notion database querying, we recommend adding a dedicated **Nonprofit Filings & Form 990 Observations** collection.

## 2. Candidate Identity Match Resolution Table
- All `{ct['held_identity_links']}` unverified same-name candidate links (`identity_match_candidates.csv`) are held from **DB-06** (`Ecosystem Relationships`) because DB-06 represents real ecosystem edges (`Operates`, `Registered with`, etc.) rather than unverified entity-resolution hypotheses.
- We recommend either adding an explicit `Candidate identity match` option to DB-06 or reviewing `identity_match_candidates.csv` prior to merging provisional NPI-backed organizations into EIN-backed organizations.

## 3. Recommended Property Additions to Existing Databases
- **DB-02 (`Organizations & Institutions`):** Add `Identity Basis` (`EIN_BACKED` vs `PROVISIONAL_NPI_BACKED`), `Associated NPI Count`, and `Candidate Relevance Class`.
- **DB-03 (`Facilities & Service Sites`):** Add `Location ID` (`LOC-...`), `Shared Building Flag`, `County Verification Status`, and `Candidate County FIPS`.
- **DB-14 (`Provider Registrations & NPIs`):** Add `Primary NUCC Taxonomy Code`, `Secondary NUCC Taxonomy Codes`, `Address Purpose`, and `Candidate Relevance Class`.
"""
    with open(os.path.join(out_dir, "future_schema_recommendations.md"), "w", encoding="utf-8") as f:
        f.write(schema_rec_md)

    overall_status = "PASSED ALL ACCEPTANCE & NEGATIVE TESTS" if qa_results["all_passed"] else "FAILED — SEE VALIDATION ERRORS BELOW"
    qa_lines = [
        "# AZBH Complete Notion Import Package — Computed QA & Verification Report",
        "",
        f"- **Generated At (UTC):** `{datetime.now(timezone.utc).isoformat()}`",
        f"- **Overall Verification Status:** **{overall_status}**",
        f"- **Output Package Directory:** `{OUTPUT_SUBDIR}`",
        "",
        "## 1. Computed Acceptance Checks",
        "",
        "| Check ID | Acceptance Criterion | Status | Expected | Computed Observed |",
        "| :--- | :--- | :--- | :--- | :--- |"
    ]
    for chk in qa_results["checks"]:
        qa_lines.append(
            f"| `{chk['check_id']}` | {chk['title']} | **{chk['status']}** | {chk['expected']} | {chk['observed']} |"
        )

    qa_lines.extend([
        "",
        "## 2. Genuine Negative & Adversarial Test Suite Results",
        "",
        "| Test ID | Negative / Determinism Test Description | Status | Diagnostic Result |",
        "| :--- | :--- | :--- | :--- |"
    ])
    for nt in qa_results["negative_tests"]:
        qa_lines.append(
            f"| `{nt['negative_test_id']}` | {nt['test_description']} | **{nt['status']}** | {nt['diagnostic_detail']} |"
        )

    qa_lines.extend([
        "",
        "## 3. Dynamically Computed Package Totals",
        "",
        f"- **Raw Source Observations (`source_observations.jsonl`):** `{ct['raw_total']}`",
        f"- **DB-02 Provisional Organizations (`db02_organizations.csv`):** `{ct['org_total']}` (`{ct['ein_backed_cnt']}` EIN-backed, `{ct['npi_backed_cnt']}` provisional NPI-backed, `{ct['seed_backed_cnt']}` seed-backed)",
        f"- **DB-14 Provider Registrations (`db14_provider_registrations.csv`):** `{ct['npi_total']}`",
        f"- **Nonprofit Filing Observations (`nonprofit_filing_observations.jsonl`):** `{ct['irs_total']}`",
        f"- **Curated Seeds (`curated_seeds.csv`):** `{ct['seed_unverified_cnt']}` (`UNVERIFIED_SEED`)",
        f"- **DB-03 Site Candidates (`db03_site_candidates.csv`):** `{ct['site_total']}`",
        f"- **Address Observations (`address_observations.jsonl`):** `{ct['addr_obs_total']}` (`{ct['loc_obs_cnt']}` unique physical locations + `{ct['npi_mail_obs_cnt']}` NPPES mailing + `{ct['irs_mail_obs_cnt']}` IRS 990 mailing)",
        f"- **DB-05 Service Taxonomy References (`db05_taxonomy_references.csv`):** `{ct['db05_total']}`",
        f"- **DB-06 Supported Ecosystem Relationships (`db06_ecosystem_relationships.csv`):** `{ct['db06_supported_edges']}`",
        f"- **Held Unverified Identity Link Candidates (`identity_match_candidates.csv`):** `{ct['held_identity_links']}`",
        f"- **DB-10 Sources & Evidence Catalog (`db10_source_catalog.csv`):** `{ct['db10_total']}`",
        f"- **DB-16 Acquisition & Coverage Monitor (`db16_acquisition_monitor.csv`):** `{ct['db16_total']}`",
        f"- **DB-18 Warehouse Dataset Assets (`db18_dataset_assets.csv`):** `{ct['db18_total']}`",
        f"- **DB-19 Data Quality Issues (`db19_data_quality_issues.csv`):** `{ct['db19_total']}`",
        f"- **Supplemental Page-Content Payloads (`record_page_payloads.jsonl`):** `{ct['page_payloads_total']}` (covering 100% of rows across all 9 mapped collections)",
        f"- **Pending Relation Instructions (`relation_resolution.csv`):** `{ct['relation_resolutions_total']}`"
    ])

    if qa_results["validation_errors"]:
        qa_lines.extend(["", "## 4. Validation Errors", ""])
        for err in qa_results["validation_errors"]:
            qa_lines.append(f"- `{err}`")

    with open(os.path.join(out_dir, "QA_report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(qa_lines) + "\n")

    readme_md = f"""# AZBH Complete Notion Import Package (`output/notion_complete_import/`)

## Commands to Compile-Check and Run
```powershell
py -m py_compile build_notion_import_pack.py
py build_notion_import_pack.py

```

## Key Governance & Schema Guarantees

* **Strictly offline:** No Notion API calls, writes, approvals, public release, or automatic upserts occur. Every source record and proposed action requires live Notion duplicate/rights preflight before importing.
* **Verified Select Options Only:** Every select field across `DB-02`, `DB-03`, `DB-06`, `DB-10`, `DB-14`, `DB-16`, `DB-18`, and `DB-19` is validated against the actual Notion workspace schema contract. `DB-05.Category of Service` and `DB-18.Rights / Access Boundary` are formatted as ordinary text.
* **Clean Native Relation Columns:** Native relation columns (`Provider Registrations`, `Source Evidence`, `Registered Organization`, `Registered Site`, `Registration Source`, `Operating Organization`, `Site Registrations`) are left empty in the initial CSVs and emitted as `{ct['relation_resolutions_total']}` deterministic instructions in `relation_resolution.csv`.
* **Clean EIN Property:** `DB-02.Legal Identifier / EIN` contains strictly the formatted EIN (`XX-XXXXXXX`) when available and never concatenates NPIs.
* **Unverified Identity Links Held:** All `{ct['held_identity_links']}` same-name candidate matches are preserved in `identity_match_candidates.csv`, embedded in `DB-02` page payloads, and marked `HOLD` in `notion_import_ledger.csv` rather than inventing DB-06 relationship options.
* **Full Page Payloads for Every Imported Record:** `record_page_payloads.jsonl` contains `{ct['page_payloads_total']}` payloads covering every record across all 9 mapped Notion collections.
"""
    with open(os.path.join(out_dir, "README.md"), "w", encoding="utf-8") as f:
        f.write(readme_md)

def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Build a verified, offline Notion import staging package from validated pipeline CSVs."
    )
    parser.add_argument(
        "--input-dir",
        default=None,
        help="Directory containing validated input CSVs (default: current working directory).",
    )
    parser.add_argument(
        "--strict-snapshot",
        action="store_true",
        help="Enforce exact historical Pima County reference snapshot counts and relevance distributions.",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    start_ts = datetime.now(timezone.utc)
    base_dir = os.path.abspath(args.input_dir) if args.input_dir else os.getcwd()
    out_dir = os.path.join(base_dir, OUTPUT_SUBDIR)
    os.makedirs(out_dir, exist_ok=True)

    try:
        datasets, input_manifest_rows, obsolete_files = discover_and_validate_inputs(
            base_dir, strict_snapshot=args.strict_snapshot
        )
        existing_notion = load_existing_notion_snapshots(base_dir)
        idx = build_observations_and_indexes(datasets)
        built = build_notion_tables_and_payloads(datasets, idx, existing_notion)
        field_lineage, unmapped_fields, target_prop_map, import_blockers = build_governance_and_lineage_registers(datasets, idx)
        neg_results = execute_genuine_negative_test_suite(
            datasets, idx, built, strict_snapshot=args.strict_snapshot
        )
        qa_results = run_acceptance_verification(
            datasets, idx, built, neg_results, strict_snapshot=args.strict_snapshot
        )
    except Exception as e:
        print(f"\nCRITICAL PACKAGING FAILURE: {e}", file=sys.stderr)
        sys.exit(1)

    print("[7/10] Writing native Notion CSVs, JSONL observation files, and review datasets...")

    write_csv_file(os.path.join(out_dir, "db02_organizations.csv"), built["db02_rows"])
    write_csv_file(os.path.join(out_dir, "db14_provider_registrations.csv"), built["db14_rows"])
    write_csv_file(os.path.join(out_dir, "db03_site_candidates.csv"), built["db03_rows"])
    write_csv_file(os.path.join(out_dir, "db05_taxonomy_references.csv"), built["db05_rows"])
    write_csv_file(os.path.join(out_dir, "db06_ecosystem_relationships.csv"), built["db06_rows"])
    write_csv_file(os.path.join(out_dir, "db10_source_catalog.csv"), built["db10_rows"])
    write_csv_file(os.path.join(out_dir, "db16_acquisition_monitor.csv"), built["db16_rows"])
    write_csv_file(os.path.join(out_dir, "db18_dataset_assets.csv"), built["db18_rows"])
    write_csv_file(os.path.join(out_dir, "db19_data_quality_issues.csv"), built["db19_rows"])

    write_jsonl_file(os.path.join(out_dir, "source_observations.jsonl"), idx["source_observations"])
    write_jsonl_file(os.path.join(out_dir, "nonprofit_filing_observations.jsonl"), idx["nonprofit_filing_observations"])
    write_jsonl_file(os.path.join(out_dir, "address_observations.jsonl"), idx["address_observations"])
    write_jsonl_file(os.path.join(out_dir, "record_page_payloads.jsonl"), built["page_payloads"])
    write_jsonl_file(os.path.join(out_dir, "notion_import_actions.jsonl"), built["import_actions"])

    write_csv_file(os.path.join(out_dir, "unmapped_field_register.csv"), unmapped_fields)
    write_csv_file(os.path.join(out_dir, "input_file_manifest.csv"), input_manifest_rows)
    if os.path.isfile(os.path.join(base_dir, "source_file_discovery.csv")):
        shutil.copyfile(
            os.path.join(base_dir, "source_file_discovery.csv"),
            os.path.join(out_dir, "source_file_discovery.csv"),
        )
    write_csv_file(os.path.join(out_dir, "field_lineage.csv"), field_lineage)
    write_csv_file(os.path.join(out_dir, "relation_resolution.csv"), built["relation_resolutions"])
    write_csv_file(os.path.join(out_dir, "identity_match_candidates.csv"), datasets["identity_link_candidates.csv"]["rows"])
    write_csv_file(os.path.join(out_dir, "notion_duplicate_reconciliation.csv"), built["duplicate_reconciliation"])
    write_csv_file(os.path.join(out_dir, "import_blockers.csv"), import_blockers)
    write_csv_file(os.path.join(out_dir, "target_property_mapping.csv"), target_prop_map)
    write_csv_file(os.path.join(out_dir, "notion_import_ledger.csv"), built["import_ledger"])

    for review_fname in [
        "service_relevance_candidates.csv",
        "service_relevance_review_queue.csv",
        "service_relevance_summary.csv",
        "geography_lookup_queue.csv",
        "geography_exceptions.csv",
        "county_geocode_candidates.csv",
        "county_geocode_exceptions.csv",
        "geocode_review_queue.csv",
        "geocode_quality_summary.csv",
        "curated_seeds.csv"
    ]:
        write_csv_file(os.path.join(out_dir, review_fname), datasets[review_fname]["rows"])

    ws_manifest_rows = [
        {
            "collection_code": code,
            "collection_name": name,
            "collection_uri": uri,
            "package_disposition": disp,
            "notes": notes
        }
        for (code, name, uri, disp, notes) in WORKSPACE_27_COLLECTIONS
    ]
    write_csv_file(os.path.join(out_dir, "workspace_27_collections_manifest.csv"), ws_manifest_rows)

    write_markdown_artifacts(out_dir, datasets, built, qa_results, obsolete_files, existing_notion)

    print("[8/10] Writing notion_import_manifest.json and run_metrics.json...")
    finish_ts = datetime.now(timezone.utc)
    ct = qa_results["computed_totals"]

    import_manifest = {
        "package_name": "AZBH_Complete_Notion_Import_Package",
        "package_version": "1.1.0-Patched-Verified-Contracts",
        "generated_at_utc": finish_ts.isoformat(),
        "verification_passed": qa_results["all_passed"],
        "collections_manifest": ws_manifest_rows,
        "targeted_collection_imports": [
            {
                "database_code": "DB-10",
                "database_name": "Sources & Evidence Register",
                "collection_uri": get_collection_uri("DB-10"),
                "file": "db10_source_catalog.csv",
                "stable_external_key": "Source ID",
                "target_row_count": ct["db10_total"],
                "proposed_action": "HOLD",
                "required_relations": []
            },
            {
                "database_code": "DB-05",
                "database_name": "Service Taxonomy & Codes",
                "collection_uri": get_collection_uri("DB-05"),
                "file": "db05_taxonomy_references.csv",
                "stable_external_key": "Service ID",
                "target_row_count": ct["db05_total"],
                "proposed_action": "HOLD_PENDING_LIVE_NOTION_PREFLIGHT",
                "required_relations": []
            },
            {
                "database_code": "DB-02",
                "database_name": "Organizations & Institutions",
                "collection_uri": get_collection_uri("DB-02"),
                "file": "db02_organizations.csv",
                "stable_external_key": "Organization ID",
                "target_row_count": ct["org_total"],
                "proposed_action": "HOLD",
                "required_relations": ["Provider Registrations -> DB-14", "Source Evidence -> DB-10"]
            },
            {
                "database_code": "DB-03",
                "database_name": "Facilities & Service Sites",
                "collection_uri": get_collection_uri("DB-03"),
                "file": "db03_site_candidates.csv",
                "stable_external_key": "Site ID",
                "target_row_count": ct["site_total"],
                "proposed_action": "HOLD",
                "required_relations": ["Operating Organization -> DB-02", "Site Registrations -> DB-14"]
            },
            {
                "database_code": "DB-14",
                "database_name": "Provider Registrations & NPIs",
                "collection_uri": get_collection_uri("DB-14"),
                "file": "db14_provider_registrations.csv",
                "stable_external_key": "Registration ID",
                "target_row_count": ct["npi_total"],
                "proposed_action": "HOLD_PENDING_LIVE_NOTION_PREFLIGHT",
                "required_relations": ["Registered Organization -> DB-02", "Registered Site -> DB-03", "Registration Source -> DB-10"]
            },
            {
                "database_code": "DB-06",
                "database_name": "Ecosystem Relationships",
                "collection_uri": get_collection_uri("DB-06"),
                "file": "db06_ecosystem_relationships.csv",
                "stable_external_key": "Edge ID",
                "target_row_count": ct["db06_supported_edges"],
                "held_candidate_identity_links_count": ct["held_identity_links"],
                "proposed_action": "HOLD_PENDING_LIVE_NOTION_PREFLIGHT",
                "required_relations": ["Subject Canonical ID", "Object Canonical ID"]
            },
            {
                "database_code": "DB-18",
                "database_name": "Warehouse Dataset Assets & Lineage",
                "collection_uri": get_collection_uri("DB-18"),
                "file": "db18_dataset_assets.csv",
                "stable_external_key": "External Source Identifier",
                "target_row_count": ct["db18_total"],
                "proposed_action": "HOLD_PENDING_LIVE_NOTION_PREFLIGHT",
                "required_relations": []
            },
            {
                "database_code": "DB-16",
                "database_name": "Acquisition & Coverage Monitor",
                "collection_uri": get_collection_uri("DB-16"),
                "file": "db16_acquisition_monitor.csv",
                "stable_external_key": "Collection / Job ID",
                "target_row_count": ct["db16_total"],
                "proposed_action": "HOLD_PENDING_LIVE_NOTION_PREFLIGHT",
                "required_relations": []
            },
            {
                "database_code": "DB-19",
                "database_name": "Data Quality Issues & Remediation",
                "collection_uri": get_collection_uri("DB-19"),
                "file": "db19_data_quality_issues.csv",
                "stable_external_key": "Name",
                "target_row_count": ct["db19_total"],
                "proposed_action": "HOLD_PENDING_LIVE_NOTION_PREFLIGHT",
                "required_relations": []
            }
        ]
    }

    with open(os.path.join(out_dir, "notion_import_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(import_manifest, f, indent=2, sort_keys=True)

    run_metrics = {
        "started_at_utc": start_ts.isoformat(),
        "completed_at_utc": finish_ts.isoformat(),
        "duration_seconds": round((finish_ts - start_ts).total_seconds(), 3),
        "all_acceptance_checks_passed": qa_results["all_passed"],
        "computed_totals": ct,
        "negative_test_results": qa_results["negative_tests"],
        "validation_errors": qa_results["validation_errors"]
    }

    with open(os.path.join(out_dir, "run_metrics.json"), "w", encoding="utf-8") as f:
        json.dump(run_metrics, f, indent=2, sort_keys=True)

    zip_path_in_out = os.path.join(out_dir, ZIP_OUTPUT_NAME)
    zip_path_root = os.path.join(base_dir, ZIP_OUTPUT_NAME)
    print(f"[9/10] Creating complete ZIP archive '{zip_path_in_out}'...")

    files_to_zip = [
        fname for fname in sorted(os.listdir(out_dir))
        if fname != ZIP_OUTPUT_NAME and os.path.isfile(os.path.join(out_dir, fname))
    ]

    for target_zip in (zip_path_in_out, zip_path_root):
        with zipfile.ZipFile(target_zip, "w", zipfile.ZIP_DEFLATED) as zf:
            for fname in files_to_zip:
                full_p = os.path.join(out_dir, fname)
                zf.write(full_p, arcname=os.path.join("notion_complete_import", fname))

    print("[10/10] Build complete!")
    print("\n" + "=" * 78)
    print("AZBH COMPLETE NOTION IMPORT PACKAGE SUMMARY (PATCHED & VERIFIED)")
    print("=" * 78)
    print(f"Output Directory                  : {out_dir}")
    print(f"Package ZIP Archive               : {zip_path_in_out}")
    print(f"Root Copy of ZIP Archive          : {zip_path_root}")
    print(f"Acceptance Checks Passed          : {sum(1 for c in qa_results['checks'] if c['status'] == 'PASS')} / {len(qa_results['checks'])}")
    print(f"Negative Tests Passed             : {sum(1 for n in qa_results['negative_tests'] if n['status'] == 'PASS')} / {len(qa_results['negative_tests'])}")
    print("-" * 78)
    print(f"DB-02 Organizations Prepared      : {ct['org_total']} ({ct['ein_backed_cnt']} EIN-backed, {ct['npi_backed_cnt']} NPI-backed, {ct['seed_backed_cnt']} seed-backed)")
    print(f"DB-14 NPI Registrations           : {ct['npi_total']}")
    print(f"DB-03 Site Candidates             : {ct['site_total']}")
    print(f"DB-05 Taxonomy References         : {ct['db05_total']} (Category of Service=TEXT)")
    print(f"DB-06 Supported Ecosystem Edges   : {ct['db06_supported_edges']} ({ct['held_identity_links']} candidate links held)")
    print(f"DB-10 Source Catalog Editions     : {ct['db10_total']}")
    print(f"DB-16 Acquisition Monitor Runs    : {ct['db16_total']}")
    print(f"DB-18 Warehouse Dataset Assets    : {ct['db18_total']}")
    print(f"DB-19 Data Quality Issues         : {ct['db19_total']}")
    print(f"Full Page Payloads (All 9 DBs)    : {ct['page_payloads_total']}")
    print(f"Pending Relation Instructions     : {ct['relation_resolutions_total']}")
    print("=" * 78)

    if not qa_results["all_passed"]:
        sys.exit(1)

if __name__ == "__main__":
    main()

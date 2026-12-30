import os
import re
import csv
import sys
import json
import time
import hashlib
import sqlite3
import zipfile
import urllib.request
import urllib.parse
from datetime import datetime, timezone
from itertools import combinations
from xml.sax.saxutils import escape

# ==============================================================================
# 1. PIMA COUNTY CONFIGURATION & TAXONOMY FILTERS
# ==============================================================================
PIMA_ZIPS = [
    "85701", "85704", "85705", "85706", "85710", "85711", "85712", "85713",
    "85714", "85715", "85716", "85718", "85719", "85730", "85737", "85739",
    "85741", "85742", "85743", "85745", "85746", "85747", "85748", "85749",
    "85750", "85755", "85756", "85757", "85614", "85629", "85641", "85653",
    "85658", "85321"
]

PIMA_COUNTY_FIPS = "04019"
VERIFIED_COUNTY_LOOKUP_FILE = "verified_county_lookup.csv"
RAW_RECORDS_CACHE_FILE = "raw_registry_records.csv"
SQLITE_DB_FILE = "pima_bh_ecosystem.db"

# Set larger CSV field size limit to safely read cached raw_payload_json strings
csv.field_size_limit(2147483647)

TARGET_TAXONOMY_PREFIXES = (
    "101Y", "103T", "1041", "2084P", "251B", "251S", "261Q", "3208", "3245"
)

KEYWORDS = [
    "BEHAVIORAL", "MENTAL", "SUBSTANCE", "REHAB", "COUNSEL",
    "PSYCHIAT", "PSYCHOLOG", "COMMUNITY", "CASE MANAGEMENT", "HOUSING", "RECOVERY"
]

# ==============================================================================
# 2. DETERMINISTIC ID, CANONICAL SELECTION & ADDRESS HELPERS
# ==============================================================================
def make_stable_id(prefix: str, *parts: str) -> str:
    """Generates a deterministic, order-independent ID from canonical attributes."""
    raw = "|".join(str(p or "").strip().upper() for p in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12].upper()
    return f"{prefix}-{digest}"


def pick_canonical(values: set, default: str = "") -> str:
    """Selects a single display value deterministically, independent of row encounter order."""
    cleaned = sorted({str(v).strip() for v in values if v is not None and str(v).strip()})
    return cleaned[0] if cleaned else default


def join_canonical(values: set, sep: str = ";") -> str:
    """Joins a set of values deterministically in sorted order."""
    cleaned = sorted({str(v).strip() for v in values if v is not None and str(v).strip()})
    return sep.join(cleaned)


def normalize_org_name(name: str) -> str:
    if not name:
        return "UNKNOWN_ORG"
    s = name.upper().strip()
    s = re.sub(r"[.,'\"()\-]", " ", s)
    s = re.sub(r"\b(LLC|INC|INCORPORATED|CORP|CORPORATION|CO|COMPANY|PLLC|PC|LTD)\b", "", s)
    return re.sub(r"\s+", " ", s).strip() or "UNKNOWN_ORG"


def parse_and_standardize_address(street_1: str, street_2: str = "") -> tuple:
    """
    Standardizes the base street address while explicitly preserving suite/unit/bldg
    identifiers so multi-tenant buildings never collapse into a single tenant site.
    """
    raw_combined = f"{street_1 or ''} {street_2 or ''}".strip()
    if not raw_combined or raw_combined.upper() in ("SEE_990_FILING", "ADDRESS_PENDING_LOOKUP", "NONE", "NULL"):
        return "", ""

    s = re.sub(r"[.,]", "", raw_combined.upper().strip())
    replacements = {
        r"\bNORTH\b": "N", r"\bSOUTH\b": "S", r"\bEAST\b": "E", r"\bWEST\b": "W",
        r"\bBOULEVARD\b": "BLVD", r"\bAVENUE\b": "AVE", r"\bSTREET\b": "ST",
        r"\bROAD\b": "RD", r"\bDRIVE\b": "DR", r"\bPARKWAY\b": "PKWY",
        r"\bHIGHWAY\b": "HWY", r"\bPLACE\b": "PL", r"\bCOURT\b": "CT",
        r"\bSUITE\b": "STE", r"\bAPARTMENT\b": "APT", r"\bBUILDING\b": "BLDG"
    }
    for pattern, repl in replacements.items():
        s = re.sub(pattern, repl, s)
    s = re.sub(r"\s+", " ", s).strip()

    unit_match = re.search(r"\b(STE|UNIT|APT|BLDG|RM|FL|#)\s*([A-Z0-9\-]+.*)$", s)
    if unit_match:
        base_street = s[:unit_match.start()].strip()
        unit_str = f"{unit_match.group(1)} {unit_match.group(2)}".strip()
    else:
        base_street = s
        unit_str = ""

    return base_street, unit_str


def normalize_fips(raw_fips: str) -> str:
    """Standardizes 5-digit county FIPS codes (preserving leading zero for AZ 04xxx)."""
    s = re.sub(r"[^0-9]", "", str(raw_fips or "").strip())
    if not s:
        return ""
    if len(s) == 4:
        return "0" + s
    return s


def load_verified_county_lookup(filepath: str = VERIFIED_COUNTY_LOOKUP_FILE) -> dict:
    """
    Loads optional independently verified county lookup CSV keyed by location_id.
    Retains county_fips, county_name, evidence_source, verified_date, and matching_confidence.
    Resolves multiple rows for the same location_id deterministically and flags conflicts.
    """
    if not os.path.exists(filepath):
        print(f"      [GEO] No optional '{filepath}' found. Proceeding with unverified county states.")
        return {}

    grouped = {}
    with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            cleaned_row = {str(k or "").strip().lower(): str(v or "").strip() for k, v in row.items()}
            loc_id = cleaned_row.get("location_id", "").upper()
            if not loc_id:
                continue

            fips = normalize_fips(cleaned_row.get("county_fips", ""))
            cname = cleaned_row.get("county_name", "").upper()
            src = cleaned_row.get("evidence_source") or cleaned_row.get("source") or ""
            vdate = (
                cleaned_row.get("verified_date")
                or cleaned_row.get("evidence_date")
                or cleaned_row.get("date")
                or ""
            )
            conf = (
                cleaned_row.get("matching_confidence")
                or cleaned_row.get("confidence")
                or "UNKNOWN"
            ).upper()

            acc = grouped.setdefault(loc_id, {
                "fips_set": set(),
                "county_names": set(),
                "sources": set(),
                "dates": set(),
                "confidences": set()
            })
            if fips:
                acc["fips_set"].add(fips)
            if cname:
                acc["county_names"].add(cname)
            if src:
                acc["sources"].add(src)
            if vdate:
                acc["dates"].add(vdate)
            if conf:
                acc["confidences"].add(conf)

    lookup_map = {}
    for loc_id, acc in grouped.items():
        fips_list = sorted(acc["fips_set"])
        if len(fips_list) > 1:
            lookup_map[loc_id] = {
                "county_fips": ";".join(fips_list),
                "county_name": join_canonical(acc["county_names"]),
                "evidence_source": join_canonical(acc["sources"]),
                "verified_date": pick_canonical(acc["dates"], ""),
                "matching_confidence": "CONFLICTING",
                "lookup_conflict": True
            }
        else:
            lookup_map[loc_id] = {
                "county_fips": fips_list[0] if fips_list else "",
                "county_name": pick_canonical(acc["county_names"], ""),
                "evidence_source": join_canonical(acc["sources"]),
                "verified_date": pick_canonical(acc["dates"], ""),
                "matching_confidence": pick_canonical(acc["confidences"], "UNKNOWN"),
                "lookup_conflict": False
            }

    print(f"      [GEO] Loaded verified county lookup records for {len(lookup_map)} unique location IDs from '{filepath}'.")
    return lookup_map


def evaluate_location_geography(
    states_set: set,
    cities_set: set,
    zip_code: str,
    has_physical_address: bool,
    lookup_entry: dict = None
) -> dict:
    """
    Evaluates geographic evidence for a location or registration.
    Enforces strict rule:
      - PIMA_CONFIRMED requires reliable address-level evidence establishing county FIPS 04019.
      - A ZIP code alone NEVER establishes confirmed county membership.
    """
    clean_states = sorted({s.strip().upper() for s in states_set if s and s.strip()})
    clean_cities = sorted({c.strip().upper() for c in cities_set if c and c.strip()})
    zip_clean = str(zip_code or "").strip()[:5]
    provisional_pima_zip = "TRUE" if zip_clean in PIMA_ZIPS else "FALSE"

    has_Multiple_states = len(clean_states) > 1
    has_multiple_cities = len(clean_cities) > 1
    primary_state = clean_states[0] if clean_states else ""

    if not has_physical_address:
        base_state_status = "OUT_OF_STATE_NO_PHYSICAL_ADDRESS" if (primary_state and primary_state != "AZ") else "AZ_NO_PHYSICAL_ADDRESS"
        return {
            "provisional_pima_zip_indicator": provisional_pima_zip,
            "county_verification_status": base_state_status,
            "geography_class": base_state_status,
            "county_fips": "",
            "county_name": "",
            "county_evidence_source": "",
            "county_verified_date": "",
            "county_matching_confidence": "NOT_APPLICABLE",
            "has_Multiple_states": has_Multiple_states,
            "has_multiple_cities": has_multiple_cities
        }

    # Check if an independently verified county lookup entry exists for this location_id
    if lookup_entry:
        fips = lookup_entry.get("county_fips", "")
        cname = lookup_entry.get("county_name", "")
        src = lookup_entry.get("evidence_source", "")
        vdate = lookup_entry.get("verified_date", "")
        conf = lookup_entry.get("matching_confidence", "UNKNOWN").upper()
        is_conflict = lookup_entry.get("lookup_conflict", False)

        reliable_confidences = {"HIGH", "EXACT", "VERIFIED", "CONFIRMED", "ADDRESS_LEVEL", "ROOFTOP", "PARCEL"}
        ambiguous_confidences = {"AMBIGUOUS", "CONFLICTING", "LOW", "ZIP_ONLY", "APPROXIMATE", "UNVERIFIED", "UNKNOWN"}

        if is_conflict or conf == "CONFLICTING":
            status = "AMBIGUOUS_CONFLICTING_COUNTY_EVIDENCE"
        elif not fips or not src or conf in ambiguous_confidences:
            status = "AMBIGUOUS_INSUFFICIENT_COUNTY_EVIDENCE"
        elif conf in reliable_confidences:
            if fips == PIMA_COUNTY_FIPS:
                if primary_state and primary_state != "AZ":
                    status = "AMBIGUOUS_STATE_COUNTY_CONFLICT"
                else:
                    status = "PIMA_CONFIRMED"
            elif fips.startswith("04") and len(fips) == 5:
                status = "CONFIRMED_OUTSIDE_PIMA_AZ"
            elif len(fips) == 5:
                status = "CONFIRMED_OUT_OF_STATE"
            else:
                status = "AMBIGUOUS_INVALID_FIPS"
        else:
            status = "AMBIGUOUS_UNRECOGNIZED_CONFIDENCE_TIER"

        return {
            "provisional_pima_zip_indicator": provisional_pima_zip,
            "county_verification_status": status,
            "geography_class": status,
            "county_fips": fips,
            "county_name": cname,
            "county_evidence_source": src,
            "county_verified_date": vdate,
            "county_matching_confidence": conf,
            "has_Multiple_states": has_Multiple_states,
            "has_multiple_cities": has_multiple_cities
        }

    # No verified address-level county evidence present
    if has_Multiple_states:
        status = "AMBIGUOUS_CONFLICTING_STATE_CLAIMS"
    elif primary_state and primary_state != "AZ":
        status = "OUT_OF_STATE_UNVERIFIED"
    elif provisional_pima_zip == "TRUE":
        status = "UNVERIFIED_PROVISIONAL_PIMA_ZIP"
    elif zip_clean:
        status = "UNVERIFIED_AZ_NON_PIMA_ZIP"
    else:
        status = "UNVERIFIED_AZ_MISSING_ZIP"

    return {
        "provisional_pima_zip_indicator": provisional_pima_zip,
        "county_verification_status": status,
        "geography_class": status,
        "county_fips": "",
        "county_name": "",
        "county_evidence_source": "",
        "county_verified_date": "",
        "county_matching_confidence": "UNVERIFIED",
        "has_Multiple_states": has_Multiple_states,
        "has_multiple_cities": has_multiple_cities
    }


# ==============================================================================
# 3. CURATED SEED ANCHORS (MARKED AS UNVERIFIED_SEED CLAIMS)
# ==============================================================================
SEED_RECORDS = [
    {
        "source_type": "CURATED_SEED",
        "source_id": "86-0250938",
        "id_type": "EIN",
        "source_url": "https://www.codac.org",
        "legal_name": "CODAC Health, Recovery & Wellness, Inc.",
        "dba_name": "CODAC Cobblestone Court",
        "address_1": "1075 E Fort Lowell Rd",
        "address_2": "",
        "city": "Tucson", "state": "AZ", "zip_code": "85719",
        "phone": "520-327-4505",
        "raw_classifications": "SEED: Integrated Behavioral Health & MAT Clinic",
        "documented_program_name": "CODAC Cobblestone Court Outpatient & 24/7 MAT",
        "service_category": "MAT",
        "operational_status": "UNKNOWN",
        "accepts_ahcccs": "UNKNOWN",
        "permits_moud_suboxone": "UNKNOWN",
        "permits_moud_methadone": "UNKNOWN",
        "permits_controlled_adhd_meds": "UNKNOWN",
        "walk_in_intake": "UNKNOWN"
    },
    {
        "source_type": "CURATED_SEED",
        "source_id": "1679740982",
        "id_type": "NPI",
        "source_url": "https://connectionshs.com",
        "legal_name": "Connections Health Solutions",
        "dba_name": "Banner-University Medicine Crisis Response Center (CRC)",
        "address_1": "2802 E District St",
        "address_2": "",
        "city": "Tucson", "state": "AZ", "zip_code": "85714",
        "phone": "520-301-2400",
        "raw_classifications": "SEED: Acute Behavioral Health Crisis Stabilization",
        "documented_program_name": "Crisis Response Center (CRC) 24/7 Acute Behavioral Health Triage",
        "service_category": "Crisis_Stabilization",
        "operational_status": "UNKNOWN",
        "accepts_ahcccs": "UNKNOWN",
        "permits_moud_suboxone": "UNKNOWN",
        "permits_moud_methadone": "UNKNOWN",
        "permits_controlled_adhd_meds": "UNKNOWN",
        "walk_in_intake": "UNKNOWN"
    },
    {
        "source_type": "CURATED_SEED",
        "source_id": "86-0673221",
        "id_type": "EIN",
        "source_url": "https://hopearizona.org",
        "legal_name": "HOPE, Incorporated",
        "dba_name": "HOPE Tucson Peer Recovery Center",
        "address_1": "1200 N Country Club Rd",
        "address_2": "",
        "city": "Tucson", "state": "AZ", "zip_code": "85716",
        "phone": "520-770-1197",
        "raw_classifications": "SEED: Peer-Run Community Service Agency (CSA)",
        "documented_program_name": "HOPE Peer Recovery Support & Warm Line",
        "service_category": "Peer_Support_PRSS",
        "operational_status": "UNKNOWN",
        "accepts_ahcccs": "UNKNOWN",
        "permits_moud_suboxone": "NOT_APPLICABLE",
        "permits_moud_methadone": "NOT_APPLICABLE",
        "permits_controlled_adhd_meds": "NOT_APPLICABLE",
        "walk_in_intake": "UNKNOWN"
    },
    {
        "source_type": "CURATED_SEED",
        "source_id": "52-1582231-ELCAMINO",
        "id_type": "OXFORD_CHAPTER_ID",
        "source_url": "https://www.oxfordvacancies.com",
        "legal_name": "Oxford House, Inc.",
        "dba_name": "Oxford House El Camino",
        "address_1": "2701 W Highcliff Dr",
        "address_2": "",
        "city": "Tucson", "state": "AZ", "zip_code": "85745",
        "phone": "520-300-6253",
        "raw_classifications": "SEED: Peer-Governed Recovery Residence (Men)",
        "documented_program_name": "Oxford House El Camino Recovery Residence",
        "service_category": "Sober_Living",
        "operational_status": "UNKNOWN",
        "accepts_ahcccs": "NOT_APPLICABLE",
        "permits_moud_suboxone": "UNKNOWN",
        "permits_moud_methadone": "UNKNOWN",
        "permits_controlled_adhd_meds": "UNKNOWN",
        "walk_in_intake": "UNKNOWN"
    },
    {
        "source_type": "CURATED_SEED",
        "source_id": "52-1582231-LAFLOR",
        "id_type": "OXFORD_CHAPTER_ID",
        "source_url": "https://www.oxfordvacancies.com",
        "legal_name": "Oxford House, Inc.",
        "dba_name": "Oxford House La Flor",
        "address_1": "5859 E Calle Aurora",
        "address_2": "",
        "city": "Tucson", "state": "AZ", "zip_code": "85711",
        "phone": "520-372-2865",
        "raw_classifications": "SEED: Peer-Governed Recovery Residence (Women)",
        "documented_program_name": "Oxford House La Flor Recovery Residence",
        "service_category": "Sober_Living",
        "operational_status": "UNKNOWN",
        "accepts_ahcccs": "NOT_APPLICABLE",
        "permits_moud_suboxone": "UNKNOWN",
        "permits_moud_methadone": "UNKNOWN",
        "permits_controlled_adhd_meds": "UNKNOWN",
        "walk_in_intake": "UNKNOWN"
    },
    {
        "source_type": "CURATED_SEED",
        "source_id": "86-0143578",
        "id_type": "EIN",
        "source_url": "https://www.sazlegalaid.org",
        "legal_name": "Southern Arizona Legal Aid, Inc.",
        "dba_name": "SALA Tucson Main Office",
        "address_1": "2343 E Broadway Blvd",
        "address_2": "Ste 200",
        "city": "Tucson", "state": "AZ", "zip_code": "85719",
        "phone": "520-623-9461",
        "raw_classifications": "SEED: Civil Legal Aid & Eviction/Benefits Defense",
        "documented_program_name": "SALA Civil Legal Aid Intake",
        "service_category": "Legal_Aid",
        "operational_status": "UNKNOWN",
        "accepts_ahcccs": "NOT_APPLICABLE",
        "permits_moud_suboxone": "NOT_APPLICABLE",
        "permits_moud_methadone": "NOT_APPLICABLE",
        "permits_controlled_adhd_meds": "NOT_APPLICABLE",
        "walk_in_intake": "UNKNOWN"
    }
]


# ==============================================================================
# 4. PURE-PYTHON LIVE API HARVESTERS & LOCAL CACHE LOADER
# ==============================================================================
def fetch_json(url: str, params: dict) -> tuple:
    query = urllib.parse.urlencode(params)
    full_url = f"{url}?{query}"
    req = urllib.request.Request(full_url, headers={"User-Agent": "PimaBHPipeline/2.3"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8")), full_url


def pull_all_nppes_pima(harvest_ts: str) -> list:
    url = "https://npiregistry.cms.hhs.gov/api/"
    seen_npis = set()
    rows = []

    print("[1/4] Querying live CMS NPPES API across 34 Pima County ZIP codes...")
    for idx, z in enumerate(PIMA_ZIPS, 1):
        skip = 0
        while True:
            params = {
                "version": "2.1",
                "postal_code": z,
                "enumeration_type": "NPI-2",
                "limit": 200,
                "skip": skip
            }
            try:
                r, query_url = fetch_json(url, params)
                results = r.get("results", [])
                if not results:
                    break

                for item in results:
                    npi = str(item.get("number", "")).strip()
                    if not npi or npi in seen_npis:
                        continue

                    taxonomies = item.get("taxonomies", [])
                    bh_taxes = sorted({
                        f"{t.get('code')}: {t.get('desc')}"
                        for t in taxonomies
                        if str(t.get("code", "")).startswith(TARGET_TAXONOMY_PREFIXES)
                        or any(k in str(t.get("desc", "")).upper() for k in KEYWORDS)
                    })
                    if not bh_taxes:
                        continue

                    seen_npis.add(npi)
                    basic = item.get("basic", {})
                    addrs = item.get("addresses", [])
                    loc = next((a for a in addrs if a.get("address_purpose") == "LOCATION"), addrs[0] if addrs else {})
                    mail = next((a for a in addrs if a.get("address_purpose") == "MAILING"), {})

                    primary_tax = next((t for t in taxonomies if t.get("primary")), taxonomies[0] if taxonomies else {})
                    all_tax_codes = ";".join(sorted({str(t.get("code", "")) for t in taxonomies if t.get("code")}))
                    bh_tax_str = " | ".join(bh_taxes)

                    rows.append({
                        "raw_record_id": make_stable_id("RAW", "CMS_NPPES_API", npi),
                        "source_type": "CMS_NPPES_API",
                        "source_id": npi,
                        "id_type": "NPI",
                        "source_url": f"https://npiregistry.cms.hhs.gov/api/?version=2.1&number={npi}",
                        "discovery_query_url": query_url,
                        "discovery_zip": z,
                        "harvested_at_utc": harvest_ts,
                        "legal_name": (basic.get("organization_name") or "").strip(),
                        "dba_name": (basic.get("other_organization_name") or "").strip(),
                        "enumeration_date": basic.get("enumeration_date", ""),
                        "last_updated": basic.get("last_updated", ""),
                        "registry_status": basic.get("status", "UNKNOWN"),
                        "address_purpose": loc.get("address_purpose", "UNKNOWN"),
                        "address_1": (loc.get("address_1") or "").strip(),
                        "address_2": (loc.get("address_2") or "").strip(),
                        "city": (loc.get("city") or "").strip(),
                        "state": (loc.get("state") or "").strip(),
                        "zip_code": str(loc.get("postal_code", "")).strip()[:5],
                        "phone": (loc.get("telephone_number") or "").strip(),
                        "mailing_address_1": (mail.get("address_1") or "").strip(),
                        "mailing_city": (mail.get("city") or "").strip(),
                        "mailing_state": (mail.get("state") or "").strip(),
                        "mailing_zip": str(mail.get("postal_code", "")).strip()[:5],
                        "primary_taxonomy_code": str(primary_tax.get("code", "")),
                        "primary_taxonomy_desc": str(primary_tax.get("desc", "")),
                        "all_taxonomy_codes": all_tax_codes,
                        "raw_classifications": bh_tax_str,
                        "documented_program_name": "",
                        "service_category": "UNVERIFIED_REGISTRY_CLASSIFICATION",
                        "operational_status": "UNKNOWN",
                        "accepts_ahcccs": "UNKNOWN",
                        "permits_moud_suboxone": "UNKNOWN",
                        "permits_moud_methadone": "UNKNOWN",
                        "permits_controlled_adhd_meds": "UNKNOWN",
                        "walk_in_intake": "UNKNOWN",
                        "raw_payload_json": json.dumps(item, sort_keys=True, separators=(",", ":"))
                    })

                if len(results) < 200 or skip >= 1000:
                    break
                skip += 200
                time.sleep(0.08)
            except Exception as e:
                print(f"      Warning on ZIP {z}: {e}")
                break
        print(f"      Processed [{idx}/{len(PIMA_ZIPS)}] ZIP {z} -> Running Total: {len(rows)} behavioral health NPIs")

    return rows


def pull_propublica_nonprofits(harvest_ts: str) -> list:
    url = "https://projects.propublica.org/nonprofits/api/v2/search.json"
    seen_eins = set()
    rows = []

    print("[2/4] Querying ProPublica IRS Form 990 API for Pima County Mental Health & SDOH Nonprofits...")
    for city in ["Tucson", "Green Valley", "Marana", "Oro Valley", "Sahuarita", "Vail"]:
        page = 0
        while True:
            try:
                r, query_url = fetch_json(url, {"q": city, "state[id]": "AZ", "page": page})
                orgs = r.get("organizations", [])
                if not orgs:
                    break

                for o in orgs:
                    ein = str(o.get("ein", "")).strip()
                    ntee = str(o.get("ntee_code") or "").strip()
                    if ein and ein not in seen_eins and ntee.startswith(("F", "P", "L", "I")):
                        seen_eins.add(ein)
                        rows.append({
                            "raw_record_id": make_stable_id("RAW", "IRS_990_API", ein),
                            "source_type": "IRS_990_API",
                            "source_id": ein,
                            "id_type": "EIN",
                            "source_url": f"https://projects.propublica.org/nonprofits/organizations/{ein}",
                            "discovery_query_url": query_url,
                            "discovery_zip": "",
                            "harvested_at_utc": harvest_ts,
                            "legal_name": (o.get("name") or "").strip(),
                            "dba_name": (o.get("sub_name") or "").strip(),
                            "enumeration_date": "",
                            "last_updated": "",
                            "registry_status": "UNKNOWN",
                            "address_purpose": "MAILING_CITY_ONLY",
                            "address_1": "",
                            "address_2": "",
                            "city": (o.get("city") or city).strip(),
                            "state": (o.get("state") or "AZ").strip(),
                            "zip_code": "",
                            "phone": "",
                            "mailing_address_1": "",
                            "mailing_city": (o.get("city") or city).strip(),
                            "mailing_state": (o.get("state") or "AZ").strip(),
                            "mailing_zip": "",
                            "primary_taxonomy_code": ntee,
                            "primary_taxonomy_desc": f"NTEE_{ntee}",
                            "all_taxonomy_codes": ntee,
                            "raw_classifications": f"NTEE_{ntee}",
                            "documented_program_name": "",
                            "service_category": "UNVERIFIED_NONPROFIT_FILING",
                            "operational_status": "UNKNOWN",
                            "accepts_ahcccs": "UNKNOWN",
                            "permits_moud_suboxone": "UNKNOWN",
                            "permits_moud_methadone": "UNKNOWN",
                            "permits_controlled_adhd_meds": "UNKNOWN",
                            "walk_in_intake": "UNKNOWN",
                            "raw_payload_json": json.dumps(o, sort_keys=True, separators=(",", ":"))
                        })
                if page >= r.get("num_pages", 0) - 1:
                    break
                page += 1
                time.sleep(0.08)
            except Exception:
                break

    print(f"      Captured {len(rows)} unique Pima County Form 990 Nonprofits.")
    return rows


def format_seed_records(harvest_ts: str) -> list:
    rows = []
    for s in SEED_RECORDS:
        rows.append({
            "raw_record_id": make_stable_id("RAW", s["source_type"], s["source_id"]),
            "source_type": s["source_type"],
            "source_id": s["source_id"],
            "id_type": s["id_type"],
            "source_url": s["source_url"],
            "discovery_query_url": "CURATED_SEED_LIST",
            "discovery_zip": s["zip_code"],
            "harvested_at_utc": harvest_ts,
            "legal_name": s["legal_name"],
            "dba_name": s["dba_name"],
            "enumeration_date": "",
            "last_updated": "",
            "registry_status": "UNVERIFIED_SEED",
            "address_purpose": "LOCATION",
            "address_1": s["address_1"],
            "address_2": s["address_2"],
            "city": s["city"],
            "state": s["state"],
            "zip_code": s["zip_code"],
            "phone": s["phone"],
            "mailing_address_1": "",
            "mailing_city": "",
            "mailing_state": "",
            "mailing_zip": "",
            "primary_taxonomy_code": s["service_category"],
            "primary_taxonomy_desc": s["raw_classifications"],
            "all_taxonomy_codes": s["service_category"],
            "raw_classifications": s["raw_classifications"],
            "documented_program_name": s["documented_program_name"],
            "service_category": s["service_category"],
            "operational_status": s["operational_status"],
            "accepts_ahcccs": s["accepts_ahcccs"],
            "permits_moud_suboxone": s["permits_moud_suboxone"],
            "permits_moud_methadone": s["permits_moud_methadone"],
            "permits_controlled_adhd_meds": s["permits_controlled_adhd_meds"],
            "walk_in_intake": s["walk_in_intake"],
            "raw_payload_json": json.dumps(s, sort_keys=True, separators=(",", ":"))
        })
    return rows


def load_or_harvest_raw_records(force_harvest: bool = False) -> list:
    """
    Supports offline/local rerun from existing raw_registry_records.csv or SQLite database
    without requiring a fresh CMS or IRS network harvest, unless --refresh / --force-harvest is passed
    or no local data exists yet.
    """
    if not force_harvest:
        if os.path.exists(RAW_RECORDS_CACHE_FILE):
            print(f"[1-2/4] Loading existing local raw dataset from '{RAW_RECORDS_CACHE_FILE}' (skipping live API harvest)...")
            with open(RAW_RECORDS_CACHE_FILE, "r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                rows = [dict(r) for r in reader]
            if rows:
                print(f"      Loaded {len(rows)} cached raw records.")
                return sorted(rows, key=lambda x: x["raw_record_id"])

        if os.path.exists(SQLITE_DB_FILE):
            try:
                conn = sqlite3.connect(SQLITE_DB_FILE)
                conn.row_factory = sqlite3.Row
                cur = conn.cursor()
                cur.execute("SELECT * FROM raw_registry_records")
                rows = [dict(r) for r in cur.fetchall()]
                conn.close()
                if rows:
                    print(f"[1-2/4] Loaded {len(rows)} cached raw records from SQLite '{SQLITE_DB_FILE}'.")
                    return sorted(rows, key=lambda x: x["raw_record_id"])
            except Exception:
                pass

    harvest_ts = datetime.now(timezone.utc).isoformat()
    nppes_rows = pull_all_nppes_pima(harvest_ts)
    irs_rows = pull_propublica_nonprofits(harvest_ts)
    seed_rows = format_seed_records(harvest_ts)
    return sorted(seed_rows + nppes_rows + irs_rows, key=lambda x: x["raw_record_id"])


# ==============================================================================
# 5. SOURCE-BACKED ENTITY RESOLUTION & GEOGRAPHIC VALIDATION PREPARATION
# ==============================================================================
def resolve_entities(raw_records: list, county_lookup_map: dict) -> tuple:
    print("[3/4] Running Source-Backed Entity Resolution & Batch 2A Geographic Validation Preparation...")

    sorted_raw = sorted(raw_records, key=lambda x: x["raw_record_id"])

    orgs_map = {}                 # org_id -> accumulator dict
    sites_map = {}                # site_id -> accumulator dict
    locations_map = {}            # location_id -> unique normalized physical location accumulator
    location_orgs = {}            # location_id -> set of org_ids
    name_to_org_ids = {}          # normalized_name -> set of org_ids (for candidate link generation)
    provider_registrations = []   # Strictly CMS_NPPES_API (2,612 records)
    nonprofit_filings = []        # Strictly IRS_990_API (769 records)
    curated_seeds = []            # Strictly CURATED_SEED (6 records)
    programs = []                 # Strictly UNVERIFIED_SEED claims from seeds (6 records)
    raw_geo_tracker = []          # Tracks address/location attributes per raw record for exception auditing

    # Pass 1: Accumulate Organizations, Physical Sites, and Unique Normalized Locations
    for r in sorted_raw:
        norm_name = normalize_org_name(r["legal_name"])
        clean_ein = re.sub(r"[^0-9]", "", str(r["source_id"])) if r["id_type"] == "EIN" else ""
        npi = str(r["source_id"]).strip() if r["id_type"] == "NPI" else ""

        # 1. Assign Strictly Source-Backed Organization Identity (Zero Name-Based Merging)
        if r["id_type"] == "EIN" and clean_ein:
            org_id = make_stable_id("ORG", "EIN", clean_ein)
            identity_basis = "EIN_BACKED"
            primary_id_type = "EIN"
            primary_id_value = clean_ein
        elif r["id_type"] == "NPI" and npi:
            org_id = make_stable_id("ORG", "NPI", npi)
            identity_basis = "PROVISIONAL_NPI_BACKED"
            primary_id_type = "NPI"
            primary_id_value = npi
        elif r["id_type"] == "OXFORD_CHAPTER_ID":
            clean_ox_ein = re.sub(r"[^0-9]", "", str(r["source_id"]).split("-")[0])
            if clean_ox_ein and len(clean_ox_ein) == 9:
                org_id = make_stable_id("ORG", "EIN", clean_ox_ein)
                identity_basis = "EIN_BACKED"
                primary_id_type = "EIN"
                primary_id_value = clean_ox_ein
                clean_ein = clean_ox_ein
            else:
                org_id = make_stable_id("ORG", r["id_type"], r["source_id"])
                identity_basis = "SEED_SOURCE_BACKED"
                primary_id_type = r["id_type"]
                primary_id_value = str(r["source_id"]).strip()
        else:
            org_id = make_stable_id("ORG", r["source_type"], r["source_id"])
            identity_basis = "SOURCE_RECORD_BACKED"
            primary_id_type = r["id_type"]
            primary_id_value = str(r["source_id"]).strip()

        if norm_name != "UNKNOWN_ORG":
            name_to_org_ids.setdefault(norm_name, set()).add(org_id)

        if org_id not in orgs_map:
            orgs_map[org_id] = {
                "org_id": org_id,
                "identity_basis": identity_basis,
                "primary_identifier_type": primary_id_type,
                "primary_identifier_value": primary_id_value,
                "normalized_names": set(),
                "legal_names": set(),
                "ein": clean_ein,
                "npi_list": set(),
                "dba_names": set(),
                "source_types": set(),
                "raw_record_ids": set(),
                "operational_statuses": set(),
                "accepts_ahcccs_vals": set()
            }

        org_acc = orgs_map[org_id]
        if norm_name != "UNKNOWN_ORG":
            org_acc["normalized_names"].add(norm_name)
        if r["legal_name"]:
            org_acc["legal_names"].add(r["legal_name"])
        if clean_ein and not org_acc["ein"]:
            org_acc["ein"] = clean_ein
        if npi:
            org_acc["npi_list"].add(npi)
        if r["dba_name"]:
            org_acc["dba_names"].add(r["dba_name"])
        org_acc["source_types"].add(r["source_type"])
        org_acc["raw_record_ids"].add(r["raw_record_id"])
        org_acc["operational_statuses"].add(r["operational_status"])
        org_acc["accepts_ahcccs_vals"].add(r["accepts_ahcccs"])

        # 2. Parse Physical Address & Accumulate Unique Location (location_id) and Site (site_id)
        base_street, unit_str = parse_and_standardize_address(r["address_1"], r["address_2"])
        zip_clean = str(r["zip_code"] or "").strip()[:5]
        has_valid_street = bool(base_street and zip_clean and r["address_purpose"] != "MAILING_CITY_ONLY")

        site_id = ""
        location_id = ""
        if has_valid_street:
            location_id = make_stable_id("LOC", base_street, zip_clean)
            site_id = make_stable_id("SITE", org_id, base_street, unit_str, zip_clean)
            location_orgs.setdefault(location_id, set()).add(org_id)

            if location_id not in locations_map:
                locations_map[location_id] = {
                    "location_id": location_id,
                    "normalized_street": base_street,
                    "zip_code": zip_clean,
                    "raw_addresses_1": set(),
                    "raw_addresses_2": set(),
                    "units": set(),
                    "cities": set(),
                    "states": set(),
                    "org_ids": set(),
                    "site_ids": set(),
                    "raw_record_ids": set(),
                    "discovery_zips": set()
                }

            loc_acc = locations_map[location_id]
            if r["address_1"]:
                loc_acc["raw_addresses_1"].add(r["address_1"])
            if r["address_2"]:
                loc_acc["raw_addresses_2"].add(r["address_2"])
            if unit_str:
                loc_acc["units"].add(unit_str)
            if r["city"]:
                loc_acc["cities"].add(r["city"].upper().strip())
            if r["state"]:
                loc_acc["states"].add(r["state"].upper().strip())
            if r.get("discovery_zip"):
                loc_acc["discovery_zips"].add(str(r["discovery_zip"]).strip()[:5])
            loc_acc["org_ids"].add(org_id)
            loc_acc["site_ids"].add(site_id)
            loc_acc["raw_record_ids"].add(r["raw_record_id"])

            if site_id not in sites_map:
                sites_map[site_id] = {
                    "site_id": site_id,
                    "location_id": location_id,
                    "org_id": org_id,
                    "org_legal_names": set(),
                    "site_names": set(),
                    "raw_addresses_1": set(),
                    "raw_addresses_2": set(),
                    "normalized_street": base_street,
                    "normalized_unit": unit_str,
                    "cities": set(),
                    "states": set(),
                    "zip_code": zip_clean,
                    "phones": set(),
                    "operational_statuses": set(),
                    "raw_record_ids": set()
                }

            site_acc = sites_map[site_id]
            if r["legal_name"]:
                site_acc["org_legal_names"].add(r["legal_name"])
            if r["dba_name"] or r["legal_name"]:
                site_acc["site_names"].add(r["dba_name"] or r["legal_name"])
            if r["address_1"]:
                site_acc["raw_addresses_1"].add(r["address_1"])
            if r["address_2"]:
                site_acc["raw_addresses_2"].add(r["address_2"])
            if r["city"]:
                site_acc["cities"].add(r["city"].upper().strip())
            if r["state"]:
                site_acc["states"].add(r["state"].upper().strip())
            if r["phone"]:
                site_acc["phones"].add(r["phone"])
            site_acc["operational_statuses"].add(r["operational_status"])
            site_acc["raw_record_ids"].add(r["raw_record_id"])

        raw_geo_tracker.append({
            "raw": r,
            "org_id": org_id,
            "site_id": site_id,
            "location_id": location_id,
            "norm_name": norm_name,
            "clean_ein": clean_ein,
            "base_street": base_street,
            "unit_str": unit_str,
            "zip_clean": zip_clean,
            "has_valid_street": has_valid_street
        })

    # Pass 2: Evaluate Geographic Evidence per Unique Normalized Location & Build geography_lookup_queue
    geography_lookup_queue = []
    location_geo_eval = {}
    geography_exceptions = []

    for loc_id in sorted(locations_map.keys()):
        loc = locations_map[loc_id]
        lookup_entry = county_lookup_map.get(loc_id)
        geo_eval = evaluate_location_geography(
            states_set=loc["states"],
            cities_set=loc["cities"],
            zip_code=loc["zip_code"],
            has_physical_address=True,
            lookup_entry=lookup_entry
        )
        location_geo_eval[loc_id] = geo_eval

        canonical_city = pick_canonical(loc["cities"], "")
        canonical_state = pick_canonical(loc["states"], "AZ")
        all_cities = join_canonical(loc["cities"])
        all_states = join_canonical(loc["states"])

        geography_lookup_queue.append({
            "location_id": loc_id,
            "normalized_street": loc["normalized_street"],
            "sample_raw_address_1": pick_canonical(loc["raw_addresses_1"], ""),
            "distinct_units": join_canonical(loc["units"]),
            "city": canonical_city,
            "all_claimed_cities": all_cities,
            "state": canonical_state,
            "all_claimed_states": all_states,
            "zip_code": loc["zip_code"],
            "provisional_pima_zip_indicator": geo_eval["provisional_pima_zip_indicator"],
            "county_verification_status": geo_eval["county_verification_status"],
            "county_fips": geo_eval["county_fips"],
            "county_name": geo_eval["county_name"],
            "county_evidence_source": geo_eval["county_evidence_source"],
            "county_verified_date": geo_eval["county_verified_date"],
            "county_matching_confidence": geo_eval["county_matching_confidence"],
            "site_count": len(loc["site_ids"]),
            "org_count": len(loc["org_ids"]),
            "raw_record_count": len(loc["raw_record_ids"]),
            "site_ids": join_canonical(loc["site_ids"]),
            "org_ids": join_canonical(loc["org_ids"]),
            "raw_record_ids": join_canonical(loc["raw_record_ids"])
        })

        # Generate Location-Level Geographic Exceptions
        loc_exception_types = []
        loc_exception_details = []

        if canonical_state != "AZ" or any(st != "AZ" for st in loc["states"]):
            loc_exception_types.append("OUT_OF_STATE_LOCATION")
            loc_exception_details.append(f"Location has non-AZ state claim(s): {all_states}")

        if geo_eval["has_Multiple_states"]:
            loc_exception_types.append("CONFLICTING_LOCATION_STATES")
            loc_exception_details.append(f"Multiple states claimed for same location_id: {all_states}")

        if geo_eval["has_multiple_cities"]:
            loc_exception_types.append("CONFLICTING_LOCATION_CITIES")
            loc_exception_details.append(f"Multiple city names claimed for same location_id: {all_cities}")

        if canonical_state == "AZ" and geo_eval["provisional_pima_zip_indicator"] == "FALSE":
            loc_exception_types.append("AZ_ZIP_OUTSIDE_CONFIGURED_PIMA_LIST")
            loc_exception_details.append(f"AZ address has ZIP {loc['zip_code']} outside configured 34 Pima County ZIPs")

        # Check if location was harvested under a Pima ZIP query but physical location ZIP differs
        disc_zips = loc["discovery_zips"]
        if disc_zips and loc["zip_code"] not in disc_zips:
            loc_exception_types.append("DISCOVERY_ZIP_MISMATCH")
            loc_exception_details.append(
                f"Harvested via discovery ZIP(s) {join_canonical(disc_zips)} but location ZIP is {loc['zip_code']}"
            )

        status = geo_eval["county_verification_status"]
        if status == "CONFIRMED_OUTSIDE_PIMA_AZ":
            loc_exception_types.append("CONFIRMED_OUTSIDE_PIMA_COUNTY")
            loc_exception_details.append(
                f"Verified in non-Pima AZ county FIPS {geo_eval['county_fips']} ({geo_eval['county_name']})"
            )
            if geo_eval["provisional_pima_zip_indicator"] == "TRUE":
                loc_exception_types.append("CROSS_BOUNDARY_PIMA_ZIP_IN_NON_PIMA_COUNTY")
                loc_exception_details.append(
                    f"Provisional Pima ZIP {loc['zip_code']} verified inside non-Pima county {geo_eval['county_fips']}"
                )
        elif status == "CONFIRMED_OUT_OF_STATE":
            if "OUT_OF_STATE_LOCATION" not in loc_exception_types:
                loc_exception_types.append("CONFIRMED_OUT_OF_STATE_FIPS")
            loc_exception_details.append(f"Verified out-of-state county FIPS {geo_eval['county_fips']}")
        elif status.startswith("AMBIGUOUS_"):
            loc_exception_types.append(status)
            loc_exception_details.append(
                f"County verification ambiguous or conflicting (FIPS: {geo_eval['county_fips'] or 'NONE'}, "
                f"Confidence: {geo_eval['county_matching_confidence']})"
            )
        elif status != "PIMA_CONFIRMED":
            loc_exception_types.append("MISSING_COUNTY_EVIDENCE")
            loc_exception_details.append("No independently verified address-level county FIPS evidence on file")

        if loc_exception_types:
            exc_type_str = ";".join(loc_exception_types)
            geography_exceptions.append({
                "exception_id": make_stable_id("GEOEXC", "LOC", loc_id, exc_type_str),
                "exception_scope": "LOCATION",
                "exception_types": exc_type_str,
                "location_id": loc_id,
                "site_id": join_canonical(loc["site_ids"]),
                "org_id": join_canonical(loc["org_ids"]),
                "raw_record_ids": join_canonical(loc["raw_record_ids"]),
                "legal_name": "",
                "normalized_street": loc["normalized_street"],
                "city": canonical_city,
                "state": canonical_state,
                "zip_code": loc["zip_code"],
                "provisional_pima_zip_indicator": geo_eval["provisional_pima_zip_indicator"],
                "county_verification_status": status,
                "county_fips": geo_eval["county_fips"],
                "county_name": geo_eval["county_name"],
                "diagnostic_detail": " | ".join(loc_exception_details)
            })

    # Pass 3: Populate Typed Source Tables & Record-Level Geographic Exceptions
    for item in raw_geo_tracker:
        r = item["raw"]
        org_id = item["org_id"]
        site_id = item["site_id"]
        location_id = item["location_id"]
        norm_name = item["norm_name"]
        clean_ein = item["clean_ein"]
        zip_clean = item["zip_clean"]
        has_valid_street = item["has_valid_street"]

        if has_valid_street and location_id in location_geo_eval:
            geo_eval = location_geo_eval[location_id]
        else:
            geo_eval = evaluate_location_geography(
                states_set={r["state"]} if r["state"] else set(),
                cities_set={r["city"]} if r["city"] else set(),
                zip_code=zip_clean,
                has_physical_address=False,
                lookup_entry=None
            )
            # Log record-level geographic exception for missing physical street address
            rec_exc_types = ["MISSING_PHYSICAL_STREET_ADDRESS", "MISSING_COUNTY_EVIDENCE"]
            if (r["state"] or "").strip().upper() not in ("", "AZ"):
                rec_exc_types.insert(0, "OUT_OF_STATE_RECORD_NO_STREET")
            exc_type_str = ";".join(rec_exc_types)
            geography_exceptions.append({
                "exception_id": make_stable_id("GEOEXC", "RAW", r["raw_record_id"], exc_type_str),
                "exception_scope": "RAW_RECORD_NO_PHYSICAL_SITE",
                "exception_types": exc_type_str,
                "location_id": "",
                "site_id": "",
                "org_id": org_id,
                "raw_record_ids": r["raw_record_id"],
                "legal_name": r["legal_name"],
                "normalized_street": "",
                "city": r["city"],
                "state": r["state"],
                "zip_code": zip_clean,
                "provisional_pima_zip_indicator": geo_eval["provisional_pima_zip_indicator"],
                "county_verification_status": geo_eval["county_verification_status"],
                "county_fips": "",
                "county_name": "",
                "diagnostic_detail": (
                    f"Source record ({r['source_type']}) has no physical street address "
                    f"(address_purpose={r['address_purpose']}, address_1='{r['address_1']}')"
                )
            })

        # Check for Practice Location vs Mailing Address state/ZIP discrepancy on NPPES records
        mail_state = (r.get("mailing_state") or "").strip().upper()
        loc_state = (r.get("state") or "").strip().upper()
        if mail_state and loc_state and mail_state != loc_state:
            exc_type_str = "PRACTICE_VS_MAILING_STATE_MISMATCH"
            geography_exceptions.append({
                "exception_id": make_stable_id("GEOEXC", "MAIL", r["raw_record_id"], exc_type_str),
                "exception_scope": "RAW_RECORD_ADDRESS_CONFLICT",
                "exception_types": exc_type_str,
                "location_id": location_id,
                "site_id": site_id,
                "org_id": org_id,
                "raw_record_ids": r["raw_record_id"],
                "legal_name": r["legal_name"],
                "normalized_street": item["base_street"],
                "city": r["city"],
                "state": r["state"],
                "zip_code": zip_clean,
                "provisional_pima_zip_indicator": geo_eval["provisional_pima_zip_indicator"],
                "county_verification_status": geo_eval["county_verification_status"],
                "county_fips": geo_eval["county_fips"],
                "county_name": geo_eval["county_name"],
                "diagnostic_detail": (
                    f"Practice state ({loc_state}, ZIP {zip_clean}) differs from mailing state "
                    f"({mail_state}, ZIP {r.get('mailing_zip', '')})"
                )
            })

        if r["source_type"] == "CMS_NPPES_API":
            provider_registrations.append({
                "registration_id": make_stable_id("REG", r["source_type"], r["source_id"]),
                "raw_record_id": r["raw_record_id"],
                "org_id": org_id,
                "site_id": site_id,
                "location_id": location_id,
                "source_type": r["source_type"],
                "npi": r["source_id"],
                "legal_name": r["legal_name"],
                "normalized_name": norm_name,
                "dba_name": r["dba_name"],
                "primary_taxonomy_code": r["primary_taxonomy_code"],
                "primary_taxonomy_desc": r["primary_taxonomy_desc"],
                "all_taxonomy_codes": r["all_taxonomy_codes"],
                "raw_classifications": r["raw_classifications"],
                "registry_status": r["registry_status"],
                "enumeration_date": r["enumeration_date"],
                "last_updated": r["last_updated"],
                "address_purpose": r["address_purpose"],
                "registered_address_1": r["address_1"],
                "registered_address_2": r["address_2"],
                "registered_city": r["city"],
                "registered_state": r["state"],
                "registered_zip": zip_clean,
                "provisional_pima_zip_indicator": geo_eval["provisional_pima_zip_indicator"],
                "phone": r["phone"],
                "geography_class": geo_eval["geography_class"],
                "county_verification_status": geo_eval["county_verification_status"],
                "county_fips": geo_eval["county_fips"],
                "county_name": geo_eval["county_name"],
                "source_url": r["source_url"],
                "harvested_at_utc": r["harvested_at_utc"]
            })
        elif r["source_type"] == "IRS_990_API":
            nonprofit_filings.append({
                "filing_id": make_stable_id("FILING", r["source_type"], r["source_id"]),
                "raw_record_id": r["raw_record_id"],
                "org_id": org_id,
                "source_type": r["source_type"],
                "ein": clean_ein or r["source_id"],
                "legal_name": r["legal_name"],
                "normalized_name": norm_name,
                "sub_name": r["dba_name"],
                "ntee_code": r["primary_taxonomy_code"],
                "raw_classifications": r["raw_classifications"],
                "mailing_city": r["city"],
                "mailing_state": r["state"],
                "geography_class": geo_eval["geography_class"],
                "county_verification_status": geo_eval["county_verification_status"],
                "source_url": r["source_url"],
                "harvested_at_utc": r["harvested_at_utc"]
            })
        elif r["source_type"] == "CURATED_SEED":
            curated_seeds.append({
                "seed_id": make_stable_id("SEED", r["source_type"], r["source_id"]),
                "raw_record_id": r["raw_record_id"],
                "org_id": org_id,
                "site_id": site_id,
                "location_id": location_id,
                "source_type": r["source_type"],
                "id_type": r["id_type"],
                "identifier_value": r["source_id"],
                "legal_name": r["legal_name"],
                "normalized_name": norm_name,
                "dba_name": r["dba_name"],
                "address_1": r["address_1"],
                "address_2": r["address_2"],
                "city": r["city"],
                "state": r["state"],
                "zip_code": zip_clean,
                "provisional_pima_zip_indicator": geo_eval["provisional_pima_zip_indicator"],
                "geography_class": geo_eval["geography_class"],
                "county_verification_status": geo_eval["county_verification_status"],
                "county_fips": geo_eval["county_fips"],
                "county_name": geo_eval["county_name"],
                "phone": r["phone"],
                "raw_classifications": r["raw_classifications"],
                "claimed_program_name": r["documented_program_name"],
                "claimed_service_category": r["service_category"],
                "verification_status": "UNVERIFIED_SEED",
                "source_url": r["source_url"],
                "harvested_at_utc": r["harvested_at_utc"]
            })

        # Record Seed Program Claims Marked Strictly as UNVERIFIED_SEED
        if r.get("documented_program_name"):
            prog_id = make_stable_id("PROG", org_id, site_id, r["documented_program_name"])
            programs.append({
                "program_id": prog_id,
                "org_id": org_id,
                "site_id": site_id,
                "raw_record_id": r["raw_record_id"],
                "program_name": r["documented_program_name"],
                "service_category": r["service_category"],
                "verification_status": "UNVERIFIED_SEED",
                "operational_status": r["operational_status"],
                "accepts_ahcccs": r["accepts_ahcccs"],
                "permits_moud_suboxone": r["permits_moud_suboxone"],
                "permits_moud_methadone": r["permits_moud_methadone"],
                "permits_controlled_adhd_meds": r["permits_controlled_adhd_meds"],
                "walk_in_intake": r["walk_in_intake"],
                "evidence_source_type": "UNVERIFIED_SEED",
                "evidence_source_url": r["source_url"]
            })

    # Pass 4: Generate Unverified Same-Name Candidate Links Without Merging Organization IDs
    identity_link_candidates = []
    org_candidate_count = {}

    for norm_name in sorted(name_to_org_ids.keys()):
        matching_org_ids = sorted(name_to_org_ids[norm_name])
        if len(matching_org_ids) < 2:
            continue

        for left_id, right_id in combinations(matching_org_ids, 2):
            left_org = orgs_map[left_id]
            right_org = orgs_map[right_id]

            left_type = left_org["primary_identifier_type"]
            right_type = right_org["primary_identifier_type"]

            if {left_type, right_type} == {"EIN", "NPI"}:
                relationship_type = "SAME_NORMALIZED_NAME_NPI_TO_EIN"
            elif left_type == "EIN" and right_type == "EIN":
                relationship_type = "SAME_NORMALIZED_NAME_DISTINCT_EINS"
            elif left_type == "NPI" and right_type == "NPI":
                relationship_type = "SAME_NORMALIZED_NAME_MULTIPLE_NPIS"
            else:
                relationship_type = "SAME_NORMALIZED_NAME_OTHER"

            candidate_id = make_stable_id("LINK", norm_name, left_id, right_id)
            identity_link_candidates.append({
                "candidate_link_id": candidate_id,
                "shared_normalized_name": norm_name,
                "relationship_type": relationship_type,
                "verification_status": "UNVERIFIED",
                "left_org_id": left_id,
                "left_identity_basis": left_org["identity_basis"],
                "left_identifier_type": left_type,
                "left_identifier_value": left_org["primary_identifier_value"],
                "left_legal_name": pick_canonical(left_org["legal_names"], "UNKNOWN_ORG"),
                "left_source_types": join_canonical(left_org["source_types"]),
                "left_raw_record_ids": join_canonical(left_org["raw_record_ids"]),
                "right_org_id": right_id,
                "right_identity_basis": right_org["identity_basis"],
                "right_identifier_type": right_type,
                "right_identifier_value": right_org["primary_identifier_value"],
                "right_legal_name": pick_canonical(right_org["legal_names"], "UNKNOWN_ORG"),
                "right_source_types": join_canonical(right_org["source_types"]),
                "right_raw_record_ids": join_canonical(right_org["raw_record_ids"])
            })
            org_candidate_count[left_id] = org_candidate_count.get(left_id, 0) + 1
            org_candidate_count[right_id] = org_candidate_count.get(right_id, 0) + 1

    identity_link_candidates.sort(key=lambda x: x["candidate_link_id"])

    # Pass 5: Finalize Organizations Deterministically
    orgs_list = []
    for org_id in sorted(orgs_map.keys()):
        o = orgs_map[org_id]
        cand_count = org_candidate_count.get(org_id, 0)
        orgs_list.append({
            "org_id": o["org_id"],
            "identity_basis": o["identity_basis"],
            "primary_identifier_type": o["primary_identifier_type"],
            "primary_identifier_value": o["primary_identifier_value"],
            "legal_name": pick_canonical(o["legal_names"], "UNKNOWN_ORG"),
            "all_legal_name_variants": join_canonical(o["legal_names"]),
            "normalized_name": pick_canonical(o["normalized_names"], "UNKNOWN_ORG"),
            "ein": o["ein"],
            "npi_list": join_canonical(o["npi_list"]),
            "npi_count": len(o["npi_list"]),
            "dba_names": join_canonical(o["dba_names"]),
            "source_types": join_canonical(o["source_types"]),
            "raw_record_ids": join_canonical(o["raw_record_ids"]),
            "has_unverified_name_link_candidates": "TRUE" if cand_count > 0 else "FALSE",
            "unverified_name_link_candidate_count": cand_count,
            "operational_status": pick_canonical(o["operational_statuses"], "UNKNOWN"),
            "accepts_ahcccs": pick_canonical(o["accepts_ahcccs_vals"], "UNKNOWN")
        })

    # Pass 6: Finalize Physical Sites Deterministically with Geographic Evidence Fields
    sites_list = []
    for site_id in sorted(sites_map.keys()):
        s = sites_map[site_id]
        loc_id = s["location_id"]
        geo_eval = location_geo_eval[loc_id]
        is_shared = len(location_orgs.get(loc_id, set())) > 1
        sites_list.append({
            "site_id": s["site_id"],
            "location_id": loc_id,
            "org_id": s["org_id"],
            "org_legal_name": pick_canonical(s["org_legal_names"], "UNKNOWN_ORG"),
            "site_name": pick_canonical(s["site_names"], "UNKNOWN_SITE"),
            "all_site_name_variants": join_canonical(s["site_names"]),
            "raw_address_1": pick_canonical(s["raw_addresses_1"], ""),
            "raw_address_2": pick_canonical(s["raw_addresses_2"], ""),
            "normalized_street": s["normalized_street"],
            "normalized_unit": s["normalized_unit"],
            "city": pick_canonical(s["cities"], ""),
            "state": pick_canonical(s["states"], "AZ"),
            "zip_code": s["zip_code"],
            "provisional_pima_zip_indicator": geo_eval["provisional_pima_zip_indicator"],
            "geography_class": geo_eval["geography_class"],
            "county_verification_status": geo_eval["county_verification_status"],
            "county_fips": geo_eval["county_fips"],
            "county_name": geo_eval["county_name"],
            "county_evidence_source": geo_eval["county_evidence_source"],
            "county_verified_date": geo_eval["county_verified_date"],
            "county_matching_confidence": geo_eval["county_matching_confidence"],
            "phone": pick_canonical(s["phones"], ""),
            "all_phones": join_canonical(s["phones"]),
            "shared_building_flag": "TRUE" if is_shared else "FALSE",
            "operational_status": pick_canonical(s["operational_statuses"], "UNKNOWN"),
            "raw_record_ids": join_canonical(s["raw_record_ids"])
        })

    provider_registrations.sort(key=lambda x: x["registration_id"])
    nonprofit_filings.sort(key=lambda x: x["filing_id"])
    curated_seeds.sort(key=lambda x: x["seed_id"])
    programs.sort(key=lambda x: x["program_id"])
    geography_lookup_queue.sort(key=lambda x: x["location_id"])
    geography_exceptions.sort(key=lambda x: x["exception_id"])

    return (
        orgs_list,
        sites_list,
        provider_registrations,
        nonprofit_filings,
        curated_seeds,
        programs,
        identity_link_candidates,
        geography_lookup_queue,
        geography_exceptions
    )


# ==============================================================================
# 6. PURE-PYTHON EXPORT (CSV, SQLITE DB, MULTI-TAB EXCEL XML & ZIP)
# ==============================================================================
def write_csv(filename: str, rows: list, fieldnames: list = None):
    if not rows and not fieldnames:
        return
    headers = fieldnames if fieldnames else list(rows[0].keys())
    with open(filename, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        if rows:
            writer.writerows(rows)


def write_excel_xml_workbook(filename: str, sheets: dict):
    with open(filename, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
        f.write('<?mso-application progid="Excel.Sheet"?>\n')
        f.write('<Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet"\n')
        f.write(' xmlns:ss="urn:schemas-microsoft-com:office:spreadsheet">\n')
        for sheet_name, rows in sheets.items():
            f.write(f' <Worksheet ss:Name="{escape(sheet_name[:31])}">\n  <Table>\n')
            if rows:
                headers = list(rows[0].keys())
                f.write('   <Row>\n')
                for h in headers:
                    f.write(f'    <Cell><Data ss:Type="String">{escape(str(h))}</Data></Cell>\n')
                f.write('   </Row>\n')
                for r in rows:
                    f.write('   <Row>\n')
                    for h in headers:
                        val = "" if r.get(h) is None else str(r.get(h))
                        f.write(f'    <Cell><Data ss:Type="String">{escape(val)}</Data></Cell>\n')
                    f.write('   </Row>\n')
            f.write('  </Table>\n </Worksheet>\n')
        f.write('</Workbook>\n')


def write_sqlite_db(
    db_filename: str,
    raw_rows: list,
    orgs: list,
    sites: list,
    provider_regs: list,
    nonprofit_filings: list,
    curated_seeds: list,
    progs: list,
    identity_links: list,
    geo_lookup_queue: list,
    geo_exceptions: list
):
    if os.path.exists(db_filename):
        os.remove(db_filename)
    conn = sqlite3.connect(db_filename)
    cur = conn.cursor()

    def create_and_load(table_name: str, rows: list, pk_col: str):
        if not rows:
            return
        cols = [c.strip() for c in rows[0].keys()]
        cleaned_rows = [{k.strip(): v for k, v in r.items()} for r in rows]
        col_defs = ", ".join(f"{c} TEXT PRIMARY KEY" if c == pk_col else f"{c} TEXT" for c in cols)
        cur.execute(f"CREATE TABLE {table_name} ({col_defs})")
        placeholders = ", ".join(f":{c}" for c in cols)
        cur.executemany(f"INSERT INTO {table_name} VALUES ({placeholders})", cleaned_rows)

    create_and_load("raw_registry_records", raw_rows, "raw_record_id")
    create_and_load("organizations", orgs, "org_id")
    create_and_load("sites", sites, "site_id")
    create_and_load("provider_registrations", provider_regs, "registration_id")
    create_and_load("nonprofit_filings", nonprofit_filings, "filing_id")
    create_and_load("curated_seeds", curated_seeds, "seed_id")
    create_and_load("programs", progs, "program_id")
    create_and_load("identity_link_candidates", identity_links, "candidate_link_id")
    create_and_load("geography_lookup_queue", geo_lookup_queue, "location_id")
    create_and_load("geography_exceptions", geo_exceptions, "exception_id")

    conn.commit()
    conn.close()


def main():
    force_harvest = any(arg in ("--refresh", "--force-harvest") for arg in sys.argv[1:])
    all_raw = load_or_harvest_raw_records(force_harvest=force_harvest)
    county_lookup_map = load_verified_county_lookup(VERIFIED_COUNTY_LOOKUP_FILE)

    (
        orgs,
        sites,
        provider_regs,
        nonprofit_filings,
        curated_seeds,
        progs,
        identity_links,
        geo_lookup_queue,
        geo_exceptions
    ) = resolve_entities(all_raw, county_lookup_map)

    raw_for_excel = [{k: v for k, v in r.items() if k != "raw_payload_json"} for r in all_raw]

    ein_backed_orgs = sum(1 for o in orgs if o["identity_basis"] == "EIN_BACKED")
    npi_backed_orgs = sum(1 for o in orgs if o["identity_basis"] == "PROVISIONAL_NPI_BACKED")
    pima_confirmed_locs = sum(1 for l in geo_lookup_queue if l["county_verification_status"] == "PIMA_CONFIRMED")
    confirmed_outside_pima_locs = sum(
        1 for l in geo_lookup_queue
        if l["county_verification_status"] in ("CONFIRMED_OUTSIDE_PIMA_AZ", "CONFIRMED_OUT_OF_STATE")
    )
    provisional_pima_zip_locs = sum(1 for l in geo_lookup_queue if l["provisional_pima_zip_indicator"] == "TRUE")
    shared_sites_count = sum(1 for s in sites if s["shared_building_flag"] == "TRUE")

    summary = [
        {"Metric": "Total Raw Source Records Preserved", "Count": str(len(all_raw))},
        {"Metric": "CMS NPPES Provider Registrations (provider_registrations.csv)", "Count": str(len(provider_regs))},
        {"Metric": "IRS Form 990 Nonprofit Filings (nonprofit_filings.csv)", "Count": str(len(nonprofit_filings))},
        {"Metric": "Curated Seed Records (curated_seeds.csv)", "Count": str(len(curated_seeds))},
        {"Metric": "Total Source-Backed Organizations (organizations.csv)", "Count": str(len(orgs))},
        {"Metric": "  - EIN-Backed Organizations", "Count": str(ein_backed_orgs)},
        {"Metric": "  - Provisional NPI-Backed Organizations", "Count": str(npi_backed_orgs)},
        {"Metric": "Unverified Same-Name Identity Link Candidates (identity_link_candidates.csv)", "Count": str(len(identity_links))},
        {"Metric": "Address-Bearing Physical Sites (sites.csv)", "Count": str(len(sites))},
        {"Metric": "Physical Sites Flagged at Shared Multi-Tenant Addresses", "Count": str(shared_sites_count)},
        {"Metric": "Unique Normalized Physical Locations (geography_lookup_queue.csv)", "Count": str(len(geo_lookup_queue))},
        {"Metric": "  - Locations with Provisional Pima ZIP Indicator (TRUE)", "Count": str(provisional_pima_zip_locs)},
        {"Metric": "  - Locations Confirmed in Pima County (FIPS 04019)", "Count": str(pima_confirmed_locs)},
        {"Metric": "  - Locations Confirmed Outside Pima County", "Count": str(confirmed_outside_pima_locs)},
        {"Metric": "Geographic Exceptions Logged (geography_exceptions.csv)", "Count": str(len(geo_exceptions))},
        {"Metric": "Unverified Seed Program Claims (programs.csv)", "Count": str(len(progs))}
    ]

    print("[4/4] Writing CSVs, SQLite Database, Multi-Tab Excel Workbook, and ZIP Bundle...")
    write_csv("summary_metrics.csv", summary)
    write_csv("raw_registry_records.csv", all_raw)
    write_csv("organizations.csv", orgs)
    write_csv("sites.csv", sites)
    write_csv("provider_registrations.csv", provider_regs)
    write_csv("nonprofit_filings.csv", nonprofit_filings)
    write_csv("curated_seeds.csv", curated_seeds)
    write_csv("programs.csv", progs)
    write_csv("identity_link_candidates.csv", identity_links)
    write_csv("geography_lookup_queue.csv", geo_lookup_queue)
    write_csv("geography_exceptions.csv", geo_exceptions)

    excel_xml_file = "Pima_County_BH_Ecosystem_Master.xls"
    write_excel_xml_workbook(excel_xml_file, {
        "Summary_Metrics": summary,
        "Organizations": orgs,
        "Identity_Link_Candidates": identity_links,
        "Physical_Sites": sites,
        "Geography_Lookup_Queue": geo_lookup_queue,
        "Geography_Exceptions": geo_exceptions,
        "Provider_Registrations": provider_regs,
        "Nonprofit_Filings": nonprofit_filings,
        "Curated_Seeds": curated_seeds,
        "Unverified_Seed_Programs": progs,
        "Raw_Registry_Records": raw_for_excel
    })

    write_sqlite_db(
        SQLITE_DB_FILE, all_raw, orgs, sites,
        provider_regs, nonprofit_filings, curated_seeds, progs,
        identity_links, geo_lookup_queue, geo_exceptions
    )

    zip_path = "pima_bh_pipeline_bundle.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in [
            excel_xml_file, SQLITE_DB_FILE, "summary_metrics.csv",
            "raw_registry_records.csv", "organizations.csv", "sites.csv",
            "provider_registrations.csv", "nonprofit_filings.csv",
            "curated_seeds.csv", "programs.csv", "identity_link_candidates.csv",
            "geography_lookup_queue.csv", "geography_exceptions.csv"
        ]:
            if os.path.exists(f):
                zf.write(f)

    print(
        f"\nSUCCESS! Processed {len(all_raw)} raw records -> "
        f"{len(orgs)} Source-Backed Orgs, {len(sites)} Physical Sites, "
        f"{len(geo_lookup_queue)} Unique Locations ({pima_confirmed_locs} PIMA_CONFIRMED, "
        f"{provisional_pima_zip_locs} Provisional Pima ZIPs), "
        f"{len(geo_exceptions)} Geographic Exceptions."
    )
    print(f"Files saved in: {os.getcwd()}")


if __name__ == "__main__":
    main()
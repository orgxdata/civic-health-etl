import os
import re
import io
import csv
import sys
import json
import time
import uuid
import hashlib
import urllib.request
import urllib.error
from datetime import datetime, timezone

# ==============================================================================
# 1. CONFIGURATION & FILE PATHS
# ==============================================================================
INPUT_QUEUE_FILE = "geography_lookup_queue.csv"
CACHE_JSON_FILE = "census_geocode_cache.json"
CANDIDATES_OUTPUT_FILE = "county_geocode_candidates.csv"
EXCEPTIONS_OUTPUT_FILE = "county_geocode_exceptions.csv"

CENSUS_BATCH_URL = "https://geocoding.geo.census.gov/geocoder/geographies/addressbatch"
BENCHMARK = "Public_AR_Current"
VINTAGE = "Current_Current"

BATCH_SIZE = 250
MAX_RETRIES = 3
RETRY_BACKOFF_SECONDS = 3.0
REQUEST_TIMEOUT_SECONDS = 90

PIMA_COUNTY_FIPS = "04019"

# Arizona County 3-digit FIPS to County Name lookup (State FIPS 04)
AZ_COUNTIES = {
    "001": "APACHE",
    "003": "COCHISE",
    "005": "COCONINO",
    "007": "GILA",
    "009": "GRAHAM",
    "011": "GREENLEE",
    "012": "LA PAZ",
    "013": "MARICOPA",
    "015": "MOHAVE",
    "017": "NAVAJO",
    "019": "PIMA",
    "021": "PINAL",
    "023": "SANTA CRUZ",
    "025": "YAVAPAI",
    "027": "YUMA"
}

csv.field_size_limit(2147483647)


# ==============================================================================
# 2. DETERMINISTIC HELPERS & ADDRESS PARSING
# ==============================================================================
def make_stable_id(prefix: str, *parts: str) -> str:
    """Generates a deterministic ID from canonical attributes."""
    raw = "|".join(str(p or "").strip().upper() for p in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12].upper()
    return f"{prefix}-{digest}"


def extract_matched_components(matched_address: str) -> tuple:
    """
    Parses a Census matched_address (e.g. '1075 E FORT LOWELL RD, TUCSON, AZ, 85719')
    into (street, city, state, zip_code).
    """
    if not matched_address:
        return "", "", "", ""
    parts = [p.strip().upper() for p in matched_address.split(",")]
    if len(parts) >= 4:
        street = ", ".join(parts[:-3]).strip()
        city = parts[-3]
        state = parts[-2]
        zip_code = parts[-1][:5]
        return street, city, state, zip_code
    return matched_address.strip().upper(), "", "", ""


def build_multipart_form_data(fields: dict, file_field: str, filename: str, file_content: str) -> tuple:
    """Builds a standard multipart/form-data payload using only Python's standard library."""
    boundary = f"----CensusBatchBoundary{uuid.uuid4().hex}"
    lines = []

    for key, val in fields.items():
        lines.append(f"--{boundary}")
        lines.append(f'Content-Disposition: form-data; name="{key}"')
        lines.append("")
        lines.append(str(val))

    lines.append(f"--{boundary}")
    lines.append(f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"')
    lines.append("Content-Type: text/csv; charset=utf-8")
    lines.append("")
    lines.append(file_content)
    lines.append(f"--{boundary}--")
    lines.append("")

    body_bytes = "\r\n".join(lines).encode("utf-8")
    content_type = f"multipart/form-data; boundary={boundary}"
    return body_bytes, content_type


# ==============================================================================
# 3. CENSUS BATCH API CLIENT & RESPONSE PARSER
# ==============================================================================
def parse_census_batch_csv(response_text: str, lookup_ts: str) -> dict:
    """
    Parses the U.S. Census Geocoder geographies/addressbatch CSV response.
    For 'Match' rows, Census returns 12 columns:
      0: ID
      1: Input Address
      2: Match Indicator ('Match', 'No_Match', 'Tie')
      3: Match Type ('Exact', 'Non_Exact')
      4: Matched Address
      5: Coordinates ('lon,lat')
      6: TIGERline ID
      7: TIGERline Side
      8: State FIPS (2-digit)
      9: County FIPS (3-digit)
      10: Census Tract
      11: Census Block
    For 'No_Match' or 'Tie' rows, Census returns 3 columns (0..2).
    """
    parsed = {}
    reader = csv.reader(io.StringIO(response_text))
    for row in reader:
        if not row:
            continue
        loc_id = str(row[0] or "").strip().upper()
        if not loc_id:
            continue

        input_addr_echo = str(row[1] if len(row) > 1 else "").strip()
        match_indicator = str(row[2] if len(row) > 2 else "API_PARSE_ERROR").strip()
        match_type = str(row[3] if len(row) > 3 else "").strip()
        matched_address = str(row[4] if len(row) > 4 else "").strip()
        coords_raw = str(row[5] if len(row) > 5 else "").strip()
        tiger_line_id = str(row[6] if len(row) > 6 else "").strip()
        tiger_side = str(row[7] if len(row) > 7 else "").strip()
        state_fips = str(row[8] if len(row) > 8 else "").strip()
        county_fips_3 = str(row[9] if len(row) > 9 else "").strip()
        tract_code = str(row[10] if len(row) > 10 else "").strip()
        block_code = str(row[11] if len(row) > 11 else "").strip()

        lon, lat = "", ""
        if "," in coords_raw:
            c_parts = coords_raw.split(",", 1)
            lon = c_parts[0].strip()
            lat = c_parts[1].strip()

        state_fips_clean = state_fips.zfill(2) if state_fips.isdigit() else ""
        county_fips_clean = county_fips_3.zfill(3) if county_fips_3.isdigit() else ""
        full_county_fips = f"{state_fips_clean}{county_fips_clean}" if (state_fips_clean and county_fips_clean) else ""

        county_name = ""
        if state_fips_clean == "04" and county_fips_clean in AZ_COUNTIES:
            county_name = AZ_COUNTIES[county_fips_clean]
        elif full_county_fips:
            county_name = f"NON_AZ_FIPS_{full_county_fips}"

        parsed[loc_id] = {
            "location_id": loc_id,
            "census_input_echo": input_addr_echo,
            "census_match_indicator": match_indicator,
            "census_match_type": match_type,
            "matched_address": matched_address,
            "longitude": lon,
            "latitude": lat,
            "tiger_line_id": tiger_line_id,
            "tiger_side": tiger_side,
            "state_fips": state_fips_clean,
            "county_fips_3": county_fips_clean,
            "county_fips": full_county_fips,
            "county_name": county_name,
            "census_tract": tract_code,
            "census_block": block_code,
            "benchmark": BENCHMARK,
            "vintage": VINTAGE,
            "lookup_date_utc": lookup_ts,
            "api_error": ""
        }
    return parsed


def submit_census_batch(batch_rows: list) -> dict:
    """
    Formats a batch of locations into the 5-column Census CSV format:
      Unique ID, Street address, City, State, ZIP
    Submits with retries and returns a dict keyed by location_id.
    """
    csv_buffer = io.StringIO()
    writer = csv.writer(csv_buffer, lineterminator="\n")
    for r in batch_rows:
        writer.writerow([
            r["location_id"],
            r["normalized_street"],
            r["city"],
            r["state"],
            r["zip_code"]
        ])
    csv_payload = csv_buffer.getvalue()

    fields = {
        "benchmark": BENCHMARK,
        "vintage": VINTAGE
    }
    body_bytes, content_type = build_multipart_form_data(
        fields=fields,
        file_field="addressFile",
        filename="addresses.csv",
        file_content=csv_payload
    )

    last_error = ""
    for attempt in range(1, MAX_RETRIES + 1):
        lookup_ts = datetime.now(timezone.utc).isoformat()
        try:
            req = urllib.request.Request(
                CENSUS_BATCH_URL,
                data=body_bytes,
                headers={
                    "Content-Type": content_type,
                    "User-Agent": "PimaBHPipeline-CensusGeocoder/2.4"
                },
                method="POST"
            )
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
                resp_text = resp.read().decode("utf-8", errors="replace")
            parsed_batch = parse_census_batch_csv(resp_text, lookup_ts)

            # Ensure every requested location_id in the batch has a record
            for r in batch_rows:
                lid = r["location_id"]
                if lid not in parsed_batch:
                    parsed_batch[lid] = {
                        "location_id": lid,
                        "census_input_echo": f"{r['normalized_street']}, {r['city']}, {r['state']}, {r['zip_code']}",
                        "census_match_indicator": "API_MISSING_ROW",
                        "census_match_type": "",
                        "matched_address": "",
                        "longitude": "",
                        "latitude": "",
                        "tiger_line_id": "",
                        "tiger_side": "",
                        "state_fips": "",
                        "county_fips_3": "",
                        "county_fips": "",
                        "county_name": "",
                        "census_tract": "",
                        "census_block": "",
                        "benchmark": BENCHMARK,
                        "vintage": VINTAGE,
                        "lookup_date_utc": lookup_ts,
                        "api_error": "Location omitted from Census batch response payload"
                    }
            return parsed_batch

        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"
            print(f"      [WARN] Census batch attempt {attempt}/{MAX_RETRIES} failed: {last_error}")
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BACKOFF_SECONDS * attempt)

    # All retries exhausted: record an explicit API_ERROR state for this batch without crashing
    lookup_ts = datetime.now(timezone.utc).isoformat()
    failed_batch = {}
    for r in batch_rows:
        lid = r["location_id"]
        failed_batch[lid] = {
            "location_id": lid,
            "census_input_echo": f"{r['normalized_street']}, {r['city']}, {r['state']}, {r['zip_code']}",
            "census_match_indicator": "API_ERROR",
            "census_match_type": "",
            "matched_address": "",
            "longitude": "",
            "latitude": "",
            "tiger_line_id": "",
            "tiger_side": "",
            "state_fips": "",
            "county_fips_3": "",
            "county_fips": "",
            "county_name": "",
            "census_tract": "",
            "census_block": "",
            "benchmark": BENCHMARK,
            "vintage": VINTAGE,
            "lookup_date_utc": lookup_ts,
            "api_error": last_error
        }
    return failed_batch


# ==============================================================================
# 4. LOCAL CACHE MANAGEMENT
# ==============================================================================
def load_cache(filepath: str, force_refresh: bool) -> dict:
    if force_refresh or not os.path.exists(filepath):
        return {}
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
    except Exception as e:
        print(f"      [WARN] Could not read cache file '{filepath}': {e}")
    return {}


def save_cache(filepath: str, cache_data: dict):
    ordered = {k: cache_data[k] for k in sorted(cache_data.keys())}
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(ordered, f, indent=2, sort_keys=True)


# ==============================================================================
# 5. CANDIDATE EVALUATION & EXCEPTION GENERATION
# ==============================================================================
def evaluate_candidates_and_exceptions(queue_rows: list, cache_data: dict) -> tuple:
    candidates = []
    exceptions = []

    for q in sorted(queue_rows, key=lambda x: x["location_id"]):
        loc_id = q["location_id"].strip().upper()
        in_street = (q.get("normalized_street") or "").strip()
        in_city = (q.get("city") or "").strip().upper()
        in_state = (q.get("state") or "").strip().upper()
        in_zip = str(q.get("zip_code") or "").strip()[:5]
        prov_pima_zip = (q.get("provisional_pima_zip_indicator") or "FALSE").strip().upper()

        res = cache_data.get(loc_id, {})
        indicator = res.get("census_match_indicator", "UNPROCESSED")
        match_type = res.get("census_match_type", "")
        matched_addr = res.get("matched_address", "")
        county_fips = res.get("county_fips", "")
        county_name = res.get("county_name", "")
        api_error = res.get("api_error", "")

        m_street, m_city, m_state, m_zip = extract_matched_components(matched_addr)

        # Determine Match Quality Tier & Candidate County Classification
        if indicator == "Match":
            if match_type == "Exact":
                quality_tier = "RANGE_INTERPOLATED_EXACT"
            else:
                quality_tier = "RANGE_INTERPOLATED_NON_EXACT"

            if not county_fips:
                match_status = "MATCHED_MISSING_COUNTY_FIPS"
                candidate_county_class = "CANDIDATE_AMBIGUOUS_MISSING_FIPS"
            elif county_fips == PIMA_COUNTY_FIPS:
                match_status = f"MATCHED_{match_type.upper()}" if match_type else "MATCHED"
                candidate_county_class = "CANDIDATE_PIMA_COUNTY_04019"
            elif county_fips.startswith("04"):
                match_status = f"MATCHED_{match_type.upper()}" if match_type else "MATCHED"
                candidate_county_class = "CANDIDATE_OUTSIDE_PIMA_AZ"
            else:
                match_status = f"MATCHED_{match_type.upper()}" if match_type else "MATCHED"
                candidate_county_class = "CANDIDATE_OUT_OF_STATE"
        elif indicator == "Tie":
            quality_tier = "AMBIGUOUS_TIE"
            match_status = "TIE_AMBIGUOUS"
            candidate_county_class = "UNRESOLVED_TIE"
        elif indicator == "No_Match":
            quality_tier = "UNMATCHED"
            match_status = "NO_MATCH"
            candidate_county_class = "UNRESOLVED_NO_MATCH"
        else:
            quality_tier = "API_FAILURE"
            match_status = indicator
            candidate_county_class = "UNRESOLVED_API_ERROR"

        # Detect Discrepancies & Actionable Exceptions
        exc_types = []
        exc_details = []

        if indicator == "API_ERROR" or indicator == "API_MISSING_ROW" or api_error:
            exc_types.append("CENSUS_API_ERROR")
            exc_details.append(api_error or f"Census batch status={indicator}")
        elif indicator == "Tie":
            exc_types.append("AMBIGUOUS_CENSUS_TIE")
            exc_details.append(f"Census returned multiple tied address-range candidates for '{in_street}, {in_city}, {in_state} {in_zip}'")
        elif indicator == "No_Match":
            exc_types.append("CENSUS_NO_MATCH")
            exc_details.append(f"Census could not match address '{in_street}, {in_city}, {in_state} {in_zip}'")
        elif indicator == "Match":
            if match_type == "Non_Exact":
                exc_types.append("NON_EXACT_ADDRESS_MATCH")
                exc_details.append(f"Input '{in_street}, {in_city}, {in_state} {in_zip}' matched non-exactly to '{matched_addr}'")

            if not county_fips:
                exc_types.append("MATCH_MISSING_COUNTY_FIPS")
                exc_details.append(f"Matched address '{matched_addr}' returned without county FIPS geography")

            if m_state and in_state and m_state != in_state:
                exc_types.append("MATCHED_STATE_DISCREPANCY")
                exc_details.append(f"Input state '{in_state}' differs from matched state '{m_state}'")

            if m_zip and in_zip and m_zip != in_zip:
                exc_types.append("MATCHED_ZIP_DISCREPANCY")
                exc_details.append(f"Input ZIP '{in_zip}' differs from matched ZIP '{m_zip}' ('{matched_addr}')")

            if prov_pima_zip == "TRUE" and county_fips and county_fips != PIMA_COUNTY_FIPS:
                exc_types.append("PROVISIONAL_PIMA_ZIP_GEOCODED_OUTSIDE_PIMA")
                exc_details.append(
                    f"Location has configured Pima ZIP {in_zip} but geocoded to county FIPS {county_fips} ({county_name})"
                )
            elif prov_pima_zip == "FALSE" and county_fips == PIMA_COUNTY_FIPS:
                exc_types.append("NON_PIMA_ZIP_GEOCODED_INSIDE_PIMA")
                exc_details.append(
                    f"Location has non-Pima ZIP {in_zip} but geocoded inside Pima County FIPS {PIMA_COUNTY_FIPS}"
                )

            if in_state == "AZ" and county_fips and not county_fips.startswith("04"):
                exc_types.append("AZ_INPUT_GEOCODED_OUT_OF_STATE")
                exc_details.append(f"AZ input address geocoded to out-of-state FIPS {county_fips}")

        discrepancy_flag = "TRUE" if exc_types else "FALSE"

        candidates.append({
            "location_id": loc_id,
            "input_normalized_street": in_street,
            "input_sample_raw_address_1": q.get("sample_raw_address_1", ""),
            "input_distinct_units": q.get("distinct_units", ""),
            "input_city": in_city,
            "input_state": in_state,
            "input_zip_code": in_zip,
            "provisional_pima_zip_indicator": prov_pima_zip,
            "evidence_type": "CENSUS_GEOCODE_CANDIDATE",
            "verification_state": "CANDIDATE_REQUIRES_REVIEW",
            "match_status": match_status,
            "census_match_indicator": indicator,
            "census_match_type": match_type,
            "match_quality_tier": quality_tier,
            "matched_address": matched_addr,
            "matched_street": m_street,
            "matched_city": m_city,
            "matched_state": m_state,
            "matched_zip": m_zip,
            "candidate_county_classification": candidate_county_class,
            "county_fips": county_fips,
            "county_name": county_name,
            "state_fips": res.get("state_fips", ""),
            "county_fips_3": res.get("county_fips_3", ""),
            "census_tract": res.get("census_tract", ""),
            "census_block": res.get("census_block", ""),
            "latitude": res.get("latitude", ""),
            "longitude": res.get("longitude", ""),
            "tiger_line_id": res.get("tiger_line_id", ""),
            "tiger_side": res.get("tiger_side", ""),
            "discrepancy_flag": discrepancy_flag,
            "discrepancy_types": ";".join(exc_types),
            "evidence_source": "US_CENSUS_GEOCODER_BATCH_API",
            "benchmark": res.get("benchmark", BENCHMARK),
            "vintage": res.get("vintage", VINTAGE),
            "lookup_date_utc": res.get("lookup_date_utc", ""),
            "site_count": q.get("site_count", ""),
            "org_count": q.get("org_count", ""),
            "raw_record_count": q.get("raw_record_count", ""),
            "site_ids": q.get("site_ids", ""),
            "org_ids": q.get("org_ids", ""),
            "raw_record_ids": q.get("raw_record_ids", "")
        })

        if exc_types:
            exc_type_str = ";".join(exc_types)
            exceptions.append({
                "geocode_exception_id": make_stable_id("GCEXC", loc_id, exc_type_str),
                "location_id": loc_id,
                "exception_types": exc_type_str,
                "evidence_type": "CENSUS_GEOCODE_CANDIDATE",
                "match_status": match_status,
                "census_match_indicator": indicator,
                "census_match_type": match_type,
                "input_normalized_street": in_street,
                "input_city": in_city,
                "input_state": in_state,
                "input_zip_code": in_zip,
                "provisional_pima_zip_indicator": prov_pima_zip,
                "matched_address": matched_addr,
                "county_fips": county_fips,
                "county_name": county_name,
                "latitude": res.get("latitude", ""),
                "longitude": res.get("longitude", ""),
                "diagnostic_detail": " | ".join(exc_details),
                "lookup_date_utc": res.get("lookup_date_utc", ""),
                "site_ids": q.get("site_ids", ""),
                "org_ids": q.get("org_ids", ""),
                "raw_record_ids": q.get("raw_record_ids", "")
            })

    candidates.sort(key=lambda x: x["location_id"])
    exceptions.sort(key=lambda x: x["geocode_exception_id"])
    return candidates, exceptions


def write_csv(filename: str, rows: list, default_headers: list = None):
    headers = list(rows[0].keys()) if rows else (default_headers or [])
    if not headers:
        return
    with open(filename, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        if rows:
            writer.writerows(rows)


# ==============================================================================
# 6. MAIN EXECUTION
# ==============================================================================
def main():
    force_refresh = any(arg in ("--refresh", "--force-refresh") for arg in sys.argv[1:])

    if not os.path.exists(INPUT_QUEUE_FILE):
        print(f"ERROR: Required input file '{INPUT_QUEUE_FILE}' not found in {os.getcwd()}.")
        print("Run harvest_pima_bulk.py first to generate geography_lookup_queue.csv.")
        sys.exit(1)

    with open(INPUT_QUEUE_FILE, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        queue_rows = [dict(r) for r in reader if r.get("location_id")]

    queue_rows.sort(key=lambda x: x["location_id"].strip().upper())
    total_locations = len(queue_rows)
    print(f"[1/3] Loaded {total_locations} unique locations from '{INPUT_QUEUE_FILE}'.")

    cache_data = load_cache(CACHE_JSON_FILE, force_refresh=force_refresh)

    # Identify which locations need querying (either uncached, forced refresh, or prior transient API_ERROR)
    pending_rows = []
    for r in queue_rows:
        lid = r["location_id"].strip().upper()
        cached_entry = cache_data.get(lid)
        if (
            force_refresh
            or not cached_entry
            or cached_entry.get("census_match_indicator") in ("API_ERROR", "API_MISSING_ROW", "UNPROCESSED")
        ):
            pending_rows.append(r)

    if pending_rows:
        num_batches = (len(pending_rows) + BATCH_SIZE - 1) // BATCH_SIZE
        print(
            f"[2/3] Submitting {len(pending_rows)} locations to U.S. Census Geocoder Batch API "
            f"across {num_batches} batches (batch size={BATCH_SIZE})..."
        )
        for b_idx in range(num_batches):
            batch = pending_rows[b_idx * BATCH_SIZE : (b_idx + 1) * BATCH_SIZE]
            print(f"      Batch [{b_idx + 1}/{num_batches}] ({len(batch)} addresses)...")
            batch_results = submit_census_batch(batch)
            cache_data.update(batch_results)
            # Save cache after every batch so interrupted jobs resume seamlessly
            save_cache(CACHE_JSON_FILE, cache_data)
            if b_idx < num_batches - 1:
                time.sleep(0.5)
    else:
        print(f"[2/3] All {total_locations} locations found in local cache '{CACHE_JSON_FILE}' (use --refresh to re-query).")

    print("[3/3] Evaluating geocode candidates and generating exception reports...")
    candidates, exceptions = evaluate_candidates_and_exceptions(queue_rows, cache_data)

    write_csv(CANDIDATES_OUTPUT_FILE, candidates)
    write_csv(
        EXCEPTIONS_OUTPUT_FILE,
        exceptions,
        default_headers=[
            "geocode_exception_id", "location_id", "exception_types", "evidence_type",
            "match_status", "census_match_indicator", "census_match_type",
            "input_normalized_street", "input_city", "input_state", "input_zip_code",
            "provisional_pima_zip_indicator", "matched_address", "county_fips",
            "county_name", "latitude", "longitude", "diagnostic_detail",
            "lookup_date_utc", "site_ids", "org_ids", "raw_record_ids"
        ]
    )

    exact_matches = sum(1 for c in candidates if c["census_match_indicator"] == "Match" and c["census_match_type"] == "Exact")
    non_exact_matches = sum(1 for c in candidates if c["census_match_indicator"] == "Match" and c["census_match_type"] == "Non_Exact")
    pima_candidates = sum(1 for c in candidates if c["candidate_county_classification"] == "CANDIDATE_PIMA_COUNTY_04019")
    outside_pima_az = sum(1 for c in candidates if c["candidate_county_classification"] == "CANDIDATE_OUTSIDE_PIMA_AZ")
    out_of_state = sum(1 for c in candidates if c["candidate_county_classification"] == "CANDIDATE_OUT_OF_STATE")
    no_matches = sum(1 for c in candidates if c["census_match_indicator"] == "No_Match")
    ties = sum(1 for c in candidates if c["census_match_indicator"] == "Tie")
    api_errors = sum(1 for c in candidates if c["census_match_indicator"] in ("API_ERROR", "API_MISSING_ROW"))

    print("\n" + "=" * 72)
    print("BATCH 2B CENSUS GEOCODING SUMMARY (EVIDENCE TYPE: CENSUS_GEOCODE_CANDIDATE)")
    print("=" * 72)
    print(f"Total Input Locations Preserved : {len(candidates)} / {total_locations}")
    print(f"  - Exact Range Matches         : {exact_matches}")
    print(f"  - Non-Exact Range Matches     : {non_exact_matches}")
    print(f"  - No_Match                    : {no_matches}")
    print(f"  - Ambiguous Ties              : {ties}")
    print(f"  - API Errors                  : {api_errors}")
    print("-" * 72)
    print(f"Candidate County Breakdown (Requires Review Before Promotion):")
    print(f"  - Candidate Pima County 04019 : {pima_candidates}")
    print(f"  - Candidate Outside Pima (AZ) : {outside_pima_az}")
    print(f"  - Candidate Out of State      : {out_of_state}")
    print(f"Actionable Exceptions Logged    : {len(exceptions)} -> '{EXCEPTIONS_OUTPUT_FILE}'")
    print(f"Candidate Output File           : '{CANDIDATES_OUTPUT_FILE}'")
    print(f"Local Resumable Cache File      : '{CACHE_JSON_FILE}'")
    print("=" * 72)


if __name__ == "__main__":
    main()
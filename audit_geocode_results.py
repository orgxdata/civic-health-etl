import os
import re
import csv
import sys
import hashlib

# ==============================================================================
# 1. CONFIGURATION & FILE PATHS
# ==============================================================================
CANDIDATES_INPUT_FILE = "county_geocode_candidates.csv"
EXCEPTIONS_INPUT_FILE = "county_geocode_exceptions.csv"

REVIEW_QUEUE_OUTPUT_FILE = "geocode_review_queue.csv"
QUALITY_SUMMARY_OUTPUT_FILE = "geocode_quality_summary.csv"

PIMA_COUNTY_FIPS = "04019"

DIRECTIONALS = {"N", "S", "E", "W", "NE", "NW", "SE", "SW"}
OPPOSITE_DIRS = {
    ("N", "S"), ("S", "N"),
    ("E", "W"), ("W", "E"),
    ("NE", "SW"), ("SW", "NE"),
    ("NW", "SE"), ("SE", "NW")
}

SUFFIX_TOKENS = {
    "ST", "STREET", "RD", "ROAD", "AVE", "AVENUE", "BLVD", "BOULEVARD",
    "DR", "DRIVE", "LN", "LANE", "CT", "COURT", "PL", "PLACE", "WAY",
    "PKWY", "PARKWAY", "CIR", "CIRCLE", "TRL", "TRAIL", "HWY", "HIGHWAY",
    "TER", "TERRACE", "LOOP", "LP", "SQ", "SQUARE", "FWY", "FREEWAY"
}

SUFFIX_CANONICAL_MAP = {
    "STREET": "ST", "ST": "ST",
    "ROAD": "RD", "RD": "RD",
    "AVENUE": "AVE", "AVE": "AVE",
    "BOULEVARD": "BLVD", "BLVD": "BLVD",
    "DRIVE": "DR", "DR": "DR",
    "LANE": "LN", "LN": "LN",
    "COURT": "CT", "CT": "CT",
    "PLACE": "PL", "PL": "PL",
    "WAY": "WAY",
    "PARKWAY": "PKWY", "PKWY": "PKWY",
    "CIRCLE": "CIR", "CIR": "CIR",
    "TRAIL": "TRL", "TRL": "TRL",
    "HIGHWAY": "HWY", "HWY": "HWY",
    "TERRACE": "TER", "TER": "TER",
    "LOOP": "LOOP", "LP": "LOOP",
    "SQUARE": "SQ", "SQ": "SQ",
    "FREEWAY": "FWY", "FWY": "FWY"
}

UNIT_TOKENS = {
    "STE", "SUITE", "APT", "APARTMENT", "UNIT", "BLDG", "BUILDING",
    "RM", "ROOM", "FL", "FLOOR", "DEPT", "LOT", "TRLR", "TRAILER", "SPC"
}

HARMLESS_BODY_SYNONYMS = {
    "SAINT": "ST",
    "MOUNT": "MT",
    "FORT": "FT",
    "FIRST": "1ST",
    "SECOND": "2ND",
    "THIRD": "3RD",
    "FOURTH": "4TH",
    "FIFTH": "5TH",
    "SIXTH": "6TH",
    "SEVENTH": "7TH",
    "EIGHTH": "8TH",
    "NINTH": "9TH",
    "TENTH": "10TH",
    "HIGHWAY": "HWY",
    "STATE": "SR",
    "ROUTE": "RT"
}

csv.field_size_limit(2147483647)


# ==============================================================================
# 2. DETERMINISTIC ADDRESS PARSING & COMPARISON HELPERS
# ==============================================================================
def make_stable_id(prefix: str, *parts: str) -> str:
    """Generates a deterministic ID from canonical attributes."""
    raw = "|".join(str(p or "").strip().upper() for p in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12].upper()
    return f"{prefix}-{digest}"


def is_st_marys_cluster(street_str: str, raw_addr_str: str = "") -> bool:
    """
    Detects the St. Mary's Road corridor cluster where 'ST MARYS RD' appears
    in either normalized or raw street strings.
    """
    combined = f"{street_str or ''} {raw_addr_str or ''}".upper()
    cleaned = re.sub(r"[^A-Z0-9\s]", "", combined)
    return bool(re.search(r"\b(ST|SAINT)\s+MARYS?\b", cleaned))


def decompose_street(street_str: str) -> dict:
    """
    Decomposes a street string while preserving hyphenated ranges and distinguishing:
      - simple numeric/alphanumeric house numbers (e.g., '1075', '1075A')
      - hyphenated/complex house number ranges (e.g., '1200-1204')
      - descriptive/non-numeric leading prefixes (e.g., 'PO BOX', 'BLDG 4', named plazas)
      - pre_dir and post_dir cardinal directionals
      - core_tokens (normalized street body tokens)
      - suffix_tokens (canonicalized street suffixes: DR, AVE, RD, ST, PL, etc.)
    """
    if not street_str:
        return {
            "house_num": "",
            "house_num_kind": "MISSING",
            "leading_token": "",
            "pre_dir": "",
            "post_dir": "",
            "all_dirs": [],
            "core_tokens": [],
            "suffix_tokens": []
        }

    # Preserve hyphens inside tokens so ranges like 1200-1204 remain intact
    s = re.sub(r"[.,#]", " ", street_str.upper().strip())
    unit_match = re.search(r"\b(STE|SUITE|UNIT|APT|APARTMENT|BLDG|BUILDING|RM|ROOM|FL|FLOOR)\b.*$", s)
    if unit_match and unit_match.start() > 0:
        s = s[:unit_match.start()].strip()

    tokens = [t for t in s.split() if t]
    if not tokens:
        return {
            "house_num": "",
            "house_num_kind": "MISSING",
            "leading_token": "",
            "pre_dir": "",
            "post_dir": "",
            "all_dirs": [],
            "core_tokens": [],
            "suffix_tokens": []
        }

    first_tok = tokens[0]
    house_num = ""
    house_num_kind = "NON_NUMERIC_PREFIX"
    idx = 0

    if re.match(r"^\d+[A-Z]?$", first_tok):
        # Check if tokens look like "1200 - 1204" split across whitespace
        if len(tokens) >= 3 and tokens[1] == "-" and re.match(r"^\d+[A-Z]?$", tokens[2]):
            house_num = f"{first_tok}-{tokens[2]}"
            house_num_kind = "RANGE_OR_COMPLEX"
            idx = 3
        else:
            house_num = first_tok
            house_num_kind = "SIMPLE"
            idx = 1
    elif re.match(r"^\d+[A-Z0-9\-/]*$", first_tok) and any(ch in first_tok for ch in ("-", "/")):
        house_num = first_tok
        house_num_kind = "RANGE_OR_COMPLEX"
        idx = 1
    elif re.match(r"^[A-Z]+\d+[A-Z0-9\-]*$", first_tok):
        house_num = first_tok
        house_num_kind = "ALPHANUMERIC_PREFIX"
        idx = 1
    else:
        house_num = ""
        house_num_kind = "NON_NUMERIC_PREFIX"
        idx = 0

    rem = tokens[idx:]
    pre_dir = ""
    post_dir = ""

    if rem and rem[0] in DIRECTIONALS:
        pre_dir = rem[0]
        rem = rem[1:]

    if len(rem) >= 2 and rem[-1] in DIRECTIONALS:
        post_dir = rem[-1]
        rem = rem[:-1]

    # Collect trailing street suffixes (canonicalized via SUFFIX_CANONICAL_MAP)
    suffix_tokens = []
    while len(rem) > 1 and rem[-1] in SUFFIX_TOKENS:
        suffix_tokens.insert(0, SUFFIX_CANONICAL_MAP.get(rem[-1], rem[-1]))
        rem = rem[:-1]

    core_tokens = []
    for tok in rem:
        if tok in UNIT_TOKENS:
            break
        norm_tok = HARMLESS_BODY_SYNONYMS.get(tok, SUFFIX_CANONICAL_MAP.get(tok, tok))
        core_tokens.append(norm_tok)

    all_dirs = [d for d in (pre_dir, post_dir) if d]

    return {
        "house_num": house_num,
        "house_num_kind": house_num_kind,
        "leading_token": first_tok,
        "pre_dir": pre_dir,
        "post_dir": post_dir,
        "all_dirs": all_dirs,
        "core_tokens": core_tokens,
        "suffix_tokens": suffix_tokens
    }


def analyze_address_comparison(cand_row: dict, exc_row: dict) -> dict:
    """
    Performs a granular, deterministic comparison between input address attributes
    and Census matched attributes:
      1. Explicit street suffix comparison (DR vs AVE, AVE vs RD, ST vs PL, etc.)
      2. ZIP-code discrepancy & non-configured-Pima ZIPs in Pima -> HIGH priority
      3. Distinguishes unparseable/range/descriptive prefixes from genuine numeric substitutions
      4. Flags matched-city differences (postal aliases vs city mismatches)
      5. Treats St. Mary's Road abbreviation explanation as a hypothesis
    """
    in_street = (cand_row.get("input_normalized_street") or exc_row.get("input_normalized_street") or "").strip().upper()
    raw_addr_1 = (cand_row.get("input_sample_raw_address_1") or "").strip().upper()
    in_units = (cand_row.get("input_distinct_units") or "").strip().upper()
    in_city = (cand_row.get("input_city") or exc_row.get("input_city") or "").strip().upper()
    in_state = (cand_row.get("input_state") or exc_row.get("input_state") or "").strip().upper()
    in_zip = str(cand_row.get("input_zip_code") or exc_row.get("input_zip_code") or "").strip()[:5]
    prov_pima_zip = (cand_row.get("provisional_pima_zip_indicator") or exc_row.get("provisional_pima_zip_indicator") or "FALSE").strip().upper()

    indicator = (cand_row.get("census_match_indicator") or exc_row.get("census_match_indicator") or "").strip()
    match_type = (cand_row.get("census_match_type") or exc_row.get("census_match_type") or "").strip()
    matched_addr = (cand_row.get("matched_address") or exc_row.get("matched_address") or "").strip().upper()
    m_street = (cand_row.get("matched_street") or "").strip().upper()
    m_city = (cand_row.get("matched_city") or "").strip().upper()
    m_state = (cand_row.get("matched_state") or "").strip().upper()
    m_zip = str(cand_row.get("matched_zip") or "").strip()[:5]

    if matched_addr and not m_street:
        parts = [p.strip() for p in matched_addr.split(",")]
        if len(parts) >= 4:
            m_street = ", ".join(parts[:-3]).strip()
            m_city = parts[-3]
            m_state = parts[-2]
            m_zip = parts[-1][:5]

    county_fips = (cand_row.get("county_fips") or exc_row.get("county_fips") or "").strip()
    county_name = (cand_row.get("county_name") or exc_row.get("county_name") or "").strip()
    cand_county_class = (cand_row.get("candidate_county_classification") or "").strip()

    in_parsed = decompose_street(in_street)
    raw_parsed = decompose_street(raw_addr_1) if raw_addr_1 else in_parsed
    m_parsed = decompose_street(m_street)

    st_marys_flag = is_st_marys_cluster(in_street, raw_addr_1)

    # 1. House Number vs Unparseable Range / Descriptive Prefix Analysis
    house_number_changed = False
    unparseable_or_range_prefix = False
    house_num_detail = ""

    if indicator == "Match":
        in_h = in_parsed["house_num"]
        m_h = m_parsed["house_num"]
        in_kind = in_parsed["house_num_kind"]
        raw_kind = raw_parsed["house_num_kind"]

        if in_kind in ("RANGE_OR_COMPLEX", "NON_NUMERIC_PREFIX", "ALPHANUMERIC_PREFIX") or raw_kind in ("RANGE_OR_COMPLEX", "NON_NUMERIC_PREFIX", "ALPHANUMERIC_PREFIX"):
            if in_h != m_h or not in_h or not m_h:
                unparseable_or_range_prefix = True
                raw_display = raw_addr_1 or in_street
                if in_kind == "RANGE_OR_COMPLEX" or raw_kind == "RANGE_OR_COMPLEX":
                    house_num_detail = (
                        f"Address contains a hyphenated/complex house-number range or building-unit prefix "
                        f"('{raw_display}') that Census interpolated to '{m_h or 'NONE'}' in '{m_street}' "
                        f"(uncertain range/prefix parsing, not a simple numeric substitution)."
                    )
                else:
                    house_num_detail = (
                        f"Address begins with a descriptive or non-standard prefix ('{raw_display}', "
                        f"leading token '{in_parsed['leading_token']}') rather than a standard street number, "
                        f"while Census matched '{m_street}' (uncertain prefix/number structure, not a verified numeric substitution)."
                    )
        elif in_h != m_h:
            if not in_h or not m_h:
                unparseable_or_range_prefix = True
                house_num_detail = (
                    f"Missing or unparseable house number between input ('{in_street}') and matched ('{m_street}')."
                )
            else:
                house_number_changed = True
                house_num_detail = (
                    f"House number substituted during match: input '{in_h}' vs matched '{m_h}' "
                    f"('{in_street}' -> '{m_street}')."
                )

    # 2. Directional Comparison (Reversal vs Shift/Drop/Addition)
    directional_reversal = False
    directional_change_other = False
    in_dir = in_parsed["pre_dir"] or in_parsed["post_dir"]
    m_dir = m_parsed["pre_dir"] or m_parsed["post_dir"]

    if indicator == "Match":
        if in_dir and m_dir and in_dir != m_dir:
            if (in_dir, m_dir) in OPPOSITE_DIRS:
                directional_reversal = True
            else:
                directional_change_other = True
        elif (in_dir and not m_dir) or (m_dir and not in_dir):
            directional_change_other = True
        elif in_parsed["pre_dir"] != m_parsed["pre_dir"] or in_parsed["post_dir"] != m_parsed["post_dir"]:
            directional_change_other = True

    # 3. Core Street Name Body Comparison
    street_body_changed = bool(
        indicator == "Match" and in_parsed["core_tokens"] != m_parsed["core_tokens"]
    )

    # 4. Explicit Street Suffix Comparison (e.g., DR vs AVE, AVE vs RD, ST vs PL)
    in_suffix_str = " ".join(in_parsed["suffix_tokens"])
    m_suffix_str = " ".join(m_parsed["suffix_tokens"])
    street_suffix_mismatch = bool(
        indicator == "Match" and in_suffix_str != m_suffix_str
    )

    # 5. Matched City Comparison (Flagging Postal Alias / Spelling / Municipality Differences)
    norm_in_city = re.sub(r"[^A-Z0-9\s]", "", in_city)
    norm_m_city = re.sub(r"[^A-Z0-9\s]", "", m_city)
    city_mismatch = bool(
        indicator == "Match" and norm_in_city and norm_m_city and norm_in_city != norm_m_city
    )

    # 6. ZIP, State, and County Discrepancies
    zip_mismatch = bool(indicator == "Match" and in_zip and m_zip and in_zip != m_zip)
    state_mismatch = bool(indicator == "Match" and in_state and m_state and in_state != m_state)

    pima_zip_outside_pima_county = bool(
        indicator == "Match" and prov_pima_zip == "TRUE" and county_fips and county_fips != PIMA_COUNTY_FIPS
    )
    non_pima_zip_inside_pima_county = bool(
        indicator == "Match" and prov_pima_zip == "FALSE" and county_fips == PIMA_COUNTY_FIPS
    )
    conflicting_county_result = bool(
        pima_zip_outside_pima_county
        or non_pima_zip_inside_pima_county
        or state_mismatch
        or (in_state == "AZ" and county_fips and not county_fips.startswith("04"))
    )

    ambiguous_tie = bool(indicator == "Tie")
    failed_match = bool(indicator == "No_Match" or indicator in ("API_ERROR", "API_MISSING_ROW"))

    # 7. Determine Whether Match Differences Are Strictly Harmless Abbreviations / Omitted Suites
    # Note: street_suffix_mismatch (DR vs AVE, AVE vs RD, ST vs PL) is NEVER harmless or LOW.
    non_harmless_match_flags = any([
        house_number_changed,
        unparseable_or_range_prefix,
        directional_reversal,
        directional_change_other,
        street_body_changed,
        street_suffix_mismatch,
        zip_mismatch,
        state_mismatch,
        conflicting_county_result,
        ambiguous_tie,
        failed_match,
        not county_fips
    ])

    harmless_normalization_only = bool(indicator == "Match" and not non_harmless_match_flags)
    suite_omitted_note = bool(in_units)

    # 8. Build Granular Risk Flags List (Deterministic Order)
    risk_flags = []
    if failed_match:
        risk_flags.append("FAILED_MATCH_NO_GEOCODE")
    if ambiguous_tie:
        risk_flags.append("AMBIGUOUS_TIE")
    if st_marys_flag:
        risk_flags.append("ST_MARYS_RD_CLUSTER")
    if directional_reversal:
        risk_flags.append("DIRECTIONAL_REVERSAL_NSEW")
    if directional_change_other:
        risk_flags.append("DIRECTIONAL_CHANGE_OR_DROP")
    if house_number_changed:
        risk_flags.append("HOUSE_NUMBER_CHANGED")
    if unparseable_or_range_prefix:
        risk_flags.append("UNPARSEABLE_RANGE_OR_DESCRIPTIVE_PREFIX")
    if street_body_changed:
        risk_flags.append("STREET_NAME_BODY_CHANGED")
    if street_suffix_mismatch:
        risk_flags.append("STREET_SUFFIX_MISMATCH")
    if zip_mismatch:
        risk_flags.append("WRONG_OR_CHANGED_ZIP_CODE")
    if city_mismatch:
        risk_flags.append("MATCHED_CITY_DIFFERENCE")
    if state_mismatch:
        risk_flags.append("STATE_MISMATCH")
    if pima_zip_outside_pima_county:
        risk_flags.append("CONFLICTING_COUNTY_PIMA_ZIP_OUTSIDE_PIMA")
    if non_pima_zip_inside_pima_county:
        risk_flags.append("CONFLICTING_COUNTY_NON_PIMA_ZIP_IN_PIMA")
    if harmless_normalization_only:
        risk_flags.append("HARMLESS_ABBREVIATION_OR_SUFFIX_ONLY")
    if suite_omitted_note:
        risk_flags.append("SUITE_UNIT_OMITTED_BY_CENSUS_STANDARD")

    # 9. Assign Review Priority (HIGH, MEDIUM, LOW)
    # Policy enforcement:
    #   - All matched ZIP discrepancies (zip_mismatch) -> HIGH
    #   - All non-configured-Pima ZIPs geocoded inside Pima (non_pima_zip_inside_pima_county) -> HIGH
    #   - Unparseable house-number ranges / descriptive prefixes -> HIGH
    #   - Street suffix mismatches (DR vs AVE, AVE vs RD, ST vs PL, etc.) -> at least MEDIUM (never LOW)
    if (
        failed_match
        or ambiguous_tie
        or directional_reversal
        or house_number_changed
        or unparseable_or_range_prefix
        or zip_mismatch
        or state_mismatch
        or pima_zip_outside_pima_county
        or non_pima_zip_inside_pima_county
        or (indicator == "Match" and not county_fips)
    ):
        priority = "HIGH"
    elif (
        directional_change_other
        or street_body_changed
        or street_suffix_mismatch
    ):
        priority = "MEDIUM"
    else:
        priority = "LOW"

    # 10. Build Problem Descriptions & Recommended Review Actions
    problems = []
    actions = []

    if ambiguous_tie:
        if st_marys_flag:
            problems.append(
                f"Ambiguous Census Tie in St. Mary's Road cluster ('{in_street}'): "
                f"Census returned multiple tied address-range candidates. One hypothesis is that "
                f"'ST' (Saint vs Street) abbreviation/tokenization interacts with multiple TIGER/Line segments, "
                f"requiring direct verification."
            )
            actions.append(
                "RESOLVE_ST_MARYS_TIE: Test explicit 'W SAINT MARYS RD' vs raw address 'W St Marys Rd' "
                "and verify parcel inside Pima County (04019) via Pima County Assessor GIS."
            )
        else:
            problems.append(
                f"Ambiguous Census Tie: multiple TIGER/Line street segments tied for '{in_street}, {in_city}, {in_state} {in_zip}'."
            )
            actions.append(
                "RESOLVE_AMBIGUOUS_TIE: Inspect raw street directional/suffix against Pima County Assessor GIS or USPS ZIP+4."
            )

    if failed_match:
        if st_marys_flag:
            problems.append(
                f"Unmatched St. Mary's Road cluster address ('{in_street}, {in_city}, {in_state} {in_zip}'). "
                f"Possible interaction with 'ST' (Saint vs Street) token formatting or medical plaza addressing."
            )
            actions.append(
                "MANUAL_ST_MARYS_LOOKUP: Verify West St. Mary's Road medical plaza address in Pima County GIS (04019)."
            )
        elif in_state != "AZ":
            problems.append(
                f"Unmatched out-of-state address ('{in_street}, {in_city}, {in_state} {in_zip}')."
            )
            actions.append(
                "VERIFY_OUT_OF_STATE_NON_PIMA: Confirm out-of-state corporate/billing address and exclude from Pima service counts."
            )
        else:
            problems.append(
                f"Failed Census range match (No_Match) for '{in_street}, {in_city}, {in_state} {in_zip}' "
                f"(possible new subdivision, highway/named plaza, or PO Box)."
            )
            actions.append(
                "MANUAL_PARCEL_OR_USPS_LOOKUP: Verify physical street existence in Pima County GIS or ADHS license registry."
            )

    if directional_reversal:
        problems.append(
            f"Cardinal directional reversal: input '{in_dir}' ('{in_street}') flipped to '{m_dir}' ('{m_street}'), "
            f"shifting location across Tucson's Broadway/Stone quadrant axes."
        )
        actions.append(
            "REJECT_CENSUS_MATCH_AND_VERIFY_QUADRANT: Do not promote; verify N/S/E/W directional against source NPPES/ADHS record."
        )

    if directional_change_other:
        problems.append(
            f"Directional discrepancy: input directional ('{in_parsed['pre_dir'] or in_parsed['post_dir'] or 'NONE'}') "
            f"changed to ('{m_parsed['pre_dir'] or m_parsed['post_dir'] or 'NONE'}') in '{m_street}'."
        )
        actions.append(
            "VERIFY_STREET_DIRECTIONAL: Confirm pre/post directional alignment on TIGER segment before promoting county FIPS."
        )

    if house_number_changed:
        problems.append(house_num_detail)
        actions.append(
            "VERIFY_HOUSE_NUMBER_SUBSTITUTION: Inspect raw_address_1 against parcel records before accepting match."
        )

    if unparseable_or_range_prefix:
        problems.append(house_num_detail)
        actions.append(
            "VERIFY_COMPLEX_RANGE_OR_DESCRIPTIVE_ADDRESS: Manually verify range/building prefix in Pima County GIS before promoting."
        )

    if street_body_changed:
        problems.append(
            f"Street name body modified: input tokens '{' '.join(in_parsed['core_tokens'])}' matched to "
            f"'{' '.join(m_parsed['core_tokens'])}' ('{in_street}' -> '{m_street}')."
        )
        actions.append(
            "VERIFY_STREET_NAME_SPELLING: Confirm whether difference is a benign spelling correction or a false-positive street match."
        )

    if street_suffix_mismatch:
        problems.append(
            f"Street suffix mismatch: input suffix '{in_suffix_str or 'NONE'}' matched to "
            f"'{m_suffix_str or 'NONE'}' ('{in_street}' -> '{m_street}'). Different suffixes (e.g., DR vs AVE, AVE vs RD, ST vs PL) "
            f"can represent distinct thoroughfares."
        )
        actions.append(
            "VERIFY_STREET_SUFFIX_THOROUGHFARE: Confirm whether the provider sits on the input suffix or matched suffix thoroughfare before promoting."
        )

    if zip_mismatch:
        problems.append(
            f"HIGH-priority ZIP code discrepancy: input ZIP '{in_zip}' matched to Census ZIP '{m_zip}' ('{matched_addr}')."
        )
        actions.append(
            "VERIFY_HIGH_RISK_ZIP_DISCREPANCY: Confirm whether input ZIP was a typo/mailing ZIP or if Census matched a wrong street segment in another ZIP."
        )

    if pima_zip_outside_pima_county:
        problems.append(
            f"Cross-county boundary conflict: location has configured Pima ZIP '{in_zip}' (e.g., 85653/85739/85321) "
            f"but geocoded outside Pima County to FIPS {county_fips} ({county_name})."
        )
        actions.append(
            f"VERIFY_COUNTY_BOUNDARY_EXCLUSION: Confirm parcel sits in {county_name} County ({county_fips}) and classify as CONFIRMED_OUTSIDE_PIMA_AZ."
        )

    if non_pima_zip_inside_pima_county:
        problems.append(
            f"HIGH-priority non-configured ZIP '{in_zip}' geocoded inside Pima County FIPS {PIMA_COUNTY_FIPS} ('{matched_addr}')."
        )
        actions.append(
            "VERIFY_NON_CONFIGURED_ZIP_IN_PIMA: Confirm whether input ZIP had a typo or legitimately overlaps Pima County before promoting."
        )

    if city_mismatch:
        problems.append(
            f"Matched city name differs from input city: input '{in_city}' vs matched '{m_city}' "
            f"(may reflect a USPS postal alias such as Tucson vs Casas Adobes/Catalina Foothills/Oro Valley, a city spelling error, or a cross-jurisdiction match)."
        )
        if harmless_normalization_only:
            actions.append(
                "LOW_RISK_REVIEW_ONLY: Verify city postal alias ('" + in_city + "' vs '" + m_city + "') during manual review; nothing is approved for automatic verification or promotion."
            )
        else:
            actions.append(
                f"VERIFY_CITY_NAME_DISCREPANCY: Check whether '{in_city}' vs '{m_city}' is an expected USPS postal alias or indicates a misgeocoded jurisdiction."
            )

    if harmless_normalization_only:
        suite_msg = f" (suite/unit '{in_units}' omitted by Census street-level matcher as expected)" if suite_omitted_note else ""
        if not city_mismatch:
            problems.append(
                f"Harmless abbreviation or punctuation normalization only: '{in_street}, {in_city} {in_zip}' -> "
                f"'{matched_addr}'{suite_msg}. House number, directional, canonical suffix, and ZIP match."
            )
            actions.append(
                "LOW_RISK_REVIEW_ONLY: Low-risk formatting difference; retain in manual review queue (nothing is approved for automatic verification or promotion)."
            )
        else:
            problems.append(
                f"Street components (house number, directional, canonical suffix, and ZIP) match cleanly for '{in_street}' -> '{matched_addr}'{suite_msg}, "
                f"with matched city difference flagged above."
            )

    return {
        "priority": priority,
        "address_change_severity": (
            "UNMATCHED_OR_TIE" if (failed_match or ambiguous_tie)
            else ("SERIOUS_ADDRESS_OR_COUNTY_DISCREPANCY" if not harmless_normalization_only else "HARMLESS_ABBREVIATION_OR_SUITE_OMISSION")
        ),
        "st_marys_cluster_flag": "TRUE" if st_marys_flag else "FALSE",
        "directional_reversal_flag": "TRUE" if directional_reversal else "FALSE",
        "directional_change_other_flag": "TRUE" if directional_change_other else "FALSE",
        "house_number_changed_flag": "TRUE" if house_number_changed else "FALSE",
        "unparseable_or_range_prefix_flag": "TRUE" if unparseable_or_range_prefix else "FALSE",
        "street_body_changed_flag": "TRUE" if street_body_changed else "FALSE",
        "street_suffix_mismatch_flag": "TRUE" if street_suffix_mismatch else "FALSE",
        "wrong_zip_flag": "TRUE" if zip_mismatch else "FALSE",
        "city_difference_flag": "TRUE" if city_mismatch else "FALSE",
        "conflicting_county_flag": "TRUE" if conflicting_county_result else "FALSE",
        "ambiguous_tie_flag": "TRUE" if ambiguous_tie else "FALSE",
        "failed_match_flag": "TRUE" if failed_match else "FALSE",
        "harmless_normalization_flag": "TRUE" if harmless_normalization_only else "FALSE",
        "suite_omitted_flag": "TRUE" if suite_omitted_note else "FALSE",
        "risk_flags": ";".join(risk_flags),
        "problem_description": " | ".join(problems),
        "recommended_review_action": " | ".join(actions),
        "in_house_num": in_parsed["house_num"],
        "matched_house_num": m_parsed["house_num"],
        "in_directional": in_dir,
        "matched_directional": m_dir,
        "in_suffix": in_suffix_str,
        "matched_suffix": m_suffix_str,
        "matched_street": m_street,
        "matched_city": m_city,
        "matched_state": m_state,
        "matched_zip": m_zip,
        "candidate_county_classification": cand_county_class
    }


# ==============================================================================
# 3. BUILD REVIEW QUEUE & QUALITY SUMMARY (WITH STRICT INPUT VALIDATION)
# ==============================================================================
def build_review_queue_and_summary(candidates: list, exceptions: list) -> tuple:
    # 1. Validate Candidate Uniqueness
    candidates_by_loc = {}
    duplicate_cand_locs = []
    for r in candidates:
        loc_id = (r.get("location_id") or "").strip().upper()
        if not loc_id:
            raise ValueError("VALIDATION ERROR: Found row with missing location_id in county_geocode_candidates.csv.")
        if loc_id in candidates_by_loc:
            duplicate_cand_locs.append(loc_id)
        candidates_by_loc[loc_id] = r

    if duplicate_cand_locs:
        raise ValueError(
            f"VALIDATION ERROR: Duplicate location_id(s) found in '{CANDIDATES_INPUT_FILE}': "
            f"{', '.join(sorted(set(duplicate_cand_locs)))}"
        )

    # 2. Validate Exception Uniqueness and Candidate Join Integrity (Never Silently Discard)
    seen_exc_ids = set()
    seen_exc_locs = set()
    duplicate_exc_ids = []
    duplicate_exc_locs = []
    missing_cand_joins = []

    for exc in exceptions:
        exc_id = (exc.get("geocode_exception_id") or "").strip().upper()
        loc_id = (exc.get("location_id") or "").strip().upper()
        if not loc_id:
            raise ValueError("VALIDATION ERROR: Found row with missing location_id in county_geocode_exceptions.csv.")
        if exc_id and exc_id in seen_exc_ids:
            duplicate_exc_ids.append(exc_id)
        if loc_id in seen_exc_locs:
            duplicate_exc_locs.append(loc_id)
        if loc_id not in candidates_by_loc:
            missing_cand_joins.append(loc_id)

        if exc_id:
            seen_exc_ids.add(exc_id)
        seen_exc_locs.add(loc_id)

    if duplicate_exc_ids or duplicate_exc_locs or missing_cand_joins:
        err_msgs = []
        if duplicate_exc_ids:
            err_msgs.append(f"Duplicate geocode_exception_id(s): {', '.join(sorted(set(duplicate_exc_ids)))}")
        if duplicate_exc_locs:
            err_msgs.append(f"Duplicate exception location_id(s): {', '.join(sorted(set(duplicate_exc_locs)))}")
        if missing_cand_joins:
            err_msgs.append(
                f"Exception location_id(s) missing from '{CANDIDATES_INPUT_FILE}': "
                f"{', '.join(sorted(set(missing_cand_joins)))}"
            )
        raise ValueError("VALIDATION ERROR in exception join integrity -> " + " | ".join(err_msgs))

    review_queue = []

    sorted_exceptions = sorted(
        exceptions,
        key=lambda x: (x.get("location_id", "").strip().upper(), x.get("geocode_exception_id", "").strip().upper())
    )

    for exc in sorted_exceptions:
        exc_id = (exc.get("geocode_exception_id") or "").strip().upper()
        loc_id = (exc.get("location_id") or "").strip().upper()
        cand = candidates_by_loc[loc_id]
        analysis = analyze_address_comparison(cand, exc)

        review_queue.append({
            "review_id": make_stable_id("REV", loc_id, exc_id),
            "geocode_exception_id": exc_id,
            "location_id": loc_id,
            "review_priority": analysis["priority"],
            "address_change_severity": analysis["address_change_severity"],
            "original_exception_types": exc.get("exception_types", ""),
            "risk_flags": analysis["risk_flags"],
            "st_marys_cluster_flag": analysis["st_marys_cluster_flag"],
            "directional_reversal_flag": analysis["directional_reversal_flag"],
            "directional_change_other_flag": analysis["directional_change_other_flag"],
            "house_number_changed_flag": analysis["house_number_changed_flag"],
            "unparseable_or_range_prefix_flag": analysis["unparseable_or_range_prefix_flag"],
            "street_body_changed_flag": analysis["street_body_changed_flag"],
            "street_suffix_mismatch_flag": analysis["street_suffix_mismatch_flag"],
            "wrong_zip_flag": analysis["wrong_zip_flag"],
            "city_difference_flag": analysis["city_difference_flag"],
            "conflicting_county_flag": analysis["conflicting_county_flag"],
            "ambiguous_tie_flag": analysis["ambiguous_tie_flag"],
            "failed_match_flag": analysis["failed_match_flag"],
            "harmless_normalization_flag": analysis["harmless_normalization_flag"],
            "suite_omitted_flag": analysis["suite_omitted_flag"],
            "input_normalized_street": exc.get("input_normalized_street") or cand.get("input_normalized_street", ""),
            "input_sample_raw_address_1": cand.get("input_sample_raw_address_1", ""),
            "input_distinct_units": cand.get("input_distinct_units", ""),
            "input_city": exc.get("input_city") or cand.get("input_city", ""),
            "input_state": exc.get("input_state") or cand.get("input_state", ""),
            "input_zip_code": exc.get("input_zip_code") or cand.get("input_zip_code", ""),
            "provisional_pima_zip_indicator": exc.get("provisional_pima_zip_indicator") or cand.get("provisional_pima_zip_indicator", ""),
            "matched_address": exc.get("matched_address") or cand.get("matched_address", ""),
            "matched_street": analysis["matched_street"],
            "matched_city": analysis["matched_city"],
            "matched_state": analysis["matched_state"],
            "matched_zip": analysis["matched_zip"],
            "input_street_suffix": analysis["in_suffix"],
            "matched_street_suffix": analysis["matched_suffix"],
            "census_match_indicator": exc.get("census_match_indicator") or cand.get("census_match_indicator", ""),
            "census_match_type": exc.get("census_match_type") or cand.get("census_match_type", ""),
            "match_status": exc.get("match_status") or cand.get("match_status", ""),
            "candidate_county_classification": analysis["candidate_county_classification"],
            "county_fips": exc.get("county_fips") or cand.get("county_fips", ""),
            "county_name": exc.get("county_name") or cand.get("county_name", ""),
            "latitude": exc.get("latitude") or cand.get("latitude", ""),
            "longitude": exc.get("longitude") or cand.get("longitude", ""),
            "evidence_type": "CENSUS_GEOCODE_CANDIDATE",
            "verification_state": "CANDIDATE_REQUIRES_REVIEW",
            "problem_description": analysis["problem_description"],
            "recommended_review_action": analysis["recommended_review_action"],
            "original_diagnostic_detail": exc.get("diagnostic_detail", ""),
            "site_count": cand.get("site_count", ""),
            "org_count": cand.get("org_count", ""),
            "raw_record_count": cand.get("raw_record_count", ""),
            "site_ids": exc.get("site_ids") or cand.get("site_ids", ""),
            "org_ids": exc.get("org_ids") or cand.get("org_ids", ""),
            "raw_record_ids": exc.get("raw_record_ids") or cand.get("raw_record_ids", ""),
            "lookup_date_utc": exc.get("lookup_date_utc") or cand.get("lookup_date_utc", "")
        })

    if len(review_queue) != len(exceptions):
        raise RuntimeError(
            f"VALIDATION ERROR: Output review_queue count ({len(review_queue)}) does not match "
            f"input exceptions count ({len(exceptions)})."
        )

    # Sort review queue deterministically: HIGH -> MEDIUM -> LOW, then location_id
    priority_rank = {"HIGH": 1, "MEDIUM": 2, "LOW": 3}
    review_queue.sort(key=lambda r: (priority_rank.get(r["review_priority"], 9), r["location_id"]))

    # ==========================================================================
    # BUILD QUALITY SUMMARY TABLE (WITH EXPLICIT OVERLAP EXPLANATIONS)
    # ==========================================================================
    summary_rows = []

    def add_summary(section: str, metric: str, count: int, denom: int, explanation: str):
        pct = f"{(count / denom * 100.0):.2f}%" if denom > 0 else "0.00%"
        summary_rows.append({
            "summary_section": section,
            "metric_or_category": metric,
            "record_count": str(count),
            "percentage_of_section_base": pct,
            "overlap_and_methodology_note": explanation
        })

    total_cands = len(candidates)
    total_rev = len(review_queue)

    # Section 1: All Candidate Locations by Match Type
    exact_cnt = sum(1 for c in candidates if c.get("census_match_indicator") == "Match" and c.get("census_match_type") == "Exact")
    non_exact_cnt = sum(1 for c in candidates if c.get("census_match_indicator") == "Match" and c.get("census_match_type") == "Non_Exact")
    no_match_cnt = sum(1 for c in candidates if c.get("census_match_indicator") == "No_Match")
    tie_cnt = sum(1 for c in candidates if c.get("census_match_indicator") == "Tie")
    err_cnt = sum(1 for c in candidates if c.get("census_match_indicator") in ("API_ERROR", "API_MISSING_ROW"))

    add_summary("1_ALL_CANDIDATES_OVERVIEW", "Total Unique Locations Audited", total_cands, total_cands, "Mutually exclusive base of all unique physical locations in county_geocode_candidates.csv.")
    add_summary("1_ALL_CANDIDATES_MATCH_TYPE", "Match - Exact (Range Interpolated)", exact_cnt, total_cands, f"Mutually exclusive match type; Exact matches with cross-county ZIPs still enter the {total_rev}-record exception queue.")
    add_summary("1_ALL_CANDIDATES_MATCH_TYPE", "Match - Non_Exact (Range Interpolated)", non_exact_cnt, total_cands, f"Mutually exclusive match type; all Non_Exact matches are routed to the {total_rev}-record exception review queue.")
    add_summary("1_ALL_CANDIDATES_MATCH_TYPE", "No_Match (Unmatched)", no_match_cnt, total_cands, "Mutually exclusive match type; all No_Match records are routed to HIGH priority review.")
    add_summary("1_ALL_CANDIDATES_MATCH_TYPE", "Tie (Ambiguous Multiple Segment Match)", tie_cnt, total_cands, "Mutually exclusive match type; includes any St. Mary's Road corridor ties.")
    add_summary("1_ALL_CANDIDATES_MATCH_TYPE", "API_Error / Missing", err_cnt, total_cands, "Mutually exclusive match type for transient or unresolved API errors.")

    # Section 2: All Candidate Locations by County Classification
    county_classes = {}
    for c in candidates:
        cc = c.get("candidate_county_classification", "UNKNOWN")
        county_classes[cc] = county_classes.get(cc, 0) + 1
    for cc in sorted(county_classes.keys()):
        add_summary(
            "2_ALL_CANDIDATES_COUNTY_CLASS",
            cc,
            county_classes[cc],
            total_cands,
            f"Mutually exclusive candidate county classification across all {total_cands} locations (sums to 100%). Remains CENSUS_GEOCODE_CANDIDATE until verified."
        )

    # Section 3: Review Queue Breakdown by Priority
    high_cnt = sum(1 for r in review_queue if r["review_priority"] == "HIGH")
    med_cnt = sum(1 for r in review_queue if r["review_priority"] == "MEDIUM")
    low_cnt = sum(1 for r in review_queue if r["review_priority"] == "LOW")

    add_summary("3_REVIEW_QUEUE_TOTAL", "Total Exceptions Preserved in Review Queue", total_rev, total_rev, f"Strict 1:1 preservation of all {total_rev} records from county_geocode_exceptions.csv (validated with zero silent drops or missing joins).")
    add_summary("3_REVIEW_QUEUE_PRIORITY", "HIGH Priority Exceptions", high_cnt, total_rev, "Mutually exclusive priority tier: includes No_Match, Ambiguous Ties, Directional Reversals, House Number Substitutions, Unparseable Range/Descriptive Prefixes, Matched ZIP Discrepancies, Non-Configured-Pima ZIPs Geocoded in Pima, and Pima-ZIPs Geocoded Outside Pima.")
    add_summary("3_REVIEW_QUEUE_PRIORITY", "MEDIUM Priority Exceptions", med_cnt, total_rev, "Mutually exclusive priority tier: includes Non_Exact matches with Street Suffix Mismatches (DR vs AVE, AVE vs RD, ST vs PL), Street-Body Changes, or Non-Opposite Directional Shifts/Drops.")
    add_summary("3_REVIEW_QUEUE_PRIORITY", "LOW Priority Exceptions (LOW_RISK_REVIEW_ONLY)", low_cnt, total_rev, "Mutually exclusive priority tier: Non_Exact matches where house number, directional, core street name, canonical street suffix, and ZIP all match (nothing is approved for automatic verification or promotion).")

    # Section 4: Review Queue by Address Change Severity (Mutually Exclusive across 213 Exceptions)
    sev_unmatched = sum(1 for r in review_queue if r["address_change_severity"] == "UNMATCHED_OR_TIE")
    sev_serious = sum(1 for r in review_queue if r["address_change_severity"] == "SERIOUS_ADDRESS_OR_COUNTY_DISCREPANCY")
    sev_harmless = sum(1 for r in review_queue if r["address_change_severity"] == "HARMLESS_ABBREVIATION_OR_SUITE_OMISSION")

    add_summary("4_REVIEW_QUEUE_SEVERITY", "Unmatched or Ambiguous Tie (No Usable Geocode)", sev_unmatched, total_rev, "Mutually exclusive severity class (No_Match + Tie).")
    add_summary("4_REVIEW_QUEUE_SEVERITY", "Serious Address, Suffix, Range, ZIP, or County Discrepancy", sev_serious, total_rev, "Mutually exclusive severity class (Matched records with house number substitutions, unparseable ranges/prefixes, directional changes, street body changes, street suffix mismatches, ZIP mismatches, or county conflicts).")
    add_summary("4_REVIEW_QUEUE_SEVERITY", "Harmless Abbreviation / Punctuation / Suite Omission Only (LOW_RISK_REVIEW_ONLY)", sev_harmless, total_rev, "Mutually exclusive severity class (Matched Non_Exact records with identical house number, directional, core street, canonical suffix, and ZIP; still requires manual review).")

    # Section 5: Original Batch 2B Exception Categories (Non-Mutually Exclusive / Overlapping)
    orig_combo_counts = {}
    orig_individual_counts = {}
    multi_type_records = 0
    for r in review_queue:
        raw_types = [t.strip() for t in r["original_exception_types"].split(";") if t.strip()]
        if len(raw_types) > 1:
            multi_type_records += 1
        combo_key = ";".join(raw_types)
        orig_combo_counts[combo_key] = orig_combo_counts.get(combo_key, 0) + 1
        for t in raw_types:
            orig_individual_counts[t] = orig_individual_counts.get(t, 0) + 1

    for t in sorted(orig_individual_counts.keys()):
        add_summary(
            "5_ORIGINAL_EXCEPTION_CATEGORIES_OVERLAPPING",
            f"Original Exception Tag: {t}",
            orig_individual_counts[t],
            total_rev,
            f"OVERLAPPING CATEGORY: A single location can trigger multiple exception tags simultaneously (e.g., NON_EXACT_ADDRESS_MATCH + MATCHED_ZIP_DISCREPANCY). {multi_type_records} of {total_rev} records carry multiple tags, so individual tag counts sum to more than {total_rev}."
        )

    for combo in sorted(orig_combo_counts.keys()):
        add_summary(
            "6_ORIGINAL_EXCEPTION_COMBINATIONS_EXACT",
            f"Exact Tag Combination: {combo}",
            orig_combo_counts[combo],
            total_rev,
            f"Mutually exclusive combination of Batch 2B exception_types across the {total_rev} review records (sums to 100%)."
        )

    # Section 7: Granular Batch 2C Risk Flag Breakdown (Overlapping Diagnostic Flags)
    flag_metrics = [
        ("ST_MARYS_RD_CLUSTER (All St. Mary's Road Exceptions)", lambda r: r["st_marys_cluster_flag"] == "TRUE"),
        ("ST_MARYS_RD_CLUSTER - Ambiguous Ties Specifically", lambda r: r["st_marys_cluster_flag"] == "TRUE" and r["ambiguous_tie_flag"] == "TRUE"),
        ("AMBIGUOUS_TIE (All Ties)", lambda r: r["ambiguous_tie_flag"] == "TRUE"),
        ("FAILED_MATCH_NO_GEOCODE (All No_Match)", lambda r: r["failed_match_flag"] == "TRUE"),
        ("DIRECTIONAL_REVERSAL_NSEW (Opposite N/S or E/W Flip)", lambda r: r["directional_reversal_flag"] == "TRUE"),
        ("DIRECTIONAL_CHANGE_OR_DROP (Non-Opposite Directional Shift/Drop)", lambda r: r["directional_change_other_flag"] == "TRUE"),
        ("HOUSE_NUMBER_CHANGED (Genuine Numeric Substitution)", lambda r: r["house_number_changed_flag"] == "TRUE"),
        ("UNPARSEABLE_RANGE_OR_DESCRIPTIVE_PREFIX (Hyphenated Range / Prefix / Missing Number)", lambda r: r["unparseable_or_range_prefix_flag"] == "TRUE"),
        ("STREET_NAME_BODY_CHANGED (Core Street Name Altered)", lambda r: r["street_body_changed_flag"] == "TRUE"),
        ("STREET_SUFFIX_MISMATCH (Explicit Suffix Change: DR vs AVE, AVE vs RD, ST vs PL, etc.)", lambda r: r["street_suffix_mismatch_flag"] == "TRUE"),
        ("WRONG_OR_CHANGED_ZIP_CODE (Input vs Matched ZIP Differ - All Upgraded to HIGH)", lambda r: r["wrong_zip_flag"] == "TRUE"),
        ("MATCHED_CITY_DIFFERENCE (Input vs Matched City Differ / Possible Postal Alias)", lambda r: r["city_difference_flag"] == "TRUE"),
        ("CONFLICTING_COUNTY_RESULT (All ZIP/State vs Geocoded County Conflicts)", lambda r: r["conflicting_county_flag"] == "TRUE"),
        ("CONFLICTING_COUNTY - Non-Configured-Pima ZIP Geocoded Inside Pima (All Upgraded to HIGH)", lambda r: "CONFLICTING_COUNTY_NON_PIMA_ZIP_IN_PIMA" in r["risk_flags"]),
        ("CONFLICTING_COUNTY - Configured Pima ZIP Geocoded Outside Pima (HIGH)", lambda r: "CONFLICTING_COUNTY_PIMA_ZIP_OUTSIDE_PIMA" in r["risk_flags"]),
        ("HARMLESS_ABBREVIATION_OR_SUFFIX_ONLY (LOW_RISK_REVIEW_ONLY)", lambda r: r["harmless_normalization_flag"] == "TRUE"),
        ("SUITE_UNIT_OMITTED_BY_CENSUS_STANDARD (Input Had Distinct Units)", lambda r: r["suite_omitted_flag"] == "TRUE")
    ]

    for label, pred in flag_metrics:
        cnt = sum(1 for r in review_queue if pred(r))
        add_summary(
            "7_GRANULAR_RISK_FLAGS_OVERLAPPING",
            label,
            cnt,
            total_rev,
            "OVERLAPPING DIAGNOSTIC FLAG: One exception record may exhibit multiple address discrepancies simultaneously."
        )

    return review_queue, summary_rows


def write_csv(filename: str, rows: list):
    if not rows:
        return
    with open(filename, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


# ==============================================================================
# 4. MAIN EXECUTION
# ==============================================================================
def main():
    print("!" * 78)
    print("WARNING [CACHE STALENESS NOTICE]:")
    print("  'census_geocode_cache.json' is keyed strictly by 'location_id'.")
    print("  If you modify address normalization rules or edit street/city/state/ZIP")
    print("  components in upstream scripts without running:")
    print("      py geocode_pima_locations.py --refresh")
    print("  cached geocodes may become stale and out of sync with updated address text.")
    print("!" * 78 + "\n")

    for req_file in (CANDIDATES_INPUT_FILE, EXCEPTIONS_INPUT_FILE):
        if not os.path.exists(req_file):
            print(f"ERROR: Required input file '{req_file}' not found in {os.getcwd()}.")
            sys.exit(1)

    with open(CANDIDATES_INPUT_FILE, "r", encoding="utf-8-sig", newline="") as f:
        candidates = [dict(r) for r in csv.DictReader(f)]

    with open(EXCEPTIONS_INPUT_FILE, "r", encoding="utf-8-sig", newline="") as f:
        exceptions = [dict(r) for r in csv.DictReader(f)]

    print(f"[1/3] Loaded {len(candidates)} candidate locations from '{CANDIDATES_INPUT_FILE}'.")
    print(f"[2/3] Loaded {len(exceptions)} exception records from '{EXCEPTIONS_INPUT_FILE}'.")

    try:
        review_queue, summary_rows = build_review_queue_and_summary(candidates, exceptions)
    except Exception as e:
        print(f"\nCRITICAL VALIDATION FAILURE: {e}", file=sys.stderr)
        sys.exit(1)

    write_csv(REVIEW_QUEUE_OUTPUT_FILE, review_queue)
    write_csv(QUALITY_SUMMARY_OUTPUT_FILE, summary_rows)

    high_cnt = sum(1 for r in review_queue if r["review_priority"] == "HIGH")
    med_cnt = sum(1 for r in review_queue if r["review_priority"] == "MEDIUM")
    low_cnt = sum(1 for r in review_queue if r["review_priority"] == "LOW")
    st_marys_ties = sum(1 for r in review_queue if r["st_marys_cluster_flag"] == "TRUE" and r["ambiguous_tie_flag"] == "TRUE")
    dir_rev_cnt = sum(1 for r in review_queue if r["directional_reversal_flag"] == "TRUE")
    hnum_cnt = sum(1 for r in review_queue if r["house_number_changed_flag"] == "TRUE")
    range_pref_cnt = sum(1 for r in review_queue if r["unparseable_or_range_prefix_flag"] == "TRUE")
    suffix_cnt = sum(1 for r in review_queue if r["street_suffix_mismatch_flag"] == "TRUE")
    zip_cnt = sum(1 for r in review_queue if r["wrong_zip_flag"] == "TRUE")
    city_cnt = sum(1 for r in review_queue if r["city_difference_flag"] == "TRUE")
    county_conf_cnt = sum(1 for r in review_queue if r["conflicting_county_flag"] == "TRUE")
    harmless_cnt = sum(1 for r in review_queue if r["harmless_normalization_flag"] == "TRUE")

    print(f"[3/3] Wrote '{REVIEW_QUEUE_OUTPUT_FILE}' ({len(review_queue)} records) and '{QUALITY_SUMMARY_OUTPUT_FILE}' ({len(summary_rows)} metrics).")
    print("\n" + "=" * 78)
    print("BATCH 2C (PATCHED) OFFLINE GEOCODING QUALITY REVIEW SUMMARY")
    print("=" * 78)
    print(f"Total Exceptions Preserved (1:1)          : {len(review_queue)} / {len(exceptions)}")
    print(f"  - HIGH Priority                         : {high_cnt}")
    print(f"  - MEDIUM Priority                       : {med_cnt}")
    print(f"  - LOW Priority (LOW_RISK_REVIEW_ONLY)   : {low_cnt}")
    print("-" * 78)
    print("Key Risk Findings (Overlapping Diagnostic Counts):")
    print(f"  - St. Mary's Road Cluster Ties          : {st_marys_ties}")
    print(f"  - Directional Reversals (N/S, E/W)      : {dir_rev_cnt}")
    print(f"  - Genuine House Number Substitutions    : {hnum_cnt}")
    print(f"  - Unparseable Range / Prefix Addresses  : {range_pref_cnt}")
    print(f"  - Street Suffix Mismatches (DR/AVE/etc) : {suffix_cnt}")
    print(f"  - Wrong / Changed ZIP Codes (All HIGH)  : {zip_cnt}")
    print(f"  - Matched City Differences              : {city_cnt}")
    print(f"  - Conflicting County Results (All HIGH) : {county_conf_cnt}")
    print(f"  - Harmless Norm Only (LOW_RISK_REVIEW)  : {harmless_cnt}")
    print("=" * 78)


if __name__ == "__main__":
    main()
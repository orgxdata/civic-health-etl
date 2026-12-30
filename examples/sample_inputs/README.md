# Synthetic Sample Inputs (`examples/sample_inputs/`)

> **Notice:** Every record in this directory is **100% synthetic demonstration data** created solely for offline testing, CI verification, and walkthroughs. All organization names, NPIs (`9900000001`–`9900000008`), EINs (`990000101`–`990000202`), street addresses, coordinates, phone numbers (`520-555-01xx`), and URLs are fictitious. **No real organizations, facilities, individuals, or protected health information (PHI) appear in these files.**

## What This Fixture Exercises

- **14 synthetic source records** (`raw_registry_records.csv`):
  - **8 CMS NPPES Type-2 registrations**: explicit Core BH (`261QM0801X`, `101YM0800X`, `324500000X`), SDOH case management (`251B00000X`), broad/integrated 261Q FQHC (`261QF0400X`), unspecified 261Q clinic (`261Q00000X`), general medical urgent care (`261QU0200X`), and primary surgical with secondary addiction taxonomy (`261QA1903X` + `101YA0400X`).
  - **4 IRS Form 990 filings**: `F30` (Core BH), `F99` (ambiguous F-series with an intentionally truncated 8-digit EIN `99000102` to exercise DB-19 `EIN_REQUIRES_NINE_DIGITS` detection), `L20` (Housing SDOH), and `P20` (Human Services SDOH).
  - **2 Curated Seeds**: `MAT` and `Legal_Aid`, both strictly flagged `UNVERIFIED_SEED`.
- **Entity resolution & address edge cases**:
  - Multi-tenant shared building (`100 E DEMO WAY`, `STE 100` vs `STE 200` -> `shared_building_flag=TRUE`).
  - Unverified same-name NPI-to-EIN candidate match (`SAGUARO RECOVERY FOUNDATION` -> `identity_link_candidates.csv`, held without merging org IDs).
  - Practice-vs-mailing state conflict (`AZ` vs `CO`).
- **Offline geocoding & QA audit edge cases** (`census_geocode_cache.json`):
  - Clean `Exact` matches in Pima County (FIPS `04019`).
  - `Non_Exact` street suffix mismatch (`DR` -> `AVE`, `MEDIUM` priority).
  - `Tie` on the St. Mary's Road corridor (`ST_MARYS_RD_CLUSTER`, `HIGH` priority).
  - `No_Match` (`HIGH` priority).
  - Cross-county boundary conflict: configured Pima ZIP (`85653`) geocoded in Pinal County (`04021`, `HIGH` priority).

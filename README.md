# ![Civic Health ETL — Pima County registry pipeline by ORGXDATA](docs/assets/civic-health.svg)

**Two registries list the same organization name. Should the records merge?** Civic Health ETL keeps both source records and flags the possible match for review. It prepares public behavioral health and social service data for Pima County, Arizona.

**Python 3.10+** · Standard library · Offline sample included · [MIT](LICENSE)

[Quick start](#quick-start) · [Sample results](#sample-results) · [Pipeline](#pipeline) · [Data limits](#data-limits) · [Contributing](#contributing)

## Quick start

Build a proposed Notion import from [14 synthetic source records](examples/sample_inputs/README.md). This walkthrough starts with prepared inputs, runs locally, and leaves the originals unchanged. It needs no API keys or Notion connection.

Run both commands from the repository root.

```bash
python prepare_azbh_inputs.py --source-dir examples/sample_inputs --stage-dir notion_import_workspace/inputs
python build_notion_import_pack.py --input-dir notion_import_workspace/inputs
```

Open `notion_import_workspace/inputs/output/notion_complete_import/QA_report.md` to review the build. The pipeline writes local files only. You decide which records are ready for import.

## Sample results

The [identity review queue](examples/sample_inputs/identity_link_candidates.csv) pairs **Saguaro Recovery Foundation Inc** with **Saguaro Recovery Foundation**. One record has a provider identifier (NPI). The other has a tax identifier (EIN). Their names match after normalization, but the pipeline has no independent link between those IDs. It keeps both identities and marks the proposed link `UNVERIFIED`.

| What the sample checks | Result |
| --- | --- |
| Source records retained | 8 provider registrations, 4 nonprofit filings, and 2 curated leads |
| Possible identity matches held for review | 1 |
| Proposed Notion pages | 105 across 9 collections |
| Relationships awaiting resolution | 64 |
| Package validation | 12 of 12 acceptance checks and 8 of 8 negative tests passed |

These numbers describe the bundled example. The live registries change over time.

<details>
<summary><strong>Find the output you need</strong></summary>

All paths below are relative to `notion_import_workspace/inputs/output/notion_complete_import/`.

| File | Use it to |
| --- | --- |
| `run_metrics.json` | Read computed counts and verification status. |
| `field_lineage.csv` | Trace an exported property back to its source column. |
| `unmapped_field_register.csv` | Inspect fields without a destination property. |
| `relation_resolution.csv` | Identify records that must exist before linking pages. |
| `notion_import_manifest.json` | Review the collection inventory and target mappings. |
| `azbh_notion_complete_import_package.zip` | Hand the proposed import to a reviewer. |

</details>

## Pipeline

| Stage | What the script does |
| --- | --- |
| [Harvest](harvest_pima_bulk.py) | Collect CMS NPPES organization registrations, nonprofit filings from ProPublica, and curated leads. |
| [Geocode](geocode_pima_locations.py) | Submit candidate addresses to the U.S. Census Geocoder and cache the results. |
| [Audit geography](audit_geocode_results.py) | Flag ties, address changes, missing matches, and county conflicts. |
| [Classify](classify_source_relevance.py) | Use taxonomy and filing codes to identify relevant services and uncertain cases. |
| [Stage](prepare_azbh_inputs.py) | Validate input files and copy them into a separate workspace. |
| [Package](build_notion_import_pack.py) | Build CSVs, page proposals, review queues, and quality reports. |

<details>
<summary><strong>Refresh from live public sources</strong></summary>

These commands make external requests. The geocoder sends address data to the Census service. Use only public organization addresses.

Run the following in a fresh checkout from the repository root. The geocoder’s refresh flag rebuilds the location cache when address normalization changes.

```bash
python harvest_pima_bulk.py --refresh
python geocode_pima_locations.py --refresh
python audit_geocode_results.py
python classify_source_relevance.py
python prepare_azbh_inputs.py
python build_notion_import_pack.py --input-dir notion_import_workspace/inputs
```

</details>

## Data limits

A ZIP code can cross county lines. A provider’s self-reported specialty cannot confirm licensure, insurance participation, or availability. Treat geocodes as candidates and curated leads as unverified until reviewed. Keep patient records and protected health information out of this pipeline.

Run the [offline tests](tests/test_pipeline.py) from the repository root.

```bash
python -m unittest discover -s tests -v
```

[Sample inputs](examples/sample_inputs) · [Geocode review queue](examples/sample_inputs/geocode_review_queue.csv) · [Service review queue](examples/sample_inputs/service_relevance_review_queue.csv) · [CI](.github/workflows/ci.yml)

## Contributing

**Fork it and make it your own.** Adapt the pipeline to another county, explore a new public source, or improve how uncertain matches are handled. You’re welcome to take the project in a different direction, whether or not you send changes back.

**Looking for a first contribution?** Use the shared building in the sample data to write a short guide to reviewing two organizations at one address.

If you’d like to share your work, [open an issue](https://github.com/orgxdata/civic-health-etl/issues) or send a pull request. Documentation fixes, questions, and examples are welcome too.

[Fork this repository](https://github.com/orgxdata/civic-health-etl/fork) · [Contribution guide](CONTRIBUTING.md) · [Pull requests](https://github.com/orgxdata/civic-health-etl/pulls)

[MIT License](LICENSE) © 2026 Nickolas Susco II

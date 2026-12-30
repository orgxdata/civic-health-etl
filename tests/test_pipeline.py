import csv
import json
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = REPO_ROOT / "examples" / "sample_inputs"

PIPELINE_SCRIPTS = [
    "harvest_pima_bulk.py",
    "geocode_pima_locations.py",
    "audit_geocode_results.py",
    "classify_source_relevance.py",
    "prepare_azbh_inputs.py",
    "build_notion_import_pack.py",
]

sys.path.insert(0, str(REPO_ROOT))
import audit_geocode_results  # noqa: E402
import build_notion_import_pack  # noqa: E402
import classify_source_relevance  # noqa: E402
import harvest_pima_bulk  # noqa: E402


class TestPipelineCompilationAndHelpers(unittest.TestCase):
    def test_all_scripts_compile_cleanly(self):
        for script in PIPELINE_SCRIPTS:
            script_path = REPO_ROOT / script
            self.assertTrue(script_path.is_file(), f"Missing script: {script}")
            py_compile.compile(str(script_path), doraise=True)

    def test_address_standardization_preserves_units(self):
        street, unit = harvest_pima_bulk.parse_and_standardize_address(
            "100 East Demo Boulevard", "Suite 200B"
        )
        self.assertEqual(street, "100 E DEMO BLVD")
        self.assertEqual(unit, "STE 200B")

    def test_zip_alone_never_establishes_pima_confirmed(self):
        geo = harvest_pima_bulk.evaluate_location_geography(
            states_set={"AZ"},
            cities_set={"TUCSON"},
            zip_code="85719",
            has_physical_address=True,
            lookup_entry=None,
        )
        self.assertEqual(geo["provisional_pima_zip_indicator"], "TRUE")
        self.assertEqual(geo["county_verification_status"], "UNVERIFIED_PROVISIONAL_PIMA_ZIP")
        self.assertNotEqual(geo["county_verification_status"], "PIMA_CONFIRMED")

        confirmed = harvest_pima_bulk.evaluate_location_geography(
            states_set={"AZ"},
            cities_set={"TUCSON"},
            zip_code="85719",
            has_physical_address=True,
            lookup_entry={
                "county_fips": "04019",
                "county_name": "PIMA",
                "evidence_source": "ASSESSOR_PARCEL_GIS",
                "verified_date": "2026-01-15",
                "matching_confidence": "PARCEL",
                "lookup_conflict": False,
            },
        )
        self.assertEqual(confirmed["county_verification_status"], "PIMA_CONFIRMED")

    def test_street_decomposition_detects_ranges_and_suffixes(self):
        parsed = audit_geocode_results.decompose_street("1200-1204 N SAMPLE DRIVE")
        self.assertEqual(parsed["house_num"], "1200-1204")
        self.assertEqual(parsed["house_num_kind"], "RANGE_OR_COMPLEX")
        self.assertEqual(parsed["pre_dir"], "N")
        self.assertEqual(parsed["suffix_tokens"], ["DR"])

    def test_url_validator_rejects_markdown_escapes_and_http(self):
        self.assertEqual(
            build_notion_import_pack.validate_and_clean_https_url("https://example.org/test"),
            "https://example.org/test",
        )
        self.assertEqual(build_notion_import_pack.validate_and_clean_https_url(""), "")
        with self.assertRaises(ValueError):
            build_notion_import_pack.validate_and_clean_https_url("http://insecure.example.org")
        with self.assertRaises(ValueError):
            build_notion_import_pack.validate_and_clean_https_url(
                "https://example.org/\\[broken\\]"
            )


class TestEndToEndOfflinePipeline(unittest.TestCase):
    def test_full_offline_pipeline_on_synthetic_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp) / "run"
            work_dir.mkdir(parents=True, exist_ok=True)

            # Seed only raw_registry_records.csv and census_geocode_cache.json
            shutil.copy2(SAMPLE_DIR / "raw_registry_records.csv", work_dir / "raw_registry_records.csv")
            shutil.copy2(SAMPLE_DIR / "census_geocode_cache.json", work_dir / "census_geocode_cache.json")

            # Stage 1 + 2A: Offline entity resolution & geographic prep
            r1 = subprocess.run(
                [sys.executable, str(REPO_ROOT / "harvest_pima_bulk.py")],
                cwd=work_dir,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r1.returncode, 0, f"harvest failed:\n{r1.stdout}\n{r1.stderr}")

            with (work_dir / "sites.csv").open("r", encoding="utf-8-sig", newline="") as f:
                sites = list(csv.DictReader(f))
            self.assertEqual(len(sites), 10)
            shared_sites = [s for s in sites if s["shared_building_flag"] == "TRUE"]
            self.assertEqual(len(shared_sites), 2)

            with (work_dir / "identity_link_candidates.csv").open("r", encoding="utf-8-sig", newline="") as f:
                links = list(csv.DictReader(f))
            self.assertGreaterEqual(len(links), 1)
            self.assertTrue(all(lnk["verification_status"] == "UNVERIFIED" for lnk in links))

            # Stage 2B: Offline geocode evaluation using cached synthetic responses
            r2 = subprocess.run(
                [sys.executable, str(REPO_ROOT / "geocode_pima_locations.py")],
                cwd=work_dir,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r2.returncode, 0, f"geocode failed:\n{r2.stdout}\n{r2.stderr}")

            # Stage 2C: Offline geocode quality audit
            r3 = subprocess.run(
                [sys.executable, str(REPO_ROOT / "audit_geocode_results.py")],
                cwd=work_dir,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r3.returncode, 0, f"audit failed:\n{r3.stdout}\n{r3.stderr}")

            with (work_dir / "geocode_review_queue.csv").open("r", encoding="utf-8-sig", newline="") as f:
                geo_rev = list(csv.DictReader(f))
            self.assertEqual(len(geo_rev), 4)
            self.assertTrue(any(r["st_marys_cluster_flag"] == "TRUE" and r["review_priority"] == "HIGH" for r in geo_rev))
            self.assertTrue(any(r["street_suffix_mismatch_flag"] == "TRUE" and r["review_priority"] == "MEDIUM" for r in geo_rev))
            self.assertTrue(any(r["conflicting_county_flag"] == "TRUE" and r["review_priority"] == "HIGH" for r in geo_rev))

            # Stage 3A: Offline service relevance classification
            r4 = subprocess.run(
                [sys.executable, str(REPO_ROOT / "classify_source_relevance.py")],
                cwd=work_dir,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r4.returncode, 0, f"classify failed:\n{r4.stdout}\n{r4.stderr}")

            with (work_dir / "service_relevance_candidates.csv").open("r", encoding="utf-8-sig", newline="") as f:
                rel_cands = list(csv.DictReader(f))
            self.assertEqual(len(rel_cands), 14)
            observed_classes = {r["candidate_relevance_class"] for r in rel_cands}
            self.assertEqual(observed_classes, classify_source_relevance.ALLOWED_CLASSES)

            # Stage 4: Input validation & staging (prepare_azbh_inputs.py)
            stage_dir = Path(tmp) / "staged_inputs"
            r5 = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "prepare_azbh_inputs.py"),
                    "--source-dir",
                    str(work_dir),
                    "--stage-dir",
                    str(stage_dir),
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r5.returncode, 0, f"prepare failed:\n{r5.stdout}\n{r5.stderr}")
            self.assertTrue((stage_dir / "source_file_discovery.csv").is_file())

            # Stage 5: Notion import package builder (12 acceptance checks + 8 negative tests)
            env = os.environ.copy()
            env["AZBH_NOTION_URI_DB02"] = "collection://test-custom-db02-uri"
            r6 = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "build_notion_import_pack.py"),
                    "--input-dir",
                    str(stage_dir),
                ],
                cwd=REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r6.returncode, 0, f"pack build failed:\n{r6.stdout}\n{r6.stderr}")

            out_dir = stage_dir / "output" / "notion_complete_import"
            metrics_path = out_dir / "run_metrics.json"
            self.assertTrue(metrics_path.is_file())
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
            self.assertTrue(metrics["all_acceptance_checks_passed"])
            self.assertEqual(len(metrics["negative_test_results"]), 8)
            self.assertTrue(all(t["status"] == "PASS" for t in metrics["negative_test_results"]))
            self.assertEqual(metrics["validation_errors"], [])

            # Verify custom env URI override was respected in manifest
            manifest = json.loads((out_dir / "notion_import_manifest.json").read_text(encoding="utf-8"))
            db02_entry = next(
                item for item in manifest["targeted_collection_imports"] if item["database_code"] == "DB-02"
            )
            self.assertEqual(db02_entry["collection_uri"], "collection://test-custom-db02-uri")

            # Verify truncated 8-digit EIN triggered DB-19 issue and was excluded from DB-02 EIN column
            with (out_dir / "db19_data_quality_issues.csv").open("r", encoding="utf-8-sig", newline="") as f:
                db19_rows = list(csv.DictReader(f))
            self.assertTrue(
                any(r["Detection Rule / Check ID"] == "EIN_REQUIRES_NINE_DIGITS" for r in db19_rows)
            )

            # Verify generated ZIP archive is valid and contains QA_report.md
            zip_path = out_dir / "azbh_notion_complete_import_package.zip"
            self.assertTrue(zip_path.is_file())
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("notion_complete_import/QA_report.md", names)
                self.assertIn("notion_complete_import/notion_import_manifest.json", names)

    def test_prepare_and_build_directly_from_committed_sample_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            stage_dir = Path(tmp) / "sample_stage"
            r_prep = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "prepare_azbh_inputs.py"),
                    "--source-dir",
                    str(SAMPLE_DIR),
                    "--stage-dir",
                    str(stage_dir),
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r_prep.returncode, 0, f"prepare on sample_inputs failed:\n{r_prep.stdout}\n{r_prep.stderr}")

            r_build = subprocess.run(
                [
                    sys.executable,
                    str(REPO_ROOT / "build_notion_import_pack.py"),
                    "--input-dir",
                    str(stage_dir),
                ],
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(r_build.returncode, 0, f"build on sample_inputs failed:\n{r_build.stdout}\n{r_build.stderr}")


if __name__ == "__main__":
    unittest.main()

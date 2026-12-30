#!/usr/bin/env python3
"""Prepare a clean, immutable-source input workspace for AZBH Notion packaging.

Searches local CSV generations and local ZIP bundles, validates the source
contracts, and copies only selected inputs to the staging directory (default:
notion_import_workspace/inputs). Original files remain untouched.
Python standard library only.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import re
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
DEFAULT_STAGE = ROOT / "notion_import_workspace" / "inputs"
EXCLUDE = {
    "notion_import_workspace",
    "notion_complete_import",
    "__pycache__",
    ".git",
    ".venv",
    "venv",
    "tests",
    "examples",
    "output",
}


def make_validator():
    target = ROOT / "build_notion_import_pack.py"
    if not target.exists():
        raise RuntimeError(f"Missing generator: {target}")
    spec = importlib.util.spec_from_file_location("azbh_import_generator", target)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def csv_details(data: bytes, name: str, module, strict_snapshot: bool = False):
    with io.StringIO(data.decode("utf-8-sig"), newline="") as f:
        reader = csv.DictReader(f)
        headers = [h.strip() for h in (reader.fieldnames or [])]
        rows = [
            {k.strip(): (v if v is not None else "") for k, v in r.items() if k is not None}
            for r in reader
        ]
    return headers, len(rows), module.validate_dataset_dict(
        name, headers, rows, strict_snapshot=strict_snapshot
    )


def scan(
    source_dir: Path = ROOT,
    stage_dir: Path = DEFAULT_STAGE,
    strict_snapshot: bool = False,
) -> int:
    source_dir = source_dir.resolve()
    stage_dir = stage_dir.resolve()
    module = make_validator()
    datafiles = []
    archives = []

    # When scanning a user-specified source directory (e.g. examples/sample_inputs),
    # do not exclude that directory itself by name.
    exclude_names = set(EXCLUDE)
    if source_dir != ROOT:
        exclude_names.discard("examples")
        exclude_names.discard("tests")

    for directory, dirs, files in os.walk(source_dir):
        dirs[:] = sorted(d for d in dirs if d not in exclude_names)
        for filename in sorted(files):
            p = Path(directory) / filename
            if p.is_file() and p.suffix.lower() == ".csv":
                datafiles.append(p)
            elif p.is_file() and p.suffix.lower() == ".zip":
                archives.append(p)

    selected = {}
    records = []
    errors = []
    for target in sorted(module.EXPECTED_DATASET_SPECS):
        stem = re.escape(Path(target).stem)
        pattern = re.compile(r"^" + stem + r"(?:\s*\((\d+)\))?\.csv$", re.I)
        candidates = []
        for p in datafiles:
            match = pattern.fullmatch(p.name)
            if not match:
                continue
            try:
                blob = p.read_bytes()
                headers, n, validation = csv_details(
                    blob, target, module, strict_snapshot=strict_snapshot
                )
                candidates.append(
                    {
                        "label": str(p.relative_to(source_dir)),
                        "bytes": blob,
                        "headers": len(headers),
                        "rows": n,
                        "rank": int(match.group(1) or 0),
                        "origin": "CSV",
                        "sha256": digest(blob),
                        "errors": validation,
                    }
                )
            except Exception as e:
                candidates.append(
                    {
                        "label": str(p.relative_to(source_dir)),
                        "errors": [str(e)],
                        "headers": 0,
                        "rows": 0,
                        "rank": -1,
                        "origin": "CSV",
                        "sha256": "",
                    }
                )

        # Archived versions are a fallback for required patched outputs that
        # are not present as valid loose CSV files. Never auto-extract whole ZIPs.
        if not any(not c["errors"] for c in candidates):
            for archive in archives:
                try:
                    with zipfile.ZipFile(archive) as z:
                        for item in sorted(z.infolist(), key=lambda x: x.filename):
                            if item.is_dir() or Path(item.filename).name.lower() != target.lower():
                                continue
                            if item.file_size > 100_000_000:
                                continue
                            blob = z.read(item)
                            headers, n, validation = csv_details(
                                blob, target, module, strict_snapshot=strict_snapshot
                            )
                            candidates.append(
                                {
                                    "label": f"{archive.relative_to(source_dir)}!/{item.filename}",
                                    "bytes": blob,
                                    "headers": len(headers),
                                    "rows": n,
                                    "rank": 0,
                                    "origin": "ZIP",
                                    "sha256": digest(blob),
                                    "errors": validation,
                                }
                            )
                except (zipfile.BadZipFile, OSError, UnicodeError):
                    continue

        valid = [c for c in candidates if not c["errors"]]
        if not valid:
            errors.append(
                f"{target}: no valid version available; candidates: "
                + "; ".join(
                    c["label"] + " (" + ", ".join(c["errors"][:2]) + ")" for c in candidates
                )
            )
            continue

        # Prefer retained field breadth, latest known numbered generation,
        # and the more complete QA summary where a fixed count is unspecified.
        valid.sort(
            key=lambda c: (
                c["headers"],
                c["rows"]
                if (not strict_snapshot or module.EXPECTED_DATASET_SPECS[target]["expected_count"] is None)
                else 0,
                c["rank"],
                c["label"],
            ),
            reverse=True,
        )
        winner = valid[0]
        selected[target] = winner
        for c in candidates:
            records.append(
                {
                    "target_dataset": target,
                    "candidate_path": c["label"],
                    "status": "SELECTED"
                    if c is winner
                    else ("VALID_ALTERNATE" if not c["errors"] else "REJECTED"),
                    "row_count": c["rows"],
                    "column_count": c["headers"],
                    "sha256": c["sha256"],
                    "source_kind": c["origin"],
                    "diagnostics": "; ".join(c["errors"]),
                }
            )

    if errors:
        raise RuntimeError("\n".join(errors))

    stage_dir.mkdir(parents=True, exist_ok=True)
    # Only selected inputs change in the generated workspace; user source files
    # are never moved or overwritten.
    for target, candidate in selected.items():
        dest = stage_dir / target
        if not dest.exists() or digest(dest.read_bytes()) != candidate["sha256"]:
            dest.write_bytes(candidate["bytes"])

    discovery = stage_dir / "source_file_discovery.csv"
    with discovery.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "target_dataset",
                "candidate_path",
                "status",
                "row_count",
                "column_count",
                "sha256",
                "source_kind",
                "diagnostics",
            ],
        )
        w.writeheader()
        w.writerows(sorted(records, key=lambda r: (r["target_dataset"], r["candidate_path"])))

    print(f"Prepared {len(selected)} validated input datasets in: {stage_dir}")
    print("Input selection:")
    for target, candidate in sorted(selected.items()):
        print(f'  {target:<39} {candidate["rows"]:>6} rows <- {candidate["label"]}')
    print("Original project source files were not modified.")
    return 0


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Validate and stage pipeline CSVs into an isolated workspace for Notion import packaging."
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=ROOT,
        help="Directory to scan for pipeline CSVs/ZIPs (default: repository root).",
    )
    parser.add_argument(
        "--stage-dir",
        type=Path,
        default=DEFAULT_STAGE,
        help="Isolated output directory for validated inputs (default: notion_import_workspace/inputs).",
    )
    parser.add_argument(
        "--strict-snapshot",
        action="store_true",
        help="Enforce exact historical Pima County reference snapshot counts and relevance distributions.",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    try:
        args = parse_args()
        sys.exit(
            scan(
                source_dir=args.source_dir,
                stage_dir=args.stage_dir,
                strict_snapshot=args.strict_snapshot,
            )
        )
    except Exception as exc:
        print(f"INPUT PREPARATION FAILED: {exc}", file=sys.stderr)
        sys.exit(1)

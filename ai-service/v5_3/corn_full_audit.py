"""Full Corn source quality audit for V5.3, not training approval.

Downloads the immutable published archive once, checks its SHA-256, and
audits every eligible original image in the three supported disease classes.
Writes only manifests and statistics; source images are not committed.
"""
import collections
import hashlib
import json
import tempfile
import zipfile
from pathlib import Path

import requests
import corn_remote_inventory as remote
import corn_candidate_extract as pilot

EXPECTED = {"Corn___Common_rust": 129, "Corn___Gray_leaf_spot": 1497,
            "Corn___healthy": 1038}

def download(path):
    digest = hashlib.sha256()
    size = 0
    with requests.get(remote.URL, stream=True, timeout=(30, 120),
                      headers={"Accept-Encoding": "identity",
                               "User-Agent": "AgroVision academic dataset audit"}) as response:
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError("Full archive response must be HTTP 200")
        with path.open("wb") as output:
            for chunk in response.iter_content(4 * 1024**2):
                if not chunk:
                    continue
                size += len(chunk)
                if size > remote.SIZE:
                    raise ValueError("Archive exceeds expected size")
                output.write(chunk)
                digest.update(chunk)
    if size != remote.SIZE or digest.hexdigest() != remote.PUBLISHED_SHA:
        raise ValueError("Published archive size or SHA-256 mismatch")
    return digest.hexdigest()

def main():
    rows, errors = [], []
    report = {"status": "blocked", "approved_for_training": False,
              "full_sha_verified": False, "old_dataset_overlap_checked": False,
              "capture_groups_verified": False, "expert_labels_verified": False,
              "expected_by_class": EXPECTED}
    try:
        with tempfile.TemporaryDirectory(prefix="v53-corn-") as directory:
            archive_path = Path(directory) / "source.zip"
            report["archive_sha256"] = download(archive_path)
            report["full_sha_verified"] = True
            print("CORN_ARCHIVE_SHA_VERIFIED", report["archive_sha256"], flush=True)
            with zipfile.ZipFile(archive_path) as archive:
                selected = [(pilot.label_for(info), info) for info in archive.infolist()]
                selected = [(label, info) for label, info in selected if label is not None]
                counts = dict(collections.Counter(label for label, _ in selected))
                report["available_by_class"] = counts
                if counts != EXPECTED:
                    raise ValueError("Class counts differ from reviewed inventory")
                if len({info.filename for _, info in selected}) != len(selected):
                    raise ValueError("Duplicate member names")
                for index, (label, info) in enumerate(selected, 1):
                    try:
                        if not 0 < info.file_size <= remote.MAX_SAMPLE_BYTES:
                            raise ValueError("Member size outside safe limit")
                        rows.append(pilot.decode(archive, info, label))
                    except (ValueError, OSError, zipfile.BadZipFile) as error:
                        errors.append({"member": info.filename, "error": str(error)})
                    if index % 250 == 0:
                        print("CORN_AUDIT_PROGRESS", index, len(selected), flush=True)
        report["duplicate_groups"] = pilot.group_duplicates(rows)
        report["status"] = "audit_complete" if not errors else "audit_complete_with_exclusions"
    except Exception as error:
        report["fatal_error"] = f"{type(error).__name__}: {error}"
    report["decoded_by_class"] = dict(collections.Counter(row["label"] for row in rows))
    report["retained_by_class"] = dict(collections.Counter(
        row["label"] for row in rows if row.get("retained_for_review")))
    report["cross_label_conflict_images"] = sum(
        row.get("cross_label_conflict", False) for row in rows)
    report["errors"] = errors
    report["limitations"] = ("Source-label audit only. Near-duplicate hashing is heuristic. "
                             "Old training/test overlap and capture groups are not verified. "
                             "No training or deployment.")
    Path("corn_full_manifest.json").write_text(json.dumps(rows, indent=2))
    Path("corn_full_report.json").write_text(json.dumps(report, indent=2))
    print("CORN_FULL_AUDIT", json.dumps(report), flush=True)
    if report["status"] == "blocked":
        raise RuntimeError("Full Corn audit blocked")

if __name__ == "__main__":
    main()

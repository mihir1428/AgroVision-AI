"""V5.3 candidate preflight against reconstructed V5 replay data.

Run in a Drive-mounted Colab environment. This produces a crop-only review
manifest; it never authorizes training, claims independent field tests, or
changes model weights. Existing test images remain excluded from adaptation.
"""
import argparse
import collections
import hashlib
import json
import sys
import zipfile
from pathlib import Path

from PIL import Image, ImageOps

SERVICE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVICE / "v5_1"))
from prepare_replay import reconstruct, read_csv
from quality_audit import dhash

def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def atomic_json(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2))
    temp.replace(path)

def canonical_banana_hash(value):
    # V5.3 Banana quality_inventory stores the first comparison as bit 0;
    # V5/V5.1 and Corn store it as bit 63.
    return int(f"{int(value, 16):064b}"[::-1], 2)

def old_references(drive, work):
    audit = reconstruct(drive, work)
    known = read_csv(audit / "manifest.csv")
    unknown = read_csv(audit / "unknown.csv")
    classes = json.loads((audit / "classes.json").read_text())
    signature = hashlib.sha256(json.dumps({
        "rows": sorted((r["split"], r["class"], r["sha256"])
                       for r in known + unknown),
        "classes": classes, "batch": 32, "epochs": 20, "fine_epochs": 15,
        "crop_backbone": "large", "code": digest(SERVICE / "v5/train.py")
    }, sort_keys=True).encode()).hexdigest()
    old = drive / "AgroVision_V5/candidate"
    if signature != (old / "training_signature.txt").read_text().strip():
        raise ValueError("V5 training signature mismatch")
    rows = known + unknown + read_csv(audit / "field_test.csv") + read_csv(audit / "new_source_test.csv")
    exact, perceptual = set(), set()
    for i, row in enumerate(rows, 1):
        path = Path(row["path"])
        if digest(path) != row["sha256"]:
            raise ValueError("Old replay image hash mismatch")
        if row["sha256"] not in exact:
            with Image.open(path) as image:
                perceptual.add(dhash(ImageOps.exif_transpose(image).convert("RGB")))
        exact.add(row["sha256"])
        if i % 2000 == 0:
            print("OLD_REPLAY_AUDIT", i, len(rows), flush=True)
    for name in ("original_test", "plantdoc_regression", "new_source_holdout"):
        for row in json.loads((old / (name + "_predictions_v5.json")).read_text()):
            exact.add(row["sha256"])
    replay = drive / "AgroVision_V5_1"
    replay_report = json.loads((replay / "replay_preparation_report.json").read_text())
    new = json.loads((replay / "new_source_split_manifest.json").read_text())
    if not replay_report["old_training_signature_match"] or len(new) != replay_report["new_total"]:
        raise ValueError("V5.1 replay manifest mismatch")
    for row in new:
        exact.add(row["sha256"])
        perceptual.add(int(row["dhash"], 16))
    # Include every saved V5.2 validation/test SHA as additional exclusions.
    validation = drive / "AgroVision_V5_2/final_validation"
    for name in ("original_test", "extra_regression", "plantdoc_regression",
                 "new_disease_test", "validation_old", "validation_new"):
        data = json.loads((validation / (name + "_predictions.json")).read_text())
        for key in ("baseline", "candidate"):
            for row in data[key]:
                exact.add(row["sha256"])
    return exact, perceptual, signature

def candidates(banana_zip, corn_manifest, corn_report):
    report = json.loads(corn_report.read_text())
    if not report.get("full_sha_verified") or report.get("status") not in (
            "audit_complete", "audit_complete_with_exclusions"):
        raise ValueError("Full Corn source audit has not passed")
    with zipfile.ZipFile(banana_zip) as archive:
        banana = json.loads(archive.read("banana_candidate_manifest.json"))["rows"]
        b_report = json.loads(archive.read("banana_quality_report.json"))
    if b_report["decoded"] != len(banana):
        raise ValueError("Banana manifest row count mismatch")
    corn = json.loads(corn_manifest.read_text())
    if len(corn) != sum(report["decoded_by_class"].values()):
        raise ValueError("Corn manifest row count mismatch")
    result = []
    for row in banana:
        result.append(dict(row, crop="Banana", source="banana_58smbhdgx9_v1",
                           member=row["path"], source_group="banana:"+str(row["group"]),
                           canonical_hash=canonical_banana_hash(row["dhash"])))
    for row in corn:
        if row["label"] not in {"Corn___Common_rust", "Corn___Gray_leaf_spot", "Corn___healthy"}:
            raise ValueError("Unexpected Corn disease label")
        result.append(dict(row, crop="Corn", source="corn_vy629dngm8_v1",
                           source_group="corn:"+str(row["duplicate_group"]),
                           canonical_hash=int(row["dhash"], 16)))
    return result

def screen(rows, exact, perceptual):
    # If any member of a source duplicate group overlaps old data, quarantine
    # the entire group, not just the chosen representative.
    groups = collections.defaultdict(list)
    for row in rows:
        groups[row["source_group"]].append(row)
    excluded = collections.Counter()
    candidates = []
    for group, members in groups.items():
        reason = None
        if any(r["cross_label_conflict"] for r in members):
            reason = "source_label_conflict"
        elif any(r["sha256"] in exact for r in members):
            reason = "old_exact"
        elif any((r["canonical_hash"] ^ h).bit_count() <= 4
                 for r in members for h in perceptual):
            reason = "old_near"
        if reason:
            excluded[reason] += len(members)
            continue
        candidates.append(min(members, key=lambda r: (
            -r["width"]*r["height"], r["sha256"], r["member"])))
        excluded["within_source_group"] += len(members)-1
    # Cross-source conflict screening at crop level, using every surviving
    # original group member rather than only representatives.
    corn = [r for r in rows if r["crop"] == "Corn"]
    banana = [r for r in rows if r["crop"] == "Banana"]
    conflicts = set()
    for a in corn:
        for b in banana:
            if (a["sha256"] == b["sha256"] or
                    (a["canonical_hash"] ^ b["canonical_hash"]).bit_count() <= 4):
                conflicts.update((a["source_group"], b["source_group"]))
    retained = []
    for row in candidates:
        if row["source_group"] in conflicts:
            excluded["cross_crop_near_group"] += 1
            continue
        retained.append({k: row[k] for k in (
            "crop", "source", "member", "source_group", "sha256", "dhash",
            "width", "height", "label")})
        retained[-1]["canonical_dhash"] = f"{row['canonical_hash']:016x}"
    return retained, dict(excluded)

def main():
    parser = argparse.ArgumentParser()
    for name in ("drive", "work", "banana_zip", "corn_manifest", "corn_report", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    report = {"status": "blocked", "approved_for_training": False,
              "expert_labels_verified": False, "capture_groups_verified": False,
              "production_ready": False}
    try:
        rows = candidates(args.banana_zip, args.corn_manifest, args.corn_report)
        exact, perceptual, signature = old_references(args.drive, args.work)
        retained, excluded = screen(rows, exact, perceptual)
        report.update(status="review_ready", old_training_signature_match=True,
                      old_training_signature=signature, old_exact_hashes=len(exact),
                      old_perceptual_hashes=len(perceptual), source_rows=len(rows),
                      retained_by_crop=dict(collections.Counter(r["crop"] for r in retained)),
                      excluded=excluded)
        atomic_json(args.out / "candidate_review_manifest.json", retained)
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
    report["limitations"] = ("Crop-only candidates; source taxonomy, capture groups, "
                             "and expert review remain unverified. Perceptual hashing "
                             "does not prove field independence. No training split created.")
    atomic_json(args.out / "preflight_report.json", report)
    print("V53_PREFLIGHT", json.dumps(report), flush=True)
    if report["status"] != "review_ready":
        raise RuntimeError("Dataset preflight blocked")

if __name__ == "__main__":
    main()

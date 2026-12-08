"""Reproducible bounded Corn pilot audit; never approves training.

Source DOI: 10.17632/vy629dngm8.1. Existing supported labels only.
The audit records original byte hashes and perceptual hashes, not training splits.
"""
import collections
import hashlib
import io
import json
import zipfile
from pathlib import Path

import requests
from PIL import Image, ImageOps
import corn_remote_inventory as remote

LABELS = {
    "Common_rust": "Corn___Common_rust",
    "Gray_leaf_spot": "Corn___Gray_leaf_spot",
    "Healthy": "Corn___healthy",
}
SEED = "agrovision-v53-corn-pilot-1"
PER_CLASS = 32
BUDGET = 256 * 1024**2

def label_for(info):
    p = Path(info.filename)
    if p.is_absolute() or ".." in p.parts or "\\" in info.filename:
        raise ValueError("Unsafe ZIP path")
    if info.is_dir() or p.suffix.lower() not in remote.IMAGE_SUFFIXES:
        return None
    if any("augment" in x.casefold() for x in p.parts):
        return None
    return LABELS.get(p.parent.name)

def choose(archive):
    groups = collections.defaultdict(list)
    for info in archive.infolist():
        label = label_for(info)
        if label and 0 < info.file_size <= remote.MAX_SAMPLE_BYTES:
            groups[label].append(info)
    chosen = []
    for label in LABELS.values():
        ordered = sorted(groups[label], key=lambda i: hashlib.sha256(
            (SEED + i.filename).encode()).hexdigest())
        chosen.extend((label, i) for i in ordered[:PER_CLASS])
    return sorted(chosen, key=lambda x: x[1].header_offset), {
        label: len(groups[label]) for label in LABELS.values()}

def decode(archive, info, label):
    with archive.open(info) as stream:
        raw = stream.read(remote.MAX_SAMPLE_BYTES + 1)
    if len(raw) != info.file_size:
        raise ValueError("Unexpected ZIP member length")
    sha = hashlib.sha256(raw).hexdigest()
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in {"JPEG", "PNG", "WEBP", "BMP"}:
            raise ValueError("Unsupported decoded format")
        w, h = im.size
        if min(w, h) < 64 or w*h > remote.MAX_SAMPLE_PIXELS:
            raise ValueError("Image dimensions outside pilot limits")
        im.verify()
    with Image.open(io.BytesIO(raw)) as im:
        im.load()
        image = ImageOps.exif_transpose(im).convert("RGB")
        sample = image.resize((64,64))
        if all(b-a <= 2 for a,b in sample.getextrema()):
            raise ValueError("Near-uniform image")
        small = image.convert("L").resize((9,8), Image.Resampling.LANCZOS)
        pixels = list(small.getdata())
        dhash = 0
        for y in range(8):
            for x in range(8):
                dhash = (dhash << 1) | int(pixels[y*9+x] > pixels[y*9+x+1])
    return {"source_doi": "10.17632/vy629dngm8.1", "member": info.filename,
            "label": label, "sha256": sha, "dhash": f"{dhash:016x}",
            "width": w, "height": h, "bytes": len(raw),
            "zip_crc_verified": True}

def group_duplicates(rows):
    parent = list(range(len(rows)))
    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i, a in enumerate(rows):
        for j in range(i):
            b = rows[j]
            if a["sha256"] == b["sha256"] or (
                int(a["dhash"],16)^int(b["dhash"],16)).bit_count() <= 4:
                parent[root(i)] = root(j)
    groups = collections.defaultdict(list)
    for i in range(len(rows)):
        groups[root(i)].append(i)
    for k, ids in groups.items():
        conflict = len({rows[i]["label"] for i in ids}) > 1
        representative = min(ids, key=lambda i: rows[i]["member"])
        for i in ids:
            rows[i].update(duplicate_group=k, group_size=len(ids),
                           cross_label_conflict=conflict,
                           retained_for_review=(not conflict and i == representative))
    return len(groups)

def main():
    remote.BUDGET = BUDGET
    rows, errors = [], []
    report = {"approved_for_training": False, "full_sha_verified": False,
              "old_dataset_overlap_checked": False, "capture_groups_verified": False,
              "per_class_requested": PER_CLASS, "range_budget_bytes": BUDGET,
              "selection_seed": SEED, "status": "blocked"}
    session = requests.Session()
    session.headers["User-Agent"] = "AgroVision academic Corn pilot"
    reader = remote.RangeReader(session)
    try:
        with zipfile.ZipFile(reader) as archive:
            selected, available = choose(archive)
            report["available_eligible"] = available
            report["selected"] = len(selected)
            if any(n < PER_CLASS for n in available.values()):
                raise ValueError("Insufficient candidates in one supported class")
            for label, info in selected:
                try:
                    rows.append(decode(archive,info,label))
                except (ValueError, OSError, zipfile.BadZipFile) as e:
                    errors.append({"member":info.filename,"error":str(e)})
        report["status"] = "pilot_complete" if not errors else "pilot_partial"
    except Exception as e:
        report["fatal_error"] = f"{type(e).__name__}: {e}"
    report["duplicate_groups"] = group_duplicates(rows)
    report["decoded_by_class"] = dict(collections.Counter(r["label"] for r in rows))
    report["retained_by_class"] = dict(collections.Counter(r["label"] for r in rows if r["retained_for_review"]))
    report["cross_label_conflict_images"] = sum(r["cross_label_conflict"] for r in rows)
    report["errors"] = errors
    report["transferred_bytes"] = reader.transferred
    report["limitations"] = "Pilot only. dHash grouping is heuristic; expert labels, capture groups and old train/test overlap must be reviewed. No training or deployment."
    Path("corn_pilot_manifest.json").write_text(json.dumps(rows,indent=2))
    Path("corn_pilot_report.json").write_text(json.dumps(report,indent=2))
    print("CORN_PILOT",json.dumps(report),flush=True)
    if report["status"] != "pilot_complete":
        raise RuntimeError("Pilot incomplete; review report before proceeding")

if __name__ == "__main__":
    main()

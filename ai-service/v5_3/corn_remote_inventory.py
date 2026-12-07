"""Inventory a large Corn ZIP and verify representative image members via HTTP ranges.
Only a few bounded sample images are read. No full archive download, extraction,
dataset promotion, or training approval is performed.
"""
import collections
import hashlib
import io
import json
import zipfile
from pathlib import Path

import requests
from PIL import Image

URL = "https://data.mendeley.com/public-files/datasets/vy629dngm8/files/e086f779-470a-4c7c-ba81-97734e9f8dd6/file_downloaded"
SIZE = 4599036050
PUBLISHED_SHA = "575628df92e69c169fa82c8506253d7d5886a8931605bf765f0e2577022dc479"
BLOCK = 1024 * 1024
BUDGET = 128 * BLOCK
MAX_SAMPLE_BYTES = 16 * 1024 * 1024
MAX_SAMPLE_PIXELS = 40000000
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


class RangeReader(io.RawIOBase):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.pos = 0
        self.transferred = 0
        self.cache = collections.OrderedDict()
        self.etag = None

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        new = offset if whence == 0 else self.pos + offset if whence == 1 else SIZE + offset if whence == 2 else -1
        if new < 0:
            raise ValueError("Invalid seek")
        self.pos = new
        return self.pos

    def block(self, index):
        if index in self.cache:
            self.cache.move_to_end(index)
            return self.cache[index]
        start = index * BLOCK
        end = min(SIZE - 1, start + BLOCK - 1)
        length = end - start + 1
        if length <= 0:
            return b""
        if self.transferred + length > BUDGET:
            raise RuntimeError("Range transfer budget exceeded")
        headers = {"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"}
        if self.etag:
            headers["If-Range"] = self.etag
        with self.session.get(URL, headers=headers, stream=True, timeout=(30, 90)) as response:
            expected = f"bytes {start}-{end}/{SIZE}"
            if response.status_code != 206 or response.headers.get("Content-Range") != expected:
                raise RuntimeError(
                    f"Required byte range unavailable: HTTP {response.status_code}, "
                    f"Content-Range {response.headers.get('Content-Range')}"
                )
            tag = response.headers.get("ETag")
            if self.etag and tag != self.etag:
                raise RuntimeError("Remote object changed during range reads")
            if tag and not tag.startswith("W/"):
                self.etag = tag
            data = response.raw.read(length + 1)
            if len(data) != length:
                raise RuntimeError("Incomplete or oversized range response")
        self.transferred += len(data)
        self.cache[index] = data
        if len(self.cache) > 16:
            self.cache.popitem(last=False)
        return data

    def read(self, n=-1):
        n = max(0, min(SIZE - self.pos, n if n >= 0 else SIZE - self.pos))
        if n > BUDGET:
            raise RuntimeError("Unbounded read refused")
        parts = []
        while n:
            offset = self.pos % BLOCK
            chunk = self.block(self.pos // BLOCK)[offset:offset + n]
            if not chunk:
                raise EOFError("Unexpected remote EOF")
            parts.append(chunk)
            self.pos += len(chunk)
            n -= len(chunk)
        return b"".join(parts)


def verify_member(archive, info):
    if info.file_size <= 0 or info.file_size > MAX_SAMPLE_BYTES:
        raise ValueError(f"Sample size outside safe limit: {info.file_size}")
    with archive.open(info, "r") as stream:
        data = stream.read(MAX_SAMPLE_BYTES + 1)
    if len(data) != info.file_size:
        raise ValueError(f"Unexpected uncompressed size: {len(data)} != {info.file_size}")
    # Reading the complete ZIP member also makes zipfile verify its CRC-32.
    with Image.open(io.BytesIO(data)) as image:
        image_format = image.format
        width, height = image.size
        if image_format not in {"JPEG", "PNG", "WEBP", "BMP"}:
            raise ValueError(f"Unsupported decoded image format: {image_format}")
        if width <= 0 or height <= 0 or width * height > MAX_SAMPLE_PIXELS:
            raise ValueError(f"Image dimensions outside safe limit: {width}x{height}")
        image.verify()
    # Force a real pixel decode after structural verification.
    with Image.open(io.BytesIO(data)) as image:
        image.load()
    return {
        "name": info.filename,
        "bytes": info.file_size,
        "compressed_bytes": info.compress_size,
        "format": image_format,
        "width": width,
        "height": height,
        "sha256": hashlib.sha256(data).hexdigest(),
        "zip_crc_verified": True,
        "image_decode_verified": True,
    }


def main():
    session = requests.Session()
    session.headers["User-Agent"] = "AgroVision academic archive inventory"
    reader = RangeReader(session)
    report = {
        "published_size": SIZE,
        "published_sha256": PUBLISHED_SHA,
        "full_sha_verified": False,
        "approved_for_training": False,
        "range_budget_bytes": BUDGET,
    }

    try:
        folders = collections.Counter()
        uncompressed = collections.Counter()
        compressed = collections.Counter()
        candidates = collections.defaultdict(list)
        archives = []
        metadata = []
        members = []

        with zipfile.ZipFile(reader) as archive:
            for item in archive.infolist():
                path = Path(item.filename)
                if path.is_absolute() or ".." in path.parts or "\\" in item.filename:
                    raise ValueError(f"Unsafe ZIP path: {item.filename}")
                if item.is_dir():
                    continue
                suffix = path.suffix.lower()
                if suffix in IMAGE_SUFFIXES:
                    folder = "/".join(path.parts[1:-1]) or path.parent.name
                    folders[folder] += 1
                    uncompressed[folder] += item.file_size
                    compressed[folder] += item.compress_size
                    candidates[folder].append(item)
                    members.append({
                        "name": item.filename,
                        "bytes": item.file_size,
                        "compressed": item.compress_size,
                        "crc32": f"{item.CRC:08x}",
                    })
                elif suffix in {".zip", ".rar", ".7z", ".tar", ".gz"}:
                    archives.append({
                        "name": item.filename,
                        "bytes": item.file_size,
                        "compressed": item.compress_size,
                    })
                elif suffix in {".txt", ".csv", ".json", ".xlsx", ".pdf", ".md"}:
                    metadata.append({"name": item.filename, "bytes": item.file_size})
                    if suffix in {".txt", ".md"} and item.file_size <= 65536:
                        metadata[-1]["preview"] = archive.read(item).decode("utf-8", errors="replace")[:4000]

            sample_results = []
            failed_classes = []
            for folder in sorted(candidates):
                eligible = [
                    item for item in candidates[folder]
                    if 0 < item.file_size <= MAX_SAMPLE_BYTES
                ]
                eligible.sort(key=lambda item: (item.file_size, item.filename))
                if not eligible:
                    failed_classes.append({"class": folder, "error": "No sample within safe size limit"})
                    continue
                median_size = eligible[len(eligible) // 2].file_size
                ordered = sorted(
                    eligible,
                    key=lambda item: (abs(item.file_size - median_size), item.filename),
                )
                verified = None
                errors = []
                for item in ordered[:5]:
                    try:
                        verified = verify_member(archive, item)
                        verified["class"] = folder
                        break
                    except Exception as error:
                        errors.append(f"{item.filename}: {type(error).__name__}: {error}")
                if verified:
                    sample_results.append(verified)
                else:
                    failed_classes.append({"class": folder, "errors": errors})

        class_totals = {
            folder: {
                "images": folders[folder],
                "uncompressed_bytes": uncompressed[folder],
                "compressed_bytes": compressed[folder],
            }
            for folder in sorted(folders)
        }
        status = "sample_probe_passed" if not failed_classes and len(sample_results) == len(folders) else "sample_probe_partial"
        report.update(
            status=status,
            image_folders=dict(sorted(folders.items())),
            class_totals=class_totals,
            total_image_uncompressed_bytes=sum(uncompressed.values()),
            total_image_compressed_bytes=sum(compressed.values()),
            nested_archives=archives,
            metadata=metadata,
            images=sum(folders.values()),
            verified_samples=sample_results,
            failed_sample_classes=failed_classes,
        )
        Path("corn_remote_members.json").write_text(json.dumps(members, indent=2))
    except Exception as error:
        report.update(status="blocked", error=f"{type(error).__name__}: {error}")

    report["transferred_bytes"] = reader.transferred
    Path("corn_remote_report.json").write_text(json.dumps(report, indent=2))
    print("CORN_REMOTE_PROBE", json.dumps(report), flush=True)
    if report["status"] != "sample_probe_passed":
        raise RuntimeError("Corn archive sample verification did not pass; dataset remains unapproved")


if __name__ == "__main__":
    main()

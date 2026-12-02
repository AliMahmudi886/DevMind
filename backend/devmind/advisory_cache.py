"""Build and select immutable local OSV npm indexes. No project data enters the importer."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory
import time
from zipfile import BadZipFile, ZipFile

import httpx

FEED = "https://storage.googleapis.com/osv-vulnerabilities/npm/all.zip"
UNAVAILABLE = "unavailable"
FORMAT = "osv-npm-v1-"
REVISION = re.compile(FORMAT + r"[0-9a-f]{64}")
PACKAGE = re.compile(r"(?:@[a-z\d_.-]+/)?[a-z\d_.-]+")
VERSION = re.compile(r"(?:0|[1-9][0-9]*)[.](?:0|[1-9][0-9]*)[.](?:0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?(?:[+][0-9A-Za-z.-]+)?")
ADVISORY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}")
MAX_ARCHIVE = 64 * 1024**2
MAX_EXPANDED = 512 * 1024**2
MAX_RECORD = 2 * 1024**2
MAX_INDEX = 24 * 1024**2
FRESH_SECONDS = 48 * 3600

def freshly_selected():
    location = os.environ.get("DEVMIND_ADVISORY_DIR")
    if not location:
        return UNAVAILABLE
    directory = Path(location)
    try:
        with (directory / "current.json").open("rb") as stream:
            value = json.loads(stream.read(2049))
        revision, refreshed_at = value.get("revision"), value.get("refreshed_at")
        if (isinstance(revision, str) and REVISION.fullmatch(revision) and type(refreshed_at) is int
                and 0 <= time.time() - refreshed_at <= FRESH_SECONDS
                and (directory / (revision + ".json")).is_file()):
            return revision
    except (OSError, ValueError, AttributeError):
        pass
    return UNAVAILABLE

def stage_index(revision, target):
    location = os.environ.get("DEVMIND_ADVISORY_DIR")
    if not location or not REVISION.fullmatch(revision):
        raise ValueError("The admission index is unavailable")
    source = Path(location) / (revision + ".json")
    with source.open("rb") as reader:
        content = reader.read(MAX_INDEX + 1)
    if len(content) > MAX_INDEX or sha256(content).hexdigest() != revision.removeprefix(FORMAT):
        raise ValueError("The admission index digest did not match")
    with target.open("xb") as writer:
        writer.write(content)

def semver(value):
    return isinstance(value, str) and len(value) <= 128 and VERSION.fullmatch(value) is not None

def segments(events):
    if not isinstance(events, list) or not events:
        return None
    opened, result = None, []
    for event in events:
        if not isinstance(event, dict) or len(event) != 1:
            return None
        kind, version = next(iter(event.items()))
        if kind == "introduced" and opened is None and (version == "0" or semver(version)):
            opened = version
        elif kind in {"fixed", "limit", "last_affected"} and opened is not None and semver(version):
            result.append([opened, kind, version])
            opened = None
        else:
            return None
    if opened is not None:
        result.append([opened, None, None])
    return result

def severity(record, affected):
    known = {"critical": "critical", "high": "high", "moderate": "medium", "medium": "medium", "low": "low"}
    for entry in (affected, record):
        value = entry.get("database_specific", {})
        label = value.get("severity") if isinstance(value, dict) else None
        if isinstance(label, str) and label.lower() in known:
            return known[label.lower()]
    return "unknown"

def archive_records(archive):
    if archive.stat().st_size > MAX_ARCHIVE:
        raise ValueError("The OSV archive exceeded its compressed size limit")
    with ZipFile(archive) as source:
        entries = source.infolist()
        if len(entries) > 100_000 or sum(entry.file_size for entry in entries) > MAX_EXPANDED:
            raise ValueError("The OSV archive exceeded its expansion limit")
        for entry in entries:
            if entry.is_dir() or not entry.filename.endswith(".json"):
                continue
            if entry.file_size > MAX_RECORD:
                raise ValueError("An OSV record exceeded its size limit")
            yield json.loads(source.read(entry))

def reviewed_records(directory):
    root = directory.resolve(strict=True)
    total = 0
    for count, path in enumerate(root.rglob("*.json"), start=1):
        if count > 100_000 or path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError("Invalid reviewed advisory checkout")
        with path.open("rb") as stream:
            data = stream.read(MAX_RECORD + 1)
        total += len(data)
        if len(data) > MAX_RECORD or total > MAX_EXPANDED:
            raise ValueError("The reviewed advisory input exceeded its size limit")
        yield json.loads(data)

def normalize(records, origin):
    packages, unsupported = {}, set()
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("An OSV record was invalid")
        if record.get("withdrawn"):
            continue
        uid = record.get("id")
        affected_values = record.get("affected", [])
        for affected in affected_values if isinstance(affected_values, list) else []:
            package = affected.get("package") if isinstance(affected, dict) else None
            if not isinstance(package, dict) or package.get("ecosystem") != "npm":
                continue
            name = package.get("name")
            if not isinstance(name, str) or not PACKAGE.fullmatch(name) or len(name) > 214:
                continue
            if not isinstance(uid, str) or not ADVISORY_ID.fullmatch(uid):
                unsupported.add(name)
                continue
            ranges = affected.get("ranges", [])
            versions = affected.get("versions", [])
            normalized_ranges = []
            if not isinstance(ranges, list):
                unsupported.add(name)
                ranges = []
            if not isinstance(versions, list):
                unsupported.add(name)
                versions = []
            for item in ranges:
                if not isinstance(item, dict):
                    unsupported.add(name)
                    continue
                if item.get("type") == "GIT":
                    if not versions and not any(isinstance(value, dict) and value.get("type") in ("SEMVER", "ECOSYSTEM") for value in ranges):
                        unsupported.add(name)
                    continue
                match = segments(item.get("events")) if item.get("type") in ("SEMVER", "ECOSYSTEM") else None
                if not match:
                    unsupported.add(name)
                else:
                    normalized_ranges.extend(match)
            exact = sorted({version for version in versions if semver(version)})
            if len(exact) != len({value for value in versions if isinstance(value, str)}) or any(not isinstance(value, str) for value in versions):
                unsupported.add(name)
            if not normalized_ranges and not exact:
                unsupported.add(name)
                continue
            packages.setdefault(name, []).append({
                "id": uid, "segments": normalized_ranges, "versions": exact, "severity": severity(record, affected),
            })
    if not packages:
        raise ValueError("No supported npm records were found in the OSV archive")
    for records in packages.values():
        records.sort(key=lambda item: (item["id"], json.dumps(item, sort_keys=True)))
    return {"source": "OSV", "origin": origin, "packages": packages, "unsupported": sorted(unsupported)}

def atomic_write(path, data):
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
        temporary.chmod(0o644)
        temporary.replace(path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)

def build_index(archive, directory):
    return publish(normalize(archive_records(archive), "osv"), directory)

def build_reviewed_index(checkout, directory):
    return publish(normalize(reviewed_records(checkout), "github-reviewed"), directory)

def publish(index, directory):
    content = json.dumps(index, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
    if len(content) > MAX_INDEX:
        raise ValueError("The normalized advisory index exceeded its size limit")
    revision = FORMAT + sha256(content).hexdigest()
    directory.mkdir(parents=True, exist_ok=True)
    artifact = directory / (revision + ".json")
    atomic_write(artifact, content)
    manifest = {"revision": revision, "refreshed_at": int(time.time()),
                "origin": index["origin"], "packages": len(index["packages"]), "records": sum(map(len, index["packages"].values()))}
    atomic_write(directory / "current.json", json.dumps(manifest).encode())
    return manifest

def fetch(destination):
    deadline = time.monotonic() + 60
    total = 0
    with httpx.Client(timeout=12, follow_redirects=False, trust_env=False) as client:
        with client.stream("GET", FEED, headers={"Accept-Encoding": "identity"}) as response:
            response.raise_for_status()
            headers = response.headers
            content_length = headers.get("content-length", "")
            if content_length.isdecimal() and int(content_length) > MAX_ARCHIVE:
                raise ValueError("The OSV response exceeded its size limit")
            for chunk in response.iter_raw(chunk_size=65_536):
                total += len(chunk)
                if total > MAX_ARCHIVE or time.monotonic() > deadline:
                    raise ValueError("The OSV download exceeded its time or size limit")
                destination.write(chunk)

def main():
    parser = argparse.ArgumentParser(description="Refresh the local npm advisory index from OSV.")
    parser.add_argument("--directory", type=Path, required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--archive", type=Path, help="Local copy of the official OSV npm ecosystem archive")
    source.add_argument("--reviewed-directory", type=Path, help="Official GitHub Advisory Database reviewed checkout directory")
    args = parser.parse_args()
    try:
        if args.archive is not None:
            manifest = build_index(args.archive, args.directory)
        elif args.reviewed_directory is not None:
            manifest = build_reviewed_index(args.reviewed_directory, args.directory)
        else:
            with TemporaryDirectory(prefix="devmind-osv-") as temporary:
                archive = Path(temporary) / "npm.zip"
                with archive.open("wb") as output:
                    fetch(output)
                manifest = build_index(archive, args.directory)
        print(json.dumps(manifest))
    except (OSError, ValueError, BadZipFile, httpx.HTTPError) as error:
        parser.exit(1, f"Advisory index refresh failed: {error}\n")

if __name__ == "__main__":
    main()

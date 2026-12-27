#!/usr/bin/env python3
"""Read-only exact documentation version-field audit."""
import argparse
from collections import Counter
import json
from pathlib import Path, PurePosixPath
import re
import stat
import sys

MAX_MANIFEST = 64 * 1024
MAX_FILE = 1024 * 1024
MAX_TOTAL = 16 * 1024 * 1024
MAX_ENTRIES = 128
MAX_LINES = 50_000
MAX_LINE = 16_384
SUPPORTED = {".md", ".txt", ".rst", ".markdown"}
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,79}\Z")


class Invalid(ValueError):
    pass


def require(test, reason):
    if not test:
        raise Invalid(reason)


def pairs(items):
    out = {}
    for key, value in items:
        require(key not in out, "duplicate JSON member")
        out[key] = value
    return out


def reject_number(_):
    raise Invalid("nonfinite JSON number")


def exact_keys(obj, keys, reason):
    require(isinstance(obj, dict) and set(obj) == set(keys), reason)


def version(value):
    return isinstance(value, str) and TOKEN.fullmatch(value) is not None


def anchored(value, nonempty=False):
    return (isinstance(value, str) and (not nonempty or bool(value))
            and len(value) <= 160 and all(ch.isprintable() for ch in value))


def safe_path(raw):
    # Portable relative explicitly named files; no interpretation of glob syntax.
    return (isinstance(raw, str) and 0 < len(raw) <= 240
            and all(c.isprintable() and c not in "\\:*?[]{}" for c in raw)
            and all(part not in ("", ".", "..") for part in raw.split("/"))
            and not PurePosixPath(raw).is_absolute())


def bounded_read(path, limit):
    require(stat.S_ISREG(path.stat().st_mode), "input is not a regular file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "input exceeds byte limit")
    return data


def manifest(path):
    raw = bounded_read(path, MAX_MANIFEST)
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=reject_number)
    exact_keys(obj, ("version", "authoritative_version", "documents"), "invalid manifest shape")
    require(type(obj["version"]) is int and obj["version"] == 1, "unsupported manifest version")
    expected, docs = obj["authoritative_version"], obj["documents"]
    require(version(expected), "invalid authoritative version")
    require(isinstance(docs, list) and 1 <= len(docs) <= MAX_ENTRIES, "invalid document selector count")
    seen = set()
    for spec in docs:
        exact_keys(spec, ("file", "prefix", "suffix", "historical_exceptions"), "invalid selector shape")
        filename, prefix, suffix = spec["file"], spec["prefix"], spec["suffix"]
        require(safe_path(filename), "invalid relative document path")
        require(anchored(prefix, True) and anchored(suffix), "invalid anchored selector")
        selector = (filename, prefix)
        require(selector not in seen, "duplicate selector")
        seen.add(selector)
        exceptions = spec["historical_exceptions"]
        require(isinstance(exceptions, dict) and len(exceptions) <= 16, "invalid exceptions")
        for old, reason in exceptions.items():
            require(version(old) and old != expected, "invalid historical version")
            require(isinstance(reason, str) and 0 < len(reason.strip()) and len(reason) <= 400
                    and all(c.isprintable() for c in reason), "invalid exception rationale")
    return expected, docs


def load_document(base, filename, budget):
    if Path(filename).suffix.lower() not in SUPPORTED:
        return "UNSUPPORTED_DOCUMENT", None, 0
    path = base
    try:
        for part in filename.split("/"):
            path = path / part
            if path.is_symlink():
                return "UNSAFE_PATH", None, 0
        if not path.resolve().is_relative_to(base):
            return "UNSAFE_PATH", None, 0
        if not path.exists():
            return "MISSING_FILE", None, 0
        if not stat.S_ISREG(path.stat().st_mode):
            return "UNSUPPORTED_DOCUMENT", None, 0
        if budget <= 0:
            return "INPUT_LIMIT", None, 0
        limit = min(MAX_FILE, budget)
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
    except (OSError, RuntimeError, ValueError):
        return "INVALID_DOCUMENT", None, 0
    used = len(data)
    if used > limit:
        return "INPUT_LIMIT", None, used
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError:
        return "INVALID_DOCUMENT", None, used
    # Newline support is explicit. Other control characters are rejected,
    # while tabs in the body are fine. No partial marker scan follows.
    text = text.replace("\r\n", "\n")
    if any(ord(ch) < 32 and ch not in "\n\t" for ch in text) or "\x7f" in text:
        return "INVALID_DOCUMENT", None, used
    lines = text.split("\n")
    if len(lines) > MAX_LINES or any(len(line) > MAX_LINE for line in lines):
        return "INPUT_LIMIT", None, used
    return "READY", lines, used


def inspect(lines, spec, expected):
    prefix, suffix = spec["prefix"], spec["suffix"]
    # Every anchored prefix hit counts, even malformed suffix or version.
    # This avoids falsely accepting a valid field alongside a broken duplicate.
    found = [(number, line[len(prefix):]) for number, line in enumerate(lines, 1)
             if line.startswith(prefix)]
    evidence = {"marker_count": len(found), "line_numbers": [n for n, _ in found[:5]]}
    if not found:
        status = "MISSING_MARKER"
    elif len(found) > 1:
        status = "AMBIGUOUS_MARKER"
    else:
        tail = found[0][1]
        if suffix and not tail.endswith(suffix):
            status = "MALFORMED_VERSION"
        else:
            observed = tail[:-len(suffix)] if suffix else tail
            if not version(observed):
                status = "MALFORMED_VERSION"
            elif observed == expected:
                status = "MATCH"
            elif observed in spec["historical_exceptions"]:
                status = "REVIEW_EXCEPTION"
            else:
                status = "VERSION_MISMATCH"
    return {"status": status, **evidence}


def audit(path):
    expected, docs = manifest(path)
    base = path.resolve().parent
    cache = {}
    budget = MAX_TOTAL
    results = []
    for index, spec in enumerate(docs, 1):
        filename = spec["file"]
        if filename not in cache:
            status, lines, used = load_document(base, filename, budget)
            budget -= used
            cache[filename] = status, lines
        status, lines = cache[filename]
        result = inspect(lines, spec, expected) if status == "READY" else {
            "status": status, "marker_count": None, "line_numbers": []}
        results.append({"selector_index": index, **result})
    counts = dict(sorted(Counter(r["status"] for r in results).items()))
    failure = any(r["status"] not in ("MATCH", "REVIEW_EXCEPTION") for r in results)
    status = "FAIL" if failure else ("REVIEW" if "REVIEW_EXCEPTION" in counts else "PASS")
    return {"status": status, "selector_count": len(results), "counts": counts, "selectors": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()
    try:
        report = audit(args.manifest)
    except Invalid as exc:
        report = {"status": "INVALID", "reason": str(exc)}
    except (OSError, UnicodeError, ValueError, RuntimeError):
        report = {"status": "INVALID", "reason": "unable to read or parse manifest"}
    print(json.dumps(report, indent=2))
    return {"PASS": 0, "FAIL": 1, "INVALID": 2, "REVIEW": 3}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())

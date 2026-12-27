"""Subprocess integration tests using only generated local test inputs."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / ".claude/skills/documentation-version-audit/scripts/audit_versions.py"


class VersionAuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.doc = self.base / "guide.md"
        self.m = self.base / "manifest.json"
        self.doc.write_text("# Example\nRelease: v2.3.0\n")
        self.selector = {"file": "guide.md", "prefix": "Release: ", "suffix": "",
                         "historical_exceptions": {}}
        self.manifest = {"version": 1, "authoritative_version": "v2.3.0",
                         "documents": [self.selector]}

    def snapshot(self):
        return {str(p.relative_to(self.base)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.base.rglob("*") if p.is_file() and not p.is_symlink()}

    def invoke(self, code, status=None, raw=None):
        self.m.write_text(json.dumps(self.manifest) if raw is None else raw, encoding="utf-8")
        before = self.snapshot()
        run = subprocess.run([sys.executable, str(CLI), str(self.m)], timeout=15,
                             text=True, capture_output=True)
        self.assertEqual(run.returncode, code, run.stderr + run.stdout)
        self.assertEqual(run.stderr, "")
        self.assertEqual(before, self.snapshot())
        out = json.loads(run.stdout)
        self.assertEqual(out["status"], {0:"PASS",1:"FAIL",2:"INVALID",3:"REVIEW"}[code])
        self.assertNotIn("guide.md",run.stdout)
        self.assertNotIn("v2.3.0",run.stdout)
        if status:
            self.assertEqual(out["selectors"][0]["status"], status)
        return out

    def test_pass(self):
        r=self.invoke(0,"MATCH")["selectors"][0]
        self.assertEqual(r["line_numbers"],[2])
        self.assertEqual(r["marker_count"],1)

    def test_exact_case(self):
        self.doc.write_text("Release: V2.3.0\n")
        self.invoke(1,"VERSION_MISMATCH")

    def test_no_numeric_semver_matching(self):
        self.doc.write_text("Release: v02.3.0\n")
        self.invoke(1,"VERSION_MISMATCH")

    def test_mismatch_not_order_inference(self):
        self.doc.write_text("Release: v99.0\n")
        self.invoke(1,"VERSION_MISMATCH")

    def test_missing_marker(self):
        self.doc.write_text("Other: v2.3.0\n")
        self.assertEqual(self.invoke(1,"MISSING_MARKER")["selectors"][0]["marker_count"],0)

    def test_not_substring(self):
        self.doc.write_text("  Release: v2.3.0\nfoo Release: v2.3.0\n")
        self.invoke(1,"MISSING_MARKER")

    def test_duplicate_identical(self):
        self.doc.write_text("Release: v2.3.0\nRelease: v2.3.0\n")
        r=self.invoke(1,"AMBIGUOUS_MARKER")["selectors"][0]
        self.assertEqual((r["marker_count"],r["line_numbers"]),(2,[1,2]))

    def test_duplicate_malformed(self):
        self.doc.write_text("Release: v2.3.0\nRelease: secret leaked?\n")
        r=self.invoke(1,"AMBIGUOUS_MARKER")
        self.assertNotIn("secret",json.dumps(r))

    def test_bounded_line_evidence(self):
        self.doc.write_text("Release: v2.3.0\n"*10)
        r=self.invoke(1,"AMBIGUOUS_MARKER")["selectors"][0]
        self.assertEqual(r["marker_count"],10)
        self.assertEqual(r["line_numbers"],[1,2,3,4,5])

    def test_literal_suffix(self):
        self.selector["prefix"]="Release: `"
        self.selector["suffix"]="`"
        self.doc.write_text("Release: `v2.3.0`\n")
        self.invoke(0,"MATCH")

    def test_literal_regex_metacharacters(self):
        self.selector["prefix"]="[Release]+: "
        self.selector["suffix"]=" (current)"
        self.doc.write_text("[Release]+: v2.3.0 (current)\n")
        self.invoke(0,"MATCH")

    def test_wrong_suffix(self):
        self.selector["suffix"]="!"
        self.invoke(1,"MALFORMED_VERSION")

    def test_malformed_version_whitespace(self):
        self.doc.write_text("Release: v2.3.0 \n")
        self.invoke(1,"MALFORMED_VERSION")

    def test_empty_version(self):
        self.doc.write_text("Release: \n")
        self.invoke(1,"MALFORMED_VERSION")

    def test_unicode_version_unsupported(self):
        self.doc.write_text("Release: vérsion\n")
        self.invoke(1,"MALFORMED_VERSION")

    def test_version_too_long(self):
        self.doc.write_text("Release: "+"v"*81)
        self.invoke(1,"MALFORMED_VERSION")

    def test_exception_requires_review(self):
        self.doc.write_text("Release: v1.0\n")
        self.selector["historical_exceptions"]={"v1.0":"confidential rationale"}
        r=self.invoke(3,"REVIEW_EXCEPTION")
        self.assertNotIn("confidential",json.dumps(r))

    def test_failure_overrides_exception(self):
        self.doc.write_text("Release: v1.0\n")
        self.selector["historical_exceptions"]={"v1.0":"historical"}
        self.manifest["documents"].append({"file":"other.md","prefix":"Release: ","suffix":"","historical_exceptions":{}})
        r=self.invoke(1,"REVIEW_EXCEPTION")
        self.assertEqual(r["counts"],{"MISSING_FILE":1,"REVIEW_EXCEPTION":1})

    def test_multiple_unique_selectors(self):
        self.doc.write_text("Release: v2.3.0\nAPI: v2.3.0\n")
        self.manifest["documents"].append({"file":"guide.md","prefix":"API: ","suffix":"","historical_exceptions":{}})
        self.assertEqual(self.invoke(0)["counts"],{"MATCH":2})

    def test_bom_crlf(self):
        self.doc.write_bytes(b"\xef\xbb\xbf# Example\r\nRelease: v2.3.0\r\n")
        self.invoke(0,"MATCH")

    def test_bad_utf8(self):
        self.doc.write_bytes(b"Release: v2.3.0\n\xff")
        self.invoke(1,"INVALID_DOCUMENT")

    def test_binary_nul(self):
        self.doc.write_bytes(b"Release: v2.3.0\x00\n")
        self.invoke(1,"INVALID_DOCUMENT")

    def test_lone_cr(self):
        self.doc.write_bytes(b"Release: v2.3.0\r")
        self.invoke(1,"INVALID_DOCUMENT")

    def test_missing_file(self):
        self.doc.unlink()
        self.invoke(1,"MISSING_FILE")

    def test_unsupported_extension(self):
        self.selector["file"]="slide.pptx"
        (self.base/"slide.pptx").write_bytes(b"Release: v2.3.0")
        self.invoke(1,"UNSUPPORTED_DOCUMENT")

    def test_nonregular_file(self):
        self.doc.unlink()
        self.doc.mkdir()
        self.invoke(1,"UNSUPPORTED_DOCUMENT")

    def test_external_symlink(self):
        with tempfile.TemporaryDirectory() as other:
            target=Path(other)/"outside.md"
            target.write_text("Release: v2.3.0")
            self.doc.unlink()
            self.doc.symlink_to(target)
            self.invoke(1,"UNSAFE_PATH")

    def test_internal_symlink(self):
        (self.base/"other.md").write_text("Release: v2.3.0")
        self.doc.unlink()
        self.doc.symlink_to(self.base/"other.md")
        self.invoke(1,"UNSAFE_PATH")

    def test_symlink_directory(self):
        real=self.base/"real"
        real.mkdir()
        (real/"sample.md").write_text("Release: v2.3.0")
        (self.base/"alias").symlink_to(real,target_is_directory=True)
        self.selector["file"]="alias/sample.md"
        self.invoke(1,"UNSAFE_PATH")

    def test_absolute_and_traversal_paths(self):
        for value in ("../outside.md",str(self.doc),"a/../guide.md","a//guide.md","*.md","C:\\x.md"):
            with self.subTest(value=value):
                self.selector["file"]=value
                self.invoke(2)

    def test_duplicate_selector(self):
        self.manifest["documents"]*=2
        self.invoke(2)

    def test_exception_matches_authoritative_invalid(self):
        self.selector["historical_exceptions"]={"v2.3.0":"reason"}
        self.invoke(2)

    def test_empty_exception_rationale(self):
        self.selector["historical_exceptions"]={"v1.0":" "}
        self.invoke(2)

    def test_empty_prefix(self):
        self.selector["prefix"]=""
        self.invoke(2)

    def test_nonfinite_and_duplicate_manifest(self):
        for raw in ('{"version":NaN}','{"version":1,"version":1}'):
            with self.subTest(raw=raw):
                self.invoke(2,raw=raw)

    def test_unknown_manifest_field(self):
        self.manifest["extra"]=True
        self.invoke(2)

    def test_bad_manifest_version(self):
        self.manifest["version"]=True
        self.invoke(2)

    def test_byte_limit(self):
        self.doc.write_bytes(b"x"*(1024*1024+1))
        self.invoke(1,"INPUT_LIMIT")

    def test_line_limit(self):
        self.doc.write_text("x"*16385)
        self.invoke(1,"INPUT_LIMIT")

    def test_line_count_limit(self):
        self.doc.write_text("x\n"*50001)
        self.invoke(1,"INPUT_LIMIT")

    def test_manifest_bound(self):
        self.invoke(2,raw="{}"+" "*(64*1024))

    def test_entry_bound(self):
        self.manifest["documents"]=[self.selector]*129
        self.invoke(2)


if __name__ == "__main__":
    unittest.main()

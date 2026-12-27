# Manifest v1

Example exact UTF-8 JSON:

```json
{
  "version": 1,
  "authoritative_version": "v2.3.0",
  "documents": [
    {"file":"guide.md","prefix":"Current release: `","suffix":"`","historical_exceptions":{}},
    {"file":"archive.md","prefix":"Archived release: ","suffix":"","historical_exceptions":{"v1.9.0":"Historical tutorial kept for review"}}
  ]
}
```

All fields are mandatory and no additional fields are permitted. Duplicate JSON object members and nonfinite JSON numbers are invalid. The authoritative token and exception keys follow a narrow ASCII grammar: first character alphanumeric, remaining characters alphanumeric or period, underscore, plus, hyphen; max 80 chars. No case folding, SemVer parsing, trimming, guessing or comparison of numeric order. Exceptions are exact alternative tokens distinct from authoritative version; each has a nonempty rationale (≤400 printable characters), max 16 per selector. An exception is not an approval to ignore or edit it.

Document files are explicit local portable relative paths under the manifest's directory; no absolute paths, traversal, glob syntax or symlink components (even if targeting inside). A path ending .md, .markdown, .rst or .txt is supported (case-insensitive extension). Directory and non-regular files are not supported. Files are UTF-8, optional BOM, LF or CRLF; raw CR, NUL and other C0 control characters except tab/newline, or DEL are rejected. Do not use adversarial or concurrently changed filesystem snapshots.

Each selector is an exact **literal**, case-sensitive prefix of a whole physical line, starting at column 1; suffix is a literal expected at the line end. Prefix must be nonempty, suffix may be empty; each is ≤160 printable characters. Include intentional spaces, Markdown delimiters or code ticks literally. No regex, fuzzy search, whitespace normalization, Markdown parsing or inline/substring match. Choose a unique prefix; even a second malformed line with the same prefix creates ambiguity. Multiple distinct prefix selectors may target one file; duplicate (file,prefix) is invalid.

The candidate is exactly the characters after prefix and before suffix, and must meet the version-token grammar. E.g. prefix `Current release: ` with empty suffix accepts `Current release: v2.3.0`, but not indentation, trailing whitespace or punctuation outside the token grammar. A version marker inside a fenced code block is still a literal marker, so explicitly choose a non-repeating prefix.

Results have only numeric selector index in manifest order, status, marker count and first five physical line numbers. No paths, actual/expected values, secret content or rationales are emitted. Marker count is null when a file is not scannable. Classifications: MATCH; REVIEW_EXCEPTION; VERSION_MISMATCH (not necessarily chronologically older); MISSING_MARKER; AMBIGUOUS_MARKER; MALFORMED_VERSION; MISSING_FILE; INVALID_DOCUMENT; UNSUPPORTED_DOCUMENT; UNSAFE_PATH; INPUT_LIMIT.

PASS=0 all selectors match; FAIL=1 any definite mismatch, missing, unsafe, unscannable or malformed document/marker; INVALID=2 invalid or unreadable manifest; REVIEW=3 all selectors match or declared exceptions, at least one exception. No auto-remediation, and no guarantee that documentation is up to date outside declared fields.

Limits: manifest 64 KiB, up to 128 selectors, doc ≤1 MiB, ≤16 MiB cumulative unique document bytes, ≤50,000 physical split lines and ≤16,384 characters per line. Once budget is exhausted further unique files are marked INPUT_LIMIT; one loaded file is reused for its distinct selectors. No network access or repository discovery.

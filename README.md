# Documentation Version Audit — Claude Code skill

Offline exact version-field checks on explicitly authorized local text files. Missing, duplicate, malformed and mismatched markers are distinguishable. Document-scoped historical versions require explicit rationale and produce REVIEW, never automatic PASS. Deterministic aggregate counts and line-number-only evidence; no source mutation or excerpts.

## Install and invoke

Copy all of `.claude/skills/documentation-version-audit` into the same relative path in your project, or `~/.claude/skills/documentation-version-audit` for personal use. Avoid overwriting an existing skill without reviewing it. Invoke `/documentation-version-audit path/to/manifest.json` in Claude Code. It is explicit-only; use `/reload-skills` if necessary per [official Claude Code skills documentation](https://code.claude.com/docs/en/skills).

Direct CLI (Python 3.9+ standard library only), from this checkout:

```bash
python3 .claude/skills/documentation-version-audit/scripts/audit_versions.py examples/pass.json
python3 .claude/skills/documentation-version-audit/scripts/audit_versions.py examples/fail.json
python3 .claude/skills/documentation-version-audit/scripts/audit_versions.py examples/review.json
python3 -m unittest discover -s tests -v
```

Expected exit codes 0, 1, 3, respectively; invalid manifest exits 2. See [manifest specification](.claude/skills/documentation-version-audit/references/schema.md). All examples are synthetic. Live Claude Code activation not tested. This does not establish the latest release, SemVer validity, global documentation completeness, or factual correctness.

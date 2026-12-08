# Release Guide

Versions are derived from git tags by `setuptools_scm`; tags use the date, e.g. `v2026.12.07`.

1. Update `CHANGELOG.md` (move "Unreleased" under the new version).
2. Make sure CI is green on `main`.
3. Tag and push: `git tag v2026.12.07 && git push origin v2026.12.07`
4. The **Release** workflow runs tests and lint first. Only if they pass does it build binaries (Windows, macOS, Linux), publish to PyPI via Trusted Publishing and create the GitHub Release.

PyPI releases cannot be overwritten, only yanked, which is why publishing is gated.

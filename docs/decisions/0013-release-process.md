# 0013. Releases go through a GitHub release and trusted publishing

Date: 2026-12-09 · Status: accepted

**Context.** Publishing by hand from a laptop risks uploading a build that does not match
the tag, and needs a stored PyPI token.

**Decision.** Creating a GitHub release (or pushing a `v*` tag) runs `release.yml`: it
checks the tag equals the version in `pyproject.toml`, builds, runs `twine check`,
attaches the files to the release, and publishes to PyPI with trusted publishing (no
token) when the repository variable `PUBLISH_TO_PYPI` is `true`. The steps are in
`ARCHITECTURE.md`.

**Consequences.** A tag that does not match the version fails the build and nothing is
published. Action examples in the docs use `@vX.Y.Z` and are updated after each release.

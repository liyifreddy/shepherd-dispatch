# Releasing

Releases go to PyPI through GitHub Actions with a Trusted Publisher (OIDC). No API token is created or stored.

## One-time setup

1. On pypi.org: if the `shepherd-dispatch` project does not exist yet, go to
   https://pypi.org/manage/account/publishing/ and add a **pending publisher**; otherwise add a GitHub
   publisher under the project's Manage → Publishing. Fields:
   - PyPI project name: `shepherd-dispatch`
   - Owner: `liyifreddy`
   - Repository name: `shepherd-dispatch`
   - Workflow filename: `publish.yml` (no directory)
   - Environment name: `pypi`
2. On GitHub: Settings → Environments → `pypi` must exist. It has no manual approval: once the release is
   created, it publishes automatically.
   The environment name on PyPI must match the workflow exactly.

## Each release

1. Update `__version__` in `shepherd/__init__.py` (`pyproject.toml` reads it),
   and give the `CHANGELOG.md` section its date.
2. Run the local checks below; push to `master` and wait for the `test` workflow to be green on every cell.
3. Create a GitHub release whose tag is `v<version>` (for example `v0.1.0`). The `publish` workflow runs the
   self-test, builds, runs `twine check`, and fails if the tag does not match the package version.
4. The `publish` run uploads to PyPI by itself (the `pypi` environment has no manual approval); wait until it
   is green.
5. After the upload, install the exact version in a clean virtual environment and run
   `shepherd --version`, `shepherd skill path` and `shepherd doctor`.
6. If the upload fails, keep `gh run view <id> --log-failed` and check the publisher fields against the
   actual OIDC error.

## Local checks

```sh
python3 -m unittest discover -s tests
python3 -m pip install build twine
python3 -m build
python3 -m twine check dist/*
```

Sources:
- https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/
- https://docs.pypi.org/trusted-publishers/adding-a-publisher/
- https://docs.pypi.org/trusted-publishers/using-a-publisher/

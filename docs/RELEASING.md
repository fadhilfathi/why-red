# Releasing

## Current release process (GitHub Releases only)

`why-red` is currently distributed via GitHub Releases and direct `git+https://` installs.

1. **Prepare the release PR:**
   - Bump `version` in `pyproject.toml`.
   - Update `CHANGELOG.md` with the release date, summary, and comparison link.
   - Update any pinned version references in `README.md` (install URLs and GitHub Action tag).
   - Run `make gate` locally and confirm all checks pass.
   - Open a PR against `main` and wait for all required checks (`gate (3.11)`, `gate (3.12)`, `gate (3.13)`, `windows-smoke`, `gitleaks`, `pinned-actions`) to pass.
2. **Merge the release PR:**
   - Squash-merge the PR into `main`.
3. **Tag and push:**
   ```bash
   git checkout main
   git pull --ff-only
   git tag -a vX.Y.Z -m "why-red vX.Y.Z"
   git push origin vX.Y.Z
   ```
4. **Automated build and GitHub Release:**
   - Pushing a `v*` tag triggers [`.github/workflows/release.yml`](../.github/workflows/release.yml).
   - The `build` job runs `uv build` to produce the source distribution (`.tar.gz`) and wheel (`.whl`).
   - The `github-release` job runs `gh release create "$GITHUB_REF_NAME" dist/* --generate-notes --title "$GITHUB_REF_NAME"` to publish the GitHub Release with both artifacts attached.

> [!IMPORTANT]
> **Best practice: publish to PyPI via Trusted Publishing (Option A)**
>
> Publishing to PyPI via OIDC Trusted Publishing is the recommended long-term distribution path for three reasons:
> 1. **Shorter install UX:** users can run `pipx install why-red` or `uv tool install why-red` instead of a full `git+https://` URL.
> 2. **Faster GitHub Action runs:** `action.yml` can install pre-built wheels directly from PyPI instead of building from the action checkout on every run.
> 3. **Name protection:** publishing `why-red` on PyPI prevents third-party name squatting.

### Enabling PyPI Trusted Publishing

When you are ready to enable PyPI distribution:

1. **Create a PyPI account with 2FA:**
   - Register at [pypi.org](https://pypi.org/) and enable two-factor authentication (required by PyPI).
2. **Add a pending publisher on PyPI:**
   - Go to **Your projects -> Publishing -> Add a new pending publisher** and enter:
     - **PyPI Project Name:** `why-red`
     - **Owner:** `fadhilfathi`
     - **Repository name:** `why-red`
     - **Workflow name:** `release.yml`
     - **Environment name:** `pypi`
3. **Verify the GitHub environment:**
   - The GitHub Actions environment `pypi` already exists in this repository and is restricted to `v*` tags. No secrets or long-lived API tokens are needed.
4. **Restore the PyPI publish job in `.github/workflows/release.yml`:**
   - Add `id-token: write` under top-level `permissions:` and restore the `publish` job using the SHA-pinned `pypa/gh-action-pypi-publish` action (`v1.14.2`):
     ```yaml
     permissions:
       contents: write
       id-token: write
     ```
     ```yaml
       publish:
         needs: build
         runs-on: ubuntu-latest
         environment: pypi
         steps:
           - uses: actions/download-artifact@3e5f45b2cfb9172054b4087a40e8e0b5a5461e7c # v8.0.1
             with:
               name: dist
               path: dist/
           - uses: pypa/gh-action-pypi-publish@dc37677b2e1c63e2034f94d8a5b11f265b73ba33 # v1.14.2
     ```
5. **Optionally update `action.yml`:**
   - Switch the `Install why-red` step back from installing `$ACTION_PATH` to `uv tool install why-red==<version>` (and update `tests/test_action.py` accordingly).
6. **Update `README.md`:**
   - Replace the `git+https://` install lines with `uv tool install why-red` / `pipx install why-red` and restore the PyPI badges.
7. **Update `docs/ROADMAP.md`:**
   - Tick the deferred P0 (`PyPI package name why-red reserved`) and Future (`Publish to PyPI via Trusted Publishing`) checklist items.

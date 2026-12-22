# Releasing django-whiteneuron

A release is a reviewed pull request, then a tag on its merge commit, then a GitHub Release. Publishing the
GitHub Release is what uploads the package to PyPI and the base images to Docker Hub; a tag alone publishes nothing.

Below, `X` is the version without the `v` (for example `0.5.0.1`) and `DATE` is `YYYY-MM-DD`.

## 1. Release pull request

Branch `release/vX` from `main2.0` and change:

| File | What |
|---|---|
| `pyproject.toml` | `version = "X"` |
| `uv.lock` | run `uv lock` |
| `whiteneuron/__init__.py` | `__version__`, `__release_date__` |
| `CHANGELOG.md` | new `### vX (DATE) — latest` section on top; remove `— latest` from the previous one |
| `README.md` | the version shown at the top and the "Latest" section |
| `docs/reports/releases/DATE-vX.md` | release notes: summary, upgrade steps, breaking changes, rollback |

Run `bash scripts/build.sh` (CSS, CI's checks and tests, build; needs uv, npm and gettext), commit what it regenerates, and open the pull request
against `main2.0`. Merge once CI is green and the last commit is approved: a commit pushed after a review needs
another look.

## 2. Tag and publish

Tag the merge commit of the release pull request, not whatever `main2.0` has become since:

```bash
git fetch origin
MERGE=$(gh pr view release/vX --json mergeCommit --jq .mergeCommit.oid)
git tag -a vX -m "Release vX" "$MERGE"
git push origin vX
gh release create vX --verify-tag --title vX --notes-file docs/reports/releases/DATE-vX.md
```

The notes file is read from the working copy, so run this from a checkout that has the merged release.

The GitHub Release starts two workflows:

- **Publish to PyPI**: refuses a tag that is not `v` + the version in `pyproject.toml` or whose commit is not on
  `main2.0`, runs the CI jobs on the tag, builds and uploads.
- **Docker base images**: builds and pushes `django-whiteneuron-{alpine,debian}:vX`. It checks the tag against the
  version, but neither waits for CI nor checks that the commit is on `main2.0`.

## 3. Check

```bash
gh run list --event release --limit 2
uv run --no-project --python 3.13 --refresh-package django-whiteneuron --with django-whiteneuron==X \
  python -c "import whiteneuron; print(whiteneuron.__version__)"
```

Then move the pin of each project in its own pull request, following the upgrade notes.

## When something fails

- **A workflow failed for a passing reason** (network, runner): re-run its failed jobs, or
  `gh workflow run python-publish.yml --ref vX`. A branch is refused.
- **The tag check failed**: nothing was uploaded to PyPI. Delete the GitHub Release and the tag, then tag the right commit.
  If the version matched but the commit was not on `main2.0`, the Docker images were pushed: releasing the right
  commit under the same tag overwrites them.
- **CI failed on the tag**: PyPI has no `X`, but the images `vX` may already be on Docker Hub. Release the fix as the
  next version, and delete the `vX` images there so that no project builds from them.
- **The package is on PyPI but broken**: PyPI never accepts the same file name again. Yank the version on PyPI and
  release the next one; do not move the tag.

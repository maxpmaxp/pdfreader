# Releasing pdfreader

The GitHub Releases page is the only supported production release entry point.
Publishing a final GitHub release creates its tag and triggers the
`Publish release to PyPI` workflow.

## Credential and repository boundary

- Store a personal, project-scoped PyPI API token in the `PYPI_API_TOKEN`
  repository secret.
- Never use an employer or other organization account, token, private package
  index, artifact repository, or credential helper for this project.
- The publishing workflow installs build tools from `https://pypi.org/simple`
  and uploads distributions only to `https://upload.pypi.org/legacy/`.
- Keep alpha and beta GitHub releases marked as prereleases. Prereleases do not
  run the PyPI publishing job.

GitHub does not expose stored secret values. Before publishing, the repository
owner must confirm that `PYPI_API_TOKEN` contains the intended personal PyPI
token. Do not paste the token into an issue, pull request, workflow file, log,
or chat.

## Version consistency

`scripts/check_release_version.py` is run by the `package` CI job and by the
publishing workflow. It requires the same plain `X.Y.Z` version in:

- `setup.py` (`version = ...`)
- `pdfreader/__init__.py` (`__version__ = version = ...`)
- the first heading of `CHANGELOG.txt` (`pdfreader X.Y.Z`)
- the pinned install command in `doc/installation.rst`

`doc/conf.py` must keep deriving `version` and `release` from `pdfreader.version`.
When the publishing workflow runs it also passes the release tag as an argument,
so the tag must equal that version exactly.

Without an argument the script also accepts a development version
(`X.Y.Z.devN`, for example `0.3.0.dev0`) in `setup.py`, `pdfreader/__init__.py`
and the first `CHANGELOG.txt` heading (optionally `pdfreader X.Y.Z.devN
(unreleased)`). The pinned install command in `doc/installation.rst` then names
the latest published release and must be older than the development version.
With a tag argument only plain `X.Y.Z` is accepted and all four locations must
match it.

Run it locally before opening the release pull request:

    python scripts/check_release_version.py

## Release checklist

0. In the release pull request, update the four version locations above and
   compile the changelog fragments once; regular pull requests never touch them
   (they add a fragment in `changes/` instead, see `changes/README.rst`).
   Run `python scripts/changelog_fragments.py compile --version X.Y.Z` to preview
   the diff, then `... compile --version X.Y.Z --write`. It appends the
   fragments to the subsections of the top `CHANGELOG.txt` section for that
   version (creating subsections or the section when missing), sets its heading
   to `pdfreader X.Y.Z` and deletes the fragment files. Review the result, then
   run `python scripts/check_release_version.py X.Y.Z`.
1. Merge the release pull request after all required checks and reviews pass.
   Optionally dry-run the release verification first (see "Verifying the
   distributions" below).
2. Open <https://github.com/maxpmaxp/pdfreader/releases> and select
   **Draft a new release**.
3. Choose **Create new tag**, enter the exact package version such as `0.2.0`,
   and target the current `master` branch. The workflow requires the tagged
   commit to be an ancestor of `origin/master`.
4. Use the same version as the release title, review the generated notes, and
   leave **Set as a pre-release** cleared for a production release.
5. Select **Publish release**. The workflow verifies that the tag, `setup.py`,
   and `pdfreader.__version__` match before building and publishing.
6. Confirm that the `Publish release to PyPI` workflow succeeds and verify the
   new version at <https://pypi.org/project/pdfreader/>.
7. Confirm that Read the Docs builds `latest` and the new release tag.

## Verifying the distributions

`scripts/verify_dist.sh` builds the sdist and wheel, runs `twine check
--strict`, installs the wheel and the sdist into fresh virtual environments and
smoke-tests each from an empty directory outside the checkout (the installed
`pdfreader.__version__` and package metadata equal the expected version, text
is extracted from a tiny PDF the test generates, `python -m pdfreader --help`
runs). It uploads nothing and needs network access to PyPI for the build tools
and dependencies.

Dry run before tagging, from the release commit on `master`:

    sh scripts/verify_dist.sh --version X.Y.Z

Without `--version` the development version in `pdfreader/__init__.py` is
expected. `--python PYTHON` selects the interpreter and `--dist DIR` keeps the
built files. The **Release check** workflow (Actions tab, **Run workflow**,
optional `version` input) runs the same script on Python 3.10 and 3.14.

The publishing workflow runs this script in a `verify` job first; its `deploy`
job needs `verify` and uploads exactly the files that were verified.

## Release checklist for dev versions

The working tree normally carries a development version. Between releases:

1. Keep `X.Y.Z.devN` in `setup.py`, `pdfreader/__init__.py` and the first
   `CHANGELOG.txt` heading; leave the `doc/installation.rst` pin on the last
   published release.
2. Run `python scripts/check_release_version.py` with no argument. It must print
   `Version X.Y.Z.devN is consistent`.
3. Never pass a `.devN` value as the tag argument and never create a tag or
   GitHub release for it: tags must be plain `X.Y.Z`
   (`python scripts/check_release_version.py 0.3.0.dev0` is rejected).
4. Development builds are produced by the `package` CI job (`python -m build`,
   `twine check`) and uploaded as workflow artifacts only; they are not
   published to PyPI.
5. To cut a release, follow the release checklist above: the release pull
   request replaces `.devN` with the final version in the three version
   locations, moves the install pin to that version and drops `(unreleased)` from the
   changelog heading. Then run `python scripts/check_release_version.py X.Y.Z`.

Release tags are immutable. Do not move or reuse an existing version tag. PyPI
release files are also immutable; inspect any partial upload before retrying a
failed publishing job.

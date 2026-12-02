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

## Release checklist

1. Merge the release pull request after all required checks and reviews pass.
2. Open <https://github.com/maxpmaxp/pdfreader/releases> and select
   **Draft a new release**.
3. Choose **Create new tag**, enter the exact package version such as `0.1.16`,
   and target the current `master` branch.
4. Use the same version as the release title, review the generated notes, and
   leave **Set as a pre-release** cleared for a production release.
5. Select **Publish release**. The workflow verifies that the tag, `setup.py`,
   and `pdfreader.__version__` match before building and publishing.
6. Confirm that the `Publish release to PyPI` workflow succeeds and verify the
   new version at <https://pypi.org/project/pdfreader/>.
7. Confirm that Read the Docs builds `latest` and the new release tag.

Release tags are immutable. Do not move or reuse an existing version tag. PyPI
release files are also immutable; inspect any partial upload before retrying a
failed publishing job.

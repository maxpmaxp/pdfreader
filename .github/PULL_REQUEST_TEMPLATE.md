## What and why

<!-- One or two sentences. Link the issue if there is one: Fixes #123 -->

## Checklist

- [ ] `scripts/check_all.sh` passes (runs the same checks as CI; add `--quick` to skip the doc builds)
- [ ] `python -m pdfreader.tests` passes (new behavior has a regression test)
- [ ] `python scripts/check_stubs.py` passes if the public API changed
- [ ] Docs updated and `python -m sphinx -W -E -b html doc doc/_build/html` is warning-free
- [ ] No private or confidential PDFs in fixtures; any new sample is minimal and redistributable
- [ ] A changelog fragment is added in `changes/` (`<number>.<type>.rst`, or `<number>.skip.rst` if no entry is needed; see `changes/README.rst`)
- [ ] The release version and `CHANGELOG.txt` are untouched (maintainers do that in the release PR)

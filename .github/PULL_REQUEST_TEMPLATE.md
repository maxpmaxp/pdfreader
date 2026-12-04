## What and why

<!-- One or two sentences. Link the issue if there is one: Fixes #123 -->

## Checklist

- [ ] `python -m pdfreader.tests` passes (new behavior has a regression test)
- [ ] `python scripts/check_stubs.py` passes if the public API changed
- [ ] Docs updated and `python -m sphinx -W -E -b html doc doc/_build/html` is warning-free
- [ ] No private or confidential PDFs in fixtures; any new sample is minimal and redistributable
- [ ] The release version and `CHANGELOG.txt` are untouched (maintainers do that in the release PR)

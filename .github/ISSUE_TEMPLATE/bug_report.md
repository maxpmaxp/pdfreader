---
name: Bug report
about: Create a report to help us improve
title: "[BUG] "
labels: bug
assignees: maxpmaxp

---

**Do not attach private or confidential PDFs.** Public issues are visible to everyone.
If your file is sensitive, reduce it to a minimal PDF that still reproduces the problem
(see CONTRIBUTING.rst, "Reporting a bug"), or describe its structure instead.

**Describe the bug**
A clear and concise description of what the bug is.

**To Reproduce**
A short, self-contained snippet:
```python
from pdfreader import PDFDocument

fd = open("minimal.pdf", "rb")
doc = PDFDocument(fd)
```

**Traceback / actual output**
```
<full traceback>
```

**Minimal, non-confidential PDF**
Attach it (zip it if GitHub refuses the extension) or link to it.

**Expected behavior**
What you expected to happen.

**Environment**
 - pdfreader version [`python -c "import pdfreader; print(pdfreader.__version__)"`]:
 - Python version [`python --version`]:
 - OS:

**Additional context**
Anything else that helps.

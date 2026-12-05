#!/bin/sh
# Run the checks that CI runs for one Python version, in one command.
#
#   scripts/check_all.sh [--python PYTHON] [--quick] [--base REF]
#
#   --python PYTHON  interpreter to use (default: python3, else python)
#   --quick          skip the Sphinx steps (doctest, HTML build, JSON-LD, metadata)
#   --base REF       branch the changelog fragment check compares with
#                    (default: origin/master)
#
# Every step runs even when an earlier one fails; each prints one PASS, FAIL or
# SKIP line (the output of a failing step follows its FAIL line) and the exit
# status is non-zero if any step failed. Needs the extras and requirements
# listed in CONTRIBUTING.rst:
#   python -m pip install -e ".[test,docs,typing]" -r requirements.txt
set -eu

PYTHON=""
QUICK=0
BASE="origin/master"
while [ $# -gt 0 ]; do
    case "$1" in
        --python)
            [ $# -ge 2 ] || { echo "--python needs a value" >&2; exit 2; }
            PYTHON="$2"; shift 2 ;;
        --base)
            [ $# -ge 2 ] || { echo "--base needs a value" >&2; exit 2; }
            BASE="$2"; shift 2 ;;
        --quick) QUICK=1; shift ;;
        -h|--help)
            sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        *) echo "unknown argument: $1" >&2; exit 2 ;;
    esac
done
if [ -z "$PYTHON" ]; then
    if command -v python3 >/dev/null 2>&1; then PYTHON=python3; else PYTHON=python; fi
fi

cd "$(dirname "$0")/.."

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT HUP INT TERM
PASSED=0
FAILED=0
SKIPPED=0
FAILED_NAMES=""

# run_step NAME COMMAND [ARGS...]: run one gate, log its output, never abort.
run_step() {
    name="$1"; shift
    log="$WORK/step.log"
    if "$@" >"$log" 2>&1; then
        echo "PASS  $name"
        PASSED=$((PASSED + 1))
    else
        echo "FAIL  $name"
        sed 's/^/      | /' "$log" | tail -n 40
        FAILED=$((FAILED + 1))
        FAILED_NAMES="$FAILED_NAMES
  - $name"
    fi
}

skip_step() {
    echo "SKIP  $1 ($2)"
    SKIPPED=$((SKIPPED + 1))
}

step_flake8() {
    "$PYTHON" -m flake8 pdfreader benchmarks scripts fuzz setup.py doc/conf.py \
        --count --show-source --statistics
}

step_benchmarks() {
    "$PYTHON" benchmarks/run.py --list &&
    "$PYTHON" -m unittest benchmarks.test_benchmarks benchmarks.test_boundary_scans \
        benchmarks.test_report
}

step_unit_tests() {
    "$PYTHON" -m coverage run -m pdfreader.tests &&
    "$PYTHON" -m coverage report
}

step_script_tests() {
    for script in scripts/*.sh; do sh -n "$script" || return 1; done &&
    "$PYTHON" -m unittest scripts.test_changelog_fragments scripts.test_check_all
}

step_doctest() {
    "$PYTHON" -m sphinx -E -b doctest doc "$WORK/doctest"
}

step_html() {
    "$PYTHON" -m sphinx -W --keep-going -E -b html doc "$WORK/html"
}

step_jsonld() {
    "$PYTHON" - "$WORK/html" <<'PY'
import glob, json, re, sys
pages = glob.glob(sys.argv[1] + "/**/*.html", recursive=True)
assert pages, "no HTML pages were built"
for path in pages:
    blocks = re.findall(
        r'<script type="application/ld\+json">(.*?)</script>',
        open(path, encoding="utf-8").read(),
        re.S,
    )
    assert len(blocks) == 1, path
    assert json.loads(blocks[0])["@type"] == "SoftwareSourceCode", path
print("JSON-LD ok on {} pages".format(len(pages)))
PY
}

step_docs_metadata() {
    "$PYTHON" scripts/check_docs_metadata.py "$WORK/html"
}

step_changelog() {
    "$PYTHON" scripts/changelog_fragments.py check --base "$BASE"
}

echo "check_all: $("$PYTHON" -c 'import sys; print(sys.version.split()[0])') ($PYTHON)"

run_step "public type stubs"            "$PYTHON" scripts/check_stubs.py
run_step "flake8 (blocking set)"        step_flake8
run_step "benchmark harness tests"      step_benchmarks
run_step "unit tests with coverage"     step_unit_tests
run_step "script tests"                 step_script_tests
if [ "$QUICK" -eq 1 ]; then
    skip_step "sphinx doctest"          "--quick"
    skip_step "sphinx html (-W)"        "--quick"
    skip_step "docs JSON-LD"            "--quick"
    skip_step "docs metadata"           "--quick"
else
    run_step "sphinx doctest"           step_doctest
    run_step "sphinx html (-W)"         step_html
    run_step "docs JSON-LD"             step_jsonld
    run_step "docs metadata"            step_docs_metadata
fi
run_step "release version consistency"  "$PYTHON" scripts/check_release_version.py
run_step "example PDFs match generators" "$PYTHON" scripts/check_example_pdfs.py
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    run_step "changelog fragment"       step_changelog
else
    skip_step "changelog fragment"      "not a git checkout"
fi

echo
echo "check_all: $PASSED passed, $FAILED failed, $SKIPPED skipped"
if [ "$FAILED" -ne 0 ]; then
    echo "Failed steps:$FAILED_NAMES"
    exit 1
fi
echo "check_all: OK"

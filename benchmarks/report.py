#!/usr/bin/env python
"""Render a concise, advisory Markdown report for a benchmark result."""

import argparse
import json
import sys

try:
    from benchmarks.compare import METRICS, _format_change, compare_results
except ImportError:
    from compare import METRICS, _format_change, compare_results


def _read(path):
    with open(path) as source:
        return json.load(source)


def _display(value, fallback="unknown"):
    if value in (None, ""):
        return fallback
    return str(value).replace("|", "\\|").replace("\n", " ")


def _revision(result):
    revision = result.get("revision", {})
    if not isinstance(revision, dict):
        raise ValueError("benchmark revision must be an object")
    return revision.get("sha") or "unknown"


def _workload_summary(result):
    workload = result.get("workload", {})
    cases = workload.get("cases") or result.get("cases", {})
    configuration = result.get("configuration", {})
    repeat = configuration.get("repeat", workload.get("repeat"))
    measurement = workload.get("measurement")
    if measurement is None:
        measurement = (
            "semantic-only"
            if configuration.get("check_only")
            else "runtime-and-memory"
        )
    return "{} cases; repeat {}; {}".format(
        len(cases), _display(repeat), _display(measurement)
    )


def _metadata_lines(label, result):
    environment = result.get("environment") or {}
    revision = result.get("revision", {})
    if not isinstance(revision, dict):
        raise ValueError("benchmark revision must be an object")
    revision_text = _display(_revision(result))
    head_sha = revision.get("head_sha")
    if head_sha and head_sha != revision.get("sha"):
        revision_text += "; PR head {}".format(_display(head_sha))
    return [
        "{} revision: `{}`; Python `{}`; platform `{}`.".format(
            label,
            revision_text,
            _display(environment.get("python_version")),
            _display(environment.get("platform")),
        ),
        "{} workload: {}.".format(label, _workload_summary(result)),
    ]


def render_report(
    candidate,
    baseline=None,
    baseline_label="master",
    baseline_error=None,
    baseline_sha=None,
):
    lines = ["## pdfreader benchmark comparison", ""]
    lines.extend(_metadata_lines("Candidate", candidate))
    lines.append("")

    if baseline is None:
        if baseline_error is not None:
            lines.append(
                "Baseline: unavailable; the retained result could not be "
                "read ({}). Measurements are advisory.".format(
                    _display(baseline_error)
                )
            )
            return "\n".join(lines) + "\n"
        lines.append(
            "Baseline: unavailable; no retained exact `master` result was "
            "found. Measurements are advisory."
        )
        return "\n".join(lines) + "\n"

    try:
        comparison = compare_results(baseline, candidate, baseline_sha)
        lines.extend(
            _metadata_lines("Baseline ({})".format(baseline_label), baseline)
        )
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        lines.append(
            "Baseline: unavailable; the retained result was not comparable "
            "({}). Measurements are advisory.".format(_display(error))
        )
        return "\n".join(lines) + "\n"

    lines.append("")
    lines.append(
        "Relative changes are candidate versus baseline; timing and memory "
        "measurements are advisory and have no regression threshold."
    )
    lines.append("")
    lines.append("| Case | Wall time | Python peak | Max RSS | Semantics |")
    lines.append("| --- | ---: | ---: | ---: | --- |")
    for name, case in sorted(comparison["cases"].items()):
        changes = [
            _format_change(case["metrics"][metric]["relative_change"])
            for metric in METRICS
        ]
        lines.append(
            "| `{}` | {} | {} | {} | {} |".format(
                _display(name),
                changes[0],
                changes[1],
                changes[2],
                "match" if case["semantics_match"] else "CHANGED",
            )
        )
    if comparison["missing_from_base"]:
        lines.append(
            "New cases: `{}`.".format(
                _display("`, `".join(comparison["missing_from_base"]))
            )
        )
    if comparison["missing_from_candidate"]:
        lines.append(
            "Missing cases: `{}`.".format(
                _display("`, `".join(comparison["missing_from_candidate"]))
            )
        )
    return "\n".join(lines) + "\n"


def _parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", help="Candidate benchmark JSON")
    parser.add_argument(
        "--baseline", help="Optional exact-master benchmark JSON"
    )
    parser.add_argument(
        "--baseline-label", default="master", help="Label for the baseline"
    )
    parser.add_argument(
        "--baseline-sha", help="Expected commit SHA for a schema v2 baseline"
    )
    parser.add_argument("--output", default="-", help="Write Markdown to this path")
    return parser.parse_args(argv)


def main(argv=None):
    args = _parse_args(argv)
    candidate = _read(args.candidate)
    baseline = None
    baseline_error = None
    if args.baseline:
        try:
            baseline = _read(args.baseline)
        except (IOError, OSError, TypeError, ValueError) as error:
            baseline_error = error
    report = render_report(
        candidate, baseline, args.baseline_label, baseline_error, args.baseline_sha
    )
    if args.output == "-":
        sys.stdout.write(report)
    else:
        with open(args.output, "w") as destination:
            destination.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

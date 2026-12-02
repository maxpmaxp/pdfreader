#!/usr/bin/env python
"""Report relative benchmark changes without enforcing noisy thresholds."""

import argparse
import json
import math
import sys


METRICS = ("median_seconds", "python_peak_bytes", "max_rss_bytes")
ENVIRONMENT_KEYS = (
    "external_pages",
    "external_random_count",
    "implementation",
    "platform",
    "python_version",
)
LEGACY_CASE_FIXTURES = {
    "parse_form": "example-form.pdf",
    "parse_tutorial": "tutorial-example.pdf",
    "render_form": "example-form.pdf",
    "render_tutorial": "tutorial-example.pdf",
}


def _relative_change(base, candidate):
    for label, value in (("base", base), ("candidate", candidate)):
        if value is not None and not math.isfinite(float(value)):
            raise ValueError(
                "{} benchmark metric must be finite, got {!r}".format(
                    label, value
                )
            )
    if base in (None, 0) or candidate is None:
        return None
    return (float(candidate) / float(base)) - 1.0


def _comparable_environment(result):
    environment = result.get("environment", {})
    return dict((key, environment.get(key)) for key in ENVIRONMENT_KEYS)


def _common_fixtures(base, candidate):
    base_fixtures = base.get("environment", {}).get("fixture_sha256", {})
    candidate_fixtures = candidate.get("environment", {}).get(
        "fixture_sha256", {}
    )
    common_names = sorted(set(base_fixtures) & set(candidate_fixtures))
    return {
        "base": dict((name, base_fixtures[name]) for name in common_names),
        "candidate": dict(
            (name, candidate_fixtures[name]) for name in common_names
        ),
    }


def compare_results(base, candidate):
    if base.get("schema_version") != candidate.get("schema_version"):
        raise ValueError("Benchmark result schemas do not match")
    base_environment = _comparable_environment(base)
    candidate_environment = _comparable_environment(candidate)
    common_fixtures = _common_fixtures(base, candidate)
    if (
        base_environment != candidate_environment
        or common_fixtures["base"] != common_fixtures["candidate"]
    ):
        raise ValueError(
            "Benchmark environments do not match: "
            "base={!r}, candidate={!r}, common fixtures={!r}".format(
                base_environment, candidate_environment, common_fixtures
            )
        )

    comparisons = {}
    common_cases = sorted(set(base["cases"]) & set(candidate["cases"]))
    for name in common_cases:
        base_case = base["cases"][name]
        candidate_case = candidate["cases"][name]
        base_digest = base_case.get("fixture_sha256")
        candidate_digest = candidate_case.get("fixture_sha256")
        if base_digest is not None and candidate_digest is not None:
            inputs_match = base_digest == candidate_digest
        else:
            known_digest = (
                base_digest if base_digest is not None else candidate_digest
            )
            fixture_name = LEGACY_CASE_FIXTURES.get(name)
            if fixture_name is not None:
                expected_digest = common_fixtures["base"].get(fixture_name)
                inputs_match = expected_digest is not None and known_digest in (
                    None,
                    expected_digest,
                )
            else:
                matched_digests = set(common_fixtures["base"].values())
                inputs_match = len(matched_digests) == 1 and known_digest in (
                    None,
                    next(iter(matched_digests)),
                )
        if not inputs_match:
            raise ValueError(
                "Benchmark input does not match for shared case {}: "
                "base={!r}, candidate={!r}".format(
                    name, base_digest, candidate_digest
                )
            )
        metrics = {}
        for metric in METRICS:
            base_value = base_case.get(metric)
            candidate_value = candidate_case.get(metric)
            metrics[metric] = {
                "base": base_value,
                "candidate": candidate_value,
                "relative_change": _relative_change(base_value, candidate_value),
            }
        comparisons[name] = {
            "metrics": metrics,
            "semantics_match": (
                base_case.get("semantic_sha256")
                == candidate_case.get("semantic_sha256")
                and base_case.get("facts") == candidate_case.get("facts")
            ),
        }

    return {
        "cases": comparisons,
        "missing_from_base": sorted(set(candidate["cases"]) - set(base["cases"])),
        "missing_from_candidate": sorted(set(base["cases"]) - set(candidate["cases"])),
        "environment": dict(
            base_environment, fixture_sha256=common_fixtures["base"]
        ),
        "schema_version": base.get("schema_version"),
    }


def _format_change(value):
    if value is None:
        return "n/a"
    return "{:+.1f}%".format(value * 100.0)


def _write_text(comparison, destination):
    destination.write(
        "case                              runtime       python peak       max RSS  semantics\n"
    )
    destination.write("-" * 88 + "\n")
    for name, case in sorted(comparison["cases"].items()):
        changes = [
            _format_change(case["metrics"][metric]["relative_change"])
            for metric in METRICS
        ]
        destination.write(
            "{:<32} {:>10} {:>17} {:>13}  {}\n".format(
                name,
                changes[0],
                changes[1],
                changes[2],
                "match" if case["semantics_match"] else "CHANGED",
            )
        )
    if comparison["missing_from_base"]:
        destination.write(
            "new cases: {}\n".format(", ".join(comparison["missing_from_base"]))
        )
    if comparison["missing_from_candidate"]:
        destination.write(
            "missing cases: {}\n".format(
                ", ".join(comparison["missing_from_candidate"])
            )
        )


def _parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Compare candidate benchmarks with saved merge-base results."
    )
    parser.add_argument("base", help="Merge-base benchmark JSON")
    parser.add_argument("candidate", help="Candidate benchmark JSON")
    parser.add_argument(
        "--output",
        help="Also write the machine-readable comparison to this JSON path.",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = _parse_args(argv)
    with open(args.base) as source:
        base = json.load(source)
    with open(args.candidate) as source:
        candidate = json.load(source)
    comparison = compare_results(base, candidate)
    _write_text(comparison, sys.stdout)
    if args.output:
        with open(args.output, "w") as destination:
            json.dump(
                comparison,
                destination,
                allow_nan=False,
                indent=2,
                sort_keys=True,
            )
            destination.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

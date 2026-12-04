#!/usr/bin/env python
"""Report relative benchmark changes without enforcing noisy thresholds."""

import argparse
import json
import math
import sys


METRICS = ("median_seconds", "python_peak_bytes", "max_rss_bytes")
SUPPORTED_SCHEMA_VERSIONS = (1, 2)
ENVIRONMENT_KEYS = (
    "external_pages",
    "external_random_count",
    "implementation",
    "platform",
    "python_version",
)
LEGACY_CASE_FIXTURES = {
    "parse_form": "maple-hollow-registration-packet.pdf",
    "parse_tutorial": "library-annual-report.pdf",
    "render_form": "maple-hollow-registration-packet.pdf",
    "render_tutorial": "library-annual-report.pdf",
}


def _validate_result(label, result, expected_revision_sha=None):
    if not isinstance(result, dict):
        raise ValueError("Malformed {} benchmark result: expected an object".format(label))
    if result.get("schema_version") not in SUPPORTED_SCHEMA_VERSIONS:
        raise ValueError(
            "Unsupported {} benchmark result schema: {}".format(
                label, result.get("schema_version")
            )
        )
    environment = result.get("environment")
    if not isinstance(environment, dict):
        raise ValueError(
            "Malformed {} benchmark result: environment must be an object".format(
                label
            )
        )
    if not isinstance(environment.get("fixture_sha256"), dict):
        raise ValueError(
            "Malformed {} benchmark result: fixture hashes must be an object".format(
                label
            )
        )
    cases = result.get("cases")
    configuration = result.get("configuration")
    revision = result.get("revision")
    workload = result.get("workload")
    if expected_revision_sha is not None and result["schema_version"] != 2:
        raise ValueError(
            "Exact-SHA baseline comparison requires schema version 2 metadata"
        )
    if result["schema_version"] == 2:
        if not isinstance(configuration, dict):
            raise ValueError(
                "Malformed {} benchmark result: configuration is required".format(
                    label
                )
            )
        if not isinstance(revision, dict) or not isinstance(
            revision.get("sha"), str
        ):
            raise ValueError(
                "Malformed {} benchmark result: revision metadata is required".format(
                    label
                )
            )
        if expected_revision_sha is not None and revision["sha"] != expected_revision_sha:
            raise ValueError(
                "{} benchmark result revision does not match expected SHA: "
                "expected {!r}, got {!r}".format(
                    label, expected_revision_sha, revision["sha"]
                )
            )
        if not isinstance(configuration.get("check_only"), bool) or not isinstance(
            configuration.get("memory_sample"), bool
        ):
            raise ValueError(
                "Malformed {} benchmark result: measurement configuration is required".format(
                    label
                )
            )
        repeat = configuration.get("repeat")
        if isinstance(repeat, bool) or not isinstance(repeat, int) or repeat < 1:
            raise ValueError(
                "Malformed {} benchmark result: repeat must be positive".format(label)
            )
        if configuration["memory_sample"] != (not configuration["check_only"]):
            raise ValueError(
                "Malformed {} benchmark result: memory sampling does not match "
                "check-only mode".format(label)
            )
        if not isinstance(workload, dict) or not isinstance(
            workload.get("cases"), list
        ):
            raise ValueError(
                "Malformed {} benchmark result: workload cases are required".format(
                    label
                )
            )
        if not isinstance(workload.get("python_hash_seed"), str):
            raise ValueError(
                "Malformed {} benchmark result: python hash seed is required".format(
                    label
                )
            )
        measurement = workload.get("measurement")
        expected_measurement = (
            "semantic-only" if configuration["check_only"] else "runtime-and-memory"
        )
        if measurement != expected_measurement:
            raise ValueError(
                "Malformed {} benchmark result: workload measurement does not "
                "match configuration".format(label)
            )
        if workload.get("repeat") != repeat:
            raise ValueError(
                "Malformed {} benchmark result: workload repeat does not match "
                "configuration".format(label)
            )
        for field in ("external_pages", "external_random_count"):
            if field not in workload:
                raise ValueError(
                    "Malformed {} benchmark result: workload {} is required".format(
                        label, field
                    )
                )
        external_pages = workload["external_pages"]
        if external_pages is not None and (
            not isinstance(external_pages, list)
            or not external_pages
            or any(
                isinstance(page, bool)
                or not isinstance(page, int)
                or page < 1
                for page in external_pages
            )
        ):
            raise ValueError(
                "Malformed {} benchmark result: external pages are invalid".format(
                    label
                )
            )
        external_random_count = workload["external_random_count"]
        if external_random_count is not None and (
            isinstance(external_random_count, bool)
            or not isinstance(external_random_count, int)
            or external_random_count < 1
        ):
            raise ValueError(
                "Malformed {} benchmark result: external random count is invalid".format(
                    label
                )
            )
        if environment.get("external_pages") != external_pages:
            raise ValueError(
                "Malformed {} benchmark result: workload external pages do not "
                "match environment".format(label)
            )
        if environment.get("external_random_count") != external_random_count:
            raise ValueError(
                "Malformed {} benchmark result: workload external random count "
                "does not match environment".format(label)
            )
        workload_names = []
        workload_fixtures = {}
        for definition in workload["cases"]:
            if not isinstance(definition, dict) or not all(
                isinstance(definition.get(key), str)
                for key in ("fixture", "name", "operation")
            ):
                raise ValueError(
                    "Malformed {} benchmark result: workload case definitions "
                    "must contain fixture, name, and operation".format(label)
                )
            workload_names.append(definition["name"])
            workload_fixtures[definition["name"]] = definition["fixture"]
        if not workload_names or len(set(workload_names)) != len(workload_names):
            raise ValueError(
                "Malformed {} benchmark result: workload cases must be unique".format(
                    label
                )
            )
        if set(workload_names) != set(cases):
            raise ValueError(
                "Malformed {} benchmark result: workload cases do not match cases".format(
                    label
                )
            )
    if not isinstance(cases, dict) or not cases:
        raise ValueError(
            "Malformed {} benchmark result: cases must be a non-empty object".format(
                label
            )
        )
    for name, case in cases.items():
        if not isinstance(name, str) or not isinstance(case, dict):
            raise ValueError(
                "Malformed {} benchmark result: case entries must be objects".format(
                    label
                )
            )
        if not isinstance(case.get("facts"), dict) or not isinstance(
            case.get("semantic_sha256"), str
        ):
            raise ValueError(
                "Malformed {} benchmark result: case {} lacks semantic data".format(
                    label, name
                )
            )
        if result["schema_version"] == 2:
            required_metrics = ("median_seconds",)
            if not configuration["check_only"]:
                required_metrics += ("python_peak_bytes", "max_rss_bytes")
            for metric in required_metrics:
                if metric not in case or (
                    metric != "max_rss_bytes" and case[metric] is None
                ):
                    raise ValueError(
                        "Malformed {} benchmark result: case {} lacks {}".format(
                            label, name, metric
                        )
                    )
            fixture_digest = case.get("fixture_sha256")
            if not isinstance(fixture_digest, str) or not fixture_digest:
                raise ValueError(
                    "Malformed {} benchmark result: case {} lacks fixture digest".format(
                        label, name
                    )
                )
            fixture_name = workload_fixtures[name]
            environment_fixture_name = (
                "external" if fixture_name == "__external__" else fixture_name
            )
            if environment.get("fixture_sha256", {}).get(
                environment_fixture_name
            ) != fixture_digest:
                raise ValueError(
                    "Malformed {} benchmark result: case {} fixture digest is "
                    "not linked to its environment fixture".format(label, name)
                )
        for metric in METRICS:
            if metric in case:
                _finite_metric(label, case[metric])


def _finite_metric(label, value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(
            "{} benchmark metric must be numeric, got {!r}".format(label, value)
        )
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(
            "{} benchmark metric must be numeric, got {!r}".format(label, value)
        )
    if not math.isfinite(numeric):
        raise ValueError(
            "{} benchmark metric must be finite, got {!r}".format(label, value)
        )
    if numeric < 0:
        raise ValueError(
            "{} benchmark metric must be non-negative, got {!r}".format(
                label, value
            )
        )
    return numeric


def _relative_change(base, candidate):
    base_value = _finite_metric("base", base)
    candidate_value = _finite_metric("candidate", candidate)
    if base_value is None or base_value == 0 or candidate_value is None:
        return None
    try:
        change = (candidate_value / base_value) - 1.0
    except (OverflowError, ZeroDivisionError):
        raise ValueError(
            "Benchmark metric change could not be computed: "
            "base={!r}, candidate={!r}".format(base, candidate)
        )
    if not math.isfinite(change):
        raise ValueError(
            "Benchmark metric change must be finite: "
            "base={!r}, candidate={!r}".format(base, candidate)
        )
    return change


def _comparable_environment(result):
    environment = result.get("environment", {})
    return dict((key, environment.get(key)) for key in ENVIRONMENT_KEYS)


def _comparable_workload(result):
    """Return workload inputs that can make two measurements incomparable.

    Schema v1 did not have a workload object, so retain the values that were
    already present in its environment when comparing old retained results.
    Repeat counts and memory sampling are intentionally excluded: they change
    measurement precision, not the workload being measured.
    """
    environment = result.get("environment", {})
    workload = result.get("workload", {})
    definitions = None
    if isinstance(workload, dict) and workload.get("cases") is not None:
        definitions = dict(
            (
                definition["name"],
                (definition["fixture"], definition["operation"]),
            )
            for definition in workload["cases"]
        )
    return {
        "cases": definitions,
        "external_pages": workload.get(
            "external_pages", environment.get("external_pages")
        ),
        "external_random_count": workload.get(
            "external_random_count", environment.get("external_random_count")
        ),
        "measurement": workload.get("measurement"),
        "python_hash_seed": workload.get("python_hash_seed"),
        "repeat": workload.get("repeat"),
        "use_mmap": workload.get(
            "use_mmap", environment.get("use_mmap", False)
        ),
    }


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


def compare_results(base, candidate, expected_base_sha=None):
    for label, result in (("base", base), ("candidate", candidate)):
        _validate_result(
            label,
            result,
            expected_base_sha if label == "base" else None,
        )
    base_environment = _comparable_environment(base)
    candidate_environment = _comparable_environment(candidate)
    base_workload = _comparable_workload(base)
    candidate_workload = _comparable_workload(candidate)
    common_fixtures = _common_fixtures(base, candidate)
    if (
        base_environment != candidate_environment
        or base_workload["external_pages"]
        != candidate_workload["external_pages"]
        or base_workload["external_random_count"]
        != candidate_workload["external_random_count"]
        or (
            base_workload["python_hash_seed"] is not None
            and candidate_workload["python_hash_seed"] is not None
            and base_workload["python_hash_seed"]
            != candidate_workload["python_hash_seed"]
        )
        or (
            base_workload["measurement"] is not None
            and candidate_workload["measurement"] is not None
            and base_workload["measurement"] != candidate_workload["measurement"]
        )
        or (
            base_workload["repeat"] is not None
            and candidate_workload["repeat"] is not None
            and base_workload["repeat"] != candidate_workload["repeat"]
        )
        or base_workload["use_mmap"] != candidate_workload["use_mmap"]
        or (
            base_workload["cases"] is not None
            and candidate_workload["cases"] is not None
            and any(
                base_workload["cases"][name]
                != candidate_workload["cases"][name]
                for name in set(base_workload["cases"])
                & set(candidate_workload["cases"])
            )
        )
        or common_fixtures["base"] != common_fixtures["candidate"]
    ):
        raise ValueError(
            "Benchmark environments do not match: "
            "base={!r}, candidate={!r}, workloads={!r}/{!r}, "
            "common fixtures={!r}".format(
                base_environment,
                candidate_environment,
                base_workload,
                candidate_workload,
                common_fixtures,
            )
        )

    comparisons = {}
    common_cases = sorted(set(base["cases"]) & set(candidate["cases"]))
    for name in common_cases:
        base_case = base["cases"][name]
        candidate_case = candidate["cases"][name]
        base_statistics = base_case.get("object_statistics")
        candidate_statistics = candidate_case.get("object_statistics")
        base_input_mapped = (
            base_statistics.get("input_mapped")
            if isinstance(base_statistics, dict)
            else None
        )
        candidate_input_mapped = (
            candidate_statistics.get("input_mapped")
            if isinstance(candidate_statistics, dict)
            else None
        )
        if (
            base_input_mapped is not None
            and candidate_input_mapped is not None
            and base_input_mapped != candidate_input_mapped
        ):
            raise ValueError(
                "Benchmark input modes do not match for {}: "
                "base={!r}, candidate={!r}".format(
                    name, base_input_mapped, candidate_input_mapped
                )
            )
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
        "schema_version": max(
            base.get("schema_version"), candidate.get("schema_version")
        ),
        "workload": base_workload,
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

import hashlib
import io
import os
import tempfile
import unittest
from unittest import mock

import benchmarks.run as benchmark_run
from benchmarks.compare import compare_results
from benchmarks.fixtures import (
    FIXTURES,
    NAVIGATION_PAGE_TREE_LEAVES,
    NAVIGATION_PAGE_TREE_PAGES,
    PAGE_TREE_DEPTH,
    deep_page_tree_pdf,
    fixture_bytes,
    navigation_page_tree_pdf,
)
from benchmarks.run import ALL_CASES_BY_NAME, _facts, _render_selected_case
from pdfreader import CacheLimits
from pdfreader.document import PDFDocument
import pdfreader.input as input_module


EXPECTED_FIXTURES = {
    "generated-deep-page-tree.pdf": (
        24665,
        "8d16c148a312a0482f49ecc80f8104bb0c37d07c28ee60b210e3ab195af59128",
    ),
    "generated-navigation-page-tree.pdf": (
        46185,
        "5fbd56c038a1194baeb4adaf14f0d7656c068b8b82240f67ce5baf1a22bfca1d",
    ),
    "generated-large-stream.pdf": (
        2097599,
        "f02658cb2f136e3d80f44d3c6e248c3a868d795538eea785bb2a17d04d5acba7",
    ),
    "generated-object-stream.pdf": (
        15706,
        "ffce6302e38b6bfe134f27fac25fe2c618c31caae43e1a2217ee37660823b59c",
    ),
    "generated-xref-heavy.pdf": (
        869182,
        "1420685c8d0ba64758ffecfefa1afc6ba8bdc8d30bba3c5721096343696749c4",
    ),
    "generated-ccitt-group4.pdf": (
        110428,
        "7ca232c4857065f0ca8b882718b6ad0e81c98cb0557155075c5d3adef47bdc0a",
    ),
    "generated-selective-resources.pdf": (
        14091,
        "02bbee5cefd462019d00c8963573c8538037bac5a3942230012ea1bbe860c17b",
    ),
}


class GeneratedFixtureTests(unittest.TestCase):

    def test_fixture_bytes_are_deterministic(self):
        self.assertEqual(set(EXPECTED_FIXTURES), set(FIXTURES))
        for name, expected in EXPECTED_FIXTURES.items():
            first = fixture_bytes(name)
            second = fixture_bytes(name)
            self.assertEqual(first, second)
            self.assertEqual(expected[0], len(first))
            self.assertEqual(expected[1], hashlib.sha256(first).hexdigest())

    def test_mmap_benchmark_reports_mapped_external_input(self):
        if input_module._mmap is None:
            self.skipTest("mmap is unavailable on this platform")
        case = ALL_CASES_BY_NAME["external_initialize"]
        with tempfile.NamedTemporaryFile(suffix=".pdf") as source:
            source.write(navigation_page_tree_pdf())
            source.flush()
            with open(source.name, "rb") as stream:
                owner, unused_result, unused_summary, unused_elapsed = (
                    benchmark_run._execute_case(
                        case,
                        stream,
                        selected_pages=[1],
                        random_count=1,
                        use_mmap=True,
                    )
                )
                try:
                    self.assertTrue(owner._input.is_mapped)
                    self.assertTrue(
                        benchmark_run._document_statistics(owner)["input_mapped"]
                    )
                finally:
                    owner.close()

    def test_object_stream_case_reports_lazy_materialization(self):
        case = ALL_CASES_BY_NAME["resolve_object_stream"]
        owner, selected, summary, unused_elapsed = benchmark_run._execute_case(
            case,
            io.BytesIO(fixture_bytes(case.fixture)),
            selected_pages=[],
            random_count=0,
        )

        self.assertEqual([10, 137, 265], summary["selected_ordinals"])
        self.assertEqual(3, len(selected))
        self.assertEqual(
            {
                "object_stream_cached": 3,
                "object_stream_evicted": 1,
                "object_stream_indexed": 256,
                "object_stream_parsed": 3,
            },
            dict(
                (key, value)
                for key, value in benchmark_run._document_statistics(owner).items()
                if key.startswith("object_stream_")
            ),
        )
        self.assertEqual(6, len(owner.registry.known_indirect_objects))

    def test_full_object_stream_case_reuses_decoded_payload(self):
        case = ALL_CASES_BY_NAME["resolve_full_object_stream"]
        owner, selected, summary, unused_elapsed = benchmark_run._execute_case(
            case,
            io.BytesIO(fixture_bytes(case.fixture)),
            selected_pages=[],
            random_count=0,
        )

        self.assertEqual(256, len(selected))
        self.assertEqual(10, summary["selected_ordinals"][0])
        self.assertEqual(265, summary["selected_ordinals"][-1])
        self.assertEqual(
            {
                "object_stream_cached": 256,
                "object_stream_evicted": 1,
                "object_stream_indexed": 256,
                "object_stream_parsed": 256,
            },
            dict(
                (key, value)
                for key, value in benchmark_run._document_statistics(owner).items()
                if key.startswith("object_stream_")
            ),
        )
        self.assertEqual(259, len(owner.registry.known_indirect_objects))

    def test_page_lookup_leaves_later_page_and_contents_unresolved(self):
        document = PDFDocument(io.BytesIO(navigation_page_tree_pdf()))
        first_page = (
            2 + PAGE_TREE_DEPTH + 1 + NAVIGATION_PAGE_TREE_LEAVES
        )
        target_page = first_page + 199
        next_page = target_page + 1
        content_object = first_page + NAVIGATION_PAGE_TREE_PAGES

        page = document.page(200)

        self.assertEqual(200, page.BenchmarkPage)
        self.assertIn((target_page, 0), document._resolved_objects)
        self.assertNotIn((next_page, 0), document._resolved_objects)
        self.assertNotIn((content_object, 0), document._resolved_objects)

    def test_page_tree_invalidation_does_not_resolve_cached_siblings(self):
        document = PDFDocument(io.BytesIO(navigation_page_tree_pdf()))
        branch = document.root.Pages
        for unused in range(PAGE_TREE_DEPTH):
            branch = branch.Kids[0]
        branch.Kids[0]
        resolved_before = set(document._resolved_objects)

        document.invalidate_page_tree()

        self.assertIn((51, 0), resolved_before)
        self.assertEqual(resolved_before, set(document._resolved_objects))
        self.assertNotIn((52, 0), document._resolved_objects)

    def test_page_tree_invalidation_preserves_real_in_place_mutation(self):
        document = PDFDocument(io.BytesIO(navigation_page_tree_pdf()))
        branch = document.root.Pages
        for unused in range(PAGE_TREE_DEPTH):
            branch = branch.Kids[0]
        second_leaf = branch.Kids[1]
        branch.Kids[:] = [second_leaf]

        document.invalidate_page_tree()

        self.assertEqual(17, document.page(1).BenchmarkPage)

    def test_bounded_page_tree_preserves_progress_across_eviction_and_clear(self):
        document = PDFDocument(
            io.BytesIO(navigation_page_tree_pdf()),
            cache_limits=CacheLimits(
                resolved_objects=1,
                registry_objects=4,
                pages=1,
            ),
        )

        self.assertEqual(200, document.page(200).BenchmarkPage)
        before = document.page_tree_statistics
        self.assertEqual(100, document.page(100).BenchmarkPage)
        after_eviction = document.page_tree_statistics

        self.assertEqual(before["children_visited"], after_eviction["children_visited"])
        self.assertEqual(0, after_eviction["generation"])

        document.clear_caches()
        after_clear = document.page_tree_statistics
        self.assertEqual(200, after_clear["discovered_pages"])
        self.assertEqual(after_eviction["pending_depth"], after_clear["pending_depth"])
        self.assertEqual(220, document.page(220).BenchmarkPage)
        self.assertEqual(0, document.page_tree_statistics["generation"])

    def test_bounded_object_stream_case_limits_retained_values(self):
        case = ALL_CASES_BY_NAME["resolve_bounded_object_stream"]
        owner, selected, summary, unused_elapsed = benchmark_run._execute_case(
            case,
            io.BytesIO(fixture_bytes(case.fixture)),
            selected_pages=[],
            random_count=0,
        )

        self.assertEqual(256, len(selected))
        self.assertEqual(list(range(10, 266)), summary["selected_ordinals"])
        self.assertLessEqual(len(owner._resolved_objects), 8)
        self.assertLessEqual(len(owner.registry.known_indirect_objects), 16)
        self.assertGreater(
            owner.cache_statistics["resolved_objects"]["evictions"], 0
        )
        self.assertGreater(
            owner.cache_statistics["registry_objects"]["evictions"], 0
        )
        statistics = benchmark_run._document_statistics(owner)
        self.assertEqual(8, statistics["resolved_objects_cache_max_size"])
        self.assertEqual(16, statistics["registry_objects_cache_max_size"])
        self.assertGreater(
            statistics["registry_objects_cache_evictions"], 0
        )


class ComparisonTests(unittest.TestCase):

    def _result(self, cases, fixture="fixture"):
        fixtures = (
            fixture
            if isinstance(fixture, dict)
            else {"fixture.pdf": fixture}
        )
        return {
            "schema_version": 1,
            "environment": {
                "fixture_sha256": fixtures,
                "implementation": "CPython",
                "platform": "test-platform",
                "python_version": "3.14.6",
            },
            "cases": cases,
        }

    def test_reports_relative_changes_without_thresholds(self):
        base = self._result(
            {
                "case": {
                    "facts": {"page_count": 1},
                    "median_seconds": 2.0,
                    "python_peak_bytes": 100,
                    "max_rss_bytes": None,
                    "semantic_sha256": "same",
                }
            }
        )
        candidate = self._result(
            {
                "case": {
                    "facts": {"page_count": 1},
                    "median_seconds": 1.0,
                    "python_peak_bytes": 110,
                    "max_rss_bytes": None,
                    "semantic_sha256": "same",
                }
            }
        )
        result = compare_results(base, candidate)
        case = result["cases"]["case"]
        self.assertEqual(-0.5, case["metrics"]["median_seconds"]["relative_change"])
        self.assertAlmostEqual(
            0.1, case["metrics"]["python_peak_bytes"]["relative_change"]
        )
        self.assertIsNone(case["metrics"]["max_rss_bytes"]["relative_change"])
        self.assertTrue(case["semantics_match"])

    def test_accepts_retained_v1_results_with_new_v2_results(self):
        base = self._result(
            {"case": {"facts": {}, "semantic_sha256": "same"}}
        )
        candidate = self._result(
            {
                "case": {
                    "facts": {},
                    "fixture_sha256": "fixture",
                    "semantic_sha256": "same",
                }
            }
        )
        candidate["schema_version"] = 2
        candidate["cases"]["case"]["median_seconds"] = 1.0
        candidate["configuration"] = {
            "check_only": True,
            "memory_sample": False,
            "repeat": 1,
        }
        candidate["revision"] = {"sha": "candidate"}
        candidate["workload"] = {
            "cases": [
                {"fixture": "fixture.pdf", "name": "case", "operation": "parse"}
            ],
            "external_pages": None,
            "external_random_count": None,
            "measurement": "semantic-only",
            "python_hash_seed": "0",
            "repeat": 1,
        }

        result = compare_results(base, candidate)

        self.assertEqual(2, result["schema_version"])
        self.assertIn("case", result["cases"])

    def test_rejects_different_v2_workload_operation(self):
        def result(operation, use_mmap=False):
            value = self._result(
                {
                    "case": {
                        "facts": {},
                        "fixture_sha256": "fixture",
                        "median_seconds": 1.0,
                        "max_rss_bytes": None,
                        "python_peak_bytes": 100,
                        "semantic_sha256": "same",
                    }
                }
            )
            value["schema_version"] = 2
            value["configuration"] = {
                "check_only": False,
                "memory_sample": True,
                "repeat": 3,
            }
            value["revision"] = {"sha": "sha"}
            value["workload"] = {
                "cases": [
                    {
                        "fixture": "fixture.pdf",
                        "name": "case",
                        "operation": operation,
                    }
                ],
                "external_pages": None,
                "external_random_count": None,
                "measurement": "runtime-and-memory",
                "python_hash_seed": "0",
                "repeat": 3,
                "use_mmap": use_mmap,
            }
            return value

        with self.assertRaisesRegex(ValueError, "environments do not match"):
            compare_results(result("parse"), result("render"))
        with self.assertRaisesRegex(ValueError, "environments do not match"):
            compare_results(result("parse"), result("parse", use_mmap=True))

    def test_rejects_unexpected_v2_baseline_revision(self):
        value = self._result(
            {
                "case": {
                    "facts": {},
                    "fixture_sha256": "fixture",
                    "median_seconds": 1.0,
                    "max_rss_bytes": None,
                    "python_peak_bytes": 100,
                    "semantic_sha256": "same",
                }
            }
        )
        value["schema_version"] = 2
        value["configuration"] = {
            "check_only": False,
            "memory_sample": True,
            "repeat": 3,
        }
        value["revision"] = {"sha": "actual"}
        value["workload"] = {
            "cases": [
                {"fixture": "fixture.pdf", "name": "case", "operation": "parse"}
            ],
            "external_pages": None,
            "external_random_count": None,
            "measurement": "runtime-and-memory",
            "python_hash_seed": "0",
            "repeat": 3,
        }

        with self.assertRaisesRegex(ValueError, "does not match expected SHA"):
            compare_results(value, value, "expected")

    def test_rejects_v1_for_exact_sha_baseline_comparison(self):
        value = self._result(
            {"case": {"facts": {}, "semantic_sha256": "same"}}
        )
        with self.assertRaisesRegex(ValueError, "schema version 2"):
            compare_results(value, value, "expected")

    def test_rejects_null_required_v2_metrics(self):
        value = self._result(
            {
                "case": {
                    "facts": {},
                    "fixture_sha256": "fixture",
                    "median_seconds": None,
                    "semantic_sha256": "same",
                }
            }
        )
        value["schema_version"] = 2
        value["configuration"] = {
            "check_only": True,
            "memory_sample": False,
            "repeat": 1,
        }
        value["revision"] = {"sha": "sha"}
        value["workload"] = {
            "cases": [
                {"fixture": "fixture.pdf", "name": "case", "operation": "parse"}
            ],
            "external_pages": None,
            "external_random_count": None,
            "measurement": "semantic-only",
            "python_hash_seed": "0",
            "repeat": 1,
        }
        with self.assertRaisesRegex(ValueError, "lacks median_seconds"):
            compare_results(value, value)

    def test_allows_v2_added_case_workload_definition(self):
        def result(cases):
            value = self._result(
                dict(
                    (
                        name,
                        {
                            "facts": {},
                            "fixture_sha256": "fixture",
                            "median_seconds": 1.0,
                            "max_rss_bytes": None,
                            "python_peak_bytes": 100,
                            "semantic_sha256": "same",
                        },
                    )
                    for name in cases
                )
            )
            value["schema_version"] = 2
            value["configuration"] = {
                "check_only": False,
                "memory_sample": True,
                "repeat": 3,
            }
            value["revision"] = {"sha": "sha"}
            value["workload"] = {
                "cases": [
                    {"fixture": "fixture.pdf", "name": name, "operation": "parse"}
                    for name in cases
                ],
                "external_pages": None,
                "external_random_count": None,
                "measurement": "runtime-and-memory",
                "python_hash_seed": "0",
                "repeat": 3,
            }
            return value

        result_value = compare_results(result(["case"]), result(["case", "new"]))
        self.assertEqual(["new"], result_value["missing_from_base"])

    def test_rejects_structurally_incomplete_results(self):
        base = self._result({"case": {"facts": {}, "semantic_sha256": "same"}})
        candidate = self._result({})
        with self.assertRaisesRegex(ValueError, "non-empty object"):
            compare_results(base, candidate)

        candidate = self._result({"case": {"facts": {}}})
        with self.assertRaisesRegex(ValueError, "lacks semantic data"):
            compare_results(base, candidate)

    def test_reports_case_and_semantic_mismatches(self):
        base = self._result(
            {
                "removed": {"facts": {}, "semantic_sha256": "removed"},
                "shared": {"facts": {}, "semantic_sha256": "old"},
            }
        )
        candidate = self._result(
            {
                "added": {"facts": {}, "semantic_sha256": "added"},
                "shared": {"facts": {}, "semantic_sha256": "new"},
            }
        )
        result = compare_results(base, candidate)
        self.assertEqual(["added"], result["missing_from_base"])
        self.assertEqual(["removed"], result["missing_from_candidate"])
        self.assertFalse(result["cases"]["shared"]["semantics_match"])

    def test_allows_fixtures_for_new_cases(self):
        base = self._result(
            {"shared": {"facts": {}, "semantic_sha256": "same"}},
            {"shared.pdf": "same"},
        )
        candidate = self._result(
            {
                "added": {"facts": {}, "semantic_sha256": "added"},
                "shared": {"facts": {}, "semantic_sha256": "same"},
            },
            {"added.pdf": "new", "shared.pdf": "same"},
        )
        result = compare_results(base, candidate)
        self.assertEqual(["added"], result["missing_from_base"])
        self.assertEqual(
            {"shared.pdf": "same"},
            result["environment"]["fixture_sha256"],
        )

    def test_rejects_different_inputs_for_a_shared_case(self):
        base = self._result(
            {
                "shared": {
                    "facts": {},
                    "fixture_sha256": "base",
                    "semantic_sha256": "same",
                }
            },
            {"base.pdf": "base"},
        )
        candidate = self._result(
            {
                "shared": {
                    "facts": {},
                    "fixture_sha256": "candidate",
                    "semantic_sha256": "same",
                }
            },
            {"candidate.pdf": "candidate"},
        )
        with self.assertRaisesRegex(ValueError, "input does not match"):
            compare_results(base, candidate)

    def test_legacy_case_requires_its_expected_fixture(self):
        fixtures = {
            "maple-hollow-registration-packet.pdf": "form",
            "library-annual-report.pdf": "tutorial",
        }
        base = self._result(
            {"parse_tutorial": {"facts": {}, "semantic_sha256": "same"}},
            fixtures,
        )
        candidate = self._result(
            {
                "parse_tutorial": {
                    "facts": {},
                    "fixture_sha256": "form",
                    "semantic_sha256": "same",
                }
            },
            fixtures,
        )
        with self.assertRaisesRegex(ValueError, "input does not match"):
            compare_results(base, candidate)

        candidate["cases"]["parse_tutorial"]["fixture_sha256"] = "tutorial"
        result = compare_results(base, candidate)
        self.assertIn("parse_tutorial", result["cases"])

    def test_rejects_different_inputs_or_interpreters(self):
        valid_case = {"facts": {}, "semantic_sha256": "same"}
        base = self._result({"case": valid_case}, fixture="base")
        candidate = self._result({"case": valid_case}, fixture="candidate")
        with self.assertRaisesRegex(ValueError, "environments do not match"):
            compare_results(base, candidate)

        base = self._result({"case": valid_case})
        candidate = self._result({"case": valid_case})
        candidate["environment"]["python_version"] = "3.13.9"
        with self.assertRaisesRegex(ValueError, "environments do not match"):
            compare_results(base, candidate)

    def test_rejects_non_finite_metrics(self):
        base = self._result(
            {
                "case": {
                    "facts": {},
                    "median_seconds": float("nan"),
                    "semantic_sha256": "same",
                }
            }
        )
        candidate = self._result(
            {
                "case": {
                    "facts": {},
                    "fixture_sha256": "fixture",
                    "median_seconds": 1.0,
                    "semantic_sha256": "same",
                }
            }
        )
        with self.assertRaisesRegex(ValueError, "must be finite"):
            compare_results(base, candidate)

    def test_rejects_non_numeric_or_negative_metrics(self):
        for value, message in (
            ("1.0", "must be numeric"),
            (True, "must be numeric"),
            (-1.0, "must be non-negative"),
        ):
            with self.subTest(value=value):
                base = self._result(
                    {
                        "case": {
                            "facts": {},
                            "median_seconds": value,
                            "semantic_sha256": "same",
                        }
                    }
                )
                candidate = self._result(
                    {"case": {"median_seconds": 1.0}}
                )
                with self.assertRaisesRegex(ValueError, message):
                    compare_results(base, candidate)

    def test_rejects_inconsistent_v2_workload_metadata(self):
        value = self._result(
            {
                "case": {
                    "facts": {},
                    "fixture_sha256": "fixture",
                    "median_seconds": 1.0,
                    "max_rss_bytes": None,
                    "python_peak_bytes": 100,
                    "semantic_sha256": "same",
                }
            }
        )
        value["schema_version"] = 2
        value["configuration"] = {
            "check_only": False,
            "memory_sample": True,
            "repeat": 3,
        }
        value["revision"] = {"sha": "sha"}
        value["workload"] = {
            "cases": [
                {"fixture": "fixture.pdf", "name": "case", "operation": "parse"}
            ],
            "external_pages": [1, 2],
            "external_random_count": 4,
            "measurement": "runtime-and-memory",
            "python_hash_seed": "1",
            "repeat": 3,
        }
        with self.assertRaisesRegex(ValueError, "do not match environment"):
            compare_results(value, value)

        value["environment"]["external_pages"] = [1, 2]
        value["environment"]["external_random_count"] = 4
        other = dict(value)
        other["workload"] = dict(value["workload"])
        other["workload"]["python_hash_seed"] = "2"
        with self.assertRaisesRegex(ValueError, "environments do not match"):
            compare_results(value, other)

    def test_rejects_inconsistent_v2_measurement_metadata(self):
        def result(check_only=False, repeat=3):
            value = self._result(
                {
                    "case": {
                        "facts": {},
                        "fixture_sha256": "fixture",
                        "median_seconds": 1.0,
                        "max_rss_bytes": None,
                        "python_peak_bytes": 100,
                        "semantic_sha256": "same",
                    }
                }
            )
            value["schema_version"] = 2
            value["configuration"] = {
                "check_only": check_only,
                "memory_sample": not check_only,
                "repeat": repeat,
            }
            value["revision"] = {"sha": "sha"}
            value["workload"] = {
                "cases": [
                    {"fixture": "fixture.pdf", "name": "case", "operation": "parse"}
                ],
                "external_pages": None,
                "external_random_count": None,
                "measurement": (
                    "semantic-only" if check_only else "runtime-and-memory"
                ),
                "python_hash_seed": "0",
                "repeat": repeat,
            }
            return value

        value = result()
        value["configuration"]["memory_sample"] = False
        with self.assertRaisesRegex(ValueError, "memory sampling"):
            compare_results(value, value)

        value = result()
        value["workload"]["measurement"] = "semantic-only"
        with self.assertRaisesRegex(ValueError, "measurement does not match"):
            compare_results(value, value)

        value = result()
        value["workload"]["repeat"] = 2
        with self.assertRaisesRegex(ValueError, "repeat does not match"):
            compare_results(value, value)

        base = result(repeat=3)
        candidate = result(repeat=1)
        with self.assertRaisesRegex(ValueError, "environments do not match"):
            compare_results(base, candidate)

    def test_rejects_missing_or_unlinked_v2_fixture_digest(self):
        value = self._result(
            {
                "case": {
                    "facts": {},
                    "median_seconds": 1.0,
                    "max_rss_bytes": None,
                    "python_peak_bytes": 100,
                    "semantic_sha256": "same",
                }
            }
        )
        value["schema_version"] = 2
        value["configuration"] = {
            "check_only": False,
            "memory_sample": True,
            "repeat": 3,
        }
        value["revision"] = {"sha": "sha"}
        value["workload"] = {
            "cases": [
                {"fixture": "fixture.pdf", "name": "case", "operation": "parse"}
            ],
            "external_pages": None,
            "external_random_count": None,
            "measurement": "runtime-and-memory",
            "python_hash_seed": "0",
            "repeat": 3,
        }
        with self.assertRaisesRegex(ValueError, "lacks fixture digest"):
            compare_results(value, value)

        value["cases"]["case"]["fixture_sha256"] = "unlinked"
        with self.assertRaisesRegex(ValueError, "not linked"):
            compare_results(value, value)

    def test_rejects_different_external_workloads(self):
        valid_case = {
            "facts": {}, "fixture_sha256": "same", "semantic_sha256": "same"
        }
        base = self._result({"shared": valid_case})
        candidate = self._result({"shared": valid_case})
        base["environment"]["external_pages"] = [1]
        candidate["environment"]["external_pages"] = [1, 2]
        with self.assertRaisesRegex(ValueError, "environments do not match"):
            compare_results(base, candidate)


class ExternalBenchmarkTests(unittest.TestCase):

    def test_rejects_per_sample_mapping_mode_changes(self):
        case = ALL_CASES_BY_NAME["external_initialize"]
        reference = {
            "facts": {},
            "object_statistics": {"input_mapped": True},
            "semantic_sha256": "same",
        }
        result = {
            "facts": {},
            "object_statistics": {"input_mapped": False},
            "semantic_sha256": "same",
        }
        with self.assertRaisesRegex(RuntimeError, "mapping mode changed"):
            benchmark_run._verify_result(case, result, {}, reference)

    def test_page_tree_navigation_reuses_discovered_positions(self):
        case = ALL_CASES_BY_NAME["navigate_deep_page_tree"]
        owner, pages, summary, unused_elapsed = benchmark_run._execute_case(
            case,
            io.BytesIO(fixture_bytes(case.fixture)),
            selected_pages=[],
            random_count=0,
        )

        self.assertEqual([200, 100, 200], summary["pages"])
        self.assertEqual([200, 100, 200], [page.BenchmarkPage for page in pages])
        stats = owner.doc.page_tree_statistics
        self.assertEqual(200, stats["discovered_pages"])
        self.assertEqual(1, stats["cache_hits"])
        self.assertEqual(261, stats["children_visited"])


    def test_render_summary_is_excluded_from_memory_measurement(self):
        case = ALL_CASES_BY_NAME["render_tutorial"]

        def summarize_after_measurement(result):
            self.assertFalse(benchmark_run.tracemalloc.is_tracing())
            return {"canvases": [], "page_count": 0}

        def open_during_measurement(*unused):
            self.assertTrue(benchmark_run.tracemalloc.is_tracing())
            return io.BytesIO(b"")

        with mock.patch(
            "benchmarks.run._open_source", side_effect=open_during_measurement
        ), mock.patch(
            "benchmarks.run._execute_case",
            return_value=(object(), [], None, 0.1),
        ), mock.patch(
            "benchmarks.run._render_summary",
            side_effect=summarize_after_measurement,
        ), mock.patch(
            "benchmarks.run._facts", return_value={}
        ), mock.patch(
            "benchmarks.run._document_statistics", return_value={}
        ):
            result = benchmark_run._worker(case, "memory")

        self.assertIsNotNone(result["python_peak_bytes"])

    def test_selected_render_summary_is_excluded_from_memory_measurement(self):
        case = ALL_CASES_BY_NAME["render_large_stream"]

        def summarize_after_measurement(result, context):
            self.assertFalse(benchmark_run.tracemalloc.is_tracing())
            return {"pages": [], "page_count": context["page_count"]}

        with mock.patch(
            "benchmarks.run._open_source", return_value=io.BytesIO(b"")
        ), mock.patch(
            "benchmarks.run._execute_case",
            return_value=(
                object(),
                [],
                {"page_count": 1, "page_numbers": [1]},
                0.1,
            ),
        ), mock.patch(
            "benchmarks.run._render_selected_summary",
            side_effect=summarize_after_measurement,
        ), mock.patch(
            "benchmarks.run._facts", return_value={}
        ), mock.patch(
            "benchmarks.run._document_statistics", return_value={}
        ):
            result = benchmark_run._worker(case, "memory")

        self.assertIsNotNone(result["python_peak_bytes"])

    def test_output_must_not_alias_external_input(self):
        with tempfile.TemporaryDirectory() as directory:
            source_path = os.path.join(directory, "source.pdf")
            alias_path = os.path.join(directory, "alias.pdf")
            with open(source_path, "wb") as destination:
                destination.write(deep_page_tree_pdf())
            os.link(source_path, alias_path)

            with mock.patch("sys.stderr", new=io.StringIO()):
                for output_path in (source_path, alias_path):
                    with self.assertRaises(SystemExit):
                        benchmark_run._parse_args(
                            ["--external", source_path, "--output", output_path]
                        )

    def test_external_metadata_cannot_collide_with_bundled_fixture(self):
        environment = benchmark_run._environment(
            [
                ALL_CASES_BY_NAME["parse_tutorial"],
                ALL_CASES_BY_NAME["external_initialize"],
            ],
            external_path="/tmp/library-annual-report.pdf",
            external_sha256="external-digest",
            external_size=123,
            external_pages=[1, 5],
            external_random_count=8,
        )
        self.assertEqual("library-annual-report.pdf", environment["external_basename"])
        self.assertEqual([1, 5], environment["external_pages"])
        self.assertEqual(8, environment["external_random_count"])
        self.assertEqual(
            {"external", "library-annual-report.pdf"},
            set(environment["fixture_sha256"]),
        )
        self.assertEqual(
            "external-digest", environment["fixture_sha256"]["external"]
        )
        self.assertEqual(123, environment["fixture_size_bytes"]["external"])

    def test_selected_render_reports_total_and_rendered_page_counts(self):
        case = ALL_CASES_BY_NAME["external_render_selected"]
        owner, canvases, summary, unused_elapsed = _render_selected_case(
            io.BytesIO(deep_page_tree_pdf()), [1, 64, 128]
        )
        facts = _facts(case, canvases, summary)
        self.assertEqual(128, facts["page_count"])
        self.assertEqual(3, facts["rendered_page_count"])
        self.assertEqual(3, len(owner._canvas_cache))

    def test_external_input_must_remain_unchanged(self):
        case = ALL_CASES_BY_NAME["external_initialize"]
        original_invoke_worker = benchmark_run._invoke_worker
        with tempfile.NamedTemporaryFile(suffix=".pdf") as source:
            source.write(deep_page_tree_pdf())
            source.flush()

            def mutate_after_measurement(*args, **kwargs):
                result = original_invoke_worker(*args, **kwargs)
                with open(source.name, "ab") as destination:
                    destination.write(b"\n")
                return result

            with mock.patch(
                "benchmarks.run._invoke_worker",
                side_effect=mutate_after_measurement,
            ):
                with self.assertRaisesRegex(RuntimeError, "input changed"):
                    benchmark_run._run(
                        [case],
                        repeat=1,
                        check_only=True,
                        external_path=source.name,
                    )

    def test_bundled_selected_render_ignores_external_pages(self):
        case = ALL_CASES_BY_NAME["render_large_stream"]
        owner, canvases, summary, unused_elapsed = benchmark_run._execute_case(
            case,
            io.BytesIO(fixture_bytes(case.fixture)),
            selected_pages=[1, 1],
            random_count=1,
        )
        self.assertEqual(1, len(canvases))
        self.assertEqual(1, summary["page_count"])
        self.assertEqual(1, len(owner._canvas_cache))


class WorkloadCoverageTests(unittest.TestCase):
    """Semantic checks for the stream, mapped-input, and reopen workloads."""

    def check(self, name):
        return benchmark_run._worker(ALL_CASES_BY_NAME[name], "runtime")

    def expected(self, name):
        return benchmark_run._load_expected()["cases"][name]

    def test_new_cases_are_listed_and_have_expected_digests(self):
        for name in (
            "stream_pages_text",
            "parse_tutorial_mapped",
            "reopen_with_persistent_index",
            "decode_ccitt_group4",
        ):
            self.assertIn(name, benchmark_run.CASES_BY_NAME)
            result = self.check(name)
            wanted = self.expected(name)
            self.assertEqual(wanted["semantic_sha256"], result["semantic_sha256"])
            self.assertEqual(wanted["facts"], result["facts"])

    def test_stream_pages_covers_every_page_in_order(self):
        case = ALL_CASES_BY_NAME["stream_pages_text"]
        with open(os.path.join(benchmark_run.FIXTURE_ROOT, case.fixture), "rb") as source:
            owner, records, summary, unused = benchmark_run._execute_case(
                case, source, [1], 1
            )
            self.assertEqual(
                list(range(1, 13)), [record.page_number for record in records]
            )
            self.assertEqual(12, summary["page_count"])
            owner.close()

    def test_mapped_parse_matches_ordinary_parse(self):
        self.assertEqual(
            self.expected("parse_tutorial")["semantic_sha256"],
            self.expected("parse_tutorial_mapped")["semantic_sha256"],
        )
        result = self.check("parse_tutorial_mapped")
        self.assertIn("input_mapped", result["object_statistics"])

    def test_ccitt_decode_reports_the_decoded_image_size(self):
        result = self.check("decode_ccitt_group4")
        # 1240 x 1754 pixels, one bit each, rows padded to whole bytes
        self.assertEqual(155 * 1754, result["facts"]["decoded_bytes"])

    def test_persistent_index_reopen_loads_the_saved_index(self):
        result = self.check("reopen_with_persistent_index")
        self.assertEqual("loaded", result["facts"]["index_status"])


if __name__ == "__main__":
    unittest.main()

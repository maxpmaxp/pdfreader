import unittest

from .cache import CacheLimits, LRUCache, normalize_cache_limits


class CacheLimitsTests(unittest.TestCase):

    def test_defaults_preserve_unlimited_behavior(self):
        limits = normalize_cache_limits(None)

        self.assertIsNone(limits.resolved_objects)
        self.assertIsNone(limits.registry_objects)
        self.assertIsNone(limits.decoders)
        self.assertIsNone(limits.cmaps)
        self.assertIsNone(limits.pages)
        self.assertIsNone(limits.canvases)

    def test_rejects_invalid_limits_and_configuration_types(self):
        for value in (0, -1, True, 1.5, "1"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    CacheLimits(pages=value)
        with self.assertRaises(TypeError):
            normalize_cache_limits({"pages": 1})


class LRUCacheTests(unittest.TestCase):

    def test_unlimited_cache_retains_all_entries(self):
        cache = LRUCache()
        for index in range(100):
            cache[index] = index

        self.assertEqual(100, len(cache))
        self.assertEqual(0, cache.statistics["evictions"])

    def test_reads_refresh_recency_and_eviction_is_deterministic(self):
        cache = LRUCache(2)
        cache[1] = "first"
        cache[2] = "second"

        self.assertEqual("first", cache[1])
        cache[3] = "third"

        self.assertEqual([1, 3], list(cache))
        self.assertNotIn(2, cache)
        self.assertEqual(1, cache.statistics["hits"])
        self.assertEqual(1, cache.statistics["evictions"])

    def test_misses_clearing_and_statistics_reset(self):
        cache = LRUCache(1)
        with self.assertRaises(KeyError):
            cache["missing"]
        cache["present"] = 1
        cache.clear()

        self.assertEqual(0, len(cache))
        self.assertEqual(1, cache.statistics["misses"])
        cache.reset_statistics()
        self.assertEqual(
            {
                "max_size": 1,
                "size": 0,
                "hits": 0,
                "misses": 0,
                "evictions": 0,
            },
            cache.statistics,
        )


if __name__ == "__main__":
    unittest.main()

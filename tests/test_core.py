#!/usr/bin/env python3
"""核心模块单元测试。"""
import math
import os
import sys
import json
import tempfile
import unittest
from copy import deepcopy

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from core import (
    DEFAULT_CONFIG,
    calculate_crap,
    calc_maintainability_index,
    estimate_cognitive,
    calc_cognitive_py,
    deep_merge,
    load_config,
    result_key,
    clear_thresholds_cache,
    get_thresholds_for_file,
    rate_crap,
    rate_cc,
    rate_cognitive,
    rate_nesting,
    rate_mi,
    rate_nloc,
    rate_params,
    evaluate_result_quality,
    should_ignore,
    _validate_config,
    _is_code_line,
)


class TestCalculateCrap(unittest.TestCase):
    def test_zero_coverage(self):
        self.assertEqual(calculate_crap(1, 0), 2)

    def test_full_coverage(self):
        self.assertEqual(calculate_crap(5, 100), 5)

    def test_partial_coverage(self):
        result = calculate_crap(10, 50)
        expected = 10**2 * (1 - 0.5) ** 3 + 10
        self.assertAlmostEqual(result, expected)


class TestMaintainabilityIndex(unittest.TestCase):
    def test_zero_loc(self):
        self.assertEqual(calc_maintainability_index(0, 5), 100.0)

    def test_small_function(self):
        mi = calc_maintainability_index(10, 2)
        self.assertGreater(mi, 0)
        self.assertLessEqual(mi, 100)

    def test_large_complex_function(self):
        mi = calc_maintainability_index(500, 50)
        self.assertLess(mi, 50)

    def test_never_negative(self):
        mi = calc_maintainability_index(10000, 200)
        self.assertGreaterEqual(mi, 0)


class TestEstimateCognitive(unittest.TestCase):
    def test_flat_function(self):
        self.assertEqual(estimate_cognitive(3, 0), 3)

    def test_nested_function(self):
        result = estimate_cognitive(5, 3)
        self.assertEqual(result, 5 + 3)  # penalty = max(0, 2) * 3 // 2 = 3


class TestCognitivePython(unittest.TestCase):
    def test_simple_function(self):
        source = "def foo():\n    return 1\n"
        result = calc_cognitive_py(source, "foo", 1)
        self.assertEqual(result, 0)

    def test_if_else(self):
        source = "def foo(x):\n    if x > 0:\n        return 1\n    return 0\n"
        result = calc_cognitive_py(source, "foo", 1)
        self.assertEqual(result, 1)

    def test_nested_if(self):
        source = (
            "def foo(x, y):\n"
            "    if x > 0:\n"
            "        if y > 0:\n"
            "            return 1\n"
            "    return 0\n"
        )
        result = calc_cognitive_py(source, "foo", 1)
        self.assertEqual(result, 3)  # if: 1+0, nested if: 1+1

    def test_bool_op(self):
        source = "def foo(x, y):\n    if x and y:\n        return 1\n    return 0\n"
        result = calc_cognitive_py(source, "foo", 1)
        self.assertEqual(result, 2)  # if: 1, and: 1

    def test_syntax_error(self):
        result = calc_cognitive_py("def foo(:\n", "foo", 1)
        self.assertIsNone(result)

    def test_function_not_found(self):
        source = "def bar():\n    pass\n"
        result = calc_cognitive_py(source, "foo", 1)
        self.assertIsNone(result)

    @unittest.skipIf(sys.version_info < (3, 10), "match/case requires Python 3.10+")
    def test_match_case(self):
        source = (
            "def foo(cmd):\n"
            "    match cmd:\n"
            "        case 'a':\n"
            "            return 1\n"
            "        case 'b':\n"
            "            return 2\n"
            "        case _:\n"
            "            return 0\n"
        )
        result = calc_cognitive_py(source, "foo", 1)
        # match: 1+0=1, case 'a': 1, case 'b': 1, case _: 1 => 4
        self.assertEqual(result, 4)


class TestDeepMerge(unittest.TestCase):
    def test_basic_merge(self):
        base = {"a": 1, "b": {"c": 2, "d": 3}}
        override = {"b": {"c": 99}}
        result = deep_merge(base, override)
        self.assertEqual(result, {"a": 1, "b": {"c": 99, "d": 3}})

    def test_no_mutation(self):
        base = {"a": {"b": 1}}
        override = {"a": {"c": 2}}
        deep_merge(base, override)
        self.assertNotIn("c", base["a"])


class TestResultKey(unittest.TestCase):
    def test_stable_key(self):
        r = {"file": "a.py", "function": "foo", "start_line": 10}
        self.assertEqual(result_key(r), ("a.py", "foo", 10))

    def test_different_results(self):
        r1 = {"file": "a.py", "function": "foo", "start_line": 10}
        r2 = {"file": "a.py", "function": "foo", "start_line": 20}
        self.assertNotEqual(result_key(r1), result_key(r2))


class TestRatingFunctions(unittest.TestCase):
    def setUp(self):
        self.t = DEFAULT_CONFIG["thresholds"]

    def test_rate_crap(self):
        self.assertEqual(rate_crap(3, self.t["crap"]), "excellent")
        self.assertEqual(rate_crap(10, self.t["crap"]), "good")
        self.assertEqual(rate_crap(25, self.t["crap"]), "attention")
        self.assertEqual(rate_crap(50, self.t["crap"]), "high_risk")

    def test_rate_cc(self):
        self.assertEqual(rate_cc(2, self.t["cc"]), "excellent")
        self.assertEqual(rate_cc(8, self.t["cc"]), "good")
        self.assertEqual(rate_cc(15, self.t["cc"]), "attention")
        self.assertEqual(rate_cc(25, self.t["cc"]), "high_risk")

    def test_rate_mi(self):
        self.assertEqual(rate_mi(90, self.t["mi"]), "excellent")
        self.assertEqual(rate_mi(70, self.t["mi"]), "good")
        self.assertEqual(rate_mi(50, self.t["mi"]), "attention")
        self.assertEqual(rate_mi(30, self.t["mi"]), "high_risk")

    def test_rate_params_legacy(self):
        self.assertEqual(rate_params(3, {"max": 5}), "excellent")
        self.assertEqual(rate_params(5, {"max": 5}), "excellent")
        self.assertEqual(rate_params(6, {"max": 5}), "good")
        self.assertEqual(rate_params(8, {"max": 5}), "attention")
        self.assertEqual(rate_params(9, {"max": 5}), "high_risk")

    def test_rate_params_explicit(self):
        t = {"excellent": 3, "good": 5, "attention": 8}
        self.assertEqual(rate_params(2, t), "excellent")
        self.assertEqual(rate_params(4, t), "good")
        self.assertEqual(rate_params(7, t), "attention")
        self.assertEqual(rate_params(10, t), "high_risk")


class TestValidateConfig(unittest.TestCase):
    def test_valid_config_unchanged(self):
        config = deepcopy(DEFAULT_CONFIG)
        result = _validate_config(config)
        self.assertEqual(result["thresholds"], DEFAULT_CONFIG["thresholds"])

    def test_bad_thresholds_type(self):
        config = deepcopy(DEFAULT_CONFIG)
        config["thresholds"] = "invalid"
        result = _validate_config(config)
        self.assertEqual(result["thresholds"], DEFAULT_CONFIG["thresholds"])

    def test_bad_threshold_entry(self):
        config = deepcopy(DEFAULT_CONFIG)
        config["thresholds"]["crap"] = "bad"
        result = _validate_config(config)
        self.assertEqual(result["thresholds"]["crap"], DEFAULT_CONFIG["thresholds"]["crap"])

    def test_bad_extensions(self):
        config = deepcopy(DEFAULT_CONFIG)
        config["extensions"] = "not a list"
        result = _validate_config(config)
        self.assertEqual(result["extensions"], list(DEFAULT_CONFIG["extensions"]))

    def test_bad_analysis(self):
        config = deepcopy(DEFAULT_CONFIG)
        config["analysis"] = 123
        result = _validate_config(config)
        self.assertEqual(result["analysis"], DEFAULT_CONFIG["analysis"])


class TestLoadConfig(unittest.TestCase):
    def test_default_config(self):
        config = load_config(config_dir="/nonexistent")
        self.assertEqual(config["thresholds"]["crap"]["excellent"], 5)

    def test_project_override(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            project_config = {"thresholds": {"crap": {"excellent": 99}}}
            with open(os.path.join(tmpdir, ".code-quality.json"), "w") as f:
                json.dump(project_config, f)
            config = load_config(project_root=tmpdir, config_dir="/nonexistent")
            self.assertEqual(config["thresholds"]["crap"]["excellent"], 99)
            self.assertEqual(config["thresholds"]["crap"]["good"], 15)

    def test_invalid_json_ignored(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, ".code-quality.json"), "w") as f:
                f.write("{invalid json")
            config = load_config(project_root=tmpdir, config_dir="/nonexistent")
            self.assertEqual(config["thresholds"], DEFAULT_CONFIG["thresholds"])


class TestThresholdsCache(unittest.TestCase):
    def test_clear_cache(self):
        config = deepcopy(DEFAULT_CONFIG)
        get_thresholds_for_file("test.py", config)
        clear_thresholds_cache()
        # 不抛异常即可，验证清除后能正常重建
        result = get_thresholds_for_file("test.py", config)
        self.assertIn("crap", result)

    def test_language_group(self):
        config = deepcopy(DEFAULT_CONFIG)
        clear_thresholds_cache()
        py_t = get_thresholds_for_file("test.py", config)
        clear_thresholds_cache()
        go_t = get_thresholds_for_file("test.go", config)
        self.assertNotEqual(py_t["crap"], go_t["crap"])


class TestIsCodeLine(unittest.TestCase):
    def test_empty_line(self):
        self.assertFalse(_is_code_line(""))

    def test_python_comment(self):
        self.assertFalse(_is_code_line("# comment"))

    def test_c_comment(self):
        self.assertFalse(_is_code_line("// comment"))
        self.assertFalse(_is_code_line("/* start"))
        self.assertFalse(_is_code_line("*/"))

    def test_block_comment_continuation(self):
        self.assertFalse(_is_code_line("* comment text"))
        self.assertFalse(_is_code_line("*"))

    def test_star_args_not_filtered(self):
        self.assertTrue(_is_code_line("*args"))
        self.assertTrue(_is_code_line("**kwargs"))

    def test_pointer_not_filtered(self):
        self.assertTrue(_is_code_line("*ptr = value;"))

    def test_normal_code(self):
        self.assertTrue(_is_code_line("x = 1"))
        self.assertTrue(_is_code_line("return foo()"))


class TestShouldIgnore(unittest.TestCase):
    def test_node_modules(self):
        self.assertTrue(should_ignore("src/node_modules/foo.js", ["**/node_modules/**"]))

    def test_normal_file(self):
        self.assertFalse(should_ignore("src/main.py", ["**/node_modules/**"]))


class TestEvaluateResultQuality(unittest.TestCase):
    def test_excellent_function(self):
        r = {
            "file": "test.py", "function": "foo", "start_line": 1, "end_line": 5,
            "complexity": 2, "crap": 2.0, "cognitive": 1, "nesting": 0,
            "nloc": 5, "params": 1, "mi": 95.0, "coverage": None,
        }
        config = deepcopy(DEFAULT_CONFIG)
        quality = evaluate_result_quality(r, config)
        self.assertEqual(quality["overall_rating"], "excellent")
        self.assertEqual(len(quality["gate_reasons"]), 0)

    def test_high_risk_gate(self):
        r = {
            "file": "test.py", "function": "bar", "start_line": 1, "end_line": 100,
            "complexity": 30, "crap": 900.0, "cognitive": 50, "nesting": 8,
            "nloc": 100, "params": 10, "mi": 20.0, "coverage": None,
        }
        config = deepcopy(DEFAULT_CONFIG)
        quality = evaluate_result_quality(r, config)
        self.assertEqual(quality["overall_rating"], "high_risk")
        self.assertGreater(len(quality["gate_reasons"]), 0)


if __name__ == "__main__":
    unittest.main()

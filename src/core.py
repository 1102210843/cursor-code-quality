#!/usr/bin/env python3
"""
代码质量分析核心模块。
被 MCP Server 调用，提供指标计算、报告生成、配置管理、重复检测等功能。
"""
import ast
import fnmatch
import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
from collections import defaultdict
from copy import deepcopy
from itertools import combinations

# ---------------------------------------------------------------------------
# 内置默认配置
# ---------------------------------------------------------------------------
LANGUAGE_GROUPS = {
    "scripting": [".py", ".rb", ".php"],
    "frontend": [".js", ".ts", ".tsx", ".jsx"],
    "modern_compiled": [".swift", ".kt"],
    "heavyweight_oop": [".java", ".cs"],
    "systems": [".go", ".c", ".cpp", ".rs"],
}

LANGUAGE_THRESHOLD_DEFAULTS = {
    "scripting": {},
    "frontend": {},
    "modern_compiled": {
        "crap": {"excellent": 8, "good": 24, "attention": 45},
        "cc": {"excellent": 5, "good": 13, "attention": 24},
        "cognitive": {"excellent": 8, "good": 16, "attention": 24},
        "nesting": {"excellent": 3, "good": 4, "attention": 6},
        "mi": {"good": 70, "moderate": 50, "low": 33},
    },
    "heavyweight_oop": {
        "crap": {"excellent": 7, "good": 22, "attention": 42},
        "cc": {"excellent": 5, "good": 12, "attention": 22},
        "cognitive": {"excellent": 7, "good": 14, "attention": 22},
        "nesting": {"excellent": 3, "good": 4, "attention": 5},
        "mi": {"good": 67, "moderate": 47, "low": 31},
    },
    "systems": {
        "crap": {"excellent": 7, "good": 20, "attention": 40},
        "cc": {"excellent": 5, "good": 11, "attention": 20},
        "cognitive": {"excellent": 7, "good": 13, "attention": 20},
        "nesting": {"excellent": 2, "good": 3, "attention": 5},
        "mi": {"good": 67, "moderate": 50, "low": 35},
    },
}

LANGUAGE_EXTENSION_THRESHOLD_DEFAULTS = {
    ".go": {
        "crap": {"excellent": 8, "good": 22, "attention": 42},
        "cc": {"excellent": 6, "good": 13, "attention": 22},
        "cognitive": {"excellent": 8, "good": 15, "attention": 22},
    },
    ".c": {
        "crap": {"excellent": 8, "good": 24, "attention": 45},
        "cc": {"excellent": 6, "good": 13, "attention": 24},
        "cognitive": {"excellent": 8, "good": 15, "attention": 23},
        "nesting": {"excellent": 2, "good": 3, "attention": 5},
        "mi": {"good": 65, "moderate": 47, "low": 30},
    },
    ".cpp": {
        "crap": {"excellent": 8, "good": 24, "attention": 45},
        "cc": {"excellent": 6, "good": 13, "attention": 24},
        "cognitive": {"excellent": 8, "good": 15, "attention": 23},
        "nesting": {"excellent": 2, "good": 3, "attention": 5},
        "mi": {"good": 65, "moderate": 47, "low": 30},
    },
}

DEFAULT_CONFIG = {
    "enabled": True,
    "thresholds": {
        "crap": {"excellent": 5, "good": 15, "attention": 30},
        "cc": {"excellent": 4, "good": 10, "attention": 20},
        "cognitive": {"excellent": 5, "good": 10, "attention": 15},
        "nesting": {"excellent": 2, "good": 3, "attention": 4},
        "nloc": {"excellent": 20, "good": 50, "attention": 80},
        "params": {"max": 5},
        "gate": {"crap_factor": 1.3, "cc_factor": 1.2, "nesting_offset": 1},
        "mi": {"good": 75, "moderate": 55, "low": 35},
    },
    "language_thresholds": {},
    "extensions": [
        ".py", ".js", ".ts", ".tsx", ".jsx",
        ".java", ".go", ".c", ".cpp", ".cs",
        ".rb", ".php", ".rs", ".kt", ".swift",
    ],
    "ignore_patterns": [
        "**/node_modules/**", "**/vendor/**", "**/dist/**",
        "**/build/**", "**/.git/**", "**/__pycache__/**",
        "**/*.test.*", "**/*.spec.*", "**/*_test.go",
        "**/*.min.js", "**/*.min.css",
    ],
    "analysis": {
        "min_complexity": 2,
        "cognitive_complexity": True,
        "nesting_depth": True,
        "maintainability_index": True,
        "max_files": 500,
    },
    "duplication": {
        "enabled": False,
        "min_tokens": 50,
        "min_lines": 5,
        "timeout": 60,
        "max_report_items": 20,
        "fallback_to_python": True,
    },
    "report": {
        "show_attention_functions": True,
        "show_summary": True,
        "show_advice": True,
        "max_functions": 30,
        "language": "zh",
    },
    "coverage": {
        "enabled": True,
        "apply_to_crap": True,
        "search_paths": [
            "coverage/lcov.info", "coverage/coverage.json",
            "htmlcov/coverage.json", ".coverage",
        ],
    },
}

# ---------------------------------------------------------------------------
# 多语言文本
# ---------------------------------------------------------------------------
I18N = {
    "zh": {
        "title": "代码质量检查报告",
        "analyzed": "本次分析了 **{files}** 个变更文件中的 **{funcs}** 个函数",
        "crap_note": "（CRAP 优先按函数覆盖率计算；未命中覆盖率数据时回退为最坏估计，可用 coverage.apply_to_crap=false 关闭）",
        "crap_note_disabled": "（CRAP 覆盖率接入已关闭：按 cov=0 估算，可通过 coverage.enabled=true 且 coverage.apply_to_crap=true 开启）",
        "coverage_source": "覆盖率来源：`{source}`",
        "coverage_hit_rate": "函数覆盖率命中",
        "coverage_avg": "命中函数平均覆盖率",
        "coverage_disabled": "已关闭",
        "coverage_none_warn": "⚠️ 覆盖率接入已开启，但未命中任何函数行区间；本次 CRAP 全部按 cov=0 估算。",
        "coverage_partial_warn": "⚠️ 覆盖率仅命中 {covered}/{total} 个函数（{rate:.1f}%）；未命中函数的 CRAP 仍按 cov=0 估算。",
        "coverage_issue_prefix": "⚠️ 覆盖率解析失败：{reason}；本次 CRAP 全部按 cov=0 估算。",
        "coverage_issue_no_project_root": "未提供 project_root，无法定位 coverage 文件",
        "coverage_issue_no_search_paths": "coverage.search_paths 为空",
        "coverage_issue_files_not_found": "未找到覆盖率文件（已尝试：{paths}）",
        "coverage_issue_unsupported_paths": "命中了不支持的覆盖率文件类型（{paths}）",
        "coverage_issue_parse_failed": "覆盖率文件解析失败（{details}）",
        "summary_title": "评分概览",
        "excellent": "优秀",
        "good": "良好",
        "attention": "需要关注",
        "high_risk": "高风险",
        "disabled_msg": "代码质量分析已关闭。在配置中设置 `enabled: true` 可重新启用。",
        "risk_title": "需要关注的函数",
        "noteworthy_title": "良好（可关注）",
        "dup_title": "重复代码检测",
        "dup_found": "发现 **{count}** 处与本次变更相关的重复代码",
        "dup_rate": "项目重复率：{rate:.1f}%",
        "advice_title": "优化建议",
        "advice_has_risk": "用户可以选择让我优化上述高风险函数，优化策略如下：",
        "advice_ok": "所有函数评分正常，代码质量良好！",
        "advice_col_issue": "问题",
        "advice_col_strategy": "优化策略",
        "advice_col_effect": "预期效果",
        "advice_crap": ("🔴 CRAP 过高", "提取子函数 + 降低分支复杂度", "降低 CRAP 评分"),
        "advice_nesting": ("🟠 嵌套过深", "卫语句 + 提前 return", "减少嵌套层级"),
        "advice_mi": ("🟡 MI 过低", "拆分职责 + 精简代码", "提升可维护性指数"),
        "advice_params": ("🟠 参数过多", "参数对象化", "降低接口复杂度"),
        "advice_cognitive": ("🟡 认知复杂度高", "简化控制流 + 提取有语义的子函数", "降低理解成本"),
        "all_clear": "✅ 本次变更的 **{files}** 个文件中所有函数复杂度均低于阈值，代码质量良好！",
        "col_file": "文件",
        "col_func": "函数",
        "col_line": "行号",
        "col_cc": "圈复杂度",
        "col_crap": "CRAP",
        "col_cognitive": "认知",
        "col_nesting": "嵌套",
        "col_mi": "MI",
        "col_nloc": "行数",
        "col_score": "综合分",
        "col_level": "评级",
        "summary_metric": "指标",
        "summary_value": "值",
        "summary_avg_score": "平均综合分",
        "summary_avg_crap": "平均 CRAP",
        "summary_avg_mi": "平均 MI",
        "summary_max_nesting": "最大嵌套",
        "func_report_title": "{func}() 质量指标",
        "func_file": "文件",
        "func_lines": "行号",
        "func_line_fmt": "{nloc} 行",
        "func_params_label": "参数",
        "func_params_fmt": "{n} 个",
        "func_overall": "综合评分",
        "func_metric": "指标",
        "func_value": "值",
        "func_rating": "评级",
        "func_cc": "圈复杂度 (CC)",
        "func_crap": "CRAP",
        "func_coverage": "函数覆盖率",
        "func_cognitive": "认知复杂度",
        "func_nesting": "嵌套深度",
        "func_mi": "可维护性 (MI)",
        "func_params": "参数个数",
        "func_nloc": "NLOC",
        "func_gate_hit": "门槛命中",
        "hot_title": "热点函数 Top {n}（共扫描 {files} 个文件）",
        "err_dir_not_found": "错误：目录不存在 - {path}",
        "err_file_not_found": "错误：文件不存在 - {path}",
        "err_file_list_empty": "错误：文件列表为空",
        "err_func_name_empty": "错误：函数名为空",
        "err_no_git_changes": "没有检测到 git 变更的代码文件。请确认目录是 git 仓库且有未提交的变更。",
        "err_no_code_files": "没有找到支持的代码文件。支持的扩展名: {exts}",
        "err_not_git_repo": "当前目录不是 git 仓库",
        "err_no_diff_changes": "相对于 {branch} 没有变更的代码文件",
        "err_no_diff_in_scope": "相对于 {branch} 变更的文件均不在分析范围内",
        "err_no_dir_files": "目录下没有找到支持的代码文件。",
        "err_all_simple": "扫描了 {files} 个文件，所有函数复杂度均为 1，代码非常简洁。",
        "err_analysis_failed": "分析失败：{error}",
        "err_func_not_found": "未找到函数 `{name}`。该文件中的函数：{funcs}",
        "err_func_not_found_empty": "未找到函数 `{name}`。该文件中没有检测到函数。",
        "err_func_ambiguous": "检测到 {count} 个同名函数 `{name}`，请使用 `函数名@L起始行` 指定目标。\n候选：",
        "err_func_line_miss": "未找到包含 `L{line}` 的函数 `{name}`。\n候选：",
        "err_func_candidate": "- `{name}@L{start}` (L{start}-L{end}, {params_label} {params})",
        "dup_fallback_warn": "⚠️ jscpd 不可用，已使用内置检测（仅限变更文件间互检）",
        "warn_files_truncated": "⚠️ 文件数超过上限（{max}），仅分析前 {max} 个文件",
    },
    "en": {
        "title": "Code Quality Report",
        "analyzed": "Analyzed **{funcs}** functions in **{files}** changed files",
        "crap_note": "(CRAP uses function-level coverage when available; falls back to 0% coverage and can be disabled by coverage.apply_to_crap=false)",
        "crap_note_disabled": "(CRAP coverage integration is disabled: cov=0 is used. Enable with coverage.enabled=true and coverage.apply_to_crap=true)",
        "coverage_source": "Coverage source: `{source}`",
        "coverage_hit_rate": "Coverage Hit Rate",
        "coverage_avg": "Avg Covered Func Coverage",
        "coverage_disabled": "Disabled",
        "coverage_none_warn": "⚠️ Coverage integration is enabled but no function line range matched; CRAP is estimated with cov=0 for all functions.",
        "coverage_partial_warn": "⚠️ Coverage only matched {covered}/{total} functions ({rate:.1f}%); unmatched functions still use cov=0 for CRAP.",
        "coverage_issue_prefix": "⚠️ Coverage parsing failed: {reason}; CRAP is estimated with cov=0 for all functions.",
        "coverage_issue_no_project_root": "project_root is not provided so coverage files cannot be resolved",
        "coverage_issue_no_search_paths": "coverage.search_paths is empty",
        "coverage_issue_files_not_found": "coverage files not found (tried: {paths})",
        "coverage_issue_unsupported_paths": "unsupported coverage file types matched ({paths})",
        "coverage_issue_parse_failed": "coverage file parse failed ({details})",
        "summary_title": "Score Overview",
        "excellent": "Excellent",
        "good": "Good",
        "attention": "Needs Attention",
        "high_risk": "High Risk",
        "disabled_msg": "Code quality analysis is disabled. Set `enabled: true` in config to re-enable.",
        "risk_title": "Functions Needing Attention",
        "noteworthy_title": "Noteworthy Functions",
        "dup_title": "Code Duplication",
        "dup_found": "Found **{count}** duplication(s) related to changed files",
        "dup_rate": "Project duplication rate: {rate:.1f}%",
        "advice_title": "Optimization Suggestions",
        "advice_has_risk": "You can ask me to optimize the above high-risk functions. Strategies:",
        "advice_ok": "All functions score well. Code quality is good!",
        "advice_col_issue": "Issue",
        "advice_col_strategy": "Strategy",
        "advice_col_effect": "Expected Effect",
        "advice_crap": ("🔴 High CRAP", "Extract sub-functions + reduce branching", "Lower CRAP score"),
        "advice_nesting": ("🟠 Deep nesting", "Guard clauses + early return", "Reduce nesting depth"),
        "advice_mi": ("🟡 Low MI", "Split responsibilities + simplify code", "Improve maintainability"),
        "advice_params": ("🟠 Too many params", "Use parameter objects", "Reduce interface complexity"),
        "advice_cognitive": ("🟡 High cognitive", "Simplify control flow + extract helpers", "Reduce comprehension cost"),
        "all_clear": "All **{files}** changed files have low complexity. Code quality is good!",
        "col_file": "File",
        "col_func": "Function",
        "col_line": "Lines",
        "col_cc": "CC",
        "col_crap": "CRAP",
        "col_cognitive": "Cogn",
        "col_nesting": "Nest",
        "col_mi": "MI",
        "col_nloc": "NLOC",
        "col_score": "Score",
        "col_level": "Level",
        "summary_metric": "Metric",
        "summary_value": "Value",
        "summary_avg_score": "Avg Score",
        "summary_avg_crap": "Avg CRAP",
        "summary_avg_mi": "Avg MI",
        "summary_max_nesting": "Max Nesting",
        "func_report_title": "{func}() Quality Metrics",
        "func_file": "File",
        "func_lines": "Lines",
        "func_line_fmt": "{nloc} lines",
        "func_params_label": "Params",
        "func_params_fmt": "{n}",
        "func_overall": "Overall Score",
        "func_metric": "Metric",
        "func_value": "Value",
        "func_rating": "Rating",
        "func_cc": "Cyclomatic Complexity (CC)",
        "func_crap": "CRAP",
        "func_coverage": "Function Coverage",
        "func_cognitive": "Cognitive Complexity",
        "func_nesting": "Nesting Depth",
        "func_mi": "Maintainability (MI)",
        "func_params": "Parameters",
        "func_nloc": "NLOC",
        "func_gate_hit": "Gate triggered",
        "hot_title": "Hot Functions Top {n} ({files} files scanned)",
        "err_dir_not_found": "Error: directory not found - {path}",
        "err_file_not_found": "Error: file not found - {path}",
        "err_file_list_empty": "Error: file list is empty",
        "err_func_name_empty": "Error: function name is empty",
        "err_no_git_changes": "No git-changed code files detected. Ensure the directory is a git repo with uncommitted changes.",
        "err_no_code_files": "No supported code files found. Supported extensions: {exts}",
        "err_not_git_repo": "Not a git repository",
        "err_no_diff_changes": "No changed code files relative to {branch}",
        "err_no_diff_in_scope": "Changed files relative to {branch} are all outside the analysis scope",
        "err_no_dir_files": "No supported code files found in this directory.",
        "err_all_simple": "Scanned {files} files, all functions have complexity of 1. Code is very clean.",
        "err_analysis_failed": "Analysis failed: {error}",
        "err_func_not_found": "Function `{name}` not found. Functions in this file: {funcs}",
        "err_func_not_found_empty": "Function `{name}` not found. No functions detected in this file.",
        "err_func_ambiguous": "Found {count} functions named `{name}`. Use `name@Lstart_line` to specify.\nCandidates:",
        "err_func_line_miss": "No function `{name}` contains `L{line}`.\nCandidates:",
        "err_func_candidate": "- `{name}@L{start}` (L{start}-L{end}, {params_label} {params})",
        "dup_fallback_warn": "⚠️ jscpd unavailable; using built-in detection (changed files only)",
        "warn_files_truncated": "⚠️ File count exceeds limit ({max}), analyzing first {max} files only",
    },
}

RATING_ICONS = {
    "excellent": "✅",
    "good": "🟡",
    "attention": "🟠",
    "high_risk": "🔴",
}

RATING_SCORES = {
    "excellent": 100,
    "good": 80,
    "attention": 60,
    "high_risk": 30,
}

OVERALL_WEIGHTS = (
    ("crap", 0.35),
    ("cognitive", 0.20),
    ("cc", 0.15),
    ("mi", 0.15),
    ("nesting", 0.10),
    ("params", 0.03),
    ("nloc", 0.02),
)

# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def result_key(r):
    """稳定的函数分析结果唯一键（替代脆弱的 id()）。"""
    return (r["file"], r["function"], r["start_line"])


def deep_merge(base, override):
    result = deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def normalize_path(p):
    """将路径统一为本地格式。
    Windows: /d:/work/other -> d:\\work\\other
    macOS/Linux: /Users/name/project -> /Users/name/project (不变)
    """
    if not p:
        return p
    if len(p) >= 3 and p[0] == "/" and p[2] == ":":
        p = p[1:]
    return os.path.normpath(p)


def should_ignore(filepath, patterns):
    normalized = filepath.replace("\\", "/")
    return any(fnmatch.fnmatch(normalized, p) for p in patterns)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate_thresholds(config):
    """校验 thresholds 字段，不合法时回退到默认值。"""
    _THRESHOLD_KEYS = ("crap", "cc", "cognitive", "nesting", "nloc", "mi", "params", "gate")
    thresholds = config.get("thresholds")
    if not isinstance(thresholds, dict):
        config["thresholds"] = deepcopy(DEFAULT_CONFIG["thresholds"])
        return
    for key in _THRESHOLD_KEYS:
        if key in thresholds and not isinstance(thresholds[key], dict):
            thresholds[key] = deepcopy(DEFAULT_CONFIG["thresholds"].get(key, {}))


def _validate_config(config):
    """确保关键配置字段类型正确，异常时回退到内置默认值。"""
    _validate_thresholds(config)
    for key in ("extensions", "ignore_patterns"):
        if not isinstance(config.get(key), list):
            config[key] = list(DEFAULT_CONFIG[key])
    for key in ("analysis", "report", "coverage", "duplication"):
        if not isinstance(config.get(key), dict):
            config[key] = deepcopy(DEFAULT_CONFIG[key])
    return config


def _safe_load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (json.JSONDecodeError, OSError):
        return None


def _resolve_global_config_path(config_dir):
    """定位全局配置文件路径：优先 config_dir，回退 ~/.code-quality/"""
    if config_dir is None:
        config_dir = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(config_dir, "code-quality.json")
    if os.path.isfile(path):
        return path
    installed = os.path.join(os.path.expanduser("~"), ".code-quality", "code-quality.json")
    return installed if os.path.isfile(installed) else None


def _merge_config_file(config, path):
    """尝试加载并合并 JSON 配置文件，返回合并后结果。"""
    data = _safe_load_json(path) if path and os.path.isfile(path) else None
    return deep_merge(config, data) if data else config


def load_config(project_root=None, config_dir=None):
    """加载配置：内置默认 -> 全局 -> 项目级"""
    config = deepcopy(DEFAULT_CONFIG)
    config = _merge_config_file(config, _resolve_global_config_path(config_dir))
    if project_root:
        config = _merge_config_file(config, os.path.join(project_root, ".code-quality.json"))
    return _validate_config(config)


def _ext_to_group(ext):
    """根据文件扩展名返回语言组名称"""
    for group, exts in LANGUAGE_GROUPS.items():
        if ext in exts:
            return group
    return "scripting"


# 阈值缓存：当前 stdio 传输下为顺序处理，无并发问题。
# 若切换为并行传输（SSE/WebSocket），需改为 per-request 或加锁。
_thresholds_cache = {}
_thresholds_config_key = None


def clear_thresholds_cache():
    """清除阈值缓存（测试或跨项目分析时使用）。"""
    global _thresholds_cache, _thresholds_config_key
    _thresholds_cache = {}
    _thresholds_config_key = None


def _config_cache_key(config):
    """基于影响阈值计算的配置内容生成缓存键。"""
    return (
        json.dumps(config.get("thresholds", {}), sort_keys=True),
        json.dumps(config.get("language_thresholds", {}), sort_keys=True),
    )


def get_thresholds_for_file(rel_path, config):
    """根据文件扩展名获取阈值。合并优先级：默认 < 语言组内置 < 内置扩展名覆盖 < 用户组覆盖 < 用户扩展名覆盖"""
    global _thresholds_cache, _thresholds_config_key
    cfg_key = _config_cache_key(config)
    if cfg_key != _thresholds_config_key:
        _thresholds_cache = {}
        _thresholds_config_key = cfg_key

    ext = os.path.splitext(rel_path)[1]
    cached = _thresholds_cache.get(ext)
    if cached is not None:
        return cached

    group = _ext_to_group(ext)
    base = deepcopy(config["thresholds"])
    group_defaults = LANGUAGE_THRESHOLD_DEFAULTS.get(group, {})
    if group_defaults:
        base = deep_merge(base, group_defaults)
    ext_defaults = LANGUAGE_EXTENSION_THRESHOLD_DEFAULTS.get(ext, {})
    if ext_defaults:
        base = deep_merge(base, ext_defaults)
    lang_cfg = config.get("language_thresholds", {})
    user_group = lang_cfg.get(group, {})
    if user_group:
        base = deep_merge(base, user_group)
    user_ext = lang_cfg.get(ext, {})
    if user_ext:
        base = deep_merge(base, user_ext)
    _thresholds_cache[ext] = base
    return base


# ---------------------------------------------------------------------------
# Git 操作
# ---------------------------------------------------------------------------

def git_run(project_root, *args):
    try:
        result = subprocess.run(
            ["git", "-C", project_root] + list(args),
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip().split("\n")
        return []
    except FileNotFoundError:
        return None
    except Exception:
        return None


def is_git_repo(project_root):
    try:
        result = subprocess.run(
            ["git", "-C", project_root, "rev-parse", "--git-dir"],
            capture_output=True, text=True, timeout=5,
        )
        return result.returncode == 0
    except Exception:
        return False


def _collect_git_files(project_root):
    """收集 git 变更文件。返回 set 或 None（git 不可用）。"""
    git_files = set()
    for result in (
        git_run(project_root, "diff", "--name-only"),
        git_run(project_root, "diff", "--cached", "--name-only"),
        git_run(project_root, "ls-files", "--others", "--exclude-standard"),
    ):
        if result is None:
            return None
        git_files.update(result)
    git_files.discard("")
    return git_files


def _is_valid_changed_file(f, full_path, extensions, ignore):
    ext = os.path.splitext(full_path)[1].lower()
    return ext in extensions and os.path.isfile(full_path) and not should_ignore(f, ignore)


def get_git_changed_files(project_root, config):
    """从 git diff 获取变更的代码文件。返回 (file_list, error)。"""
    L = get_locale(config)
    if not is_git_repo(project_root):
        return [], L["err_not_git_repo"]

    git_files = _collect_git_files(project_root)
    if git_files is None:
        return [], "Git 未安装或不可用。请确认 git 已安装并在 PATH 中。"

    extensions = set(config["extensions"])
    ignore = config["ignore_patterns"]
    results = []
    for f in git_files:
        full_path = os.path.normpath(os.path.join(project_root, f))
        if _is_valid_changed_file(f, full_path, extensions, ignore):
            results.append((f, full_path))
    if not results:
        return [], L["err_no_git_changes"]
    return results, None


def _get_diff_file_list(project_root, base_branch):
    """尝试获取 diff 文件列表，优先三点比较，回退两点比较。"""
    files = git_run(project_root, "diff", "--name-only", "--diff-filter=ACMR", base_branch + "...HEAD")
    return files or git_run(project_root, "diff", "--name-only", "--diff-filter=ACMR", base_branch)


def _filter_diff_files(diff_files, project_root, config):
    """过滤 diff 文件列表，仅保留符合扩展名和忽略规则的文件。"""
    extensions = set(config["extensions"])
    ignore = config["ignore_patterns"]
    results = []
    for f in diff_files:
        full_path = os.path.normpath(os.path.join(project_root, f))
        if _is_valid_changed_file(f, full_path, extensions, ignore):
            results.append((f, full_path))
    return results


def get_git_diff_files(project_root, base_branch, config):
    """获取当前分支相对于基线分支新增/修改的代码文件"""
    L = get_locale(config)
    if not is_git_repo(project_root):
        return [], L["err_not_git_repo"]

    diff_files = _get_diff_file_list(project_root, base_branch)
    if not diff_files:
        return [], L["err_no_diff_changes"].format(branch=base_branch)

    results = _filter_diff_files(diff_files, project_root, config)
    if not results:
        return [], L["err_no_diff_in_scope"].format(branch=base_branch)
    return results, None


def _rel_path_for(fp, project_root):
    if project_root and fp.startswith(os.path.normpath(project_root)):
        return os.path.relpath(fp, project_root)
    return os.path.basename(fp)


def _accept_code_file(fp, extensions, ignore, project_root):
    if not os.path.isfile(fp):
        return None
    ext = os.path.splitext(fp)[1].lower()
    if ext not in extensions:
        return None
    rel = _rel_path_for(fp, project_root)
    if should_ignore(rel, ignore):
        return None
    return rel


def filter_code_files(file_paths, project_root, config):
    """过滤文件列表，仅保留支持的代码文件"""
    extensions = set(config["extensions"])
    ignore = config["ignore_patterns"]
    results = []
    seen = set()

    for fp in file_paths:
        fp = os.path.normpath(fp)
        if fp in seen:
            continue
        rel = _accept_code_file(fp, extensions, ignore, project_root)
        if rel is not None:
            seen.add(fp)
            results.append((rel, fp))
    return results


_SKIP_DIRS = frozenset(('node_modules', '__pycache__', 'venv', '.venv', 'dist', 'build'))


def _is_scannable_dir(name):
    """判断目录是否应被扫描（排除隐藏目录和常见无关目录）"""
    return not name.startswith('.') and name not in _SKIP_DIRS


def _prune_dirs(dirs):
    """原地过滤不需要扫描的子目录"""
    dirs[:] = [d for d in dirs if _is_scannable_dir(d)]


def _walk_code_files(project_root, extensions):
    """遍历目录生成 (rel_path, full_path) 对"""
    for root, dirs, files in os.walk(project_root):
        _prune_dirs(dirs)
        for fname in files:
            if os.path.splitext(fname)[1] not in extensions:
                continue
            fp = os.path.join(root, fname)
            yield os.path.relpath(fp, project_root), fp


def scan_all_code_files(project_root, config):
    """递归扫描项目目录，返回所有支持的代码文件列表"""
    extensions = set(config["extensions"])
    ignore = config["ignore_patterns"]
    return [(rel, fp) for rel, fp in _walk_code_files(project_root, extensions)
            if not should_ignore(rel, ignore)]


# ---------------------------------------------------------------------------
# 指标计算
# ---------------------------------------------------------------------------

def calculate_crap(complexity, coverage=0):
    return complexity ** 2 * (1 - coverage / 100) ** 3 + complexity


def calc_maintainability_index(nloc, complexity):
    if nloc <= 0:
        return 100.0
    raw = 171 - 21.4 * math.log(max(nloc, 1)) - 0.5 * complexity
    return round(max(0.0, raw / 171 * 100), 1)


class _CognitiveVisitor(ast.NodeVisitor):
    def __init__(self):
        self.complexity = 0
        self._nesting = 0

    def _incr_nesting(self, node):
        self.complexity += 1 + self._nesting
        self._nesting += 1
        self.generic_visit(node)
        self._nesting -= 1

    visit_If = _incr_nesting
    visit_For = _incr_nesting
    visit_While = _incr_nesting
    visit_With = _incr_nesting
    visit_ExceptHandler = _incr_nesting
    visit_AsyncFor = _incr_nesting
    visit_AsyncWith = _incr_nesting

    def visit_IfExp(self, node):
        self.complexity += 1
        self.generic_visit(node)

    def visit_BoolOp(self, node):
        self.complexity += 1
        self.generic_visit(node)

    def _visit_comprehension(self, node):
        # 推导式本身不加嵌套惩罚（声明式写法，可读性高于等价 for 循环）
        self._nesting += 1
        for generator in node.generators:
            self.complexity += 1
            for if_clause in generator.ifs:
                self.complexity += 1
        self.generic_visit(node)
        self._nesting -= 1

    visit_ListComp = _visit_comprehension
    visit_SetComp = _visit_comprehension
    visit_DictComp = _visit_comprehension
    visit_GeneratorExp = _visit_comprehension

    def visit_Match(self, node):
        self.complexity += 1 + self._nesting
        self._nesting += 1
        for case_node in node.cases:
            self.complexity += 1
        self.generic_visit(node)
        self._nesting -= 1


def _find_func_node(tree, func_name, start_line):
    best = None
    best_dist = float("inf")
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name != func_name:
            continue
        dist = abs(node.lineno - start_line)
        if dist < best_dist:
            best = node
            best_dist = dist
    return best


def calc_cognitive_py(source, func_name, start_line):
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    node = _find_func_node(tree, func_name, start_line)
    if node is None:
        return None
    visitor = _CognitiveVisitor()
    visitor.visit(node)
    return visitor.complexity


def estimate_cognitive(cyclomatic_complexity, max_nesting_depth):
    nesting_penalty = max(0, max_nesting_depth - 1) * max_nesting_depth // 2
    return cyclomatic_complexity + nesting_penalty


# ---------------------------------------------------------------------------
# 覆盖率解析（用于 CRAP）
# ---------------------------------------------------------------------------

def _normalize_cov_key(path):
    return os.path.normpath(path).replace("\\", "/")


def _coverage_entry():
    return {"measured": set(), "covered": set()}


def _coverage_key_candidates(path, project_root):
    if not path:
        return []
    seen, keys = set(), []

    def _add(p):
        if not p:
            return
        key = _normalize_cov_key(p)
        if key in seen:
            return
        seen.add(key)
        keys.append(key)

    norm_path = os.path.normpath(path)
    _add(norm_path)
    if project_root:
        root = os.path.normpath(project_root)
        abs_path = norm_path if os.path.isabs(norm_path) else os.path.normpath(os.path.join(root, norm_path))
        _add(abs_path)
        try:
            rel = os.path.relpath(abs_path, root)
            if rel and rel != "." and not rel.startswith(".."):
                _add(rel)
        except Exception:
            pass
    return keys


def _resolve_coverage_paths(raw_path, project_root):
    raw = (raw_path or "").strip()
    if not raw:
        return []
    candidates = []
    if os.path.isabs(raw):
        candidates.append(os.path.normpath(raw))
    else:
        if project_root:
            candidates.append(os.path.normpath(os.path.join(project_root, raw)))
        candidates.append(os.path.normpath(raw))
    seen, paths = set(), []
    for c in candidates:
        key = _normalize_cov_key(c)
        if key in seen:
            continue
        seen.add(key)
        paths.append(c)
    return paths


def _register_coverage_line(coverage_map, file_path, line_no, hits, project_root):
    if not isinstance(line_no, int) or line_no <= 0:
        return
    for key in _coverage_key_candidates(file_path, project_root):
        entry = coverage_map.setdefault(key, _coverage_entry())
        entry["measured"].add(line_no)
        if hits > 0:
            entry["covered"].add(line_no)


def _parse_lcov_da_line(line):
    """解析 LCOV DA 行，返回 (line_no, hits) 或 None。"""
    payload = line[3:].split(",", 1)
    if len(payload) != 2:
        return None
    try:
        return int(payload[0]), int(float(payload[1]))
    except ValueError:
        return None


def _process_lcov_da(line, current_paths, coverage_map, project_root):
    """处理 LCOV 文件中的 DA: 行。"""
    parsed = _parse_lcov_da_line(line)
    if not parsed:
        return
    line_no, hits = parsed
    for p in current_paths:
        _register_coverage_line(coverage_map, p, line_no, hits, project_root)


def _parse_lcov_lines(f, project_root):
    """解析 lcov 文件内容，返回 coverage_map。"""
    coverage_map = {}
    current_paths = []
    for raw in f:
        line = raw.strip()
        if line.startswith("SF:"):
            current_paths = _resolve_coverage_paths(line[3:], project_root)
        elif line == "end_of_record":
            current_paths = []
        elif current_paths and line.startswith("DA:"):
            _process_lcov_da(line, current_paths, coverage_map, project_root)
    return coverage_map


def _parse_lcov_file(report_path, project_root):
    try:
        with open(report_path, "r", encoding="utf-8", errors="ignore") as f:
            coverage_map = _parse_lcov_lines(f, project_root)
    except Exception as exc:
        return None, f"lcov read error: {exc.__class__.__name__}"
    if coverage_map:
        return coverage_map, None
    return None, "lcov has no valid DA entries"


def _valid_line_numbers(lines):
    """从行号列表中过滤出有效行号（正整数）。"""
    return {ln for ln in lines if isinstance(ln, int) and ln > 0}


def _register_coverage_for_paths(coverage_map, resolved, line_no, hits, project_root):
    """为多个路径候选注册覆盖率行。"""
    for p in resolved:
        _register_coverage_line(coverage_map, p, line_no, hits, project_root)


def _process_python_coverage_entry(file_path, file_data, coverage_map, project_root):
    """处理 Python coverage.json 中的单文件覆盖率数据。"""
    if not isinstance(file_data, dict):
        return
    resolved = _resolve_coverage_paths(file_path, project_root)
    if not resolved:
        return
    executed = _valid_line_numbers(file_data.get("executed_lines", []))
    missing = _valid_line_numbers(file_data.get("missing_lines", []))
    measured = executed | missing
    if not measured:
        return
    for ln in measured:
        hits = 1 if ln in executed else 0
        _register_coverage_for_paths(coverage_map, resolved, ln, hits, project_root)


def _parse_python_coverage_json(payload, project_root):
    files = payload.get("files")
    if not isinstance(files, dict):
        return None
    coverage_map = {}
    for file_path, file_data in files.items():
        _process_python_coverage_entry(file_path, file_data, coverage_map, project_root)
    return coverage_map if coverage_map else None


def _iter_statement_lines(stmt_loc):
    if not isinstance(stmt_loc, dict):
        return []
    start = stmt_loc.get("start", {})
    end = stmt_loc.get("end", {})
    s_line = start.get("line")
    e_line = end.get("line")
    if not isinstance(s_line, int) or not isinstance(e_line, int):
        return []
    if s_line <= 0 or e_line < s_line:
        return []
    return range(s_line, e_line + 1)


def _get_statement_hit_count(statement_hits, sid):
    """获取语句命中次数。"""
    hits = statement_hits.get(str(sid), statement_hits.get(sid, 0))
    return int(hits) if isinstance(hits, (int, float)) else 0


def _process_istanbul_entry(key, file_data, coverage_map, project_root):
    """处理 Istanbul JSON 中的单文件覆盖率数据。"""
    if not isinstance(file_data, dict):
        return
    statement_map = file_data.get("statementMap")
    statement_hits = file_data.get("s")
    if not isinstance(statement_map, dict) or not isinstance(statement_hits, dict):
        return
    file_path = file_data.get("path") or key
    resolved = _resolve_coverage_paths(file_path, project_root)
    if not resolved:
        return
    for sid, stmt_loc in statement_map.items():
        hit_count = _get_statement_hit_count(statement_hits, sid)
        for ln in _iter_statement_lines(stmt_loc):
            _register_coverage_for_paths(coverage_map, resolved, ln, hit_count, project_root)


def _parse_istanbul_json(payload, project_root):
    if not isinstance(payload, dict):
        return None
    coverage_map = {}
    for key, file_data in payload.items():
        _process_istanbul_entry(key, file_data, coverage_map, project_root)
    return coverage_map if coverage_map else None


def _parse_json_coverage_file(report_path, project_root):
    try:
        with open(report_path, "r", encoding="utf-8", errors="ignore") as f:
            payload = json.load(f)
    except json.JSONDecodeError:
        return None, "json decode error"
    except Exception as exc:
        return None, f"json read error: {exc.__class__.__name__}"
    parsers = (_parse_python_coverage_json, _parse_istanbul_json)
    for parser in parsers:
        data = parser(payload, project_root)
        if data:
            return data, None
    return None, "json schema unsupported"


def _parse_coverage_db_file(report_path, project_root):
    """将 .coverage 数据文件转换为 json 后复用解析逻辑。"""
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            json_path = os.path.join(tmpdir, "coverage.json")
            result = subprocess.run(
                ["coverage", "json", "--data-file", report_path, "-o", json_path, "-i"],
                capture_output=True,
                text=True,
                timeout=20,
                cwd=project_root,
            )
            if result.returncode != 0 or not os.path.isfile(json_path):
                stderr = (result.stderr or "").strip().splitlines()
                reason = stderr[0] if stderr else "coverage command failed"
                return None, f".coverage convert failed: {reason}"
            return _parse_json_coverage_file(json_path, project_root)
    except FileNotFoundError:
        return None, "coverage command not found"
    except Exception as exc:
        return None, f".coverage convert error: {exc.__class__.__name__}"


def _coverage_issue(code, **extra):
    issue = {"code": code}
    issue.update(extra)
    return issue


def _display_coverage_path(path, project_root):
    if not path:
        return path
    if project_root:
        try:
            rel = os.path.relpath(path, project_root)
            if not rel.startswith(".."):
                return rel
        except Exception:
            pass
    return path


_COVERAGE_PARSERS = {
    ".info": "_parse_lcov_file",
    ".lcov": "_parse_lcov_file",
    ".json": "_parse_json_coverage_file",
    ".coverage": "_parse_coverage_db_file",
}


def _select_coverage_parser(report_path):
    """根据文件扩展名选择解析器，返回解析函数或 None。"""
    for ext, func_name in _COVERAGE_PARSERS.items():
        if report_path.endswith(ext):
            return globals()[func_name]
    return None


def _build_coverage_issue(missing_paths, unsupported_paths, parse_errors):
    """根据累积的错误信息构建最终的 coverage issue。"""
    if parse_errors:
        return _coverage_issue("parse_failed", details="; ".join(parse_errors[:3]))
    if unsupported_paths:
        return _coverage_issue("unsupported_paths", paths=unsupported_paths)
    if missing_paths:
        return _coverage_issue("files_not_found", paths=missing_paths)
    return _coverage_issue("parse_failed", details="unknown reason")


def _coverage_source_display(report_path, project_root):
    """获取覆盖率文件的展示路径。"""
    try:
        return os.path.relpath(report_path, project_root)
    except Exception:
        return report_path


def _resolve_report_path(rel, project_root):
    """将配置中的相对/绝对路径转为规范化绝对路径。"""
    path = rel if os.path.isabs(rel) else os.path.join(project_root, rel)
    return os.path.normpath(path)


def _try_parse_coverage_file(report_path, project_root):
    """尝试解析单个覆盖率文件。返回 (coverage_map, category, error_msg)。
    category: "missing" | "unsupported" | "parsed" | "failed"
    """
    if not os.path.isfile(report_path):
        return None, "missing", None
    parser = _select_coverage_parser(report_path)
    if parser is None:
        return None, "unsupported", None
    coverage_map, parse_error = parser(report_path, project_root)
    if coverage_map:
        return coverage_map, "parsed", None
    return None, "failed", parse_error or "unknown error"


def load_coverage_map(project_root, config):
    """按配置查找并解析覆盖率文件，返回 (coverage_map, source_path, issue)。"""
    cov_cfg = config.get("coverage", {})
    if not cov_cfg.get("enabled", True) or not cov_cfg.get("apply_to_crap", True):
        return {}, None, None
    if not project_root:
        return {}, None, _coverage_issue("no_project_root")
    search_paths = cov_cfg.get("search_paths", [])
    if not search_paths:
        return {}, None, _coverage_issue("no_search_paths")

    missing_paths, unsupported_paths, parse_errors = [], [], []
    for rel in search_paths:
        report_path = _resolve_report_path(rel, project_root)
        display = _display_coverage_path(report_path, project_root)
        coverage_map, category, error = _try_parse_coverage_file(report_path, project_root)
        if category == "parsed":
            return coverage_map, _coverage_source_display(report_path, project_root), None
        if category == "missing":
            missing_paths.append(display)
        elif category == "unsupported":
            unsupported_paths.append(display)
        else:
            parse_errors.append(f"{display}: {error}")

    return {}, None, _build_coverage_issue(missing_paths, unsupported_paths, parse_errors)


def _get_file_coverage_entry(rel_path, full_path, coverage_map, project_root):
    if not coverage_map:
        return None
    probes = [rel_path, full_path]
    if project_root and rel_path and not os.path.isabs(rel_path):
        probes.append(os.path.join(project_root, rel_path))
    for probe in probes:
        for key in _coverage_key_candidates(probe, project_root):
            entry = coverage_map.get(key)
            if entry:
                return entry
    return None


def _calc_function_coverage(file_coverage, start_line, end_line):
    if not file_coverage:
        return None
    measured = {
        ln for ln in file_coverage["measured"]
        if start_line <= ln <= end_line
    }
    if not measured:
        return None
    covered = len(measured & file_coverage["covered"])
    return round(covered * 100.0 / len(measured), 1)


# ---------------------------------------------------------------------------
# lizard 分析
# ---------------------------------------------------------------------------

def _try_python_cognitive(func, is_python, source):
    if is_python and source:
        return calc_cognitive_py(source, func.name, func.start_line)
    return None


def _calc_cognitive(func, is_python, source, config):
    if not config["analysis"].get("cognitive_complexity", True):
        return None
    result = _try_python_cognitive(func, is_python, source)
    if result is not None:
        return result
    nesting = getattr(func, "max_nesting_depth", 0) or 0
    return estimate_cognitive(func.cyclomatic_complexity, nesting)


def _coverage_enabled_for_crap(config):
    cov_cfg = config.get("coverage", {})
    return cov_cfg.get("enabled", True) and cov_cfg.get("apply_to_crap", True)


def _build_func_result(func, rel_path, is_python, source, coverage_pct, config):
    cc = func.cyclomatic_complexity
    if cc < config["analysis"].get("min_complexity", 2):
        return None
    nesting = getattr(func, "max_nesting_depth", 0) or 0
    use_coverage = _coverage_enabled_for_crap(config)
    coverage_for_crap = coverage_pct if (use_coverage and coverage_pct is not None) else 0
    mi_enabled = config["analysis"].get("maintainability_index", True)
    mi_value = calc_maintainability_index(func.nloc, cc) if mi_enabled else None
    return {
        "file": rel_path,
        "function": func.name,
        "complexity": cc,
        "crap": round(calculate_crap(cc, coverage_for_crap), 1),
        "coverage": coverage_pct if use_coverage else None,
        "cognitive": _calc_cognitive(func, is_python, source, config),
        "nesting": nesting,
        "nloc": func.nloc,
        "params": len(func.parameters),
        "mi": mi_value,
        "start_line": func.start_line,
        "end_line": func.end_line,
    }


def _read_source_if_python(rel_path, full_path, config):
    if not rel_path.endswith(".py"):
        return None
    if not config["analysis"].get("cognitive_complexity", True):
        return None
    try:
        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    except Exception:
        return None


def _analyze_single_file(analyzer, rel_path, full_path, config, coverage_map=None, project_root=None):
    try:
        analysis = analyzer(full_path)
    except Exception:
        return []

    is_python = rel_path.endswith(".py")
    source = _read_source_if_python(rel_path, full_path, config)
    file_coverage = _get_file_coverage_entry(rel_path, full_path, coverage_map or {}, project_root)
    entries = []
    for func in analysis.function_list:
        coverage_pct = _calc_function_coverage(file_coverage, func.start_line, func.end_line)
        entry = _build_func_result(func, rel_path, is_python, source, coverage_pct, config)
        if entry:
            entries.append(entry)
    return entries


def analyze_files(file_list, config, project_root=None):
    """分析文件列表，返回 (results, coverage_meta, error)。
    coverage_meta: {"source": str|None, "issue": dict|None}
    """
    try:
        import lizard
    except ImportError:
        return None, {}, (
            "lizard 未安装，请运行:\n"
            "```\npip install lizard\n```\n"
            "安装后代码质量检查将自动生效。"
        )

    ext_names = ["nd"] if config["analysis"].get("nesting_depth", True) else []
    analyzer = lizard.FileAnalyzer(lizard.get_extensions(ext_names))
    coverage_map, coverage_source, coverage_issue = load_coverage_map(project_root, config)
    coverage_meta = {"source": coverage_source, "issue": coverage_issue}

    results = []
    for rel_path, full_path in file_list:
        results.extend(
            _analyze_single_file(
                analyzer,
                rel_path,
                full_path,
                config,
                coverage_map=coverage_map,
                project_root=project_root,
            )
        )
    return results, coverage_meta, None


# ---------------------------------------------------------------------------
# 重复代码检测
# ---------------------------------------------------------------------------

def _is_jscpd_available():
    try:
        result = subprocess.run(
            ["jscpd", "--version"], capture_output=True, text=True, timeout=5,
        )
        return result.returncode == 0
    except Exception:
        return False


def _jscpd_formats(changed_files):
    ext_map = {
        ".py": "python", ".js": "javascript", ".ts": "typescript",
        ".tsx": "tsx", ".jsx": "jsx", ".java": "java",
        ".go": "go", ".c": "c", ".cpp": "cpp", ".cs": "csharp",
        ".rb": "ruby", ".php": "php", ".rs": "rust",
    }
    fmts = set()
    for f, _ in changed_files:
        ext = os.path.splitext(f)[1].lower()
        if ext in ext_map:
            fmts.add(ext_map[ext])
    return ",".join(fmts) if fmts else "python,javascript,typescript"


def _normalize_line(line):
    line = re.sub(r"\s+", " ", line)
    return line.replace('"', "'")


def _is_code_line(stripped):
    if not stripped:
        return False
    if stripped.startswith("#") or stripped.startswith("//"):
        return False
    if stripped.startswith("/*") or stripped.startswith("*/"):
        return False
    if stripped.startswith("* ") or stripped == "*":
        return False
    if stripped in ('"""', "'''"):
        return False
    return True


def _check_block_end(stripped, block_marker):
    """检查是否在块注释结束行，返回 True 表示块已关闭。"""
    if block_marker == "/*":
        return "*/" in stripped
    return block_marker in stripped


def _check_block_start(stripped):
    """检查是否是块注释开始行，返回 block_marker 或 None。"""
    if stripped.startswith("/*") and "*/" not in stripped:
        return "/*"
    for marker in ('"""', "'''"):
        if marker in stripped and stripped.count(marker) == 1:
            return marker
    return None


def _read_file_lines(full_path):
    """读取文件所有行，失败返回空列表。"""
    try:
        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.readlines()
    except Exception:
        return []


def _extract_clean_lines(full_path):
    lines = _read_file_lines(full_path)
    result = []
    in_block = False
    block_marker = None
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if in_block:
            if _check_block_end(stripped, block_marker):
                in_block = False
            continue
        block_marker = _check_block_start(stripped)
        if block_marker:
            in_block = True
            continue
        if _is_code_line(stripped):
            result.append((i, _normalize_line(stripped)))
    return result


def _build_block_index(changed_files, window, deadline=None):
    import time
    block_index = defaultdict(list)
    for rel_path, full_path in changed_files:
        if deadline and time.monotonic() > deadline:
            break
        cleaned = _extract_clean_lines(full_path)
        for i in range(len(cleaned) - window + 1):
            win = cleaned[i : i + window]
            text = "\n".join(t for _, t in win)
            h = hashlib.md5(text.encode()).hexdigest()
            block_index[h].append({
                "file": rel_path, "start_line": win[0][0], "end_line": win[-1][0],
            })
    return block_index


def _is_overlapping_pair(a, b, window):
    return a["file"] == b["file"] and abs(a["start_line"] - b["start_line"]) < window


def _make_dup_entry(a, b, window):
    return {
        "file_a": a["file"], "lines_a": f"L{a['start_line']}-{a['end_line']}",
        "file_b": b["file"], "lines_b": f"L{b['start_line']}-{b['end_line']}",
        "lines": window,
    }


def _collect_pairs_from_locs(locs, window, seen):
    pairs = []
    for a, b in combinations(locs, 2):
        if _is_overlapping_pair(a, b, window):
            continue
        key = (a["file"], a["start_line"], b["file"], b["start_line"])
        if key in seen:
            continue
        seen.add(key)
        pairs.append(_make_dup_entry(a, b, window))
    return pairs


def _collect_duplicate_pairs(block_index, window):
    seen = set()
    duplicates = []
    for locs in block_index.values():
        if len(locs) >= 2:
            duplicates.extend(_collect_pairs_from_locs(locs, window, seen))
    return duplicates


def _python_fallback_duplicates(project_root, changed_files, dup_config):
    import time
    timeout = dup_config.get("timeout", 60)
    deadline = time.monotonic() + timeout
    window = max(dup_config.get("min_lines", 5), 5)
    block_index = _build_block_index(changed_files, window, deadline)
    duplicates = _collect_duplicate_pairs(block_index, window)
    max_items = dup_config.get("max_report_items", 20)
    return {
        "duplicates": duplicates[:max_items],
        "relevant_duplicates": len(duplicates),
        "detection_method": "python_fallback",
    }


def _run_jscpd(project_root, changed_files, dup_config, ignore_patterns):
    with tempfile.TemporaryDirectory() as tmpdir:
        cmd = [
            "jscpd", project_root,
            "--min-tokens", str(dup_config.get("min_tokens", 50)),
            "--min-lines", str(dup_config.get("min_lines", 5)),
            "--reporters", "json",
            "--output", tmpdir,
            "--format", _jscpd_formats(changed_files),
        ]
        for p in ignore_patterns:
            cmd.extend(["--ignore", p])

        subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=dup_config.get("timeout", 60), cwd=project_root,
        )

        report_path = os.path.join(tmpdir, "jscpd-report.json")
        if not os.path.isfile(report_path):
            return None
        with open(report_path, "r", encoding="utf-8") as f:
            return json.load(f)


def _parse_jscpd_loc(file_info):
    return "L{}-{}".format(
        file_info.get("startLoc", {}).get("line", "?"),
        file_info.get("endLoc", {}).get("line", "?"),
    )


def _filter_jscpd_results(raw, changed_files, dup_config):
    changed_set = set(os.path.normpath(f) for f, _ in changed_files)
    relevant = []
    for dup in raw.get("duplicates", []):
        first, second = dup.get("firstFile", {}), dup.get("secondFile", {})
        fa = os.path.normpath(first.get("name", ""))
        fb = os.path.normpath(second.get("name", ""))
        if fa not in changed_set and fb not in changed_set:
            continue
        relevant.append({
            "file_a": first.get("name", ""), "lines_a": _parse_jscpd_loc(first),
            "file_b": second.get("name", ""), "lines_b": _parse_jscpd_loc(second),
            "lines": dup.get("lines", 0),
        })

    stats = raw.get("statistics", {})
    max_items = dup_config.get("max_report_items", 20)
    return {
        "duplicates": relevant[:max_items],
        "relevant_duplicates": len(relevant),
        "total_duplicates_in_project": len(raw.get("duplicates", [])),
        "duplication_percentage": stats.get("total", {}).get("percentage", 0),
        "detection_method": "jscpd",
    }


def _try_fallback(project_root, changed_files, dup_config):
    if dup_config.get("fallback_to_python", True):
        return _python_fallback_duplicates(project_root, changed_files, dup_config)
    return None


def detect_duplicates(project_root, changed_files, config):
    dup_config = config.get("duplication", {})
    if not dup_config.get("enabled", False):
        return None

    if not _is_jscpd_available():
        return _try_fallback(project_root, changed_files, dup_config)

    try:
        raw = _run_jscpd(project_root, changed_files, dup_config, config.get("ignore_patterns", []))
    except Exception:
        return _try_fallback(project_root, changed_files, dup_config)

    if not raw:
        return None
    return _filter_jscpd_results(raw, changed_files, dup_config)


# ---------------------------------------------------------------------------
# 评级
# ---------------------------------------------------------------------------

def rate_crap(score, thresholds):
    if score <= thresholds.get("excellent", 5):
        return "excellent"
    if score <= thresholds.get("good", 15):
        return "good"
    if score <= thresholds.get("attention", 30):
        return "attention"
    return "high_risk"


def rate_cc(score, thresholds):
    if score <= thresholds.get("excellent", 4):
        return "excellent"
    if score <= thresholds.get("good", 10):
        return "good"
    if score <= thresholds.get("attention", 20):
        return "attention"
    return "high_risk"


def rate_cognitive(score, thresholds):
    if score <= thresholds.get("excellent", 5):
        return "excellent"
    if score <= thresholds.get("good", 10):
        return "good"
    if score <= thresholds.get("attention", 15):
        return "attention"
    return "high_risk"


def rate_nesting(depth, thresholds):
    if depth <= thresholds.get("excellent", 2):
        return "excellent"
    if depth <= thresholds.get("good", 3):
        return "good"
    if depth <= thresholds.get("attention", 4):
        return "attention"
    return "high_risk"


def rate_mi(score, thresholds):
    if score >= thresholds.get("good", 80):
        return "excellent"
    if score >= thresholds.get("moderate", 60):
        return "good"
    if score >= thresholds.get("low", 40):
        return "attention"
    return "high_risk"


def rate_nloc(score, thresholds):
    if score <= thresholds.get("excellent", 20):
        return "excellent"
    if score <= thresholds.get("good", 50):
        return "good"
    if score <= thresholds.get("attention", 80):
        return "attention"
    return "high_risk"


def _params_boundaries(thresholds):
    """将 params 阈值归一化为 (excellent, good, attention) 三档上界。"""
    if "excellent" in thresholds:
        exc = thresholds["excellent"]
        return exc, thresholds.get("good", exc + 2), thresholds.get("attention", exc + 4)
    m = thresholds.get("max", 5)
    return m, m + 1, m + 3


def rate_params(score, thresholds):
    exc, good, attention = _params_boundaries(thresholds)
    if score <= exc:
        return "excellent"
    if score <= good:
        return "good"
    if score <= attention:
        return "attention"
    return "high_risk"


def _rate_overall_score(score):
    if score >= 85:
        return "excellent"
    if score >= 70:
        return "good"
    if score >= 55:
        return "attention"
    return "high_risk"


def _build_metric_ratings(result, thresholds):
    cognitive_value = result.get("cognitive")
    if cognitive_value is None:
        cognitive_value = estimate_cognitive(result["complexity"], result["nesting"])
    mi_score = result.get("mi")
    return {
        "crap": rate_crap(result["crap"], thresholds["crap"]),
        "cognitive": rate_cognitive(cognitive_value, thresholds["cognitive"]),
        "cc": rate_cc(result["complexity"], thresholds["cc"]),
        "mi": rate_mi(mi_score, thresholds["mi"]) if _is_number(mi_score) else None,
        "nesting": rate_nesting(result["nesting"], thresholds["nesting"]),
        "params": rate_params(result.get("params", 0), thresholds.get("params", {})),
        "nloc": rate_nloc(result.get("nloc", 0), thresholds.get("nloc", {})),
    }


def _gate_reasons(result, thresholds):
    gate = thresholds.get("gate", {})
    reasons = []
    has_coverage = _is_number(result.get("coverage"))
    if has_coverage and result["crap"] > thresholds["crap"].get("attention", 30) * gate.get("crap_factor", 1.3):
        reasons.append("crap")
    if result["complexity"] > thresholds["cc"].get("attention", 20) * gate.get("cc_factor", 1.2):
        reasons.append("cc")
    if result["nesting"] > thresholds["nesting"].get("attention", 4) + gate.get("nesting_offset", 1):
        reasons.append("nesting")
    if _is_number(result.get("mi")) and result["mi"] < thresholds["mi"].get("low", 40):
        reasons.append("mi")
    return reasons


def _weighted_quality_score(metric_ratings):
    score, total_weight = 0.0, 0.0
    for metric, weight in OVERALL_WEIGHTS:
        rating = metric_ratings.get(metric)
        if rating is None:
            continue
        score += RATING_SCORES[rating] * weight
        total_weight += weight
    if total_weight <= 0:
        return 0.0
    return round(score / total_weight, 1)


def evaluate_result_quality(result, config):
    thresholds = get_thresholds_for_file(result["file"], config)
    metric_ratings = _build_metric_ratings(result, thresholds)
    gate_reasons = _gate_reasons(result, thresholds)
    quality_score = _weighted_quality_score(metric_ratings)
    overall_rating = "high_risk" if gate_reasons else _rate_overall_score(quality_score)
    return {
        "thresholds": thresholds,
        "metric_ratings": metric_ratings,
        "gate_reasons": gate_reasons,
        "quality_score": quality_score,
        "overall_rating": overall_rating,
    }


# ---------------------------------------------------------------------------
# 报告生成
# ---------------------------------------------------------------------------

def _format_avg_mi(avg_mi, thresholds):
    if not _is_number(avg_mi):
        return "N/A"
    return f"{avg_mi:.1f} {RATING_ICONS[rate_mi(avg_mi, thresholds)]}"


def _format_mi_cell(mi_value, thresholds):
    if not _is_number(mi_value):
        return "N/A"
    mi_icon = RATING_ICONS[rate_mi(mi_value, thresholds["mi"])]
    return f"{mi_icon} {mi_value:.0f}"


def _coverage_display(config, results, L):
    """计算覆盖率展示字符串，返回 (hit_display, avg_display)。"""
    if not _coverage_enabled_for_crap(config):
        return L["coverage_disabled"], L["coverage_disabled"]
    cov_stats = _collect_coverage_stats(results)
    hit_display = f"{cov_stats['covered']}/{cov_stats['total']} ({cov_stats['hit_rate']:.1f}%)"
    avg_display = f"{cov_stats['avg']:.1f}%" if cov_stats["covered"] > 0 else "N/A"
    return hit_display, avg_display


def _safe_avg(values):
    """计算列表均值，空列表返回 None。"""
    return (sum(values) / len(values)) if values else None


def _compute_summary_stats(results, qmap):
    """计算报告摘要所需的统计数据。"""
    counts = {"excellent": 0, "good": 0, "attention": 0, "high_risk": 0}
    scores, craps, mi_values, nests = [], [], [], []
    for r in results:
        q = qmap[result_key(r)]
        counts[q["overall_rating"]] += 1
        scores.append(q["quality_score"])
        craps.append(r["crap"])
        nests.append(r["nesting"])
        if _is_number(r.get("mi")):
            mi_values.append(r["mi"])
    n = max(len(results), 1)
    return counts, sum(scores) / n, sum(craps) / n, _safe_avg(mi_values), max(nests, default=0)


def _report_summary(results, qmap, config, L):
    counts, avg_score, avg_crap, avg_mi, max_nest = _compute_summary_stats(results, qmap)
    cov_hit_display, cov_avg_display = _coverage_display(config, results, L)
    base_t = config["thresholds"]
    return [
        f"### 📈 {L['summary_title']}\n",
        f"| {L['col_level']} | # |",
        "|------|------|",
        f"| ✅ {L['excellent']} | {counts['excellent']} |",
        f"| 🟡 {L['good']} | {counts['good']} |",
        f"| 🟠 {L['attention']} | {counts['attention']} |",
        f"| 🔴 {L['high_risk']} | {counts['high_risk']} |",
        "",
        f"| {L['summary_metric']} | {L['summary_value']} |",
        "|--------|-------|",
        f"| {L['summary_avg_score']} | {avg_score:.1f} {RATING_ICONS[_rate_overall_score(avg_score)]} |",
        f"| {L['summary_avg_crap']} | {avg_crap:.1f} {RATING_ICONS[rate_crap(avg_crap, base_t['crap'])]} |",
        f"| {L['summary_avg_mi']} | {_format_avg_mi(avg_mi, base_t['mi'])} |",
        f"| {L['summary_max_nesting']} | {max_nest} {RATING_ICONS[rate_nesting(max_nest, base_t['nesting'])]} |",
        f"| {L['coverage_hit_rate']} | {cov_hit_display} |",
        f"| {L['coverage_avg']} | {cov_avg_display} |",
        "",
    ]


def _build_table_header(L):
    header = f"| {L['col_file']} | {L['col_func']} | {L['col_cc']} | {L['col_nesting']} | {L['col_mi']} | {L['col_crap']} | {L['col_score']} | {L['col_level']} |"
    sep = "|------|------|:----:|:----:|:----:|:----:|:----:|:----:|"
    return [header, sep]


def _build_func_row(r, qmap, L):
    quality = qmap[result_key(r)]
    t = quality["thresholds"]
    overall_rating = quality["overall_rating"]
    cc_icon = RATING_ICONS[rate_cc(r["complexity"], t["cc"])]
    nest_icon = RATING_ICONS[rate_nesting(r["nesting"], t["nesting"])]
    mi_cell = _format_mi_cell(r.get("mi"), t)
    return (
        f"| `{r['file']}` | `{r['function']}()` | "
        f"{cc_icon} {r['complexity']} | {nest_icon} {r['nesting']} | "
        f"{mi_cell} | **{r['crap']:.1f}** | "
        f"**{quality['quality_score']:.1f}** | {RATING_ICONS[overall_rating]} |"
    )


def _report_risk_table(risk_funcs, max_funcs, qmap, config, L):
    lines = [f"### ⚠️ {L['risk_title']}\n"]
    lines.extend(_build_table_header(L))
    for r in risk_funcs[:max_funcs]:
        lines.append(_build_func_row(r, qmap, L))
    lines.append("")
    return lines


def _report_noteworthy_table(results, qmap, max_funcs, config, L):
    att_funcs = [r for r in results if qmap[result_key(r)]["overall_rating"] == "good"]
    if not att_funcs:
        return []
    att_funcs.sort(key=lambda x: qmap[result_key(x)]["quality_score"])
    lines = [f"### 🟡 {L['noteworthy_title']}\n"]
    lines.extend(_build_table_header(L))
    for r in att_funcs[:max_funcs]:
        lines.append(_build_func_row(r, qmap, L))
    lines.append("")
    return lines


def _report_duplicates(dup_result, L):
    dups = dup_result.get("duplicates")
    if not dups:
        return []
    lines = [f"### 🔄 {L['dup_title']}\n", L["dup_found"].format(count=len(dups))]
    pct = dup_result.get("duplication_percentage", 0)
    if pct:
        lines.append(L["dup_rate"].format(rate=pct))
    if dup_result.get("detection_method") == "python_fallback":
        lines.append(L["dup_fallback_warn"])
    lines.append("")
    lines.append(f"| {L['col_file']} A | Loc | {L['col_file']} B | Loc | {L['col_nloc']} |")
    lines.append("|------|------|------|------|------|")
    for d in dups:
        lines.append(
            f"| `{d['file_a']}` | {d['lines_a']} | "
            f"`{d['file_b']}` | {d['lines_b']} | {d.get('lines', '?')} |"
        )
    lines.append("")
    return lines


def _report_advice(has_risk, L):
    lines = [f"### 💡 {L['advice_title']}\n"]
    if has_risk:
        lines.append(L["advice_has_risk"])
        lines.append("")
        lines.append(f"| {L['advice_col_issue']} | {L['advice_col_strategy']} | {L['advice_col_effect']} |")
        lines.append("|------|------|------|")
        for key in ("advice_crap", "advice_nesting", "advice_mi", "advice_params", "advice_cognitive"):
            issue, strategy, effect = L[key]
            lines.append(f"| {issue} | {strategy} | {effect} |")
    else:
        lines.append(L["advice_ok"])
    return lines


def _collect_risk_funcs(results, qmap):
    risk = [r for r in results if qmap[result_key(r)]["overall_rating"] in ("attention", "high_risk")]
    risk.sort(key=lambda x: qmap[result_key(x)]["quality_score"])
    return risk


def _report_sections(results, risk_funcs, dup_result, qmap, config, L):
    max_funcs = config["report"].get("max_functions", 30)
    report_cfg = config["report"]
    generators = [
        (report_cfg.get("show_summary", True), lambda: _report_summary(results, qmap, config, L)),
        (bool(risk_funcs), lambda: _report_risk_table(risk_funcs, max_funcs, qmap, config, L)),
        (report_cfg.get("show_attention_functions", True), lambda: _report_noteworthy_table(results, qmap, max_funcs, config, L)),
        (bool(dup_result), lambda: _report_duplicates(dup_result, L)),
        (report_cfg.get("show_advice", True), lambda: _report_advice(bool(risk_funcs), L)),
    ]
    sections = []
    for enabled, gen in generators:
        if enabled:
            sections.extend(gen())
    return sections


def _build_crap_note(results, config, L):
    if not _coverage_enabled_for_crap(config):
        return L["crap_note_disabled"]
    return L["crap_note"]


def _collect_coverage_stats(results):
    covered_values = [
        r["coverage"]
        for r in results
        if _is_number(r.get("coverage"))
    ]
    total = len(results)
    covered = len(covered_values)
    hit_rate = (covered * 100.0 / total) if total else 0.0
    avg_cov = (sum(covered_values) / covered) if covered else 0.0
    return {
        "total": total,
        "covered": covered,
        "hit_rate": hit_rate,
        "avg": avg_cov,
    }


def _join_display_paths(paths, max_items=3):
    if not paths:
        return "-"
    shown = [str(p) for p in paths[:max_items]]
    if len(paths) > max_items:
        shown.append("...")
    return ", ".join(shown)


def _coverage_issue_message(issue, L):
    if not issue:
        return None
    code = issue.get("code")
    _SIMPLE_CODES = {"no_project_root", "no_search_paths"}
    _PATH_CODES = {"files_not_found", "unsupported_paths"}
    if code in _SIMPLE_CODES:
        reason = L[f"coverage_issue_{code}"]
    elif code in _PATH_CODES:
        reason = L[f"coverage_issue_{code}"].format(
            paths=_join_display_paths(issue.get("paths", []))
        )
    elif code == "parse_failed":
        reason = L["coverage_issue_parse_failed"].format(
            details=issue.get("details", "unknown")
        )
    else:
        reason = str(issue)
    return L["coverage_issue_prefix"].format(reason=reason)


def _coverage_warn_line(stats, L):
    """根据覆盖率统计生成警告行（无警告返回 None）。"""
    if stats["covered"] == 0:
        return L["coverage_none_warn"]
    if stats["covered"] < stats["total"]:
        return L["coverage_partial_warn"].format(
            covered=stats["covered"],
            total=stats["total"],
            rate=stats["hit_rate"],
        )
    return None


def _coverage_report_lines(results, config, coverage_meta, L):
    if not _coverage_enabled_for_crap(config):
        return []
    stats = _collect_coverage_stats(results)
    if stats["total"] <= 0:
        return []
    lines = []
    source = coverage_meta.get("source")
    if source:
        lines.append(L["coverage_source"].format(source=source))
    issue_line = _coverage_issue_message(coverage_meta.get("issue"), L)
    if issue_line:
        lines.append(issue_line)
        return lines
    warn = _coverage_warn_line(stats, L)
    if warn:
        lines.append(warn)
    return lines


def build_report(results, file_count, dup_result, config, coverage_meta=None):
    L = get_locale(config)
    if coverage_meta is None:
        coverage_meta = {}

    lines = [
        "---",
        f"## 📊 {L['title']}",
        "",
        L["analyzed"].format(files=file_count, funcs=len(results)),
        _build_crap_note(results, config, L),
        "",
    ]
    lines.extend(_coverage_report_lines(results, config, coverage_meta, L))
    if lines[-1] != "":
        lines.append("")

    qmap = {result_key(r): evaluate_result_quality(r, config) for r in results}
    risk_funcs = _collect_risk_funcs(results, qmap)
    lines.extend(_report_sections(results, risk_funcs, dup_result, qmap, config, L))
    return "\n".join(lines)


def get_locale(config):
    lang = config["report"].get("language", "zh")
    return I18N.get(lang, I18N["zh"])


def run_analysis(file_list, config, project_root=None):
    """完整分析流程：分析文件 + 重复检测 + 生成报告。返回 markdown 报告字符串。"""
    if not file_list:
        return get_locale(config)["all_clear"].format(files=0)

    results, coverage_meta, error = analyze_files(file_list, config, project_root=project_root)
    if error:
        return f"⚠️ {error}"
    if not results:
        return get_locale(config)["all_clear"].format(files=len(file_list))

    dup_result = detect_duplicates(project_root, file_list, config) if project_root else None
    return build_report(results, len(file_list), dup_result, config, coverage_meta=coverage_meta)

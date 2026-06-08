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
        "crap": {"excellent": 10, "good": 30, "attention": 60},
        "cc": {"excellent": 6, "good": 15, "attention": 30},
        "cognitive": {"excellent": 10, "good": 20, "attention": 30},
        "nesting": {"excellent": 3, "good": 5, "attention": 7},
        "mi": {"good": 65, "moderate": 45, "low": 30},
    },
    "heavyweight_oop": {
        "crap": {"excellent": 8, "good": 25, "attention": 50},
        "cc": {"excellent": 5, "good": 13, "attention": 25},
        "cognitive": {"excellent": 8, "good": 15, "attention": 25},
        "nesting": {"excellent": 3, "good": 4, "attention": 6},
        "mi": {"good": 70, "moderate": 50, "low": 35},
    },
    "systems": {
        "crap": {"excellent": 8, "good": 20, "attention": 45},
        "cc": {"excellent": 5, "good": 12, "attention": 22},
        "cognitive": {"excellent": 7, "good": 12, "attention": 20},
        "nesting": {"excellent": 2, "good": 4, "attention": 5},
        "mi": {"good": 70, "moderate": 55, "low": 38},
    },
}

DEFAULT_CONFIG = {
    "enabled": True,
    "thresholds": {
        "crap": {"excellent": 5, "good": 15, "attention": 30},
        "cc": {"excellent": 4, "good": 10, "attention": 20},
        "cognitive": {"excellent": 5, "good": 10, "attention": 15},
        "nesting": {"excellent": 2, "good": 3, "attention": 4},
        "params": {"max": 5},
        "mi": {"good": 80, "moderate": 60, "low": 40},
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
        "show_good_functions": False,
        "show_attention_functions": True,
        "show_summary": True,
        "show_advice": True,
        "max_functions": 30,
        "language": "zh",
    },
    "coverage": {
        "enabled": False,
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
        "crap_note": "（CRAP 评分基于圈复杂度，未集成覆盖率数据时为最坏估计）",
        "summary_title": "评分概览",
        "excellent": "优秀",
        "good": "良好",
        "attention": "需要关注",
        "high_risk": "高风险",
        "risk_title": "需要关注的函数",
        "attention_title": "可关注函数",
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
        "col_level": "评级",
    },
    "en": {
        "title": "Code Quality Report",
        "analyzed": "Analyzed **{funcs}** functions in **{files}** changed files",
        "crap_note": "(CRAP scores assume 0% coverage when no coverage data is available)",
        "summary_title": "Score Overview",
        "excellent": "Excellent",
        "good": "Good",
        "attention": "Needs Attention",
        "high_risk": "High Risk",
        "risk_title": "Functions Needing Attention",
        "attention_title": "Noteworthy Functions",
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
        "col_level": "Level",
    },
}

RATING_ICONS = {
    "excellent": "✅",
    "good": "🟡",
    "attention": "🟠",
    "high_risk": "🔴",
}

# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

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


def load_config(project_root=None, config_dir=None):
    """加载配置：内置默认 -> 全局 -> 项目级"""
    config = deepcopy(DEFAULT_CONFIG)

    if config_dir is None:
        config_dir = os.path.dirname(os.path.abspath(__file__))
    global_path = os.path.join(config_dir, "code-quality.json")
    if os.path.isfile(global_path):
        with open(global_path, "r", encoding="utf-8") as f:
            config = deep_merge(config, json.load(f))

    if project_root:
        project_path = os.path.join(project_root, ".code-quality.json")
        if os.path.isfile(project_path):
            with open(project_path, "r", encoding="utf-8") as f:
                config = deep_merge(config, json.load(f))

    return config


def _ext_to_group(ext):
    """根据文件扩展名返回语言组名称"""
    for group, exts in LANGUAGE_GROUPS.items():
        if ext in exts:
            return group
    return "scripting"


_thresholds_cache = {}


def get_thresholds_for_file(rel_path, config):
    """根据文件扩展名获取阈值。合并优先级：默认 < 语言组内置 < 用户组覆盖 < 用户扩展名覆盖"""
    ext = os.path.splitext(rel_path)[1]
    cache_key = (ext, id(config))
    cached = _thresholds_cache.get(cache_key)
    if cached is not None:
        return cached

    group = _ext_to_group(ext)
    base = deepcopy(config["thresholds"])
    group_defaults = LANGUAGE_THRESHOLD_DEFAULTS.get(group, {})
    if group_defaults:
        base = deep_merge(base, group_defaults)
    lang_cfg = config.get("language_thresholds", {})
    user_group = lang_cfg.get(group, {})
    if user_group:
        base = deep_merge(base, user_group)
    user_ext = lang_cfg.get(ext, {})
    if user_ext:
        base = deep_merge(base, user_ext)
    _thresholds_cache[cache_key] = base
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
    except Exception:
        pass
    return []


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
    git_files = set()
    git_files.update(git_run(project_root, "diff", "--name-only"))
    git_files.update(git_run(project_root, "diff", "--cached", "--name-only"))
    git_files.update(git_run(project_root, "ls-files", "--others", "--exclude-standard"))
    git_files.discard("")
    return git_files


def _is_valid_changed_file(f, full_path, extensions, ignore):
    ext = os.path.splitext(full_path)[1].lower()
    return ext in extensions and os.path.isfile(full_path) and not should_ignore(f, ignore)


def get_git_changed_files(project_root, config):
    """从 git diff 获取变更的代码文件"""
    if not is_git_repo(project_root):
        return []

    extensions = set(config["extensions"])
    ignore = config["ignore_patterns"]
    results = []
    for f in _collect_git_files(project_root):
        full_path = os.path.normpath(os.path.join(project_root, f))
        if _is_valid_changed_file(f, full_path, extensions, ignore):
            results.append((f, full_path))
    return results


def get_git_diff_files(project_root, base_branch, config):
    """获取当前分支相对于基线分支新增/修改的代码文件"""
    if not is_git_repo(project_root):
        return [], "当前目录不是 git 仓库"

    diff_files = git_run(project_root, "diff", "--name-only", "--diff-filter=ACMR", base_branch + "...HEAD")
    if not diff_files:
        diff_files = git_run(project_root, "diff", "--name-only", "--diff-filter=ACMR", base_branch)
    if not diff_files:
        return [], f"相对于 {base_branch} 没有变更的代码文件"

    extensions = set(config["extensions"])
    ignore = config["ignore_patterns"]
    results = []
    for f in diff_files:
        full_path = os.path.normpath(os.path.join(project_root, f))
        if _is_valid_changed_file(f, full_path, extensions, ignore):
            results.append((f, full_path))
    if not results:
        return [], f"相对于 {base_branch} 变更的文件均不在分析范围内"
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
    raw = 171 - 5.2 * math.log(max(nloc, 1)) - 0.23 * complexity - 16.2 * math.log(max(nloc, 1))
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

    def visit_BoolOp(self, node):
        self.complexity += 1
        self.generic_visit(node)

    def visit_Break(self, node):
        self.complexity += 1

    def visit_Continue(self, node):
        self.complexity += 1


def _find_func_node(tree, func_name, start_line):
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name == func_name and node.lineno >= start_line:
            return node
    return None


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


def _build_func_result(func, rel_path, is_python, source, config):
    cc = func.cyclomatic_complexity
    if cc < config["analysis"].get("min_complexity", 2):
        return None
    nesting = getattr(func, "max_nesting_depth", 0) or 0
    return {
        "file": rel_path,
        "function": func.name,
        "complexity": cc,
        "crap": round(calculate_crap(cc), 1),
        "cognitive": _calc_cognitive(func, is_python, source, config),
        "nesting": nesting,
        "nloc": func.nloc,
        "params": len(func.parameters),
        "mi": calc_maintainability_index(func.nloc, cc),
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


def _analyze_single_file(analyzer, rel_path, full_path, config):
    try:
        analysis = analyzer(full_path)
    except Exception:
        return []

    is_python = rel_path.endswith(".py")
    source = _read_source_if_python(rel_path, full_path, config)
    entries = []
    for func in analysis.function_list:
        entry = _build_func_result(func, rel_path, is_python, source, config)
        if entry:
            entries.append(entry)
    return entries


def analyze_files(file_list, config):
    """分析文件列表，返回 (results, error)"""
    try:
        import lizard
    except ImportError:
        return None, (
            "lizard 未安装，请运行:\n"
            "```\npip install lizard\n```\n"
            "安装后代码质量检查将自动生效。"
        )

    ext_names = ["nd"] if config["analysis"].get("nesting_depth", True) else []
    analyzer = lizard.FileAnalyzer(lizard.get_extensions(ext_names))

    results = []
    for rel_path, full_path in file_list:
        results.extend(_analyze_single_file(analyzer, rel_path, full_path, config))
    return results, None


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
    import re
    line = re.sub(r"\s+", " ", line)
    return line.replace('"', "'")


def _is_code_line(stripped):
    return stripped and not stripped.startswith("#") and not stripped.startswith("//")


def _extract_clean_lines(full_path):
    try:
        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
    except Exception:
        return []
    return [
        (i, _normalize_line(line.strip()))
        for i, line in enumerate(lines, 1)
        if _is_code_line(line.strip())
    ]


def _build_block_index(changed_files, window):
    block_index = defaultdict(list)
    for rel_path, full_path in changed_files:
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
    window = max(dup_config.get("min_lines", 5), 5)
    block_index = _build_block_index(changed_files, window)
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


# ---------------------------------------------------------------------------
# 报告生成
# ---------------------------------------------------------------------------

def _report_summary(results, config, L):
    counts = {"excellent": 0, "good": 0, "attention": 0, "high_risk": 0}
    for r in results:
        t = get_thresholds_for_file(r["file"], config)
        counts[rate_crap(r["crap"], t["crap"])] += 1

    avg_crap = sum(r["crap"] for r in results) / max(len(results), 1)
    avg_mi = sum(r["mi"] for r in results) / max(len(results), 1)
    max_nest = max((r["nesting"] for r in results), default=0)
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
        "| Metric | Value |",
        "|--------|-------|",
        f"| Avg CRAP | {avg_crap:.1f} {RATING_ICONS[rate_crap(avg_crap, base_t['crap'])]} |",
        f"| Avg MI | {avg_mi:.1f} {RATING_ICONS[rate_mi(avg_mi, base_t['mi'])]} |",
        f"| Max Nesting | {max_nest} {RATING_ICONS[rate_nesting(max_nest, base_t['nesting'])]} |",
        "",
    ]


def _build_table_header(analysis_cfg, L):
    header = f"| {L['col_file']} | {L['col_func']} | {L['col_cc']} | {L['col_nesting']} | {L['col_mi']} | {L['col_crap']} | {L['col_level']} |"
    sep = "|------|------|:----:|:----:|:----:|:----:|:----:|"
    return [header, sep]


def _build_func_row(r, analysis_cfg, config):
    t = get_thresholds_for_file(r["file"], config)
    rating = rate_crap(r["crap"], t["crap"])
    crap_icon = RATING_ICONS[rating]
    cc_icon = RATING_ICONS[rate_cc(r["complexity"], t["cc"])]
    nest_icon = RATING_ICONS[rate_nesting(r["nesting"], t["nesting"])]
    mi_icon = RATING_ICONS[rate_mi(r["mi"], t["mi"])]
    row = (
        f"| `{r['file']}` | `{r['function']}()` | "
        f"{cc_icon} {r['complexity']} | {nest_icon} {r['nesting']} | "
        f"{mi_icon} {r['mi']:.0f} | **{r['crap']:.1f}** | {crap_icon} |"
    )
    return row


def _report_risk_table(risk_funcs, max_funcs, config, L):
    lines = [f"### ⚠️ {L['risk_title']}\n"]
    lines.extend(_build_table_header(config["analysis"], L))
    for r in risk_funcs[:max_funcs]:
        lines.append(_build_func_row(r, config["analysis"], config))
    lines.append("")
    return lines


def _report_attention_table(results, config, max_funcs, L):
    att_funcs = [r for r in results
                 if rate_crap(r["crap"], get_thresholds_for_file(r["file"], config)["crap"]) == "good"]
    if not att_funcs:
        return []
    att_funcs.sort(key=lambda x: -x["crap"])
    lines = [
        f"### 🟡 {L['attention_title']}\n",
        f"| {L['col_file']} | {L['col_func']} | {L['col_cc']} | {L['col_nesting']} | {L['col_mi']} | {L['col_crap']} | {L['col_level']} |",
        "|------|------|:----:|:----:|:----:|:----:|:----:|",
    ]
    for r in att_funcs[:max_funcs]:
        t = get_thresholds_for_file(r["file"], config)
        rating = rate_crap(r["crap"], t["crap"])
        crap_icon = RATING_ICONS[rating]
        cc_icon = RATING_ICONS[rate_cc(r["complexity"], t["cc"])]
        nest_icon = RATING_ICONS[rate_nesting(r["nesting"], t["nesting"])]
        mi_icon = RATING_ICONS[rate_mi(r["mi"], t["mi"])]
        lines.append(
            f"| `{r['file']}` | `{r['function']}()` | "
            f"{cc_icon} {r['complexity']} | {nest_icon} {r['nesting']} | "
            f"{mi_icon} {r['mi']:.0f} | **{r['crap']:.1f}** | {crap_icon} |"
        )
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


def _collect_risk_funcs(results, config):
    risk = [r for r in results
            if rate_crap(r["crap"], get_thresholds_for_file(r["file"], config)["crap"]) in ("attention", "high_risk")]
    risk.sort(key=lambda x: -x["crap"])
    return risk


def _report_sections(results, risk_funcs, dup_result, config, L):
    max_funcs = config["report"].get("max_functions", 30)
    report_cfg = config["report"]
    generators = [
        (report_cfg.get("show_summary", True), lambda: _report_summary(results, config, L)),
        (bool(risk_funcs), lambda: _report_risk_table(risk_funcs, max_funcs, config, L)),
        (report_cfg.get("show_attention_functions", True), lambda: _report_attention_table(results, config, max_funcs, L)),
        (bool(dup_result), lambda: _report_duplicates(dup_result, L)),
        (report_cfg.get("show_advice", True), lambda: _report_advice(bool(risk_funcs), L)),
    ]
    sections = []
    for enabled, gen in generators:
        if enabled:
            sections.extend(gen())
    return sections


def build_report(results, file_count, dup_result, config):
    L = _get_locale(config)

    lines = [
        "---",
        f"## 📊 {L['title']}",
        "",
        L["analyzed"].format(files=file_count, funcs=len(results)),
        L["crap_note"],
        "",
    ]

    risk_funcs = _collect_risk_funcs(results, config)
    lines.extend(_report_sections(results, risk_funcs, dup_result, config, L))
    return "\n".join(lines)


def _get_locale(config):
    lang = config["report"].get("language", "zh")
    return I18N.get(lang, I18N["zh"])


def run_analysis(file_list, config, project_root=None):
    """完整分析流程：分析文件 + 重复检测 + 生成报告。返回 markdown 报告字符串。"""
    if not file_list:
        return _get_locale(config)["all_clear"].format(files=0)

    results, error = analyze_files(file_list, config)
    if error:
        return f"⚠️ {error}"
    if not results:
        return _get_locale(config)["all_clear"].format(files=len(file_list))

    dup_result = detect_duplicates(project_root, file_list, config) if project_root else None
    return build_report(results, len(file_list), dup_result, config)

#!/usr/bin/env python3
"""
Code Quality MCP Server — stdio 传输
支持客户端: Cursor MCP / Claude Desktop / Claude Code / Codex / OpenCode / Trae

工具:
  analyze_project    分析项目 git 变更文件的代码质量
  analyze_all        分析项目所有代码文件的质量
  analyze_diff       分析相对于基线分支新增/修改的代码质量
  analyze_code       分析指定文件列表的代码质量
  analyze_function   分析指定文件中的单个函数
  list_hot_functions 扫描目录找出最复杂的函数
  get_config         查看项目生效的质量检查配置
"""
import json
import os
import subprocess
import sys
from copy import deepcopy

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
INSTALLED_DIR = os.path.join(os.path.expanduser("~"), ".code-quality")
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)
if INSTALLED_DIR not in sys.path:
    # 本地开发时优先使用仓库源码；安装目录作为兜底路径。
    sys.path.append(INSTALLED_DIR)

from mcp.server.fastmcp import FastMCP

from core import (
    DEFAULT_CONFIG, RATING_ICONS,
    load_config, get_locale, get_git_changed_files, get_git_diff_files,
    filter_code_files, scan_all_code_files,
    run_analysis, normalize_path, analyze_files,
    evaluate_result_quality, result_key,
)

mcp = FastMCP(
    "code-quality",
    instructions=(
        "代码质量分析工具，按需调用而非每次强制。\n"
        "调用时机：\n"
        "- 用户明确要求检查代码质量、复杂度分析、重构建议时\n"
        "- 用户完成较大规模代码变更后，主动提供质量反馈时\n"
        "不调用：单行修复、配置修改、文档编写、闲聊问答。\n\n"
        "工具选择：\n"
        "- analyze_project(project_root) — 分析 git 变更文件\n"
        "- analyze_all(project_root) — 分析项目所有代码文件\n"
        "- analyze_diff(project_root, base) — 分析相对于基线分支的新增代码\n"
        "- analyze_code(files, project_root) — 分析指定文件\n"
        "- analyze_function(file_path, function_name) — 分析单个函数\n"
        "- list_hot_functions(directory) — 找出最需重构的热点函数"
    ),
)

# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------

@mcp.resource("config://default")
def resource_default_config() -> str:
    """内置默认配置模板（JSON）。可作为 .code-quality.json 的参考。"""
    return json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False)


@mcp.resource("docs://scoring")
def resource_scoring_guide() -> str:
    """CRAP / CC / MI / 认知复杂度 / 嵌套深度的评分标准和公式。"""
    from core import (
        LANGUAGE_GROUPS,
        LANGUAGE_THRESHOLD_DEFAULTS,
        LANGUAGE_EXTENSION_THRESHOLD_DEFAULTS,
    )

    base_t = DEFAULT_CONFIG["thresholds"]
    lines = [
        "# 代码质量评分标准",
        "",
        "## 语言感知阈值",
        "",
        "不同语言因语法特性天然复杂度不同，阈值按语言组自动调整：",
        "",
        "| 语言组 | 语言 | CRAP (优/良/关注) | 嵌套 (优/良/关注) | 认知 (优/良/关注) |",
        "|--------|------|-------------------|-------------------|-------------------|",
    ]
    for group, exts in LANGUAGE_GROUPS.items():
        t = LANGUAGE_THRESHOLD_DEFAULTS.get(group, {})
        crap = t.get("crap", base_t["crap"])
        nest = t.get("nesting", base_t["nesting"])
        cog = t.get("cognitive", base_t["cognitive"])
        lang_names = ", ".join(e.lstrip(".").upper() for e in exts[:4])
        lines.append(
            f"| {group} | {lang_names} | "
            f"{crap['excellent']} / {crap['good']} / {crap['attention']} | "
            f"{nest['excellent']} / {nest['good']} / {nest['attention']} | "
            f"{cog['excellent']} / {cog['good']} / {cog['attention']} |"
        )

    if LANGUAGE_EXTENSION_THRESHOLD_DEFAULTS:
        lines.extend([
            "",
            "内置扩展名覆盖（优先级高于语言组默认）：",
            "",
            "| 扩展名 | CRAP (优/良/关注) | 嵌套 (优/良/关注) | 认知 (优/良/关注) |",
            "|--------|-------------------|-------------------|-------------------|",
        ])
        for ext, t in sorted(LANGUAGE_EXTENSION_THRESHOLD_DEFAULTS.items()):
            crap = t.get("crap", base_t["crap"])
            nest = t.get("nesting", base_t["nesting"])
            cog = t.get("cognitive", base_t["cognitive"])
            lines.append(
                f"| `{ext}` | "
                f"{crap['excellent']} / {crap['good']} / {crap['attention']} | "
                f"{nest['excellent']} / {nest['good']} / {nest['attention']} | "
                f"{cog['excellent']} / {cog['good']} / {cog['attention']} |"
            )

    lines.extend([
        "",
        "放宽原因：",
        "- Swift/Kotlin: guard let/if let 可选解包、switch 模式匹配、do-catch 各自增加 CC",
        "- Java/C#: 显式类型、checked exception、装饰器模式增加结构复杂度",
        "- Go/Rust: 显式错误处理（if err != nil / match Result）、无异常机制",
        "- C/C++: 指针和内存管理分支较多，默认阈值比 Go/Rust 略宽",
        "",
        "用户可通过 `language_thresholds` 按组或按扩展名覆盖。",
        "",
        "## 综合评级模型",
        "",
        "最终评级采用 **硬门槛 + 综合分**：",
        "- 先看硬门槛：若 CRAP/CC/嵌套/MI 任一项越界，直接判定高风险（门槛系数可通过 thresholds.gate 配置）",
        "- 否则计算综合分（0-100）：CRAP 35%、认知 20%、CC 15%、MI 15%、嵌套 10%、参数 3%、NLOC 2%",
        "- 评级区间：85+ 优秀，70-84 良好，55-69 关注，<55 高风险",
        "",
        "## CRAP (Change Risk Anti-Patterns)",
        "",
        "公式: `CRAP(m) = CC² × (1 - cov/100)³ + CC`",
        "- CC = 圈复杂度, cov = 测试覆盖率(%)",
        "- 当 `coverage.enabled=true` 且 `coverage.apply_to_crap=true` 时，cov 优先使用函数覆盖率",
        "- 未提供覆盖率或未命中函数行号时 cov=0，为最坏估计",
        "- 可通过 `coverage.apply_to_crap=false` 主动关闭覆盖率接入",
        "- 报告会展示函数覆盖率命中率；若仅部分命中，会给出显式告警",
        "- 当覆盖率文件解析失败时，报告会显示失败原因（文件缺失/格式不支持/命令缺失等）",
        "",
        "## 圈复杂度 (Cyclomatic Complexity, CC)",
        "",
        "每个独立执行路径 +1（if/else/for/while/case/catch/&&/||）",
        "- 1-4: 简单",
        "- 5-10: 中等",
        "- 11-20: 复杂",
        "- > 20: 极复杂",
        "",
        "## 认知复杂度 (Cognitive Complexity)",
        "",
        "衡量代码理解难度，嵌套越深惩罚越大。",
        "- Python: AST 精确计算",
        "- 其他语言: 基于 CC 和嵌套深度的近似值",
        "",
        "## 嵌套深度 (Nesting Depth)",
        "",
        "函数内最大嵌套层级（if/for/while/try 等）",
        "",
        "## 可维护性指数 (Maintainability Index, MI)",
        "",
        "当前实现采用简化公式（不含 Halstead Volume）：",
        "公式: `MI = max(0, (171 - 21.4×ln(LOC) - 0.23×CC) / 171 × 100)`",
        "",
        "## 优化策略",
        "",
        "| 问题 | 策略 |",
        "|------|------|",
        "| CRAP 过高 | 提取子函数 + 降低分支复杂度 + 提高覆盖率 |",
        "| 嵌套过深 | 卫语句 + 提前 return + 提取方法 |",
        "| MI 过低 | 拆分职责 + 精简代码 + 删除冗余 |",
        "| 参数过多 | 参数对象化 / Builder 模式 |",
        "| 认知复杂度高 | 简化控制流 + 提取有语义的子函数 |",
    ])
    return "\n".join(lines)


@mcp.resource("docs://config-guide")
def resource_config_guide() -> str:
    """配置文件说明：如何自定义阈值、扩展名、忽略模式等。"""
    return """# 配置指南

## 配置加载优先级（从低到高）

1. 内置默认值（DEFAULT_CONFIG）
2. 全局配置: `~/.code-quality/code-quality.json`
3. 项目级配置: `<project_root>/.code-quality.json`

高优先级的值覆盖低优先级，对象类型深度合并。

## 项目级配置示例

在项目根目录创建 `.code-quality.json`，只需写要覆盖的字段：

```json
{
  "thresholds": {
    "crap": { "good": 20, "attention": 40 }
  },
  "extensions": [".py", ".ts"],
  "ignore_patterns": ["**/generated/**"],
  "analysis": {
    "min_complexity": 3
  },
  "duplication": {
    "enabled": true,
    "min_lines": 8
  },
  "report": {
    "language": "en",
    "max_functions": 50
  }
}
```

## 常用配置场景

### 只分析 Python
```json
{ "extensions": [".py"] }
```

### 放宽阈值（大型遗留项目）
```json
{
  "thresholds": {
    "crap": { "excellent": 10, "good": 30, "attention": 60 }
  }
}
```

### 按语言组调整阈值
```json
{
  "language_thresholds": {
    "modern_compiled": {
      "crap": { "excellent": 15, "good": 40, "attention": 80 }
    }
  }
}
```

### 按单个语言调整阈值（覆盖语言组）
```json
{
  "language_thresholds": {
    ".swift": {
      "crap": { "excellent": 15, "good": 40, "attention": 80 },
      "nesting": { "excellent": 4, "good": 6, "attention": 8 }
    }
  }
}
```

### 调整硬门槛系数
```json
{
  "thresholds": {
    "gate": { "crap_factor": 1.5, "cc_factor": 1.3, "nesting_offset": 2 }
  }
}
```

### 开启重复代码检测
```json
{ "duplication": { "enabled": true } }
```

### 主动关闭 coverage 接入 CRAP
```json
{
  "coverage": {
    "enabled": false
  }
}
```

或仅关闭 CRAP 接入（保留覆盖率文件扫描能力）：

```json
{
  "coverage": {
    "apply_to_crap": false
  }
}
```

### 英文报告
```json
{ "report": { "language": "en" } }
```

### 忽略生成代码
```json
{
  "ignore_patterns": [
    "**/generated/**",
    "**/proto/**",
    "**/*.pb.go"
  ]
}
```
"""


@mcp.resource("docs://supported-languages")
def resource_supported_languages() -> str:
    """支持分析的编程语言和文件扩展名列表。"""
    lang_map = {
        ".py": "Python",
        ".js": "JavaScript",
        ".ts": "TypeScript",
        ".tsx": "TypeScript (React)",
        ".jsx": "JavaScript (React)",
        ".java": "Java",
        ".go": "Go",
        ".c": "C",
        ".cpp": "C++",
        ".cs": "C#",
        ".rb": "Ruby",
        ".php": "PHP",
        ".rs": "Rust",
        ".kt": "Kotlin",
        ".swift": "Swift",
    }
    lines = ["# 支持的编程语言", "", "| 扩展名 | 语言 | 认知复杂度 |", "|--------|------|-----------|"]
    for ext, lang in lang_map.items():
        cognitive = "AST 精确计算" if ext == ".py" else "近似估算"
        lines.append(f"| `{ext}` | {lang} | {cognitive} |")
    lines.append("")
    lines.append("所有语言均支持: 圈复杂度、CRAP、嵌套深度、可维护性指数、代码行数。")
    lines.append("Python 额外支持 AST 级别的精确认知复杂度计算。")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------

@mcp.prompt()
def review_quality(project_root: str) -> str:
    """对项目变更代码进行质量审查，列出问题清单供用户选择。"""
    return f"""请使用 code-quality 工具对项目进行代码质量审查。

步骤：
1. 调用 `analyze_project` 分析项目 "{project_root}" 的 git 变更文件
2. 展示完整的质量报告
重要：只展示检测结果，不要自动修改任何代码。等待用户从报告中选择需要优化的函数后再执行重构。"""


@mcp.prompt()
def refactor_function(file_path: str, function_name: str) -> str:
    """分析指定函数的质量指标，展示问题并等待用户确认后重构。"""
    return f"""请分析并优化文件 "{file_path}" 中的函数 "{function_name}"。

步骤：
1. 调用 `analyze_function` 获取该函数的详细质量指标（若同名函数冲突，可使用 `函数名@L起始行`）
2. 展示当前指标：CRAP、圈复杂度、认知复杂度、嵌套深度、MI
3. 列出该函数的具体问题和可选优化策略：
   - CRAP 过高 → 提取子函数 / 降低分支复杂度
   - 嵌套过深 → 卫语句 / 提前 return
   - MI 过低 → 拆分职责 / 精简代码
   - 参数过多 → 参数对象化
   - 认知复杂度高 → 简化控制流 / 提取有语义的子函数
4. 询问用户确认是否执行重构，以及偏好哪种策略
5. 用户确认后执行重构，完成后再次调用 `analyze_function` 验证改善

目标：降低 CRAP 和嵌套深度至该语言组的"良好"水平（阈值因语言而异，参考 docs://scoring）。不要在用户确认前修改代码。"""


@mcp.prompt()
def find_refactor_targets(directory: str) -> str:
    """扫描目录找出热点函数，列出重构候选清单供用户选择。"""
    return f"""请扫描目录找出最需要优化的代码。

步骤：
1. 调用 `list_hot_functions` 扫描目录 "{directory}"，获取 Top 20 热点函数
2. 展示热点函数列表（按综合评分升序，越低越优先）
重要：只展示分析结果，不要自动修改任何代码。等待用户从报告中选择需要优化的函数后再执行重构。"""


@mcp.prompt()
def setup_config(project_root: str) -> str:
    """帮助用户配置项目的代码质量检查规则。"""
    return f"""请帮我为项目配置代码质量检查规则。

步骤：
1. 调用 `get_config` 查看项目 "{project_root}" 当前生效的配置
2. 读取 `docs://config-guide` 了解配置选项
3. 读取 `docs://supported-languages` 确认语言支持
4. 根据项目特点，建议一份合适的 `.code-quality.json` 配置：
   - 遗留项目 → 放宽阈值
   - 新项目 → 严格标准
   - 根据项目语言调整 extensions
   - 有生成代码 → 添加到 ignore_patterns
5. 输出完整的配置文件内容供用户确认

请解释每个配置项的选择理由，用户确认后再写入文件。"""


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


def _check_enabled(config):
    """检查全局开关，返回提示文案或 None。"""
    if not config.get("enabled", True):
        return get_locale(config)["disabled_msg"]
    return None


@mcp.tool()
def analyze_project(project_root: str) -> str:
    """分析项目中 git 变更文件的代码质量，返回 CRAP/CC/MI 等指标报告。
    需要项目目录为 git 仓库。

    Args:
        project_root: 项目根目录的绝对路径
    """
    project_root = normalize_path(os.path.expanduser(project_root))
    if not os.path.isdir(project_root):
        L = get_locale(load_config())
        return L["err_dir_not_found"].format(path=project_root)

    config = load_config(project_root)
    disabled_msg = _check_enabled(config)
    if disabled_msg:
        return disabled_msg
    file_list, error = get_git_changed_files(project_root, config)
    if error:
        return error

    return run_analysis(file_list, config, project_root)


def _resolve_project_root(project_root):
    if not project_root:
        return None
    pr = normalize_path(os.path.expanduser(project_root))
    return pr if os.path.isdir(pr) else None


def _find_config_root(start_dir):
    current = os.path.normpath(start_dir)
    while True:
        if os.path.isfile(os.path.join(current, ".code-quality.json")):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return None


def _resolve_file_project_root(file_path):
    """尽量定位文件所属项目根：git 根 > 配置根 > 文件所在目录。"""
    start_dir = os.path.dirname(os.path.realpath(file_path))
    try:
        result = subprocess.run(
            ["git", "-C", start_dir, "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0:
            git_root = os.path.realpath(normalize_path(result.stdout.strip()))
            if os.path.isdir(git_root):
                return git_root
    except Exception:
        pass

    config_root = _find_config_root(start_dir)
    if config_root:
        return os.path.realpath(config_root)
    return os.path.realpath(start_dir)


def _infer_project_root_from_files(file_paths):
    roots = set()
    for fp in file_paths:
        if not os.path.isfile(fp):
            continue
        roots.add(os.path.realpath(_resolve_file_project_root(fp)))
    if len(roots) == 1:
        return roots.pop()
    return None


def _truncate_file_list(file_list, config):
    """按 max_files 截断文件列表，返回 (截断后列表, 是否截断)。"""
    max_files = config["analysis"].get("max_files", 500)
    if max_files > 0 and len(file_list) > max_files:
        return file_list[:max_files], True
    return file_list, False


@mcp.tool()
def analyze_all(project_root: str) -> str:
    """分析项目中所有代码文件的质量（不限于 git 变更），返回 CRAP/CC/MI 等指标报告。
    递归扫描项目目录，跳过 ignore_patterns 匹配的文件。

    Args:
        project_root: 项目根目录的绝对路径
    """
    project_root = normalize_path(os.path.expanduser(project_root))
    if not os.path.isdir(project_root):
        return get_locale(load_config())["err_dir_not_found"].format(path=project_root)

    config = load_config(project_root)
    disabled_msg = _check_enabled(config)
    if disabled_msg:
        return disabled_msg
    L = get_locale(config)
    file_list = scan_all_code_files(project_root, config)
    if not file_list:
        return L["err_no_code_files"].format(exts=", ".join(config["extensions"]))

    file_list, truncated = _truncate_file_list(file_list, config)
    report = run_analysis(file_list, config, project_root)
    if truncated:
        max_files = config["analysis"].get("max_files", 500)
        report = L["warn_files_truncated"].format(max=max_files) + "\n\n" + report
    return report


@mcp.tool()
def analyze_diff(project_root: str, base: str = "master") -> str:
    """分析当前分支相对于基线分支新增/修改的代码质量。
    比较 base...HEAD 之间的差异文件，适用于 PR/MR 代码审查场景。

    Args:
        project_root: 项目根目录的绝对路径
        base: 基线分支名称，默认 "master"（也可以是 "main"、"develop" 或任意 commit/tag）
    """
    project_root = normalize_path(os.path.expanduser(project_root))
    if not os.path.isdir(project_root):
        L = get_locale(load_config())
        return L["err_dir_not_found"].format(path=project_root)

    config = load_config(project_root)
    disabled_msg = _check_enabled(config)
    if disabled_msg:
        return disabled_msg
    file_list, error = get_git_diff_files(project_root, base, config)
    if error:
        return error

    return run_analysis(file_list, config, project_root)


def _infer_base_dir(normalized_files):
    """从已规范化的文件列表推断公共基目录。"""
    existing = [os.path.dirname(f) for f in normalized_files if os.path.isfile(f)]
    if not existing:
        return None
    try:
        return os.path.commonpath(existing)
    except ValueError:
        return None


@mcp.tool()
def analyze_code(files: list[str], project_root: str = "") -> str:
    """分析指定文件列表的代码质量，返回 CRAP/CC/MI 等指标报告。
    适用于非 git 仓库或需要分析特定文件的场景。

    Args:
        files: 要分析的文件绝对路径列表
        project_root: 可选，项目根目录（用于加载项目级配置和相对路径计算）
    """
    if not files:
        return get_locale(load_config())["err_file_list_empty"]

    normalized = [os.path.realpath(normalize_path(os.path.expanduser(f))) for f in files]
    pr = _resolve_project_root(project_root) or _infer_project_root_from_files(normalized)
    config = load_config(pr)
    disabled_msg = _check_enabled(config)
    if disabled_msg:
        return disabled_msg
    L = get_locale(config)

    if pr is None:
        config = deepcopy(config)
        config.setdefault("coverage", {})["enabled"] = False

    base_dir = pr or _infer_base_dir(normalized) or os.getcwd()
    file_list = filter_code_files(normalized, base_dir, config)
    if not file_list:
        return L["err_no_code_files"].format(exts=", ".join(config["extensions"]))

    return run_analysis(file_list, config, pr)


@mcp.tool()
def get_config(project_root: str = "") -> str:
    """查看项目生效的质量检查配置（合并后的最终配置）。
    显示阈值、支持的扩展名、忽略模式等所有配置项。

    Args:
        project_root: 可选，项目根目录。提供后会合并项目级 .code-quality.json
    """
    pr = normalize_path(os.path.expanduser(project_root)) if project_root else None
    if pr and not os.path.isdir(pr):
        pr = None

    config = load_config(pr)
    return json.dumps(config, indent=2, ensure_ascii=False)


def _format_function_report(r, fp, config):
    L = get_locale(config)
    quality = evaluate_result_quality(r, config)
    metric = quality["metric_ratings"]
    overall = quality["overall_rating"]
    cognitive_val = r.get("cognitive", "-")
    coverage_val = r.get("coverage")
    coverage_display = f"{coverage_val:.1f}%" if isinstance(coverage_val, (int, float)) else "N/A"
    mi_value = r.get("mi")
    mi_display = f"{mi_value:.1f}" if isinstance(mi_value, (int, float)) else "N/A"
    mi_rating = metric.get("mi")
    mi_rating_display = f"{RATING_ICONS[mi_rating]} {mi_rating}" if mi_rating else "-"
    lines = [
        f"## {L['func_report_title'].format(func=r['function'])}",
        f"- {L['func_file']}: `{fp}`",
        f"- {L['func_lines']}: L{r['start_line']}-{r['end_line']} ({L['func_line_fmt'].format(nloc=r['nloc'])})",
        f"- {L['func_params_label']}: {L['func_params_fmt'].format(n=r['params'])}",
        f"- {L['func_overall']}: {quality['quality_score']:.1f} ({RATING_ICONS[overall]} {overall})",
        "",
        f"| {L['func_metric']} | {L['func_value']} | {L['func_rating']} |",
        "|------|-----|------|",
        f"| {L['func_cc']} | {r['complexity']} | {RATING_ICONS[metric['cc']]} {metric['cc']} |",
        f"| {L['func_crap']} | {r['crap']} | {RATING_ICONS[metric['crap']]} {metric['crap']} |",
        f"| {L['func_coverage']} | {coverage_display} | - |",
        f"| {L['func_cognitive']} | {cognitive_val} | {RATING_ICONS[metric['cognitive']]} {metric['cognitive']} |",
        f"| {L['func_nesting']} | {r['nesting']} | {RATING_ICONS[metric['nesting']]} {metric['nesting']} |",
        f"| {L['func_mi']} | {mi_display} | {mi_rating_display} |",
        f"| {L['func_params']} | {r['params']} | {RATING_ICONS[metric['params']]} {metric['params']} |",
        f"| {L['func_nloc']} | {r['nloc']} | {RATING_ICONS[metric['nloc']]} {metric['nloc']} |",
    ]
    if quality["gate_reasons"]:
        lines.extend([
            "",
            f"{L['func_gate_hit']}: " + ", ".join(quality["gate_reasons"]),
        ])
    return "\n".join(lines)


def _parse_function_selector(selector):
    raw = (selector or "").strip()
    if not raw:
        return "", None
    for marker in ("@L", "@l"):
        if marker not in raw:
            continue
        name, line = raw.rsplit(marker, 1)
        name = name.strip()
        if not name:
            return raw, None
        return name, int(line) if line.isdigit() else None
    return raw, None


def _find_function_matches(results, function_name):
    target = function_name.strip()
    if not target:
        return []
    return [r for r in results if r["function"] == target]


def _pick_function_by_line(matches, line_hint):
    if line_hint is None:
        return matches[0] if len(matches) == 1 else None
    for r in matches:
        if r["start_line"] <= line_hint <= r["end_line"]:
            return r
    return None


def _function_not_found_msg(results, function_name, L):
    all_funcs = [r["function"] for r in results]
    if all_funcs:
        return L["err_func_not_found"].format(name=function_name, funcs=", ".join(all_funcs))
    return L["err_func_not_found_empty"].format(name=function_name)


def _format_function_candidates(matches, L):
    lines = []
    for r in sorted(matches, key=lambda x: (x.get("start_line", 0), x.get("end_line", 0))):
        lines.append(L["err_func_candidate"].format(
            name=r["function"], start=r["start_line"], end=r["end_line"],
            params_label=L["func_params_label"], params=r["params"],
        ))
    return "\n".join(lines)


def _function_ambiguous_msg(matches, function_name, L):
    return L["err_func_ambiguous"].format(count=len(matches), name=function_name) + \
        "\n" + _format_function_candidates(matches, L)


def _function_line_hint_miss_msg(matches, function_name, line_hint, L):
    return L["err_func_line_miss"].format(line=line_hint, name=function_name) + \
        "\n" + _format_function_candidates(matches, L)


def _safe_relpath(fp, project_root):
    """计算相对路径，失败时返回文件名。"""
    try:
        rel = os.path.relpath(fp, project_root)
        return rel if not rel.startswith("..") else os.path.basename(fp)
    except Exception:
        return os.path.basename(fp)


def _resolve_match_result(matches, selected_name, line_hint, rel, config, L):
    """从匹配列表中选定函数并返回报告或错误消息。"""
    match = _pick_function_by_line(matches, line_hint)
    if match:
        return _format_function_report(match, rel, config)
    if line_hint is not None:
        return _function_line_hint_miss_msg(matches, selected_name, line_hint, L)
    return _function_ambiguous_msg(matches, selected_name, L)


@mcp.tool()
def analyze_function(file_path: str, function_name: str) -> str:
    """分析指定文件中某个函数的代码质量指标。
    返回该函数的 CRAP、圈复杂度、认知复杂度、嵌套深度、MI 等详细数据。

    Args:
        file_path: 文件的绝对路径
        function_name: 要分析的函数名。重名时可使用 `name@Lstart_line` 指定函数
    """
    raw_fp = normalize_path(os.path.expanduser(file_path))
    if not os.path.isfile(raw_fp):
        return get_locale(load_config())["err_file_not_found"].format(path=raw_fp)

    selected_name, line_hint = _parse_function_selector(function_name)
    if not selected_name:
        return get_locale(load_config())["err_func_name_empty"]

    fp = os.path.realpath(raw_fp)
    project_root = os.path.realpath(_resolve_file_project_root(fp))
    config = load_config(project_root)
    L = get_locale(config)
    config = deepcopy(config)
    config["analysis"]["min_complexity"] = 1

    rel = _safe_relpath(fp, project_root)
    results, _cov_meta, error = analyze_files([(rel, fp)], config, project_root=project_root)
    if error:
        return L["err_analysis_failed"].format(error=error)

    matches = _find_function_matches(results or [], selected_name)
    if not matches:
        return _function_not_found_msg(results or [], selected_name, L)
    return _resolve_match_result(matches, selected_name, line_hint, rel, config, L)



def _format_hot_table(top, qmap, config, file_count):
    L = get_locale(config)
    lines = [
        f"## {L['hot_title'].format(n=len(top), files=file_count)}",
        "",
        f"| # | {L['col_file']} | {L['col_func']} | {L['col_cc']} | {L['col_crap']} | {L['col_nesting']} | {L['col_mi']} | {L['col_score']} | {L['col_level']} |",
        "|---|------|------|----|------|------|----|--------|------|",
    ]
    for i, r in enumerate(top, 1):
        quality = qmap[result_key(r)]
        rating = quality["overall_rating"]
        mi_value = r.get("mi")
        mi_display = f"{mi_value:.1f}" if isinstance(mi_value, (int, float)) else "N/A"
        lines.append(
            f"| {i} | `{r['file']}` | `{r['function']}()` | "
            f"{r['complexity']} | {r['crap']} | {r['nesting']} | {mi_display} | "
            f"{quality['quality_score']:.1f} | "
            f"{RATING_ICONS[rating]} |"
        )
    return "\n".join(lines)


def _prepare_hot_analysis_config(d):
    """为热点分析准备配置（min_complexity=1）。返回 (config, L, error_msg)。"""
    config = load_config(d)
    disabled_msg = _check_enabled(config)
    if disabled_msg:
        return None, None, disabled_msg
    config = deepcopy(config)
    config["analysis"]["min_complexity"] = 1
    return config, get_locale(config), None


def _rank_and_slice(results, config, top_n):
    """按质量评分排序并截取前 N 个结果，返回 (top, qmap)。"""
    qmap = {result_key(r): evaluate_result_quality(r, config) for r in results}
    results.sort(key=lambda x: (qmap[result_key(x)]["quality_score"], -x["crap"]))
    return results[:max(1, min(top_n, 100))], qmap


def _scan_and_analyze(d, config, L):
    """扫描文件并分析，返回 (results, file_count, error_msg)。"""
    file_list = scan_all_code_files(d, config)
    if not file_list:
        return None, 0, L["err_no_dir_files"]
    file_list, _ = _truncate_file_list(file_list, config)
    results, _cov_meta, error = analyze_files(file_list, config, project_root=d)
    if error:
        return None, len(file_list), L["err_analysis_failed"].format(error=error)
    if not results:
        return None, len(file_list), L["err_all_simple"].format(files=len(file_list))
    return results, len(file_list), None


@mcp.tool()
def list_hot_functions(directory: str, top_n: int = 20) -> str:
    """扫描目录下所有代码文件，找出复杂度最高的函数（热点函数）。
    按综合评分升序排列（同分按 CRAP 降序），帮助快速定位需要重构的代码。

    Args:
        directory: 要扫描的目录绝对路径
        top_n: 返回前 N 个最复杂的函数，默认 20
    """
    d = normalize_path(os.path.expanduser(directory))
    if not os.path.isdir(d):
        return get_locale(load_config())["err_dir_not_found"].format(path=d)

    config, L, err = _prepare_hot_analysis_config(d)
    if err:
        return err

    results, file_count, scan_err = _scan_and_analyze(d, config, L)
    if scan_err:
        return scan_err

    top, qmap = _rank_and_slice(results, config, top_n)
    return _format_hot_table(top, qmap, config, file_count)


if __name__ == "__main__":
    mcp.run(transport="stdio")

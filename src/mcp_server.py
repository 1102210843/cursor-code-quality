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
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.expanduser("~"), ".code-quality"))

from mcp.server.fastmcp import FastMCP

from core import (
    DEFAULT_CONFIG, RATING_ICONS,
    load_config, get_git_changed_files, get_git_diff_files,
    filter_code_files, scan_all_code_files,
    run_analysis, normalize_path, analyze_files,
    rate_crap, rate_mi, rate_nesting, get_thresholds_for_file,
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
    from core import LANGUAGE_GROUPS, LANGUAGE_THRESHOLD_DEFAULTS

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

    lines.extend([
        "",
        "放宽原因：",
        "- Swift/Kotlin: guard let/if let 可选解包、switch 模式匹配、do-catch 各自增加 CC",
        "- Java/C#: 显式类型、checked exception、装饰器模式增加结构复杂度",
        "- Go/Rust: 显式错误处理（if err != nil / match Result）、无异常机制",
        "",
        "用户可通过 `language_thresholds` 按组或按扩展名覆盖。",
        "",
        "## CRAP (Change Risk Anti-Patterns)",
        "",
        "公式: `CRAP(m) = CC² × (1 - cov/100)³ + CC`",
        "- CC = 圈复杂度, cov = 测试覆盖率(%)",
        "- 未提供覆盖率时 cov=0，为最坏估计",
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
        "公式: `MI = max(0, (171 - 5.2×ln(V) - 0.23×CC - 16.2×ln(LOC)) / 171 × 100)`",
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

### 开启重复代码检测
```json
{ "duplication": { "enabled": true } }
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
1. 调用 `analyze_function` 获取该函数的详细质量指标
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
2. 展示热点函数列表（按 CRAP 降序）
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


@mcp.tool()
def analyze_project(project_root: str) -> str:
    """分析项目中 git 变更文件的代码质量，返回 CRAP/CC/MI 等指标报告。
    需要项目目录为 git 仓库。

    Args:
        project_root: 项目根目录的绝对路径
    """
    project_root = normalize_path(os.path.expanduser(project_root))
    if not os.path.isdir(project_root):
        return f"错误：目录不存在 - {project_root}"

    config = load_config(project_root)
    file_list = get_git_changed_files(project_root, config)
    if not file_list:
        return "没有检测到 git 变更的代码文件。请确认目录是 git 仓库且有未提交的变更。"

    return run_analysis(file_list, config, project_root)


def _resolve_project_root(project_root):
    if not project_root:
        return None
    pr = normalize_path(os.path.expanduser(project_root))
    return pr if os.path.isdir(pr) else None


@mcp.tool()
def analyze_all(project_root: str) -> str:
    """分析项目中所有代码文件的质量（不限于 git 变更），返回 CRAP/CC/MI 等指标报告。
    递归扫描项目目录，跳过 ignore_patterns 匹配的文件。

    Args:
        project_root: 项目根目录的绝对路径
    """
    project_root = normalize_path(os.path.expanduser(project_root))
    if not os.path.isdir(project_root):
        return f"错误：目录不存在 - {project_root}"

    config = load_config(project_root)
    file_list = scan_all_code_files(project_root, config)
    if not file_list:
        return "没有找到支持的代码文件。支持的扩展名: " + ", ".join(config["extensions"])

    return run_analysis(file_list, config, project_root)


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
        return f"错误：目录不存在 - {project_root}"

    config = load_config(project_root)
    file_list, error = get_git_diff_files(project_root, base, config)
    if error:
        return error

    return run_analysis(file_list, config, project_root)


@mcp.tool()
def analyze_code(files: list[str], project_root: str = "") -> str:
    """分析指定文件列表的代码质量，返回 CRAP/CC/MI 等指标报告。
    适用于非 git 仓库或需要分析特定文件的场景。

    Args:
        files: 要分析的文件绝对路径列表
        project_root: 可选，项目根目录（用于加载项目级配置和相对路径计算）
    """
    if not files:
        return "错误：文件列表为空"

    normalized = [normalize_path(os.path.expanduser(f)) for f in files]
    pr = _resolve_project_root(project_root)
    config = load_config(pr)
    file_list = filter_code_files(normalized, pr or os.getcwd(), config)
    if not file_list:
        return "没有找到支持的代码文件。支持的扩展名: " + ", ".join(config["extensions"])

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
    t = get_thresholds_for_file(fp, config)
    crap_rating = rate_crap(r["crap"], t["crap"])
    mi_rating = rate_mi(r["mi"], t["mi"])
    nest_rating = rate_nesting(r["nesting"], t["nesting"])
    return "\n".join([
        f"## `{r['function']}()` 质量指标",
        f"- 文件: `{fp}`",
        f"- 行号: L{r['start_line']}-{r['end_line']} ({r['nloc']} 行)",
        f"- 参数: {r['params']} 个",
        "",
        "| 指标 | 值 | 评级 |",
        "|------|-----|------|",
        f"| 圈复杂度 (CC) | {r['complexity']} | - |",
        f"| CRAP | {r['crap']} | {RATING_ICONS[crap_rating]} {crap_rating} |",
        f"| 认知复杂度 | {r.get('cognitive', '-')} | - |",
        f"| 嵌套深度 | {r['nesting']} | {RATING_ICONS[nest_rating]} {nest_rating} |",
        f"| 可维护性 (MI) | {r['mi']} | {RATING_ICONS[mi_rating]} {mi_rating} |",
    ])


def _find_function_in_results(results, function_name):
    for r in results:
        if r["function"] == function_name:
            return r
    return None


def _function_not_found_msg(results, function_name):
    all_funcs = [r["function"] for r in results]
    if all_funcs:
        return f"未找到函数 `{function_name}`。该文件中的函数：{', '.join(all_funcs)}"
    return f"未找到函数 `{function_name}`。该文件中没有检测到函数。"


@mcp.tool()
def analyze_function(file_path: str, function_name: str) -> str:
    """分析指定文件中某个函数的代码质量指标。
    返回该函数的 CRAP、圈复杂度、认知复杂度、嵌套深度、MI 等详细数据。

    Args:
        file_path: 文件的绝对路径
        function_name: 要分析的函数名
    """
    fp = normalize_path(os.path.expanduser(file_path))
    if not os.path.isfile(fp):
        return f"错误：文件不存在 - {fp}"

    project_root = os.path.dirname(fp)
    config = load_config(project_root)
    config["analysis"]["min_complexity"] = 1

    rel = os.path.basename(fp)
    results, error = analyze_files([(rel, fp)], config)
    if error:
        return f"分析失败：{error}"

    results = results or []
    match = _find_function_in_results(results, function_name)
    if not match:
        return _function_not_found_msg(results, function_name)

    return _format_function_report(match, rel, config)



def _format_hot_table(top, config, file_count):
    lines = [
        f"## 热点函数 Top {len(top)}（共扫描 {file_count} 个文件）",
        "",
        "| # | 文件 | 函数 | CC | CRAP | 嵌套 | MI | 评级 |",
        "|---|------|------|----|------|------|----|------|",
    ]
    for i, r in enumerate(top, 1):
        t = get_thresholds_for_file(r["file"], config)
        rating = rate_crap(r["crap"], t["crap"])
        lines.append(
            f"| {i} | `{r['file']}` | `{r['function']}()` | "
            f"{r['complexity']} | {r['crap']} | {r['nesting']} | {r['mi']} | "
            f"{RATING_ICONS[rating]} |"
        )
    return "\n".join(lines)


@mcp.tool()
def list_hot_functions(directory: str, top_n: int = 20) -> str:
    """扫描目录下所有代码文件，找出复杂度最高的函数（热点函数）。
    按 CRAP 评分降序排列，帮助快速定位需要重构的代码。

    Args:
        directory: 要扫描的目录绝对路径
        top_n: 返回前 N 个最复杂的函数，默认 20
    """
    d = normalize_path(os.path.expanduser(directory))
    if not os.path.isdir(d):
        return f"错误：目录不存在 - {d}"

    config = load_config(d)
    config["analysis"]["min_complexity"] = 1
    file_list = scan_all_code_files(d, config)

    if not file_list:
        return f"目录 `{d}` 下没有找到支持的代码文件。"

    results, error = analyze_files(file_list, config)
    if error:
        return f"分析失败：{error}"
    if not results:
        return f"扫描了 {len(file_list)} 个文件，所有函数复杂度均为 1，代码非常简洁。"

    results.sort(key=lambda x: -x["crap"])
    top = results[:max(1, min(top_n, 100))]
    return _format_hot_table(top, config, len(file_list))


if __name__ == "__main__":
    mcp.run(transport="stdio")

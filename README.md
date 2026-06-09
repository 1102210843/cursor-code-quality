# Code Quality MCP Server

AI 代码质量分析工具，通过 MCP Server 和 Cursor Skill 为 AI 客户端提供代码质量检查能力。
支持 Cursor / Claude Desktop / Claude Code / Codex / OpenCode / Trae 等客户端。

## 功能

- **CRAP 评分** — 基于圈复杂度和测试覆盖率的变更风险评估
- **认知复杂度** — Python 精确计算（AST），其他语言近似估算
- **嵌套深度** — 函数最大嵌套层级检测
- **可维护性指数 (MI)** — 综合可维护性评分（0-100）
- **重复代码检测** — jscpd（150+ 语言）/ Python fallback
- **多语言支持** — Python、JS/TS、Java、Go、C/C++、Rust、Ruby、PHP、Kotlin、Swift 等 15 种语言
- **Skill 命令** — `/code-quality` 命令触发（Cursor / Claude Code / Codex / OpenCode / Trae）
- **报告语言** — 中文 / 英文可切换

## 使用方式

| 方式 | 说明 | 支持客户端 |
|------|------|-----------|
| **MCP Server** | AI 客户端按需调用工具 | Cursor / Claude Desktop / Claude Code / Codex / OpenCode / Trae |
| **Skill 命令** | `/code-quality` 命令触发 | Cursor / Claude Desktop* / Claude Code / Codex / OpenCode / Trae |

> *Claude Desktop 的 Skill 需要手动上传：安装脚本会在桌面生成 `code-quality-skill.zip`，需通过 Settings > Customize > Skills > Upload Skill 手动导入。更新 Skill 时需先删除旧版再重新上传。

### Skill 命令

| 命令 | 说明 |
|------|------|
| `/code-quality` | 分析当前项目 git 变更文件 |
| `/code-quality --all` | 分析项目所有代码文件（不限 git 变更） |
| `/code-quality --diff [base]` | 分析相对于基线分支新增/修改的代码（默认 master） |
| `/code-quality <目录>` | 扫描指定目录找热点函数 |
| `/code-quality <文件>` | 分析指定文件 |
| `/code-quality <文件> <函数名>` | 分析单个函数（重名时可用 `函数名@L起始行`） |

也可用自然语言触发："检查代码质量"、"分析复杂度"、"找热点函数"、"重构建议"。

## 安装

一键安装，自动完成：依赖安装 → 核心文件部署 → AI 客户端配置 → Skill 部署。

### macOS / Linux

```bash
chmod +x install.sh

# 一键安装（自动检测所有已安装的 AI 客户端）
./install.sh

# 只配置指定客户端
./install.sh cursor
./install.sh claude
./install.sh claudecode
./install.sh codex
./install.sh opencode
./install.sh trae

# 更新（核心文件 + Skill + MCP 配置，跳过依赖安装）
./install.sh --update

# 卸载（移除所有配置 + 核心文件）
./install.sh --uninstall
```

### Windows (PowerShell)

```powershell
# 一键安装
powershell -ExecutionPolicy Bypass -File .\install.ps1

# 只配置指定客户端
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Client cursor

# 更新
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Update

# 卸载
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Uninstall
```

### 安装脚本做了什么

| 步骤 | 说明 |
|------|------|
| 1. 检测 Python | 解析绝对路径（兼容 pyenv/conda/GUI 应用） |
| 2. 安装依赖 | `pip install lizard mcp`（自动跳过已安装） |
| 3. 安装 jscpd | 有 Node.js 时自动安装，无则跳过（可选） |
| 4. 部署核心文件 | 复制 `core.py` + `mcp_server.py` 到 `~/.code-quality/` |
| 5. 配置 MCP | 写入各客户端 MCP 配置 |
| 6. 部署 Skill | 部署到各客户端 skills 目录（Claude Desktop 生成 zip） |

> `--update` 跳过步骤 2-3（依赖安装），只更新核心文件、MCP 配置和 Skill。

### 前置要求

| 依赖 | 必需 | 说明 |
|------|------|------|
| Python >= 3.8 | 是 | 脚本自动检测并解析绝对路径 |
| pip | 是 | 脚本自动安装 lizard、mcp |
| Git | 是 | `analyze_project` 需要 |
| Node.js | 否 | 有则自动装 jscpd（重复代码检测） |

### 安装后的文件

```
~/.code-quality/                # 核心引擎
├── core.py                     # 分析引擎（指标计算/报告/配置）
├── mcp_server.py               # MCP Server
└── code-quality.json           # 全局配置

~/.cursor/skills/code-quality/  # Cursor Skill
└── SKILL.md

~/.claude/skills/code-quality/  # Claude Code Skill
└── SKILL.md

~/.codex/skills/code-quality/   # Codex Skill
└── SKILL.md
```

## 工作原理

```
用户触发（/code-quality 命令 / 自然语言 / MCP 调用）
→ MCP Server 接收请求
→ 核心引擎分析代码文件
→ 返回 Markdown 报告（含评级表格）
→ 用户选择需要修改的函数
→ 执行重构
```

**核心原则：只检测，不自动修改。** AI 展示分析报告后，由用户选择哪些函数需要优化。

**交互流程示例：**

```
用户: /code-quality --all

AI: [展示质量报告，包含风险函数表格]

    ⚠️ 需要关注的函数
    | 文件 | 函数 | CC | 嵌套 | MI | CRAP | 综合分 | 评级 |
    |------|------|----|------|----|------|--------|------|
    | src/core.py | build_report() | 8 | 🟠 4 | 🟡 55 | **25.0** | **61.2** | 🟠 |
    | src/utils.py | parse_config() | 6 | 🟡 3 | 🟡 62 | **18.0** | **71.5** | 🟡 |

用户: 帮我优化 build_report

AI: [对选中的函数进行重构]
```

**MCP 调用时机（通过 server instructions 传达给 AI 客户端）：**
- 用户明确要求检查代码质量时
- 用户完成较大规模代码变更后，主动提供质量反馈
- 不触发：单行修复、配置修改、文档编写、闲聊问答

## MCP Server 详情

### 工具 (Tools)

| 工具名 | 说明 |
|--------|------|
| `analyze_project` | 分析项目 git 变更文件（需要 git 仓库） |
| `analyze_all` | 分析项目所有代码文件（递归扫描，不限 git） |
| `analyze_diff` | 分析相对于基线分支新增/修改的代码（适用于 PR/MR 审查） |
| `analyze_code` | 分析指定文件列表 |
| `analyze_function` | 分析单个函数的详细指标 |
| `list_hot_functions` | 扫描目录找出 Top N 最复杂函数 |
| `get_config` | 查看项目生效的质量检查配置 |

### 资源 (Resources)

| URI | 说明 |
|-----|------|
| `config://default` | 内置默认配置模板 |
| `docs://scoring` | CRAP/CC/MI/认知复杂度评分标准和公式 |
| `docs://config-guide` | 配置文件使用指南和常见场景 |
| `docs://supported-languages` | 支持的编程语言和文件扩展名 |

### 提示词 (Prompts)

| 名称 | 说明 |
|------|------|
| `review_quality` | 对项目变更代码进行完整的质量审查 |
| `refactor_function` | 分析并重构指定的复杂函数 |
| `find_refactor_targets` | 扫描目录找出最需要重构的代码 |
| `setup_config` | 帮助配置项目的代码质量检查规则 |

## MCP 手动配置

安装脚本会自动配置，也可手动编辑：

### Cursor

`~/.cursor/mcp.json`：

```json
{
  "mcpServers": {
    "code-quality": {
      "command": "/absolute/path/to/python3",
      "args": ["/Users/<username>/.code-quality/mcp_server.py"]
    }
  }
}
```

### Claude Desktop

`~/Library/Application Support/Claude/claude_desktop_config.json`（macOS）
`%APPDATA%\Claude\claude_desktop_config.json`（Windows）

```json
{
  "mcpServers": {
    "code-quality": {
      "command": "/absolute/path/to/python3",
      "args": ["/Users/<username>/.code-quality/mcp_server.py"]
    }
  }
}
```

### Claude Code

```bash
claude mcp add code-quality -- python3 ~/.code-quality/mcp_server.py
```

### Codex

`~/.codex/config.toml`：

```toml
[mcp_servers.code-quality]
command = "/absolute/path/to/python3"
args = ["/Users/<username>/.code-quality/mcp_server.py"]
```

### OpenCode

`~/.config/opencode/config.json`：

```json
{
  "mcp": {
    "code-quality": {
      "type": "stdio",
      "command": "/absolute/path/to/python3",
      "args": ["/Users/<username>/.code-quality/mcp_server.py"]
    }
  }
}
```

### Trae

`~/.trae/mcp.json`：

```json
{
  "mcpServers": {
    "code-quality": {
      "command": "/absolute/path/to/python3",
      "args": ["/Users/<username>/.code-quality/mcp_server.py"]
    }
  }
}
```

> **注意：** `command` 建议使用 Python 绝对路径（如 `/usr/bin/python3`）。GUI 应用（如 Claude Desktop）可能无法解析 PATH 中的 shim。安装脚本会自动检测并使用绝对路径。

## 配置

### 全局配置

安装后位于 `~/.code-quality/code-quality.json`，控制所有项目的默认行为。

### 项目级覆盖

在项目根目录创建 `.code-quality.json`，只需写要覆盖的字段：

```json
{
  "thresholds": {
    "crap": { "good": 20, "attention": 40 }
  },
  "extensions": [".py"],
  "duplication": { "enabled": true }
}
```

### 配置项

| 字段 | 说明 | 默认值 |
|------|------|--------|
| `enabled` | 全局开关 | `true` |
| `thresholds.crap` | CRAP 评分阈值 | 5 / 15 / 30 |
| `thresholds.cc` | 圈复杂度阈值 | 4 / 10 / 20 |
| `thresholds.cognitive` | 认知复杂度阈值 | 5 / 10 / 15 |
| `thresholds.nesting` | 嵌套深度阈值 | 2 / 3 / 4 |
| `thresholds.nloc` | 函数行数阈值 | 20 / 50 / 80 |
| `thresholds.params` | 参数个数阈值 | max = 5 |
| `thresholds.gate` | 硬门槛系数（crap_factor / cc_factor / nesting_offset） | 1.3 / 1.2 / 1 |
| `thresholds.mi` | 可维护性指数阈值 | 80 / 60 / 40 |
| `language_thresholds` | 按语言组或扩展名覆盖阈值 | `{}` |
| `extensions` | 分析的文件扩展名 | 15 种常见语言 |
| `ignore_patterns` | 忽略的文件模式 | node_modules, vendor, dist 等 |
| `analysis.min_complexity` | 忽略复杂度低于此值的函数 | `2` |
| `duplication.enabled` | 重复代码检测开关 | `false` |
| `report.language` | 报告语言 `"zh"` / `"en"` | `"zh"` |
| `report.max_functions` | 报告最大函数数 | `30` |
| `coverage.enabled` | 覆盖率扫描开关（用于 CRAP） | `true` |
| `coverage.apply_to_crap` | 是否将函数覆盖率接入 CRAP | `true` |
| `coverage.search_paths` | 覆盖率文件查找顺序 | `coverage/lcov.info`, `coverage/coverage.json`, ... |

## 质量指标详解

报告中的每个指标从不同角度衡量代码的可维护性。以下说明帮助你判断优先处理哪些问题。

### 语言感知阈值

不同语言因语法特性天然复杂度不同，阈值按语言组自动调整：

| 语言组 | 语言 | CRAP (优/良/关注) | CC (优/良/关注) | 嵌套 (优/良/关注) | 认知 (优/良/关注) | MI (良/中/低) |
|--------|------|-------------------|-----------------|-------------------|-------------------|---------------|
| scripting | Python, Ruby, PHP | 5 / 15 / 30 | 4 / 10 / 20 | 2 / 3 / 4 | 5 / 10 / 15 | 80 / 60 / 40 |
| frontend | JS, TS, JSX, TSX | 5 / 15 / 30 | 4 / 10 / 20 | 2 / 3 / 4 | 5 / 10 / 15 | 80 / 60 / 40 |
| modern_compiled | Swift, Kotlin | 8 / 24 / 45 | 5 / 13 / 24 | 3 / 4 / 6 | 8 / 16 / 24 | 75 / 55 / 38 |
| heavyweight_oop | Java, C# | 7 / 22 / 42 | 5 / 12 / 22 | 3 / 4 / 5 | 7 / 14 / 22 | 72 / 52 / 36 |
| systems | Go, Rust | 7 / 20 / 40 | 5 / 11 / 20 | 2 / 3 / 5 | 7 / 13 / 20 | 72 / 55 / 40 |

内置扩展名覆盖（优先级高于语言组默认）：

| 扩展名 | CRAP (优/良/关注) | CC (优/良/关注) | 嵌套 (优/良/关注) | 认知 (优/良/关注) | MI (良/中/低) |
|--------|-------------------|-----------------|-------------------|-------------------|---------------|
| `.c` | 8 / 24 / 45 | 6 / 13 / 24 | 2 / 4 / 5 | 8 / 15 / 23 | 70 / 52 / 35 |
| `.cpp` | 8 / 24 / 45 | 6 / 13 / 24 | 2 / 4 / 5 | 8 / 15 / 23 | 70 / 52 / 35 |

**放宽原因：**
- **Swift/Kotlin（modern_compiled）** — `guard let`/`if let`、`switch` 模式匹配、`do-catch` 会天然增加分支
- **Java/C#（heavyweight_oop）** — 显式类型、异常体系、模板化结构会提高结构复杂度
- **Go/Rust（systems）** — 显式错误处理（`if err != nil` / `match Result`）会增加控制流
- **C/C++（扩展名覆盖）** — 指针/内存管理分支更重，阈值比 Go/Rust 略宽

**合并优先级：** `默认阈值` < `语言组内置阈值` < `内置扩展名覆盖` < `用户组覆盖` < `用户扩展名覆盖`

用户可通过 `language_thresholds` 按组或按扩展名覆盖：

```json
{
  "language_thresholds": {
    "modern_compiled": { "crap": { "good": 40, "attention": 80 } },
    ".swift": { "nesting": { "attention": 8 } }
  }
}
```

> 未列入上表的语言扩展名默认归入 `scripting` 组，使用最严格的基础阈值。

### 指标一览

| 指标 | 衡量什么 | 计算方式 | 降低方法 |
|------|---------|---------|---------|
| **CRAP** | 改动引入 bug 的风险 | `CC² × (1 - cov)³ + CC`（cov 优先取函数覆盖率） | 加测试、降低 CC |
| **CC（圈复杂度）** | 独立执行路径数 | 每个 `if/for/while/case/&&/\|\|` +1 | 提取子函数、策略模式、查表法 |
| **认知复杂度** | 人类理解代码的心智负担 | 类似 CC，但嵌套有额外惩罚 | 卫语句（提前 return）、语义化子函数 |
| **嵌套深度** | 最深缩进层级 | 统计 `{` 或缩进最大层数 | 提前 return、循环体提取成函数 |
| **MI（可维护性指数）** | 综合可维护程度（越高越好） | 简化版：`max(0, (171 - 21.4×ln(LOC) - 0.23×CC) / 171 × 100)` | 缩短函数、降低复杂度 |

### 综合评级模型

最终评级采用两步：

1. **硬门槛（Gate）**：命中任一条件直接判定高风险（系数可通过 `thresholds.gate` 配置）  
   - `CRAP > attention × crap_factor`（默认 1.3）
   - `CC > attention × cc_factor`（默认 1.2）
   - `Nesting > attention + nesting_offset`（默认 1）
   - `MI < low`
2. **综合分（0-100）**：未命中硬门槛时按权重加权  
   - CRAP 35%、认知 20%、CC 15%、MI 15%、嵌套 10%、参数 3%、NLOC 2%

| 评级 | 综合分 |
|------|--------|
| ✅ 优秀 | `>= 85` |
| 🟡 良好 | `70 - 84` |
| 🟠 关注 | `55 - 69` |
| 🔴 高风险 | `< 55` 或命中硬门槛 |

> 其他语言组按[语言感知阈值](#语言感知阈值)自动放宽，无需手动调整。

### 覆盖率接入与关闭

- 默认会从 `coverage.search_paths` 中读取覆盖率文件，并按函数行号区间计算覆盖率接入 CRAP
- 报告“评分概览”会展示函数覆盖率命中率和命中函数平均覆盖率
- 当只命中部分函数时，会在报告顶部给出显式告警（未命中函数仍按 cov=0）
- 当覆盖率文件解析失败时，报告会直接给出失败原因（路径未找到、格式不支持、命令缺失等）
- 如果找不到覆盖率或无法映射到函数行号，会自动回退到最坏估计（cov=0）
- 用户可主动关闭：

```json
{
  "coverage": {
    "enabled": false
  }
}
```

或仅关闭 CRAP 接入：

```json
{
  "coverage": {
    "apply_to_crap": false
  }
}
```

### 处理优先级

| 优先级 | 条件 | 原因 |
|--------|------|------|
| P0 紧急 | 综合评级为高风险且近期有改动计划 | 改动放大风险，需要先降复杂度 |
| P1 高 | 综合评级为关注，且硬门槛命中 | 存在结构性风险，优先做局部重构 |
| P2 中 | 综合评级为关注，但未命中硬门槛 | 可随需求开发同步治理 |
| P3 低 | 综合评级为良好或优秀 | 按需优化，不阻塞交付 |

**不需要处理：** 自动生成的代码（加入 `ignore_patterns`）、一次性脚本、指标刚过阈值但逻辑清晰易读。

## 项目结构

```
cursor-code-quality/
├── src/
│   ├── core.py                 # 核心引擎（指标计算/报告生成/配置管理）
│   └── mcp_server.py           # MCP Server（7 Tools + 4 Resources + 4 Prompts）
├── config/
│   ├── code-quality.json       # 默认配置模板
│   └── skills/code-quality/
│       └── SKILL.md            # Skill 定义（所有客户端通用）
├── install.sh                  # macOS/Linux 一键安装
├── install.ps1                 # Windows 一键安装
└── README.md
```

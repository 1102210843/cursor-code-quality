---
name: code-quality
description: >-
  代码质量检查。用户说"检查代码质量"、"分析复杂度"、"找热点函数"、"重构建议"时触发。
  通过 MCP code-quality 工具分析项目代码的 CRAP、圈复杂度、认知复杂度、嵌套深度、可维护性指数。
disable-model-invocation: true
---

# 代码质量检查

通过 MCP `code-quality` 工具对代码进行质量分析，输出 CRAP/CC/MI 等指标报告。

## 使用方式

用户可以用以下任意方式触发：

- `/code-quality` — 分析当前项目 git 变更文件
- `/code-quality --all` — 分析项目所有代码文件（不限于 git 变更）
- `/code-quality --diff [base]` — 分析相对于基线分支新增/修改的代码（默认 base=master）
- `/code-quality <目录路径>` — 扫描指定目录找热点函数
- `/code-quality <文件路径>` — 分析指定文件
- `/code-quality <文件路径> <函数名>` — 分析单个函数

## 执行逻辑

根据用户输入选择对应工具：

### 1. 无参数 — 分析项目变更

调用 `mcp__code-quality__analyze_project`，传入当前项目根目录：

```
analyze_project(project_root="<项目根目录绝对路径>")
```

项目根目录优先从 workspace_roots 获取，其次从用户消息上下文推断。

### 2. --all — 分析所有文件

调用 `mcp__code-quality__analyze_all`，分析项目中所有代码文件：

```
analyze_all(project_root="<项目根目录绝对路径>")
```

### 3. --diff [base] — 分析基线分支后的新增代码

调用 `mcp__code-quality__analyze_diff`，比较当前分支与基线分支的差异文件：

```
analyze_diff(project_root="<项目根目录绝对路径>", base="master")
```

base 参数可选，默认 "master"。用户可指定 "main"、"develop" 或任意分支/tag/commit。

### 4. 传入目录 — 找热点函数

调用 `mcp__code-quality__list_hot_functions`：

```
list_hot_functions(directory="<目录绝对路径>", top_n=20)
```

### 5. 传入文件 — 分析文件

调用 `mcp__code-quality__analyze_code`：

```
analyze_code(files=["<文件绝对路径>"], project_root="<项目根目录>")
```

### 6. 传入文件+函数名 — 分析单个函数

调用 `mcp__code-quality__analyze_function`：

```
analyze_function(file_path="<文件绝对路径>", function_name="<函数名>")
```

## 输出要求

- 直接展示工具返回的 Markdown 报告，不要二次加工
- **禁止自动修改代码**，只展示检测结果
- 等待用户从报告中选择需要优化的函数后，再执行重构
- 如果返回"没有检测到 git 变更"，告知用户当前没有可分析代码

## 配置查看

用户说"查看代码质量配置"时，调用：

```
get_config(project_root="<项目根目录>")
```

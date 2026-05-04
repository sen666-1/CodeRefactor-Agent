# CodeRefactor-Agent

面向 Python 代码仓库的自动理解、问题诊断、重构建议与测试骨架生成工具。

## 项目内容

本压缩包包含：

- `code_refactor_agent.py`：完整可运行的 Python 单文件程序
- `README.md`：项目说明与运行方法

## 运行环境

- Python 3.9 或以上版本
- 不依赖第三方库
- 不需要硬件设备
- 不强制接入大模型 API

## 使用方法

在命令行中进入该文件所在目录，然后执行：

```bash
python code_refactor_agent.py ./你的项目路径
```

示例：

```bash
python code_refactor_agent.py D:/my_python_project
```

## 输出结果

程序运行后，会在被分析项目目录下生成：

```text
.coderefactor_agent/
├── code_refactor_report.md
└── generated_tests/
```

其中：

- `code_refactor_report.md` 是代码分析报告
- `generated_tests/` 是自动生成的 pytest 测试骨架目录

## 项目定位

该项目是一个纯代码 Agent 原型，核心流程包括：

1. 代码仓库扫描
2. Python 文件 AST 解析
3. 函数、类、导入关系提取
4. 可维护性问题诊断
5. 重复代码检测
6. 重构建议生成
7. pytest 测试骨架生成
8. Markdown 报告输出

后续可在此基础上接入 LLM API，实现更深入的代码语义理解、自动补丁生成和 PR 描述生成。

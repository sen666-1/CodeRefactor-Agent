import ast
import os
import sys
import hashlib
import argparse
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict, Optional, Tuple


# =========================
# 数据结构定义
# =========================

@dataclass
class FunctionInfo:
    name: str
    file_path: str
    lineno: int
    end_lineno: int
    args: List[str]
    returns: Optional[str]
    docstring: Optional[str]
    statement_count: int
    has_try: bool
    has_bare_except: bool
    has_type_hints: bool


@dataclass
class ClassInfo:
    name: str
    file_path: str
    lineno: int
    methods: List[str] = field(default_factory=list)
    docstring: Optional[str] = None


@dataclass
class ImportInfo:
    module: str
    name: Optional[str]
    file_path: str
    lineno: int


@dataclass
class FileAnalysis:
    file_path: str
    line_count: int
    functions: List[FunctionInfo] = field(default_factory=list)
    classes: List[ClassInfo] = field(default_factory=list)
    imports: List[ImportInfo] = field(default_factory=list)
    syntax_error: Optional[str] = None


@dataclass
class Issue:
    level: str
    file_path: str
    lineno: int
    title: str
    detail: str
    suggestion: str


# =========================
# Agent 1：代码仓库扫描 Agent
# =========================

class RepositoryScannerAgent:
    """
    扫描目标项目目录，识别 Python 源码文件。
    """

    def __init__(self, root_path: str):
        self.root_path = Path(root_path).resolve()
        self.ignore_dirs = {
            ".git",
            ".idea",
            ".vscode",
            "__pycache__",
            ".pytest_cache",
            "venv",
            ".venv",
            "env",
            "dist",
            "build",
            "node_modules",
        }

    def scan_python_files(self) -> List[Path]:
        if not self.root_path.exists():
            raise FileNotFoundError(f"路径不存在：{self.root_path}")

        python_files = []

        for current_root, dirs, files in os.walk(self.root_path):
            dirs[:] = [d for d in dirs if d not in self.ignore_dirs]

            for file in files:
                if file.endswith(".py"):
                    python_files.append(Path(current_root) / file)

        return python_files


# =========================
# Agent 2：代码理解 Agent
# =========================

class CodeUnderstandingAgent:
    """
    基于 AST 解析 Python 文件，提取函数、类、导入信息。
    """

    def analyze_file(self, file_path: Path) -> FileAnalysis:
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        line_count = len(text.splitlines())

        analysis = FileAnalysis(
            file_path=str(file_path),
            line_count=line_count,
        )

        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            analysis.syntax_error = f"{e.msg} at line {e.lineno}"
            return analysis

        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                analysis.functions.append(
                    self._parse_function(node, str(file_path))
                )

            elif isinstance(node, ast.AsyncFunctionDef):
                analysis.functions.append(
                    self._parse_function(node, str(file_path))
                )

            elif isinstance(node, ast.ClassDef):
                analysis.classes.append(
                    self._parse_class(node, str(file_path))
                )

            elif isinstance(node, ast.Import):
                for alias in node.names:
                    analysis.imports.append(
                        ImportInfo(
                            module=alias.name,
                            name=None,
                            file_path=str(file_path),
                            lineno=node.lineno,
                        )
                    )

            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                for alias in node.names:
                    analysis.imports.append(
                        ImportInfo(
                            module=module,
                            name=alias.name,
                            file_path=str(file_path),
                            lineno=node.lineno,
                        )
                    )

        return analysis

    def _parse_function(self, node: ast.AST, file_path: str) -> FunctionInfo:
        args = []

        if hasattr(node, "args"):
            for arg in node.args.args:
                args.append(arg.arg)

        end_lineno = getattr(node, "end_lineno", node.lineno)
        statement_count = len(getattr(node, "body", []))
        docstring = ast.get_docstring(node)

        has_try = False
        has_bare_except = False

        for child in ast.walk(node):
            if isinstance(child, ast.Try):
                has_try = True
                for handler in child.handlers:
                    if handler.type is None:
                        has_bare_except = True

        has_type_hints = True

        if hasattr(node, "args"):
            for arg in node.args.args:
                if arg.arg != "self" and arg.annotation is None:
                    has_type_hints = False

        returns = None
        if getattr(node, "returns", None) is not None:
            returns = ast.unparse(node.returns)
        else:
            has_type_hints = False

        return FunctionInfo(
            name=node.name,
            file_path=file_path,
            lineno=node.lineno,
            end_lineno=end_lineno,
            args=args,
            returns=returns,
            docstring=docstring,
            statement_count=statement_count,
            has_try=has_try,
            has_bare_except=has_bare_except,
            has_type_hints=has_type_hints,
        )

    def _parse_class(self, node: ast.ClassDef, file_path: str) -> ClassInfo:
        methods = []

        for child in node.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                methods.append(child.name)

        return ClassInfo(
            name=node.name,
            file_path=file_path,
            lineno=node.lineno,
            methods=methods,
            docstring=ast.get_docstring(node),
        )


# =========================
# Agent 3：问题诊断 Agent
# =========================

class IssueDiagnosisAgent:
    """
    根据代码分析结果，发现可维护性问题。
    """

    def __init__(
        self,
        max_function_lines: int = 60,
        max_file_lines: int = 400,
        max_function_args: int = 6,
    ):
        self.max_function_lines = max_function_lines
        self.max_file_lines = max_file_lines
        self.max_function_args = max_function_args

    def diagnose(self, analyses: List[FileAnalysis]) -> List[Issue]:
        issues: List[Issue] = []

        for analysis in analyses:
            if analysis.syntax_error:
                issues.append(
                    Issue(
                        level="HIGH",
                        file_path=analysis.file_path,
                        lineno=1,
                        title="文件存在语法错误",
                        detail=analysis.syntax_error,
                        suggestion="优先修复语法错误，否则后续静态分析和测试生成可能不准确。",
                    )
                )
                continue

            if analysis.line_count > self.max_file_lines:
                issues.append(
                    Issue(
                        level="MEDIUM",
                        file_path=analysis.file_path,
                        lineno=1,
                        title="文件行数较多",
                        detail=f"当前文件共 {analysis.line_count} 行，超过建议阈值 {self.max_file_lines} 行。",
                        suggestion="考虑按功能拆分模块，降低文件复杂度。",
                    )
                )

            for func in analysis.functions:
                func_lines = func.end_lineno - func.lineno + 1

                if func_lines > self.max_function_lines:
                    issues.append(
                        Issue(
                            level="MEDIUM",
                            file_path=func.file_path,
                            lineno=func.lineno,
                            title="函数过长",
                            detail=f"函数 {func.name} 共 {func_lines} 行，超过建议阈值 {self.max_function_lines} 行。",
                            suggestion="考虑将该函数拆分为若干职责单一的辅助函数。",
                        )
                    )

                if len(func.args) > self.max_function_args:
                    issues.append(
                        Issue(
                            level="LOW",
                            file_path=func.file_path,
                            lineno=func.lineno,
                            title="函数参数较多",
                            detail=f"函数 {func.name} 包含 {len(func.args)} 个参数。",
                            suggestion="考虑使用配置对象、数据类或参数分组减少接口复杂度。",
                        )
                    )

                if not func.docstring and not func.name.startswith("_"):
                    issues.append(
                        Issue(
                            level="LOW",
                            file_path=func.file_path,
                            lineno=func.lineno,
                            title="公共函数缺少文档字符串",
                            detail=f"函数 {func.name} 缺少 docstring。",
                            suggestion="补充函数用途、参数含义、返回值和异常情况说明。",
                        )
                    )

                if not func.has_type_hints and not func.name.startswith("_"):
                    issues.append(
                        Issue(
                            level="LOW",
                            file_path=func.file_path,
                            lineno=func.lineno,
                            title="公共函数类型标注不足",
                            detail=f"函数 {func.name} 的参数或返回值缺少类型标注。",
                            suggestion="为函数参数和返回值增加类型注解，提高可读性和静态检查能力。",
                        )
                    )

                if func.has_bare_except:
                    issues.append(
                        Issue(
                            level="HIGH",
                            file_path=func.file_path,
                            lineno=func.lineno,
                            title="存在裸 except",
                            detail=f"函数 {func.name} 中存在 except: 写法。",
                            suggestion="改为捕获明确异常类型，例如 except ValueError as e。",
                        )
                    )

            for cls in analysis.classes:
                if not cls.docstring and not cls.name.startswith("_"):
                    issues.append(
                        Issue(
                            level="LOW",
                            file_path=cls.file_path,
                            lineno=cls.lineno,
                            title="公共类缺少文档字符串",
                            detail=f"类 {cls.name} 缺少 docstring。",
                            suggestion="补充类的职责、主要属性和典型使用方式。",
                        )
                    )

        return issues


# =========================
# Agent 4：重复代码检测 Agent
# =========================

class DuplicateCodeAgent:
    """
    简单重复代码检测：
    按固定窗口提取连续代码片段，计算哈希值，发现重复片段。
    """

    def __init__(self, window_size: int = 8):
        self.window_size = window_size

    def detect(self, python_files: List[Path]) -> List[Issue]:
        fingerprints: Dict[str, List[Tuple[str, int]]] = {}

        for file_path in python_files:
            lines = file_path.read_text(
                encoding="utf-8",
                errors="ignore"
            ).splitlines()

            normalized = [
                self._normalize_line(line)
                for line in lines
            ]

            for i in range(0, max(0, len(normalized) - self.window_size + 1)):
                window = normalized[i:i + self.window_size]

                if self._is_meaningful_window(window):
                    digest = self._hash_window(window)
                    fingerprints.setdefault(digest, []).append(
                        (str(file_path), i + 1)
                    )

        issues = []

        for digest, locations in fingerprints.items():
            unique_locations = list(dict.fromkeys(locations))

            if len(unique_locations) >= 2:
                first_file, first_line = unique_locations[0]
                other_locations = unique_locations[1:4]

                detail = "发现重复代码片段，相关位置包括：" + "; ".join(
                    [f"{path}:{line}" for path, line in other_locations]
                )

                issues.append(
                    Issue(
                        level="MEDIUM",
                        file_path=first_file,
                        lineno=first_line,
                        title="疑似重复代码",
                        detail=detail,
                        suggestion="考虑抽取为公共函数、工具类或统一的业务处理模块。",
                    )
                )

        return issues

    def _normalize_line(self, line: str) -> str:
        line = line.strip()

        if not line:
            return ""

        if line.startswith("#"):
            return ""

        return " ".join(line.split())

    def _is_meaningful_window(self, window: List[str]) -> bool:
        non_empty = [line for line in window if line]
        return len(non_empty) >= self.window_size - 2

    def _hash_window(self, window: List[str]) -> str:
        text = "\n".join(window)
        return hashlib.md5(text.encode("utf-8")).hexdigest()


# =========================
# Agent 5：重构建议生成 Agent
# =========================

class RefactorSuggestionAgent:
    """
    将问题转换为更具体的重构建议。
    """

    def generate_suggestions(self, issues: List[Issue]) -> List[str]:
        suggestions = []

        priority_order = {
            "HIGH": 0,
            "MEDIUM": 1,
            "LOW": 2,
        }

        sorted_issues = sorted(
            issues,
            key=lambda x: (
                priority_order.get(x.level, 3),
                x.file_path,
                x.lineno,
            )
        )

        for index, issue in enumerate(sorted_issues, start=1):
            suggestions.append(
                f"{index}. [{issue.level}] {issue.title}\n"
                f"   位置：{issue.file_path}:{issue.lineno}\n"
                f"   说明：{issue.detail}\n"
                f"   建议：{issue.suggestion}"
            )

        return suggestions


# =========================
# Agent 6：测试用例生成 Agent
# =========================

class TestGenerationAgent:
    """
    为可识别的公共函数生成 pytest 测试骨架。
    注意：该模块不理解具体业务逻辑，只生成测试模板。
    """

    def generate_pytest_skeletons(
        self,
        analyses: List[FileAnalysis],
        root_path: Path,
        output_dir: Path,
    ) -> List[Path]:
        test_dir = output_dir / "generated_tests"
        test_dir.mkdir(parents=True, exist_ok=True)

        generated_files = []

        for analysis in analyses:
            if analysis.syntax_error:
                continue

            public_functions = [
                func for func in analysis.functions
                if not func.name.startswith("_")
            ]

            if not public_functions:
                continue

            source_path = Path(analysis.file_path)
            module_name = self._module_name_from_path(source_path, root_path)

            test_file_name = f"test_{source_path.stem}_generated.py"
            test_file_path = test_dir / test_file_name

            content = self._build_test_file_content(
                module_name=module_name,
                functions=public_functions,
            )

            test_file_path.write_text(content, encoding="utf-8")
            generated_files.append(test_file_path)

        return generated_files

    def _module_name_from_path(self, file_path: Path, root_path: Path) -> str:
        try:
            relative = file_path.relative_to(root_path)
        except ValueError:
            relative = file_path.name

        if isinstance(relative, Path):
            parts = list(relative.with_suffix("").parts)
        else:
            parts = [str(relative).replace(".py", "")]

        return ".".join(parts)

    def _build_test_file_content(
        self,
        module_name: str,
        functions: List[FunctionInfo],
    ) -> str:
        lines = []
        lines.append('"""')
        lines.append("由 CodeRefactor-Agent 自动生成的 pytest 测试骨架。")
        lines.append("请根据实际业务逻辑补充输入、期望输出和断言条件。")
        lines.append('"""')
        lines.append("")
        lines.append("import pytest")
        lines.append("")
        lines.append(f"# from {module_name} import " + ", ".join(f.name for f in functions))
        lines.append("")

        for func in functions:
            test_name = f"test_{func.name}_basic_behavior"
            lines.append("")
            lines.append(f"def {test_name}():")
            lines.append(f"    \"\"\"测试 {func.name} 的基础行为。\"\"\"")
            lines.append("    # TODO: 根据函数真实逻辑构造输入数据")
            lines.append("    # TODO: 调用目标函数")
            lines.append("    # TODO: 使用 assert 判断实际输出是否符合预期")
            lines.append("    assert True")

        lines.append("")
        return "\n".join(lines)


# =========================
# 报告生成模块
# =========================

class MarkdownReportWriter:
    """
    输出 Markdown 格式代码审查报告。
    """

    def write_report(
        self,
        output_dir: Path,
        root_path: Path,
        analyses: List[FileAnalysis],
        issues: List[Issue],
        suggestions: List[str],
        generated_tests: List[Path],
    ) -> Path:
        output_dir.mkdir(parents=True, exist_ok=True)
        report_path = output_dir / "code_refactor_report.md"

        total_files = len(analyses)
        total_lines = sum(a.line_count for a in analyses)
        total_functions = sum(len(a.functions) for a in analyses)
        total_classes = sum(len(a.classes) for a in analyses)
        syntax_error_count = sum(1 for a in analyses if a.syntax_error)

        high_count = sum(1 for i in issues if i.level == "HIGH")
        medium_count = sum(1 for i in issues if i.level == "MEDIUM")
        low_count = sum(1 for i in issues if i.level == "LOW")

        lines = []

        lines.append("# CodeRefactor-Agent 代码分析报告")
        lines.append("")
        lines.append("## 1. 项目概况")
        lines.append("")
        lines.append(f"- 项目路径：`{root_path}`")
        lines.append(f"- Python 文件数量：{total_files}")
        lines.append(f"- 总代码行数：{total_lines}")
        lines.append(f"- 函数数量：{total_functions}")
        lines.append(f"- 类数量：{total_classes}")
        lines.append(f"- 语法错误文件数量：{syntax_error_count}")
        lines.append("")

        lines.append("## 2. 问题统计")
        lines.append("")
        lines.append(f"- 高风险问题：{high_count}")
        lines.append(f"- 中风险问题：{medium_count}")
        lines.append(f"- 低风险问题：{low_count}")
        lines.append(f"- 问题总数：{len(issues)}")
        lines.append("")

        lines.append("## 3. 文件结构分析")
        lines.append("")

        for analysis in analyses:
            lines.append(f"### {analysis.file_path}")
            lines.append("")
            lines.append(f"- 行数：{analysis.line_count}")
            lines.append(f"- 函数数：{len(analysis.functions)}")
            lines.append(f"- 类数：{len(analysis.classes)}")
            lines.append(f"- 导入数：{len(analysis.imports)}")

            if analysis.syntax_error:
                lines.append(f"- 语法错误：{analysis.syntax_error}")

            if analysis.classes:
                lines.append("")
                lines.append("类：")
                for cls in analysis.classes:
                    lines.append(f"- `{cls.name}`，方法：{', '.join(cls.methods) if cls.methods else '无'}")

            if analysis.functions:
                lines.append("")
                lines.append("函数：")
                for func in analysis.functions:
                    func_lines = func.end_lineno - func.lineno + 1
                    lines.append(
                        f"- `{func.name}`，位置：{func.lineno}-{func.end_lineno}，"
                        f"行数：{func_lines}，参数：{', '.join(func.args) if func.args else '无'}"
                    )

            lines.append("")

        lines.append("## 4. 详细问题列表")
        lines.append("")

        if not issues:
            lines.append("未发现明显可维护性问题。")
            lines.append("")
        else:
            for issue in issues:
                lines.append(f"### [{issue.level}] {issue.title}")
                lines.append("")
                lines.append(f"- 位置：`{issue.file_path}:{issue.lineno}`")
                lines.append(f"- 说明：{issue.detail}")
                lines.append(f"- 建议：{issue.suggestion}")
                lines.append("")

        lines.append("## 5. 重构建议")
        lines.append("")

        if suggestions:
            for suggestion in suggestions:
                lines.append("```text")
                lines.append(suggestion)
                lines.append("```")
                lines.append("")
        else:
            lines.append("暂无重构建议。")
            lines.append("")

        lines.append("## 6. 自动生成的测试骨架")
        lines.append("")

        if generated_tests:
            for test_file in generated_tests:
                lines.append(f"- `{test_file}`")
        else:
            lines.append("未生成测试骨架。")

        lines.append("")
        lines.append("## 7. 后续优化方向")
        lines.append("")
        lines.append("1. 对高风险问题优先修复，例如语法错误、裸 except 和明显重复逻辑。")
        lines.append("2. 对中风险问题进行逐步重构，例如拆分过长函数、拆分超长文件。")
        lines.append("3. 对公共函数补充类型注解和 docstring，提高代码可读性。")
        lines.append("4. 根据自动生成的 pytest 骨架补充真实断言，逐步提高测试覆盖率。")
        lines.append("5. 在重构前后运行完整测试，确保功能行为保持一致。")
        lines.append("")

        report_path.write_text("\n".join(lines), encoding="utf-8")

        return report_path


# =========================
# 总控 Agent：CodeRefactor-Agent
# =========================

class CodeRefactorAgent:
    """
    总控 Agent，负责调度各子 Agent。
    """

    def __init__(self, root_path: str):
        self.root_path = Path(root_path).resolve()
        self.output_dir = self.root_path / ".coderefactor_agent"

        self.scanner = RepositoryScannerAgent(str(self.root_path))
        self.understanding_agent = CodeUnderstandingAgent()
        self.diagnosis_agent = IssueDiagnosisAgent()
        self.duplicate_agent = DuplicateCodeAgent()
        self.suggestion_agent = RefactorSuggestionAgent()
        self.test_agent = TestGenerationAgent()
        self.report_writer = MarkdownReportWriter()

    def run(self) -> Path:
        print("[1/6] 正在扫描 Python 代码文件...")
        python_files = self.scanner.scan_python_files()

        print(f"发现 {len(python_files)} 个 Python 文件。")

        print("[2/6] 正在解析代码结构...")
        analyses = [
            self.understanding_agent.analyze_file(file_path)
            for file_path in python_files
        ]

        print("[3/6] 正在诊断代码问题...")
        issues = self.diagnosis_agent.diagnose(analyses)

        print("[4/6] 正在检测重复代码...")
        duplicate_issues = self.duplicate_agent.detect(python_files)
        issues.extend(duplicate_issues)

        print("[5/6] 正在生成重构建议和测试骨架...")
        suggestions = self.suggestion_agent.generate_suggestions(issues)

        generated_tests = self.test_agent.generate_pytest_skeletons(
            analyses=analyses,
            root_path=self.root_path,
            output_dir=self.output_dir,
        )

        print("[6/6] 正在输出 Markdown 分析报告...")
        report_path = self.report_writer.write_report(
            output_dir=self.output_dir,
            root_path=self.root_path,
            analyses=analyses,
            issues=issues,
            suggestions=suggestions,
            generated_tests=generated_tests,
        )

        return report_path


# =========================
# 命令行入口
# =========================

def parse_args():
    parser = argparse.ArgumentParser(
        description="CodeRefactor-Agent：面向 Python 代码仓库的自动理解、问题诊断、重构建议与测试骨架生成工具。"
    )

    parser.add_argument(
        "project_path",
        type=str,
        help="需要分析的 Python 项目路径。",
    )

    return parser.parse_args()


def main():
    args = parse_args()

    try:
        agent = CodeRefactorAgent(args.project_path)
        report_path = agent.run()

        print("")
        print("分析完成。")
        print(f"报告路径：{report_path}")
        print(f"测试骨架目录：{report_path.parent / 'generated_tests'}")

    except Exception as e:
        print("")
        print("运行失败：")
        print(str(e))
        sys.exit(1)


if __name__ == "__main__":
    main()

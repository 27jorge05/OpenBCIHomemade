import ast
import re
import unittest
from pathlib import Path


SOURCE_ROOT = Path(__file__).parents[2] / "src" / "homemadeOpenBciGui"


class ArchitectureTests(unittest.TestCase):
    def testDomainDoesNotImportOuterLayersOrFrameworks(self) -> None:
        forbiddenNames = (
            "homemadeOpenBciGui.application",
            "homemadeOpenBciGui.infrastructure",
            "homemadeOpenBciGui.presentation",
            "PySide6",
            "pyqtgraph",
        )
        violations = []
        for sourcePath in (SOURCE_ROOT / "domain").glob("*.py"):
            sourceText = sourcePath.read_text(encoding="utf-8")
            for forbiddenName in forbiddenNames:
                if forbiddenName in sourceText:
                    violations.append(f"{sourcePath.name}: {forbiddenName}")
        self.assertEqual(violations, [])

    def testPublicFunctionsAndMethodsUseCamelCase(self) -> None:
        camelCasePattern = re.compile(r"^[a-z][A-Za-z0-9]*$")
        violations = []
        for sourcePath in SOURCE_ROOT.rglob("*.py"):
            syntaxTree = ast.parse(sourcePath.read_text(encoding="utf-8"))
            for node in ast.walk(syntaxTree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if node.name.startswith("_"):
                        continue
                    if not camelCasePattern.fullmatch(node.name):
                        violations.append(f"{sourcePath.name}: {node.name}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()

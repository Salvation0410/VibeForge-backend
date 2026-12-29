"""在本地与 CI 共用同一组静态、离线回归及编译器集成检查。"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
AI = ROOT / "ai-service"
FIXTURES = ROOT / "scripts" / "quality"
JAVA_TESTS = (
    "VueComponentContractCheckTest",
    "VueEventCheckTest",
    "InternalAiToolContractTest",
    "InternalAiToolsHttpContractTest",
)


def run(*args: str, cwd: Path = ROOT, env: dict[str, str] | None = None) -> None:
    # Windows 上 npm、mvn 可能是 .cmd 文件，显式定位并保留下游失败码。
    executable = shutil.which(args[0])
    if not executable:
        raise SystemExit(f"缺少命令 {args[0]}")
    print(">", *args, flush=True)
    subprocess.run([executable, *args[1:]], cwd=cwd, env=env, check=True)


def require_executed(report: Path) -> None:
    # 条件注解意外跳过时，测试进程也可能返回零。
    cases = ElementTree.parse(report).findall(".//testcase")
    if not cases or any(case.find("skipped") is not None for case in cases):
        raise SystemExit(f"核心测试缺失或跳过，请检查 {report.name}")


def check_python() -> None:
    run("uv", "lock", "--check", cwd=AI)
    uv = ("uv", "run", "--frozen")
    run(*uv, "ruff", "check", cwd=AI)
    run(*uv, "ruff", "format", "--check", "--output-format", "concise", cwd=AI)
    run(*uv, "pyright", cwd=AI)
    with TemporaryDirectory() as folder:
        report = Path(folder) / "pytest.xml"
        run(
            *uv,
            "pytest",
            "-rs",
            "@tests/vue-regressions.txt",
            "tests/test_vue_progress_contract.py",
            "tests/test_tool_contract.py",
            f"--junitxml={report}",
            cwd=AI,
        )
        require_executed(report)


def check_contracts() -> None:
    # 不读取同级前端项目的依赖，不执行第三方安装脚本。
    run("npm", "ci", "--ignore-scripts", "--no-audit", "--no-fund", cwd=FIXTURES)
    env = {
        **os.environ,
        "VUE_COMPONENT_INTEGRATION": "true",
        "VUE_CHECK_COMPILER_ROOT": str(FIXTURES),
    }
    with TemporaryDirectory() as folder:
        node_report = Path(folder) / "node.xml"
        run(
            "node",
            "--test",
            "--test-reporter=spec",
            "--test-reporter-destination=stdout",
            "--test-reporter=junit",
            f"--test-reporter-destination={node_report}",
            "scripts/tests/vue-component-contract.test.cjs",
            "scripts/tests/vue-event-check.test.cjs",
            "scripts/tests/vue-event-arguments.test.cjs",
            env=env,
        )
        require_executed(node_report)
    run("mvn", "-B", f"-Dtest={','.join(JAVA_TESTS)}", "test", env=env)
    for name in JAVA_TESTS:
        (report,) = (ROOT / "target" / "surefire-reports").glob(f"TEST-*.{name}.xml")
        require_executed(report)


def check_browser() -> None:
    # 独立运行时复用已安装的锁定依赖，浏览器缺失必须报错。
    # 避免两份测试在 Windows 上同时冷启动浏览器。
    run(
        "node", "--test", "--test-concurrency=1",
        "browser/functional.test.cjs", "browser/shop.test.cjs", cwd=FIXTURES,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "suite", choices=["all", "python", "contracts", "browser"], nargs="?", default="all"
    )
    suite = parser.parse_args().suite
    if suite in {"all", "python"}:
        check_python()
    if suite in {"all", "contracts"}:
        check_contracts()
    if suite in {"all", "browser"}:
        check_browser()


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)

"""Find an interpreter that can complete a model or offline browser review."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from platformio_build import platformio_command

SCRIPTS = {"review_models.py", "build_workbench.py", "check_workbench.py"}
PROBE = """
import sys, json
result = {"python":sys.executable,"version":sys.version.split()[0],"pillow":False,"playwright":False}
try:
    from PIL import Image, ImageOps, ImageStat
    result["pillow"]=True
except (ImportError,OSError):
    pass
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        result["chromium"]=p.chromium.executable_path
        result["playwright"]=True
except Exception:
    pass
print(json.dumps(result))
"""


def candidates():
    options = [os.getenv("WORKBENCH_PYTHON"), sys.executable, shutil.which("python3"), shutil.which("python")]
    if os.name == "nt":
        home = Path.home() / "AppData/Local/Programs/Python"
        options.extend(sorted(home.glob("Python3*/python.exe"), reverse=True))
    seen = set()
    for path in filter(None, options):
        # Do not resolve venv symlinks. The path determines site-packages.
        path = Path(path).absolute()
        if path not in seen and path.is_file() and "windowsapps" not in str(path).lower():
            seen.add(path)
            yield path


def browser(preferred, bundled):
    paths = [preferred, os.getenv("WORKBENCH_BROWSER"), shutil.which("chromium"), shutil.which("google-chrome"),
             bundled, "C:/Program Files/Google/Chrome/Application/chrome.exe",
             "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
             "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    return next((str(Path(p).absolute()) for p in paths if p and Path(p).is_file()), None)


def inspect(preferred=None):
    report = {"interpreters": [], "selected": None, "platformio": None, "pdf": bool(shutil.which("pdftoppm"))}
    for path in candidates():
        try:
            # Probe outside the project folder so project files cannot shadow dependencies.
            result = subprocess.run([str(path), "-B", "-X", "utf8", "-c", PROBE], capture_output=True,
                                    cwd=Path(__file__).resolve().parent, timeout=12, check=True)
            row = json.loads(result.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            report["interpreters"].append({"python": str(path), "unavailable": True})
            continue
        row["browser"] = browser(preferred, row.pop("chromium", None))
        report["interpreters"].append(row)
        if not report["selected"] and row["pillow"] and row["playwright"] and row["browser"]:
            report["selected"] = row
    try:
        report["platformio"] = platformio_command()
    except ValueError:
        pass
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--run", nargs=argparse.REMAINDER, help="review_models.py, build_workbench.py or check_workbench.py and its arguments")
    args = parser.parse_args()
    if args.run is not None and (not args.run or args.run[0] not in SCRIPTS):
        parser.error("请指定随包的 review_models.py、build_workbench.py 或 check_workbench.py")
    options = args.run or []
    preferred = next((options[i+1] for i, word in enumerate(options[:-1]) if word == "--browser"), None)
    report = inspect(preferred)
    selected = report["selected"]
    if args.run:
        if not selected:
            parser.exit(2, "缺少可同时使用 Pillow、Playwright 和浏览器的环境。用 WORKBENCH_PYTHON 或 WORKBENCH_BROWSER 指明已安装的程序，再重试。\n")
        command = [selected["python"], "-B", "-X", "utf8", str(Path(__file__).with_name(options[0])), *options[1:]]
        return subprocess.call(command, env=dict(os.environ, WORKBENCH_BROWSER=selected["browser"], PYTHONUTF8="1"))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for row in report["interpreters"]:
            missing = [k for k in ("pillow", "playwright", "browser") if not row.get(k)]
            print(row["python"], "·", row.get("version", "不可用"), "·", "缺少 " + ", ".join(missing) if missing else "依赖齐全")
        if selected:
            print("网页检查将使用", selected["python"], "·", selected["browser"])
        else:
            print("可先选型、查资料和检查数据。完整网页验收还需补齐上述环境。")
        print("PlatformIO", *(report["platformio"] or ["未找到，可指定 --platformio 或用本项目原生编译命令"]))
        print("PDF 对照", "可用" if report["pdf"] else "缺少 pdftoppm，仅 PDF 对照需要")
        print("这里只查工具。图片识别能力、实际编译、浏览器交互和实物功能需要分别验证。")
    return 0 if selected else 2


if __name__ == "__main__":
    sys.exit(main())

"""Build the public package from an explicit inventory, reproducibly."""
import argparse
import io
import re
import sys
import zipfile
from pathlib import Path

PUBLIC = (
    "SKILL.md", "LICENSE", "THIRD_PARTY.md", "VERSION.txt", "agents/openai.yaml",
    "references/component-research.md", "references/experiment-data.md", "references/hardware-intake.md",
    "references/physical-template.md", "references/workbench.md", "references/electrical.md",
    "scripts/circuit.py", "scripts/doctor.py", "scripts/pin_plan.py", "assets/parts.json",
    "scripts/build_workbench.py", "scripts/build_inputs.py", "scripts/check_workbench.py", "scripts/firmware_delivery.py", "scripts/platformio_build.py", "scripts/review_models.py",
    "scripts/page_shell.py", "scripts/model_evidence.py", "scripts/prepare_experiment.py", "scripts/prototype.py", "scripts/mounting.py", "scripts/hardware_review.py", "scripts/i2c_wiring.py",
    "assets/pico-button/experiment.json", "assets/pico-button/main.py", "assets/pico-button/models.js",
    "assets/physical-bench/breadboard.js", "assets/physical-bench/model-tools.js", "assets/physical-bench/review-view.js",
    "assets/physical-bench/flash-panel.html", "assets/physical-bench/flash-ui.js", "assets/physical-bench/esp-loader.min.js",
    "assets/physical-bench/shell.css", "assets/physical-bench/model-page.html", "assets/physical-bench/model-view.js",
    "assets/physical-bench/wire-focus.js", "assets/physical-bench/page.html", "assets/physical-bench/reader.js",
    "assets/pico-button/preview.html", "assets/physical-bench/stage.js",
    "assets/physical-bench/three-kit.min.js", "assets/physical-bench/three-lighting.js",
)


def version_at(root):
    version = (root / "VERSION.txt").read_text("utf-8").strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("VERSION.txt must be major.minor.patch")
    return version


def read_inventory(root, names):
    root = root.resolve()
    result = {}
    for name in names:
        if name != "LICENSE" and Path(name).suffix.lower() not in {".md", ".txt", ".html", ".js", ".py", ".json", ".css", ".yaml"}:
            raise ValueError(f"Unsupported publication file type: {name}")
        path = (root / name).resolve()
        if root not in path.parents or not path.is_file():
            raise ValueError(f"Missing package resource: {name}")
        raw = path.read_bytes()
        result[name] = raw.replace(b"\r\n", b"\n")
    return result


def archive(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        for name, data in sorted(entries.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            out.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return buffer.getvalue()


def save(path, data):
    if path.is_file():
        if path.read_bytes() == data:
            return
        raise ValueError(f"Different file already exists: {path}. Use a new release directory or version.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(data)


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill", type=Path, help="skill directory containing SKILL.md")
    parser.add_argument("--out", type=Path, default=root / "dist")
    args = parser.parse_args()
    if args.skill:
        root = args.skill.resolve()
    elif not (root / "SKILL.md").is_file() and (root / "esp32-build" / "SKILL.md").is_file():
        root = root / "esp32-build"   # Authoring repo; exported repos have SKILL.md at their root.
    try:
        dest = args.out / ("esp32-build-" + version_at(root) + ".zip")
        save(dest, archive(read_inventory(root, PUBLIC)))
        print(dest)
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

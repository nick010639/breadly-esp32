"""Build a standalone offline experiment or single-component viewer."""
import argparse
from html import escape
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import quote

from firmware_delivery import check_firmware
from build_inputs import file_hash, verify_snapshot
from page_shell import requires_firmware, STYLE, navigation_for, render_header, render_hardware_table
from platformio_build import build_release, build_native_release
from hardware_review import EXAMPLE, MATERIAL_RECEIPTS, local_file
from prepare_experiment import check_review_receipt, index_records, prepare, view_for
from prototype import check_prototype

ASSETS = STYLE.parent
CORE = {"THREE_LIGHTING": "three-lighting.js", "THREE_RUNTIME": "three-kit.min.js",
        "GEOMETRY_TOOLS": "model-tools.js"}
WORKBENCH = {**CORE, "WIRE_FOCUS": "wire-focus.js", "BREADBOARD": "breadboard.js", "STAGE": "stage.js", "READER": "reader.js"}


def inline_script(code):
    return re.sub(r"</script", lambda _: r"<\/script", code, flags=re.I)


def model_facts(parts):
    sections = []
    for part in parts:
        lines = []
        if part.get("notes"):
            lines.append(f'<p>{escape(part["notes"])}</p>')
        evidence = part.get("modelEvidence")
        if evidence:
            lines.append(f'<p>{escape(evidence["variant"])}</p>')
            for source in evidence["sources"]:
                title = escape(source["title"])
                if source.get("url"):
                    url = escape(source["url"], quote=True)
                    lines.append(f'<p><a href="{url}" target="_blank" rel="noopener noreferrer">{title}</a></p>')
                else:
                    lines.append(f'<p>{title} · {escape(source["record"])}</p>')
            if evidence.get("unknowns"):
                lines.append('<p>近似或待核对 · ' + escape("、".join(evidence["unknowns"])) + '</p>')
        if lines:
            sections.append(f'<h2>{escape(part["name"])}</h2>' + "".join(lines))
    if not sections:
        return ""
    return '<aside id="model-facts" aria-label="模型资料" hidden>' + "".join(sections) + '</aside>'


def render_workbench(project, models=None, additions=None, *, local_to=None, wiring_preview=False):
    """local_to links the packaged reference to adjacent scripts. Deliverables embed their dependencies."""
    view = view_for(project)
    check_review_receipt(project)
    title = project.get("shortTitle") or project["title"]
    payload = json.dumps(project, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    if view == "hardware":
        if models or additions:
            raise ValueError("独立采购清单只需项目 JSON。")
        return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
                f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)} · Made by Z</title>'
                f'<style>{STYLE.read_text(encoding="utf-8")}</style></head><body class="bench-list-page">'
                f'{render_header(title, view="hardware")}<main>{render_hardware_table(project["hardwareList"])}</main>'
                f'<script id="experiment" type="application/json">{payload}</script></body></html>')
    if not models:
        raise ValueError("三维实验或模型页需要本项目的 models.js。")
    receipt = project["hardwareVerification"]
    if receipt["kind"] in MATERIAL_RECEIPTS:
        signature = hashlib.sha256(models.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        match = receipt.get("modelMatch", {})
        if match.get("model") != signature or not match.get("visual"):
            raise ValueError("先对照本次照片核对各零件渲染，保存 model-review.json 后生成页面")
    model_only = view == "model"
    if project["hardwareVerification"]["kind"] == "bundled-example":
        if models.read_text(encoding="utf-8-sig") != EXAMPLE.with_name("models.js").read_text(encoding="utf-8-sig"):
            raise ValueError("替换示范零件后须在自己的工程核对实物。")
    if not model_only:
        check_prototype(project)
    template = (ASSETS / ("model-page.html" if model_only else "page.html")).read_text(encoding="utf-8")
    additions = additions or {}
    navigation = navigation_for(project, additions.get("TAB", "")) if not model_only else ""
    if wiring_preview:
        if (project.get("delivery") != "wiring-preview" or view != "experiment"
                or not requires_firmware(project) or "flash" in project):
            raise ValueError("完整实验需要实际编译固件。仅用户明确只要接线预览时，才使用 delivery=wiring-preview")
        navigation = navigation.replace('data-tab="run">烧录</button>', 'data-tab="run">固件待编译</button>')
    elif not model_only and requires_firmware(project):
        config = project.get("flash") or {}
        check_firmware(config.get("images"), config.get("chip"), config.get("flashBytes"), config.get("partitionTableOffset", 0x8000))
    values = {"__PROJECT_DATA__": payload,
              "__DOCUMENT_TITLE__": escape(title + ("（接线预览）" if wiring_preview else "") + " · Made by Z"),
              "/* SHELL_STYLE */": STYLE.read_text(encoding="utf-8")}
    if model_only:
        values["<!-- PAGE_HEADER -->"] = render_header(title)
        facts = model_facts(project["parts"])
        values["<!-- MODEL_FACTS -->"] = facts
        values["<!-- FACTS_TOGGLE -->"] = (
            '<button id="facts-toggle" type="button" aria-expanded="false" aria-controls="model-facts">模型资料</button>'
            if facts else "")
        modules = {**CORE, "READER": "model-view.js"}
    else:
        note = project.get("wiringNote")
        values["<!-- WIRING_NOTE -->"] = f'<p class="bench-wiring-note">{escape(note)}</p>' if note else ""
        values["<!-- HARDWARE_TABLE -->"] = render_hardware_table(project["hardwareList"])
        values["<!-- PAGE_HEADER -->"] = render_header(title, navigation=navigation)
        for slot in ("HEAD", "SECTION", "SCRIPT"):
            values["<!-- ADD_" + slot + " -->"] = additions.get(slot, "")
        if "flash" in project:
            config = project["flash"]
            values["<!-- RUN_PANEL -->"] = (ASSETS / "flash-panel.html").read_text(encoding="utf-8").replace(
                "__TARGET__", escape(config["target"])).replace("__USB__", escape(config["usb"]))
            values["<!-- FLASH_SCRIPT -->"] = "<script>/* ESP_LOADER */</script><script>/* FLASH_UI */</script>"
        else:
            values["<!-- RUN_PANEL -->"] = '<section id="run" class="read" hidden><h2 id="method"></h2><ol id="steps"></ol><h3>实物验证</h3><div id="checks"></div></section>'
            values["<!-- FLASH_SCRIPT -->"] = ""
        template = template.replace("<!-- FLASH_SCRIPT -->", values.pop("<!-- FLASH_SCRIPT -->"))
        modules = dict(WORKBENCH)
        if "flash" in project:
            modules.update(ESP_LOADER="esp-loader.min.js", FLASH_UI="flash-ui.js")
    paths = {**{key: ASSETS / name for key, name in modules.items()}, "ASSEMBLY_FACTORY": models}
    for key, path in paths.items():
        tag = "<script>/* " + key + " */</script>"
        attrs = ' id="bench-model-factory"' if key == "ASSEMBLY_FACTORY" else ""
        if local_to is not None:
            rel = Path(os.path.relpath(path, local_to)).as_posix()
            values[tag] = '<script' + attrs + ' src="' + quote(rel, safe="/.") + '"></script>'
        else:
            code = path.read_text(encoding="utf-8-sig")
            values[tag] = "<script" + attrs + ">" + inline_script(code) + "</script>"
    if any(template.count(key) != 1 for key in values):
        raise ValueError("invalid HTML template")
    pattern = re.compile("|".join(re.escape(key) for key in values))
    return pattern.sub(lambda m: values[m.group()], template)


def resume_command(args, manifest, models, output, from_release):
    command = [sys.executable, "-B", str(Path(__file__).resolve()), str(manifest)]
    if models:
        command.append(str(models))
    command.extend(["--output", str(output)])
    if from_release:
        command.append("--from-release")
    for option in ("platformio", "environment"):
        if getattr(args, option):
            command.extend(["--" + option, getattr(args, option)])
    if args.require_firmware:
        command.append("--require-firmware")
    if args.browser:
        command.extend(["--browser", args.browser])
    if args.native_build:
        command.extend(["--native-build", *args.native_build])
    if os.name == "nt":
        return "& " + " ".join("'" + arg.replace("'", "''") + "'" for arg in command)
    return shlex.join(command)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="project JSON with title and parts")
    parser.add_argument("models", nargs="?", type=Path, help="local JS defining makeAssembly or makeModel for a 3D page")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--platformio", help="PlatformIO executable for a new ESP build")
    parser.add_argument("--environment", help="selected platformio.ini environment")
    parser.add_argument("--browser", help="installed Chromium or Chrome for the final firmware check")
    parser.add_argument("--from-release", action="store_true", help="resume with a checked build of the same sources")
    delivery = parser.add_mutually_exclusive_group()
    delivery.add_argument("--require-firmware", action="store_true", help="this request is for a complete device firmware build")
    delivery.add_argument("--wiring-preview", action="store_true", help="only for an explicitly requested wiring-only preview")
    parser.add_argument("--native-build", nargs=argparse.REMAINDER, metavar="ARG",
                        help="run the project's native build command (place this option last)")
    args = parser.parse_args()
    manifest, dest = args.manifest.resolve(), args.output.resolve()
    models = args.models.resolve() if args.models else None
    complete = args.require_firmware
    from_release = args.from_release
    stage = "项目核对"
    try:
        raw = json.loads(manifest.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise ValueError("项目清单须为 JSON 对象")
        if from_release:
            previous = raw.get("flash") or {}
            if not isinstance(previous, dict) or not previous or args.wiring_preview:
                raise ValueError("--from-release 需要本项目的固件发布清单。")
            origin = previous.get("sourceManifest")
            if origin is None and (manifest.parent / "experiment.json").is_file():
                origin = "experiment.json"  # Pre-0.2.19 releases lack a source-manifest link.
            if origin:
                manifest = local_file(manifest.parent, origin)
                raw = json.loads(manifest.read_text(encoding="utf-8-sig"))
            old_inputs = previous.get("buildInputs") or {}
            if (not args.environment and isinstance(old_inputs, dict) and old_inputs.get("kind") == "platformio"
                    and previous.get("manifestSha256") == file_hash(manifest)):
                args.environment = previous.get("environmentOverride")
        files = index_records(raw.get("files", []), "path", "files")
        has_config = any(Path(name).name.lower() == "platformio.ini" for name in files)
        complete = (args.require_firmware or from_release or args.native_build is not None or requires_firmware(raw)) and not args.wiring_preview
        if args.require_firmware and view_for(raw) != "experiment":
            raise ValueError("制作完整固件实验请使用 view=experiment，并列出本次项目的源码和构建配置。")
        if args.native_build is not None and (not args.native_build or args.wiring_preview):
            raise ValueError("--native-build 需要本项目的原生编译命令。")
        # Espressif/PlatformIO resolves headers, library versions, scripts, environment and partitions.
        # Re-enter the real build on resume instead of trying to infer that closure from the page's file list.
        from_release = False
        if complete and not has_config and not args.native_build:
            raise ValueError("请将本项目的原生编译命令放在 --native-build 后，或在 files 列出当前 platformio.ini。")
        project, sources = prepare(manifest, models, for_firmware_build=complete)
        if dest.suffix.lower() not in (".html", ".htm") or dest in sources | {manifest, models} or ASSETS in dest.parents:
            raise ValueError("choose a separate output HTML in the experiment project")
        if complete and not project.get("flash"):
            stage = "固件构建"
            if args.native_build:
                manifest = build_native_release(manifest, project, args.native_build)
            else:
                manifest = build_release(manifest, project, platformio=args.platformio, environment=args.environment)
            from_release = True
            project, _ = prepare(manifest, models)
        elif complete:
            from_release = True
        stage = "生成实验页"
        html = render_workbench(project, models, wiring_preview=args.wiring_preview)
        dest.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                             dir=dest.parent, suffix=".html", delete=False) as f:
                temp = Path(f.name)
                f.write(html)
            if complete:
                stage = "烧录页面验收"
                checker = Path(__file__).with_name("check_workbench.py")
                with tempfile.TemporaryDirectory(prefix="bench-flash-check-") as capture:
                    command = [sys.executable, "-B", str(checker), str(temp), "--view", "experiment",
                               "--require-firmware", "--hardware-manifest", str(manifest), "--capture", capture]
                    if args.browser:
                        command.extend(["--browser", args.browser])
                    verified = subprocess.run(command, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                                              env=dict(os.environ, PYTHONIOENCODING="utf-8"))
                    if verified.returncode:
                        raise ValueError(verified.stderr.strip() or f"验收程序退出码 {verified.returncode}")
                verify_snapshot(manifest.parent, project["flash"], project["files"])
            stage = "保存实验页"
            os.replace(temp, dest)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        print(f"{dest} | {view_for(project)}")
        if complete:
            print("固件和烧录入口已验收。构建清单", manifest)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"{stage}未完成 · {exc}", file=sys.stderr)
        if complete:
            print("修正后继续运行以下命令。", file=sys.stderr)
            print(resume_command(args, manifest, models, dest, from_release), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

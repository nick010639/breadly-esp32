"""Check experiment wiring and teaching links, and optionally bundle the actual sources."""
import argparse
import base64
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path, PureWindowsPath

from hardware_review import EXAMPLE, MATERIAL_RECEIPTS, check_project_materials, model_match
from i2c_wiring import check_source_constants
from build_inputs import verify_snapshot
from firmware_delivery import check_firmware, esp_target
from model_evidence import check_model_evidence
from page_shell import render_hardware_table
from prototype import check_dimensions, prepare_prototype


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text_value(value, context):
    require(isinstance(value, str) and value.strip(), f"{context}: expected text")
    return value


def records(value, context):
    require(isinstance(value, list) and all(isinstance(item, dict) for item in value),
            f"{context}: expected a list of objects")
    return value


def strings(value, context):
    require(isinstance(value, list), f"{context}: expected a list")
    return [text_value(item, context) for item in value]


def index_records(items, key, context):
    index = {}
    for item in records(items, context):
        identifier = text_value(item.get(key), f"{context}.{key}")
        require(identifier not in index, f"{context}: duplicate {key} {identifier!r}")
        index[identifier] = item
    return index


def check_wiring(data):
    parts = index_records(data.get("parts"), "id", "parts")
    require(parts, "parts: list at least one component")
    pins = {}
    for part_id, part in parts.items():
        text_value(part.get("name"), f"{part_id}.name")
        labels = strings(part.get("pins"), f"{part_id}.pins")
        require(len(set(labels)) == len(labels), f"{part_id}: duplicate pin label")
        pins[part_id] = set(labels)

    wires = index_records(data.get("wires"), "id", "wires")
    for wire_id, wire in wires.items():
        text_value(wire.get("name"), f"{wire_id}.name")
        status = wire.get("status")
        require(status in ("confirmed", "pending"), f"{wire_id}: unknown connection status")
        if status == "pending":
            text_value(wire.get("note"), f"{wire_id}.note")
        for end in ("from", "to"):
            require(end in wire, f"{wire_id}: missing {end}")
            endpoint = wire[end]
            if endpoint is None and status == "pending":
                continue
            pair = strings(endpoint, f"{wire_id}.{end}")
            require(len(pair) == 2 and pair[0] in pins and pair[1] in pins[pair[0]],
                    f"{wire_id}.{end}: unknown endpoint {endpoint!r}")
        require(wire["from"] != wire["to"], f"{wire_id}: two distinct endpoints are needed")
    return wires


def attach_sources(data, root, wires, private_files):
    files = index_records(data.setdefault("files", []), "path", "files")
    sources = set()
    for name, entry in files.items():
        text_value(entry.get("role"), f"{name}.role")
        relative = Path(name)
        require(not relative.is_absolute() and not PureWindowsPath(name).anchor
                and "\\" not in name and ".." not in relative.parts,
                f"{name}: use a project-relative path with forward slashes")
        path = (root / relative).resolve()
        require(root in path.parents and path.is_file(), f"{name}: missing project source")
        require(path not in private_files, f"{name}: 实物核对附件和用户回复不能作为公开源码")
        require(path not in sources, f"{name}: duplicate source path")
        sources.add(path)
        for related in strings(entry.get("related", []), f"{name}.related"):
            require(related in files, f"{name}: unknown related file {related!r}")

        raw = path.read_bytes()
        try:
            source = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError as exc:
            raise ValueError(f"{name}: source must be UTF-8 text") from exc
        entry["text"] = source
        if re.search(r"""(?ix)(?:\b(?:wifi_?pass(?:word)?|api_?key|access_?token|client_?secret|password)\s*(?:=|\s)\s*["'][^"'\n]{4,}["']|WiFi\.begin\s*\(\s*"[^"]+"\s*,\s*"[^"]+"|-----BEGIN\ (?:RSA\ |EC\ )?PRIVATE\ KEY-----)""", source):
            raise ValueError(f"{name} · 源码疑似含明文凭据，请改用本机配网或运行时配置，禁止把凭据打入网页和固件")
        entry["sha256"] = hashlib.sha256(raw).hexdigest()
        lines = source.split("\n")
        for stop in records(entry.get("stops", []), f"{name}.stops"):
            fragment = text_value(stop.get("find"), f"{name}.find")
            text_value(stop.get("note"), f"{name}.note")
            require("\n" not in fragment and "\r" not in fragment, f"{name}: find must be one line")
            matches = [i for i, line in enumerate(lines, 1) if fragment in line]
            require(len(matches) == 1, f"{name}: {fragment!r} matches {len(matches)} lines")
            if "wire" in stop:
                wire_id = text_value(stop["wire"], f"{name}.wire")
                require(wire_id in wires, f"{name}: unknown wire {wire_id!r}")
            stop["line"] = matches[0]
    return sources


def view_for(data):
    if "view" in data:
        require(data["view"] in ("model", "experiment", "hardware"), "view: choose model, experiment or hardware")
        return data["view"]
    standalone = (len(data.get("parts") or []) == 1 and not data.get("breadboards") and not data.get("wires") and
                  not data.get("files") and not data.get("run") and not data.get("checks")
                  and "flash" not in data and not data.get("i2cBuses"))
    return "model" if standalone else "experiment"


def check_hardware_list(data):
    require(set(data) <= {"view", "title", "shortTitle", "hardwareList"} and data.get("view") == "hardware",
            "独立采购清单仅接受项目名和 hardwareList。实物搭建请使用 experiment。")
    text_value(data.get("title"), "title")
    if "shortTitle" in data:
        text_value(data["shortTitle"], "shortTitle")
    render_hardware_table(data.get("hardwareList"))


def check_build_sources(config, files):
    # Match the snapshot recorded by the build, never stamp the current sources during packaging.
    hashes = config.get("sourceHashes", {})
    if not isinstance(hashes, dict):
        raise ValueError("flash.sourceHashes 须记录实际编译时的项目源码摘要")
    indexed = {f["path"]: f["sha256"] for f in files}
    for path in indexed:
        source = Path(path)
        if (source.suffix.lower() in {".ino", ".c", ".cc", ".cpp", ".h", ".hpp", ".s", ".rs"} or
                source.name in {"platformio.ini", "sdkconfig", "CMakeLists.txt"}):
            require(path in hashes, f"{path}: 缺少本次编译记录中的源码 SHA-256")
    for path, digest in hashes.items():
        require(path in indexed and digest == indexed[path], f"{path}: 编译记录与页面源码不一致，请重新编译或选对构建记录")


def prepare(manifest, model_path=None, *, for_model_review=False, for_firmware_build=False):
    manifest = Path(manifest).resolve()
    data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    require(isinstance(data, dict), "experiment: expected an object")
    text_value(data.get("title"), "title")
    if "shortTitle" in data:
        text_value(data["shortTitle"], "shortTitle")
    data["view"] = view_for(data)
    if for_firmware_build and data["view"] == "experiment":
        data.pop("flash", None)  # A fresh build takes its target and images from this project.
    require(data.get("delivery", "complete") in ("complete", "wiring-preview"), "delivery 须为 complete 或 wiring-preview")
    if data["view"] == "hardware":
        check_hardware_list(data)
        return data, set()
    records(data.get("parts"), "parts")
    require("hardwareVerification" not in data, "不能把旧 HTML 的核对标记当作本次实物资料")
    if data["view"] == "model":
        require("flash" not in data and not any(data.get(k) for k in ("wires", "breadboards", "files", "run", "checks", "i2cBuses")),
                "a project with wiring, firmware or running instructions needs view=experiment")
        for part in data["parts"]:
            part.setdefault("pins", [])
    else:
        text_value(data.get("goal"), "goal")
    data.setdefault("wires", [])
    check_wiring(data)
    receipt, private_files = check_project_materials(data, manifest)
    private_review = manifest.parent / data.get("hardwareReview", "hardware-review.json")
    match_file = manifest.parent / "model-review.json"
    if not for_model_review and receipt["kind"] in MATERIAL_RECEIPTS and (model_path is not None or match_file.is_file()):
        source = Path(model_path) if model_path else None
        parts = [p["id"] for p in data["parts"] if "onboard" not in p]
        receipt["modelMatch"], extra_private = model_match(manifest, private_review, source, parts)
        private_files.update(extra_private)
    if model_path is not None:
        require(Path(model_path).resolve() not in private_files | {manifest}, "模型脚本不能引用私有实物核对资料")
    data.pop("hardwareReview", None)
    data["hardwareVerification"] = receipt
    if data["view"] == "experiment":
        prepare_prototype(data)
    else:
        check_dimensions(data["parts"])
    wires = check_wiring(data)
    check_model_evidence(data["parts"], data["wires"])
    run = data.get("run")
    if run is not None:
        require(isinstance(run, dict), "run: expected an object")
        text_value(run.get("method"), "run.method")
        require(strings(run.get("steps"), "run.steps"), "run.steps: provide at least one step")
        require(run.get("kind") in (None, "firmware", "script", "host", "circuit"), "run.kind: unknown execution method")
    checks = records(data.setdefault("checks", []), "checks")
    if "electrical" in data:
        require(run and checks, "新实验须给出上手步骤、实物操作与预期结果")
        for check in checks:
            text_value(check.get("ifFailed"), "请逐项说明失败时先检查什么（ifFailed）")
    for check in checks:
        for key in ("action", "expect"):
            text_value(check.get(key), f"checks.{key}")
    sources = attach_sources(data, manifest.parent, wires, private_files | {manifest}) | private_files
    if data["view"] == "experiment":
        if "electrical" in data and data.get("delivery") != "wiring-preview":
            require(data["files"], "完整 ESP32 实验需要本次实际源码，与接线和自检一起验收")
        check_source_constants(data)
    if "flash" in data:
        config = data["flash"]
        require(isinstance(config, dict), "flash: expected an object")
        for key in ("target", "usb", "chip"):
            text_value(config.get(key), "flash." + key)
        config["chip"] = esp_target(config["chip"])
        check_build_sources(config, data["files"])
        verify_snapshot(manifest.parent, config, data["files"])
        capacity = config.get("flashBytes")
        require(type(capacity) is int and capacity > 0, "flash.flashBytes: expected capacity in bytes")
        previous_end = 0
        for image in records(config.get("images", []), "flash.images"):
            path = (manifest.parent / text_value(image.get("path"), "flash image path")).resolve()
            require(manifest.parent in path.parents and path.is_file(), f"missing local firmware: {path.name}")
            require(path not in private_files and path != manifest, f"{path.name}: 实物核对资料不能用作固件")
            raw = path.read_bytes()
            offset = image.get("offset")
            require(type(offset) is int and offset >= previous_end and offset % 4096 == 0
                    and raw and offset + len(raw) <= capacity, "invalid or overlapping flash images")
            require(hashlib.sha256(raw).hexdigest() == image.get("sha256"), f"firmware hash mismatch: {path.name}")
            previous_end = offset + len(raw)
            image["bytes"] = base64.b64encode(raw).decode("ascii")
            sources.add(path)
        check_firmware(config.get("images"), config["chip"], capacity, config.get("partitionTableOffset", 0x8000))
    return data, sources


def check_review_receipt(project, manifest=None):
    if view_for(project) == "hardware":
        check_hardware_list(project)
        if manifest is not None and project != prepare(manifest)[0]:
            raise ValueError("成品采购清单与本项目不一致。")
        return
    receipt = project.get("hardwareVerification")
    require(isinstance(receipt, dict), "缺少本次实物清单的核对记录")
    kind = receipt.get("kind")
    if kind == "bundled-example":
        reference, _ = prepare(EXAMPLE)
        # Git checkouts may have CRLF while the downloadable example has LF.
        delivered = {entry["path"]: entry for entry in project.get("files", [])}
        for entry in reference["files"]:
            source = entry["text"]
            known = {hashlib.sha256(src.encode("utf-8")).hexdigest() for src in (source, source.replace("\n", "\r\n"))}
            stored = delivered.get(entry["path"], {}).get("sha256")
            if stored in known:
                entry["sha256"] = stored
        require(project == reference, "随包案例的核验状态不能用于其他实验")
    elif kind == "catalog":
        require(view_for(project) == "model" and project.get("hardwareScope") == "catalog"
                and not any(project.get(k) for k in ("breadboards", "wires", "files", "run", "checks", "flash")),
                "公开型号展示不能用作实物实验核验")
    else:
        code = receipt.get("fingerprint")
        if kind == "attachments-reviewed":
            raise ValueError("旧记录只核对了附件。请从本次用户消息补记实际选用的款式，再重新生成。")
        require(kind in MATERIAL_RECEIPTS and isinstance(code, str) and len(code) == 64
                and all(c in "0123456789abcdef" for c in code), "缺少本次零件资料的核对记录")
    if manifest is not None:
        expected, _ = prepare(manifest)
        for field in ("view", "delivery", "firmwareBuild", "title", "shortTitle", "goal", "hardwareVerification", "parts", "breadboards",
                      "carrierProfiles", "standardAccessories", "wires", "i2cBuses", "electrical", "wiringNote", "hardwareList", "files", "run", "checks", "flash"):
            require(project.get(field) == expected.get(field), f"成品 HTML 的 {field} 与当前项目不一致，请重新生成。")


def write_bundle(data, destination):
    # Valid JSON that can also be embedded in a script[type=application/json] element.
    payload = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).replace("<", r"\u003c")
    destination.parent.mkdir(parents=True, exist_ok=True)
    pending = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                         dir=destination.parent, delete=False) as stream:
            pending = Path(stream.name)
            stream.write(payload + "\n")
        os.replace(pending, destination)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, help="write validated project data to this JSON file")
    args = parser.parse_args()
    try:
        manifest = args.manifest.resolve()
        data, sources = prepare(manifest)
        if args.output:
            destination = args.output.resolve()
            require(destination != manifest and destination not in sources,
                    "--output must differ from the manifest and all source files")
            write_bundle(data, destination)
        if data["view"] == "hardware":
            print(f"Hardware list | {len(data['hardwareList'])} items")
        else:
            stop_count = sum(len(entry.get("stops", [])) for entry in data["files"])
            print(f"Parts {len(data['parts'])} | Wires {len(data['wires'])} | "
                  f"Source files {len(data['files'])} | Teaching links {stop_count}")
    except (OSError, ValueError, RecursionError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

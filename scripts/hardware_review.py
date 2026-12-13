"""Check current component references and the terminals used by this design."""
import argparse
import hashlib
import json
import math
import os
import re
import tempfile
import unicodedata
from functools import lru_cache
from itertools import zip_longest
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit

from prototype import STANDARD_CARRIERS, board_layout
from firmware_delivery import esp_target


EXAMPLE = Path(__file__).resolve().parents[1] / "assets/pico-button/experiment.json"
EXAMPLE_SHA256 = "96a33a89023bc16bf09d0679ad5ad257afe05412cb207d6add6706e6f31464db"
PHOTO_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".avif", ".tif", ".tiff", ".bmp", ".pdf"}
MATERIAL_RECEIPTS = ("user-selected", "owner-confirmed")
STANDARD_ACCESSORIES = {"bench-psu", "dupont", "usb-cable"}


def digest(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def local_file(root, name):
    if not isinstance(name, str) or not name.strip() or PureWindowsPath(name).anchor:
        raise ValueError("请提供项目内的资料文件")
    path = (root / name).resolve()
    if root not in path.parents or not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"找不到有效的项目内资料 {name}")
    return path


def source_ref(value, root, hashes, *, photo=False):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("待提供")
    url = urlsplit(value)
    if not photo and url.scheme in {"http", "https"} and url.hostname and not url.username and not url.password:
        return value
    path = local_file(root, value)
    if photo and path.suffix.lower() not in PHOTO_TYPES:
        raise ValueError("参考附件应为照片、商品图、引脚图或 PDF")
    if photo:
        with path.open("rb") as stream:
            head = stream.read(32)
        if not (head.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"%PDF-", b"II*\x00", b"MM\x00*", b"BM"))
                or head[:4] == b"RIFF" and head[8:12] == b"WEBP" or head[4:8] == b"ftyp"):
            raise ValueError("参考附件的文件内容与图片或 PDF 格式不符")
    if path not in hashes:
        checksum = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(chunk)
        hashes[path] = checksum.hexdigest()
    return hashes[path]


def pin_rows(value):
    if not isinstance(value, list) or not value:
        return None
    if any(not isinstance(row, list) or not row or
           any(not isinstance(pin, str) or not pin.strip() for pin in row) for row in value):
        return None
    return [[pin.strip() for pin in row] for row in value]


def terminal_rows(item):
    """Combine complementary labels in the same view. Keep same-variant conflicts for the wiring check."""
    front = pin_rows(item.get("photoRows"))
    diagram = pin_rows(item.get("diagramRows")) if item.get("diagramApplies", True) else None
    if not front or not diagram:
        return front or diagram or [], []
    rows = [row[:] for row in front]
    conflicts = []
    for i, (front_row, diagram_row) in enumerate(zip_longest(front, diagram, fillvalue=())):
        for j, (primary, other) in enumerate(zip_longest(front_row, diagram_row)):
            if primary is None or other is None:
                conflicts.append((i, j, primary or "无此位置", other or "无此位置"))
            elif primary == "?":
                rows[i][j] = other
            elif other != "?" and primary.replace(" ", "").casefold() != other.replace(" ", "").casefold():
                conflicts.append((i, j, primary, other))
    return rows, conflicts


def specified_accessory(item):
    return isinstance(item, dict) and (item.get("custom") is True or any(
        item.get(field) for field in ("photos", "photoRows", "diagramRows", "pinout", "circuit")))


def project_scope(review_file):
    return digest(["hardware-project-v1", os.path.normcase(str(review_file.resolve()))])


def normal(value):
    return unicodedata.normalize("NFKC", value).casefold().strip()


def undecided(words):
    return re.search(r"[?？]|[吗嘛么]|能否|可否|是否|行不行|能不能|可以不|可不可以|好不好|需要不|能用|合适不|还是|怎么|哪种|哪款|想问|咨询|试问|"
                     r"没|不是|不对|不用|不选|不要|不确定|不想|不打算|不准备|不再|不采用|不买|不适合|不一定|不清楚|不知道|别[用选买]|选错|未定|未确认|未决定|待定|还在选|暂缓|再说|先等|等我|如果|可能|考虑|"
                     r"\b(?:can|could|should|would|may|might|how|which|or)\b|"
                     r"换成.{0,3}(另一|别)|换.{0,3}(一款|一个|别的)|\b(no|not|unsure|maybe|if|wait|different|instead)\b|n['’]t\b",
                     words.replace("没错", "正确"))


def positive_choice(choice, variant):
    reply = choice.get("userReply")
    question = choice.get("actualPartsQuestion", "")
    if not isinstance(reply, str) or not isinstance(question, str) or not reply.strip():
        return False
    # A mixed answer can bind only a verbatim, variant-specific clause.
    clause = choice.get("partReply", reply)
    if not isinstance(clause, str) or not clause.strip() or clause not in reply:
        return False
    answer, asked = normal(clause), normal(question)
    fragment = clause != reply
    boundaries = r"[,，。.!！;；\n]"
    if fragment and not re.search(r"(?:^|" + boundaries + r")\s*" +
            re.escape(answer.strip(" .!,;。！；")) + r"\s*(?:$|" + boundaries + ")", normal(reply)):
        return False
    names = [normal(variant)]
    url = choice.get("productUrl")
    if isinstance(url, str):
        parsed = urlsplit(url)
        if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password:
            names.append(normal(url))
    pattern = r"(?<![a-z0-9_-])(?:" + "|".join(re.escape(name) for name in names) + r")(?![a-z0-9_-])"
    named = bool(re.search(pattern, answer))
    if fragment and not named:
        return False
    words = answer.replace("没错", "正确")
    for name in names:
        words = words.replace(name, " sku ")
    # A short excerpt cannot revive a superseded board. Voice input often
    # lacks punctuation. Only bind an unambiguous choice for the current part.
    full = normal(reply)
    for name in names:
        full = full.replace(name, " sku ")
    if fragment:
        for sentence in re.split(boundaries, full):
            if re.search(r"\bsku\b", sentence) and undecided(sentence):
                return False
    history = r"(?:之前|原来|上次|以前|曾经|上一版|之前的|曾用|previously|used to)"
    replacement = r"(?:改成|改用|换成|换用|换了|换掉|改选|不再用|不准备用|先不用|不要了|取消|instead)"
    if re.search(history + r"(?:(?!" + replacement + r")[^,，。;；])*?\bsku\b", full):
        return False
    if re.search(r"\bsku\b(?:[^,，。;；\n]*?|[\s,，。;；]*(?:我|这次|现在|后来|决定|打算|已经|就|再|要|想)*)"
                 + replacement, full):
        return False
    if undecided(re.sub(r"[,， ]*不要别的[。!！ ]*$", "", words)):
        return False
    if named:
        return ((not fragment and answer.strip(" 。.!！") in names) or bool(re.search(
            r"用|选|改成\s*sku|换成\s*sku|手[里上]|实物|实际|我的.{0,12}是|我买|买的|就这|(?:就是|是)\s*sku|确定|确认|"
            r"\b(use|using|chose|choose|have|bought|own)\b", words)))
    if (not re.search(r"\w", answer) or re.search(r"喜欢|玩法|采购建议|外观效果|还是|哪[一款块个]|\bor\b|do you like", asked)
            or not re.search(pattern, asked) or not re.search(
            r"实物|实际|手[头里上]|用的|采用|选用|就是|选的是|你买|你有|\b(using|have|own|selected)\b", asked)):
        return False
    return bool(re.fullmatch(r"(?:是的?|对的?|没错|可以|确定|确认|好[的啊]?|嗯|就?用这[个块款套些]|就是这[个块款套些]|"
                             r"就?按这[个块款套些]做|这[个块款套些]是我的|yes|yep|correct|confirmed|that's (?:it|right)|[\s，,。.!！])+",
                             answer))


def user_selected(item, refs):
    choice = item.get("selection")
    variant = item.get("variant")
    if (not isinstance(choice, dict) or not isinstance(variant, str) or not variant.strip()
            or choice.get("variant") != variant or item.get("status") in
            ("proposed", "candidate", "recommended", "rejected", "declined", "pending", "replaced")):
        return False
    if choice.get("source") == "user-attachment":
        return any(key.startswith("photo") and stamp == choice.get("photoSha256") for key, stamp in refs.items())
    return choice.get("source") == "user-choice" and positive_choice(choice, variant)


def inspect_materials(review_file, active_ids=None, *, evidence_out=None):
    raw = json.loads(review_file.read_text(encoding="utf-8-sig"))
    items = raw.get("items") if isinstance(raw, dict) else None
    if not isinstance(items, dict) or not items:
        raise ValueError("尚无本次零件记录。先给硬件方案，等待用户确定所用款式。")
    errors, evidence, hashes, selected = [], {}, {}, set()
    for key, item in items.items():
        if key in STANDARD_ACCESSORIES and not specified_accessory(item):
            continue
        # Keep other supplied attachments private and fingerprinted without blocking this design.
        missing = errors if active_ids is None or key in active_ids else []
        if not isinstance(item, dict):
            missing.append(f"{key} · 缺少零件资料")
            continue
        if not isinstance(item.get("variant"), str) or not item["variant"].strip():
            missing.append(f"{key} · 记录图片上的板型或外观特征")
        refs = {}
        photos = item.get("photos")
        if not isinstance(photos, list) or not photos:
            missing.append(f"{key} · 记录中没有本次参考图片")
        else:
            for i, photo in enumerate(photos):
                try:
                    refs[f"photo{i+1}"] = source_ref(photo, review_file.parent, hashes, photo=True)
                except ValueError as exc:
                    missing.append(f"{key} · 参考图片 {i+1}：{exc}")
        for field, label in (("dimensions", "尺寸资料"), ("pinout", "针位资料"), ("circuit", "电路资料")):
            if field not in item or (field == "pinout" and item.get("diagramApplies") is False):
                continue
            try:
                refs[field] = source_ref(item.get(field), review_file.parent, hashes)
            except ValueError as exc:
                missing.append(f"{key} · {label}：{exc}")
        for field in ("photoRows", "diagramRows"):
            if field in item and not pin_rows(item[field]):
                missing.append(f"{key} · {field} 应按物理顺序记录，未标注的位置写 ?")
        if "diagramApplies" in item and type(item["diagramApplies"]) is not bool:
            missing.append(f"{key} · diagramApplies 应为 true 或 false")
        rows, _ = terminal_rows(item)
        if rows and (not isinstance(item.get("orientation"), str) or not item["orientation"].strip()):
            missing.append(f"{key} · 请按图片记录观察面和读针方向")
        if "sizeMm" in item:
            size = item["sizeMm"]
            if not isinstance(size, list) or len(size) != 3 or not all(
                    type(n) in (int, float) and math.isfinite(n) and n > 0 for n in size):
                missing.append(f"{key} · 主体尺寸须为三个正数 [X, Z, 高度]，单位毫米")
        aliases = item.get("aliases", {})
        if not isinstance(aliases, dict) or any(not alias.strip() or not isinstance(target, str)
                                               or not target.strip() or target == "?"
                                               for alias, target in aliases.items()):
            missing.append(f"{key} · 端子别名须指向可辨识的标注")
        choice = item.get("selection") or {}
        original = dict(item)
        if isinstance(choice, dict) and choice.get("source") == "confirmed-batch":
            original.pop("selection", None)
        elif isinstance(choice, dict) and "project" in choice:
            original["selection"] = {k: v for k, v in choice.items() if k != "project"}
        evidence[key] = [original, refs]
        if evidence_out is not None:
            evidence_out[key] = refs
        if not isinstance(choice, dict) or choice.get("project") != project_scope(review_file):
            continue
        old = raw.get("confirmation") or {}
        photos = sorted({value for field, value in refs.items() if field.startswith("photo")})
        migrated = (choice.get("source") == "confirmed-batch" and item.get("status") == "owned"
                    and choice.get("variant") == item.get("variant") and bool(photos) and choice.get("photos") == photos
                    and isinstance(old, dict) and old.get("decision") == "approved" and approved_batch(old.get("userReply"))
                    and old.get("fingerprint")
                    and choice.get("batch") == old.get("fingerprint"))
        if migrated or user_selected(item, refs):
            selected.add(key)
    return raw, digest(evidence), set(hashes) | {review_file}, selected, errors


def material_fingerprint(review_file, active_ids=None):
    """Retain the fingerprint API used by existing projects and their saved confirmations."""
    review, signature, files, _, errors = inspect_materials(review_file, active_ids)
    if errors:
        raise ValueError("\n".join(errors))
    return review, signature, files


def approved_batch(reply):
    if not isinstance(reply, str) or not reply.strip() or undecided(normal(reply)):
        return False
    answer = normal(reply).strip(" ,，.。!！")
    return bool(re.fullmatch(r"对[的]?|是[的]?|没错|确认|确定|yes|confirmed|approved", answer)
                or re.search(r"(?:按|用|选|就是)\s*(?:这|那|我手)[套批组些里头]|(?:这些|这批|零件|实物).{0,9}(?:一致|吻合|确定|确认|是我的)"
                             r"|\b(?:use these|these are (?:mine|my parts)|confirmed this set)\b", answer))


def record_selections(review_file, current=(), *, migrate=False):
    """Record only named current choices. Read-only checks never adopt imported decisions."""
    review_file = review_file.resolve()
    with review_file.with_suffix(".intake.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            if lock.tell() == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        before = review_file.read_bytes()
        refs = {}
        raw, signature, _, _, _ = inspect_materials(review_file, evidence_out=refs)
        scope = project_scope(review_file)
        decision = raw.get("confirmation") or {}
        if migrate:
            if (not isinstance(decision, dict) or decision.get("decision") != "approved"
                    or decision.get("fingerprint") != signature or not approved_batch(decision.get("userReply"))):
                raise ValueError("原整组确认与资料不符。先从该项目已有消息逐件补记实际选用。")
            current = [k for k, item in raw["items"].items() if k in refs and item.get("status") == "owned"]
        for key in current:
            item = raw["items"].get(key)
            if not isinstance(item, dict):
                raise ValueError("等待用户确定实际采用的零件：" + key)
            choice = item.get("selection") or {}
            if not isinstance(choice, dict) or choice.get("project") not in (None, scope):
                raise ValueError(key + " 的选用记录属于另一项目，请按本次消息登记该件。")
            if migrate and (not choice or choice.get("source") == "confirmed-batch"):
                photos = sorted({v for k, v in refs[key].items() if k.startswith("photo")})
                if not photos:
                    raise ValueError(key + " 缺少原项目已确认的实物参考图。")
                choice = dict(source="confirmed-batch", variant=item["variant"], photos=photos, batch=signature)
            elif not user_selected(item, refs.get(key, {})):
                raise ValueError("等待用户确定实际采用的零件：" + key)
            item["selection"] = dict(choice, project=scope)
        if not current:
            raise ValueError("请指定这条用户消息实际选定的零件。")
        if not migrate:
            raw["circuitRules"] = 1
        payload = json.dumps(raw, ensure_ascii=False, indent=2) + "\n"
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=review_file.parent, delete=False) as out:
            pending = Path(out.name)
            out.write(payload)
        try:
            if review_file.read_bytes() != before:
                raise ValueError("实物资料已变动，请按最新文件重试。")
            os.replace(pending, review_file)
        finally:
            pending.unlink(missing_ok=True)


def selection_receipt(review, fingerprint, selected, part_ids):
    items = review["items"]
    required = {key for key in part_ids if key not in STANDARD_ACCESSORIES
                or (isinstance(items.get(key), dict) and items[key].get("custom") is True)}
    if not required:
        raise ValueError("请列出硬件方案中的关键零件。")
    decision = review.get("confirmation")
    if isinstance(decision, dict) and decision.get("fingerprint") == fingerprint:
        if decision.get("decision") in ("rejected", "declined"):
            raise ValueError("这份资料已被用户指出不符，请先按本次更正更新资料。")
        reply = decision.get("userReply")
        owned = {key for key, item in review["items"].items() if isinstance(item, dict) and item.get("status") == "owned"}
        if (decision.get("decision") == "approved" and isinstance(reply, str) and reply.strip()
                and required.issubset(owned & selected)):
            return {"kind": "owner-confirmed", "fingerprint": fingerprint}
    pending = sorted(required - selected)
    if pending:
        raise ValueError("请先停在硬件方案，等待用户确定实际采用的零件：" + "、".join(pending))
    return {"kind": "user-selected", "fingerprint": fingerprint}


def check_project_materials(data, manifest):
    """Read the private evidence locally. Only the review fingerprint goes into the HTML."""
    if manifest == EXAMPLE:
        stamp = hashlib.sha256()
        for name in ("experiment.json", "models.js", "main.py"):
            stamp.update(EXAMPLE.with_name(name).read_bytes().replace(b"\r\n", b"\n"))
            stamp.update(b"\0")
        if stamp.hexdigest() != EXAMPLE_SHA256:
            raise ValueError("随包示范已改动。请将实物项目放入单独的目录，先核对自己的零件。")
        return {"kind": "bundled-example"}, set()
    scope = data.get("hardwareScope", "owned")
    if scope == "catalog":
        if data["view"] != "model" or any(data.get(k) for k in ("breadboards", "wires", "run", "checks", "files", "flash", "hardwareReview")):
            raise ValueError("公开型号展示只适用于独立外观页。实体实验须先核对用户的实物。")
        return {"kind": "catalog"}, set()
    if scope != "owned":
        raise ValueError("hardwareScope 须为 owned 或仅供公开型号展示的 catalog")
    name = data.get("hardwareReview", "hardware-review.json")
    try:
        review_file = local_file(manifest.parent, name)
    except ValueError as exc:
        raise ValueError("请先核对当前对话已提供的图片或具体款式。尚未选定时只给硬件方案，等待用户回复。" + str(exc)) from exc
    models = {part["id"]: part for part in data["parts"] if "onboard" not in part}
    selection = data.get("breadboards")
    boards = board_layout(None if selection == "auto" else selection, data.get("carrierProfiles", {})) if data["view"] == "experiment" else []
    custom_boards = [board for board in boards if board["profile"] not in STANDARD_CARRIERS]
    active_ids = set(models) | {board["id"] for board in custom_boards} | {"bench-psu", "dupont"}
    review, fingerprint, private_files, selected, errors = inspect_materials(review_file, active_ids)
    items = review["items"]
    needed = {}
    used = {key: set() for key in models}
    for wire in data.get("wires", []):
        for end in (wire["from"], wire["to"]):
            if end and end[0] in used:
                used[end[0]].add(end[1])
    for key, part in models.items():
        info = part.get("modelEvidence") or {}
        needed[key] = (info.get("variant"), info.get("sizeMm"), part.get("pins", []))
        if data["view"] == "model":
            used[key].update(info.get("verifiedPins", []))
    if data["view"] == "experiment":
        standard = data.get("standardAccessories", [])
        if not isinstance(standard, list) or any(not isinstance(k, str) or k not in STANDARD_ACCESSORIES for k in standard):
            raise ValueError("通用配件可列常规电源、USB 数据线和杜邦线")
        for board in custom_boards:
            spec = board["spec"]
            needed[board["id"]] = (spec["model"], spec["sizeMm"], [])
        used_outputs = set()
        for part in models.values():
            power = part.get("powerPins", {})
            if not isinstance(power, dict) or any(val not in ("5V", "3.3V", "GND") for val in power.values()):
                raise ValueError(f"{part['id']}：请核对 powerPins 中的实际供电端子及所接电源轨。")
            used[part["id"]].update(power)
            outputs = part.get("railOutputs", {})
            if not isinstance(outputs, dict) or not all(isinstance(v, str) for v in outputs.values()):
                raise ValueError("railOutputs 应从电压指向实际的开发板输出脚")
            used[part["id"]].update(outputs.values())
            used_outputs.update(power.values())
        from prototype import rail_origins
        used_outputs.difference_update(rail_origins(list(models.values())))
        if used_outputs and specified_accessory(items.get("bench-psu")):
            needed["bench-psu"] = (None, None, [])
        if (used_outputs or data.get("wires")) and specified_accessory(items.get("dupont")):
            needed["dupont"] = (None, None, [])
    receipt = selection_receipt(review, fingerprint, selected, needed)
    receipt["project"] = project_scope(review_file)
    if data["view"] == "experiment":
        electrical = data.get("electrical")
        if electrical is None:
            if "circuitRules" in review or not (manifest.parent / "model-review.json").is_file():
                raise ValueError("新实验请先按 references/electrical.md 填写 electrical，核对主控、电平和供电余量")
            receipt["legacyElectrical"] = True
        else:
            if not isinstance(electrical, dict) or not isinstance(electrical.get("controller"), str):
                raise ValueError("electrical.controller 须为实际的 ESP32 开发板编号")
            controller = electrical["controller"]
            if controller not in models or esp_target(items.get(controller, {}).get("chip")) != esp_target(electrical.get("chip")):
                raise ValueError("electrical 的主控或芯片与本次选定的 ESP32 开发板不一致")
            if any(key in data and not isinstance(data[key], dict) for key in ("firmwareBuild", "flash")):
                raise ValueError("firmwareBuild、flash 需要提供本项目构建记录")
            build_part = (data.get("firmwareBuild") or {}).get("part")
            if build_part and build_part != controller:
                raise ValueError("编译主控必须与 electrical.controller 一致")
            if "flash" in data and data["flash"].get("part") != controller:
                raise ValueError("烧录主控必须与 electrical.controller 一致")
    if errors:
        raise ValueError("\n".join(errors))
    problems = []
    for key, (variant, size, pins) in needed.items():
        item = items.get(key)
        if not item:
            problems.append(f"{key} · 尚无这件实物的资料")
            continue
        if variant is not None and variant != item["variant"]:
            problems.append(f"{key} · 项目板型与实物版本不符")
        if size is not None and "sizeMm" in item and size != item["sizeMm"]:
            problems.append(f"{key} · 模型主体尺寸与实物核对记录不符")
        rows, conflicts = terminal_rows(item)
        labels = {pin for row in rows for pin in row if pin != "?"}
        aliases = item.get("aliases", {})
        required_labels = {aliases.get(pin, pin) for pin in used.get(key, ())}
        if key == "bench-psu":
            recognised = {"5V": "5V", "+5V": "5V", "3.3V": "3.3V", "+3.3V": "3.3V",
                          "3V3": "3.3V", "GND": "GND", "0V": "GND", "V-": "GND"}
            outputs = {recognised[pin.upper().replace(" ", "")]: pin for pin in labels
                       if pin.upper().replace(" ", "") in recognised}
            outputs.update(item.get("aliases", {}))
            for net in sorted(used_outputs - outputs.keys()):
                problems.append(f"{key} · 按接线需要 {net}，请用实物输出资料核对对应端子及电压")
            selected = [outputs[net] for net in used_outputs if net in outputs]
            required_labels.update(selected)
            if len(set(selected)) != len(selected):
                problems.append(f"{key} · 同一电源端子不能同时承担两种不同电位")
        for i, j, primary, other in conflicts:
            if primary in required_labels or other in required_labels:
                problems.append(f"{key} · 第 {i+1} 排第 {j+1} 脚在本次同版资料中分别标为 {primary} 和 {other}")
                break
        for label in sorted(required_labels - labels):
            problems.append(f"{key} · 本次连接的 {label} 在参考图中还无法定位")
        info = models.get(key, {}).get("modelEvidence", {})
        disputed = {label for _, _, first, second in conflicts for label in (first, second)}
        if disputed and isinstance(info.get("verifiedPins"), list):
            info["verifiedPins"] = [pin for pin in info["verifiedPins"] if aliases.get(pin, pin) not in disputed]
        layout = info.get("pinRowsMm")
        if layout:
            if (not isinstance(layout, list) or len(layout) != len(rows)
                    or any(not isinstance(r, list) or len(r) != 5 or r[4] != len(labels_row)
                           or not all(type(n) in (int, float) and math.isfinite(n) for n in r)
                           for r, labels_row in zip(layout, rows))):
                problems.append(f"{key} · 模型排针与实物的行数或每行针数不同")
                continue
            positions = {}
            for (x, z, dx, dz, _), row in zip(layout, rows):
                for n, label in enumerate(row):
                    positions.setdefault(label, []).append([x + n * dx, z + n * dz])
            checked = {}
            for pin in pins:
                label = item.get("aliases", {}).get(pin, pin)
                if label in positions and label not in disputed and label != "?":
                    checked[pin] = positions[label]
            info["reviewedPinPositions"] = checked
    if "flash" in data:
        flash = data["flash"]
        if not isinstance(flash, dict):
            raise ValueError("flash 须说明目标板、芯片和容量。")
        target = esp_target(flash.get("chip"))
        part_id = flash.get("part")
        item = items.get(part_id, {}) if isinstance(part_id, str) and part_id in models else {}
        if not item.get("chip") or type(item.get("flashBytes")) is not int:
            problems.append("烧录目标须用 flash.part 指向已核对芯片及闪存容量的实物开发板")
        elif esp_target(item["chip"]) != target or flash.get("flashBytes") != item["flashBytes"]:
            problems.append("固件目标芯片或闪存容量与本次开发板资料不一致")
    if any(w.get("status") == "pending" for w in data.get("wires", [])):
        problems.append("还有待核对的接线，请先解决实物与资料间的疑点。")
    if problems:
        raise ValueError("\n".join(problems))
    return receipt, private_files


@lru_cache(maxsize=1)
def review_renderer_digest():
    assets = Path(__file__).resolve().parents[1] / "assets/physical-bench"
    scripts = [assets / name for name in ("three-lighting.js", "three-kit.min.js", "model-tools.js", "review-view.js")]
    scripts.append(Path(__file__).with_name("review_models.py"))
    return digest([hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for path in scripts])


def comparison_input(manifest, key, model_hash, photos, item, decision):
    view = decision.get("view")
    if not isinstance(view, dict) or view.get("photo") not in item["photos"]:
        raise ValueError(f"{key} · 旧文字记录缺少实物对照。请用已有照片设置 view，运行 review_models.py")
    crop = view.get("crop")
    if crop is not None and not (isinstance(crop, list) and len(crop) == 4 and
            all(type(n) is int and n >= 0 for n in crop) and crop[0] < crop[2] and crop[1] < crop[3]):
        raise ValueError(f"{key} · crop 采用正向照片的像素边界 [左,上,右,下]")
    if type(view.get("page", 1)) is not int or view.get("page", 1) < 1:
        raise ValueError(f"{key} · 页码从 1 开始")
    pose = view.get("camera", [0, 90, 0])
    if not (isinstance(pose, list) and len(pose) == 3 and
            all(type(n) in (int, float) and math.isfinite(n) for n in pose) and -90 <= pose[1] <= 90):
        raise ValueError(f"{key} · camera 须写方位、仰角和画面旋转角度")
    landmarks = view.get("landmarks")
    if not isinstance(landmarks, list) or not landmarks:
        raise ValueError(f"{key} · 先从照片选出能辨认这款零件的实体特征")
    names = set()
    for mark in landmarks:
        if not isinstance(mark, dict):
            raise ValueError(f"{key} · 无效的照片特征记录")
        name, xy = mark.get("mesh"), mark.get("xy")
        if (not isinstance(name, str) or not name.strip() or name in names or
                not isinstance(xy, list) or len(xy) != 2 or
                not all(type(n) in (float, int) and 0 <= n <= 1 for n in xy) or
                type(mark.get("plain", False)) is not bool or type(mark.get("color", False)) is not bool):
            raise ValueError(f"{key} · 指定不同的实体 mesh 和原图裁切内的归一化位置 xy")
        names.add(name)
    geometry = {field: manifest.get(field) for field in ("view", "parts", "breadboards", "wires")}
    return digest(["photo-model-v1", key, geometry, model_hash, photos, view, review_renderer_digest()])


def comparison_path(root, key, signature):
    return root / "model-views" / (hashlib.sha256(key.encode()).hexdigest()[:12] + "-" + signature[:20] + ".png")


def verified_comparison(path, signature, expected, key):
    if not path.is_file() or path.with_suffix(".draft.png").exists():
        raise ValueError(f"{key} · 缺少本次实物与最终模型的对照图，请运行 review_models.py")
    image_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    if expected != image_hash:
        raise ValueError(f"{key} · 请实际查看最新对照图；有差异先改模型，通过后登记 comparedSha256")
    from PIL import Image
    with Image.open(path) as picture:
        if picture.format != "PNG" or picture.size != (1120, 560) or picture.info.get("workbench-comparison") != signature:
            raise ValueError(f"{key} · 对照图与当前图片、模型或特征记录不符")
        picture.verify()
    return image_hash


def model_match(manifest, review_file, model_path, part_ids):
    """Bind the reviewed rendering to this project's photos, including a reused component."""
    record = local_file(manifest.parent, "model-review.json")
    match = json.loads(record.read_text(encoding="utf-8-sig"))
    if not isinstance(match, dict):
        raise ValueError("model-review.json 须包含本次零件与模型文件的比对记录")
    if model_path is None:
        model_path = local_file(manifest.parent, match.get("modelFile", "models.js"))
    model_hash = hashlib.sha256(model_path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    if match.get("modelSha256") != model_hash:
        raise ValueError("模型文件已变动，请将实际渲染与本次照片对照后更新 model-review.json")
    items = json.loads(review_file.read_text(encoding="utf-8-sig"))["items"]
    decisions = match.get("parts")
    if not isinstance(decisions, dict) or set(decisions) != set(part_ids):
        raise ValueError("按本次清单逐件记录新建或复用的比对结果")
    hashes, pictures = {}, {}
    project = json.loads(manifest.read_text(encoding="utf-8-sig"))
    private = {record}
    for key in part_ids:
        decision = decisions[key]
        if not isinstance(decision, dict) or decision.get("mode") not in ("rebuilt", "matched"):
            raise ValueError(f"{key} · 请按本次照片重建，或记录同版模型的比对结果")
        observed = decision.get("features")
        if not isinstance(observed, dict) or not all(isinstance(observed.get(k), str) and observed[k].strip()
                for k in ("outline", "connectors", "pins", "landmarks")):
            raise ValueError(f"{key} · 请记录照片可辨认的轮廓、接口朝向、排针和板面特征")
        photos = sorted({source_ref(p, review_file.parent, hashes, photo=True) for p in items[key]["photos"]})
        if photos != decision.get("photoSha256"):
            raise ValueError(f"{key} · 当前照片与模型比对记录不符，请用新资料重新核对")
        signature = comparison_input(project, key, model_hash, photos, items[key], decision)
        path = comparison_path(manifest.parent, key, signature)
        pictures[key] = verified_comparison(path, signature, decision.get("comparedSha256"), key)
        private.add(path)
    return {"model": model_hash, "review": digest(match), "visual": digest(pictures)}, private


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="开发前检查方案中的关键零件是否由用户实际选定。")
    parser.add_argument("review", type=Path)
    parser.add_argument("--parts", nargs="+", metavar="ID", help="本次方案里全部关键零件的 ID")
    record = parser.add_mutually_exclusive_group()
    record.add_argument("--record-current", nargs="+", metavar="ID", help="登记本次用户消息实际选定的零件")
    record.add_argument("--migrate-confirmed", action="store_true", help="在原项目内把仍匹配的旧整组确认转为逐件记录")
    args = parser.parse_args()
    try:
        if args.record_current or args.migrate_confirmed:
            record_selections(args.review, args.record_current, migrate=args.migrate_confirmed)
        review, signature, _, selected, _ = inspect_materials(args.review.resolve(), args.parts)
        proposed = args.parts if args.parts else review["items"]
        selection_receipt(review, signature, selected, proposed)
        print("本次关键零件已由用户选定。清单指纹 " + signature)
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + "\n")

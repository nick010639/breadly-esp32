"""Prepare a breadboard assembly and its jumpers from documented parts and supply pins."""
from collections import Counter
import math
import re
from urllib.parse import quote
from i2c_wiring import check_i2c
from model_evidence import GEOMETRY
from mounting import FIT_MM, PITCH, board_candidates, find_mounts, footprint, joined_depth
from circuit import check_electrical, check_inventory_parts


# Dimensions are the manufacturer's nominal body dimensions in mm. Each named
# bus is one continuous metal strip, independent of the other side and board.
def busboard(model, size, columns, groups, first_rail_column):
    # In the manufacturer's top view each group starts six pitches after the last.
    pitch = 2.54
    starts = [(first_rail_column - (columns + 1) / 2 + 6 * i) * pitch for i in range(groups)]
    return dict(model="BusBoard " + model, sizeMm=size, columns=columns, railSections=[groups],
                railStartX=starts, railZ=[row * pitch for row in (-9, -8, 8, 9)],
                source=f"https://www.busboard.com/documents/datasheets/BPS-DAT-({model})-Datasheet.pdf")


PROFILES = {
    "BB400": busboard("BB400", [84, 54.3, 8.5], 30, 5, 2),
    "BB830": busboard("BB830", [165.1, 54.6, 8.5], 63, 10, 3),
}
# Studio carriers use the dimensions on the supplied product cards. Keep the
# manufacturer's BB400/BB830 entries for projects that explicitly name them.
STANDARD_CARRIERS = {"STD400", "STD830"}
for key, model, size, columns, sections, first, join_pitches in (
    ("STD400", "400 孔面包板", [85, 55, 8.5], 30, [5], 2, 7),
    ("STD830", "830 孔面包板", [165, 56, 8.5], 63, [5, 5], 3, 8),
):
    profile = busboard(key, size, columns, sum(sections), first)
    profile.update(model=model, railSections=sections, continuousRailMarkings=True, joinEdgeMm=join_pitches*PITCH,
                   source="工作台面包板规格图；高度为展示近似")
    PROFILES[key] = profile
SUPPLY = "bench-psu"
OUTPUTS = ("5V", "3.3V", "GND")
RAIL = {"5V": "A+", "3.3V": "J+", "GND": "A-"}


def positive_sizes(value, length):
    return (isinstance(value, list) and len(value) == length and
            all(type(v) in (int, float) and math.isfinite(v) and v > 0 for v in value))


def check_dimensions(parts):
    by_id = {p["id"]: p for p in parts}
    for p in parts:
        if "onboard" in p:
            parent = by_id.get(p["onboard"])
            if not parent or parent is p or "onboard" in parent or p.get("powerPins"):
                raise ValueError(f"{p['id']}: identify the physical board that carries this device")
            continue
        evidence = p.get("modelEvidence") or {}
        if (not isinstance(evidence, dict) or not isinstance(evidence.get("geometry"), str)
                or evidence["geometry"] not in GEOMETRY
                or not positive_sizes(evidence.get("sizeMm"), 3)):
            raise ValueError(f"{p['id']}: record body sizeMm [X, Z, height] and its geometry confidence")


def seat_board_edges(layout):
    # Older layouts rounded the centre spacing to the hole grid. Join nearby edges and
    # mating rail-strip faces, keeping independently positioned boards and stagger intact.
    for axis, cross, size, cross_size in (("x", "z", 0, 1), ("z", "x", 1, 0)):
        ordered = sorted(((b[axis], b) for b in layout), key=lambda item: item[0])
        for i, (original, board) in enumerate(ordered):
            width = board["spec"]["sizeMm"][size]
            neighbours = []
            for other_original, other in ordered[:i]:
                sizes = other["spec"]["sizeMm"]
                overlap = (board["spec"]["sizeMm"][cross_size] + sizes[cross_size]) / 2 - abs(board[cross] - other[cross])
                if overlap <= FIT_MM:
                    continue
                neighbours.append((other_original + sizes[size]/2, other[axis] + sizes[size]/2, other))
            if not neighbours:
                continue
            edge = max(n[0] for n in neighbours)
            nearest = [n for n in neighbours if edge - n[0] <= FIT_MM]
            gap = original - width/2 - edge
            mating = (axis == "z" and board.get("removeRailSide") == "A"
                      and any(n[2].get("removeRailSide") == "J" for n in nearest))
            if (mating and gap >= -PITCH - FIT_MM) or -FIT_MM <= gap <= 2 * PITCH + FIT_MM:
                board[axis] = round(max(n[1] for n in nearest) + width/2, 8)
    for i, board in enumerate(layout):
        for other in layout[:i]:
            if all(abs(board[axis] - other[axis]) + 1e-7 <
                   (board["spec"]["sizeMm"][k] + other["spec"]["sizeMm"][k]) / 2
                   for k, axis in enumerate(("x", "z"))):
                raise ValueError("breadboard bodies overlap; use real offsets or automatic placement")


def board_layout(boards, extra_profiles):
    if boards is None:
        boards = [{"id": "BB1", "profile": "STD400"}]
    if not isinstance(boards, list) or not boards:
        raise ValueError("breadboards: select a documented carrier by id and profile (e.g. BB400 or BB830)")
    if not isinstance(extra_profiles, dict) or set(extra_profiles).intersection(PROFILES):
        raise ValueError("give measured or additional breadboard variants their own profile name")
    profiles = dict(PROFILES)
    for name, spec in extra_profiles.items():
        if not isinstance(spec, dict) or not all(isinstance(spec.get(k), str) and spec[k].strip()
                                                  for k in ("model", "source")):
            raise ValueError(f"{name}: identify the carrier revision and its dimension drawing or measurement record")
        if not positive_sizes(spec.get("sizeMm"), 3) or type(spec.get("columns")) is not int or spec["columns"] < 1:
            raise ValueError(f"{name}: specify measured length, width, height and number of signal columns")
        groups = spec.get("railSections")
        if not isinstance(groups, list) or not groups or not all(type(n) is int and n > 0 for n in groups):
            raise ValueError(f"{name}: list consecutive electrically continuous sections in five-hole groups")
        if not isinstance(spec.get("continuousRailMarkings", False), bool):
            raise ValueError(f"{name}: continuousRailMarkings 须为 true 或 false")
        starts, rows = spec.get("railStartX"), spec.get("railZ")
        width, depth, _ = spec["sizeMm"]
        if (not isinstance(starts, list) or len(starts) != sum(groups)
            or not isinstance(rows, list) or len(rows) != 4
            or not all(type(n) in (int, float) and math.isfinite(n) for n in starts + rows)
            or any(starts[i+1] - x < 5*2.54-.001 for i,x in enumerate(starts[:-1]))
            or starts[0]-1.27 < -width/2 or starts[-1]+4.5*2.54 > width/2
            or (spec["columns"]-1)*2.54 + 2.54 > width or min(rows) <= -depth/2 or max(rows) >= depth/2
            or max(rows[:2]) >= -17.27 or min(rows[2:]) <= 17.27
            or any(abs(abs(rows[i]-rows[i+1])-2.54) > .05 for i in (0,2))):
            raise ValueError(f"{name}: specify the actual X of each rail group and Z of A+, A-, J+, J-")
        profiles[name] = spec
    layout = []
    for board in boards:
        if not isinstance(board, dict) or not isinstance(board.get("id"), str) or not board["id"].strip():
            raise ValueError("breadboards: each board needs its own id")
        board = {"profile": "STD400", **board}
        if set(board) - {"id", "profile", "x", "z", "removeRailSide"} or board["profile"] not in profiles:
            raise ValueError("use a sourced breadboard profile; add verified geometry for a different carrier rather than resizing one")
        spec = profiles[board["profile"]]
        if "removeRailSide" in board:
            side = board["removeRailSide"]
            if board["profile"] not in STANDARD_CARRIERS or side not in ("A", "J"):
                raise ValueError("仅标准可拼接板可拆 A 或 J 一侧的整对电源轨")
            w, d, h = spec["sizeMm"]
            depth = joined_depth(spec)
            offset = round((d - depth) / 2, 6) * (1 if side == "J" else -1)
            spec = dict(spec, stockSizeMm=spec["sizeMm"], sizeMm=[w, depth, h],
                        fieldOffset=offset, railZ=[z+offset for z in spec["railZ"]],
                        removedRails=[side+"+", side+"-"])
        width, depth, _ = spec["sizeMm"]
        if layout and layout[-1].get("removeRailSide") == "J" and board.get("removeRailSide") == "A":
            neighbour = layout[-1]
            x = board.get("x", neighbour["x"])
            z = board.get("z", neighbour["z"] + (neighbour["spec"]["sizeMm"][1] + depth) / 2)
        else:
            right = max((b["x"] + b["spec"]["sizeMm"][0] / 2 for b in layout), default=0)
            x, z = board.get("x", right + width / 2 if layout else 0), board.get("z", 0)
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in (x, z)):
            raise ValueError("breadboard offsets must be finite millimetres")
        layout.append(dict(board, x=x, z=z, spec=spec))
    seat_board_edges(layout)
    return layout


def rail_name(base, section, spec):
    return base if len(spec["railSections"]) == 1 else f"{base}·{section}"


def rail_origins(parts):
    """Account for USB return and explicitly documented regulator outputs."""
    origins = {}
    usb = [p for p in parts if p.get("powerVia") == "USB"]
    if len(usb) > 1 or any(not isinstance(p.get("powerPins", {}), dict) for p in parts):
        raise ValueError("请指定一块 USB 主控，并逐件记录 powerPins")
    required = {v for p in parts for v in p.get("powerPins", {}).values()}
    for part in parts:
        outputs = part.get("railOutputs", {})
        info = part.get("modelEvidence", {})
        if not isinstance(outputs, dict) or (outputs and part not in usb):
            raise ValueError("只有经核对的 USB 主控可用 railOutputs 给面包板供电")
        for net, pin in outputs.items():
            if (not isinstance(pin, str) or not isinstance(info.get("outputVoltages"), dict) or
                net not in ("3.3V", "5V") or net in origins or net not in required or
                pin not in info.get("supplyOutputs", []) or pin in part.get("powerPins", {}) or
                info.get("outputVoltages", {}).get(pin) != net or
                (pin.upper() in ("3V3", "3.3V", "5V") and pin.upper().replace("3V3", "3.3V") != net)):
                raise ValueError(f"{part['id']} · 请核对 {net} 的实际输出脚、允许输出电压和负载")
            origins[net] = [part["id"], pin]
    if usb and "GND" in required and not required.difference(origins, {"GND"}):
        grounds = [pin for pin, net in usb[0].get("powerPins", {}).items() if net == "GND"]
        if not grounds:
            raise ValueError("USB 主控给外设供电时需要实际公共地端子")
        origins["GND"] = [usb[0]["id"], grounds[0]]
    return origins


def supply_wiring(parts, boards, signal_parts):
    profiles = {b["id"]: b["spec"] for b in boards}
    wires = []
    fed = {}
    endpoints = Counter()
    rail_nets = {}
    usb_supply = False
    origins = rail_origins(parts)

    def jumper(name, net, start, end):
        # Stable destination IDs keep lesson links valid when another module is added.
        wire_id = "supply/" + "/".join(quote(value, safe="") for value in end)
        wires.append({"id": wire_id, "name": name, "kind": "ground" if net == "GND" else "power",
                      "status": "confirmed", "net": net, "from": start, "to": end})
        endpoints.update([tuple(start), tuple(end)])

    for part in parts:
        pins = part.get("powerPins", {})
        if not isinstance(pins, dict):
            raise ValueError(f"{part['id']}: powerPins maps physical terminals to 5V, 3.3V or GND")
        evidence = part.get("modelEvidence") or {}
        has_power_source = any("power" in s.get("scope", []) for s in evidence.get("sources", []))
        ratings = evidence.get("supplyInputs", {})
        if not isinstance(ratings, dict) or any(
                pin not in part["pins"] or not isinstance(values, list) or not values or
                any(value not in ("5V", "3.3V") for value in values) for pin, values in ratings.items()):
            raise ValueError(f"{part['id']}: verify supplyInputs for the actual input terminals")
        # A silk label may name a regulator output. Ask for its documented role instead of picking a voltage.
        ground = {pin for pin in part["pins"] if re.fullmatch(r"(?:[ADP]?GND\d*|VSS|0V)", pin.strip(), re.I)}
        power_labels = {pin for pin in part["pins"] if pin.strip().upper() in {"VCC", "VDD", "VIN", "VSYS", "3V3", "3.3V", "5V"}}
        outputs = evidence.get("supplyOutputs", [])
        if not isinstance(outputs, list) or any(pin not in part["pins"] for pin in outputs) or (outputs and not has_power_source):
            raise ValueError(f"{part['id']}: supplyOutputs 需要实物端子与供电资料")
        if ground and power_labels.difference(outputs) and not ratings and not part.get("onboard") and part.get("powerVia") != "USB":
            raise ValueError(f"{part['id']}: 请据实物电路确认电源端子的输入或输出用途，填写 supplyInputs 或 supplyOutputs")
        if part.get("powerVia") == "USB":
            if not has_power_source or any(net != "GND" for net in pins.values()):
                raise ValueError(f"{part['id']}: verify the USB supply and remove parallel external feed to this board")
            usb_supply = True
            if part["id"] in signal_parts and "GND" not in pins.values():
                raise ValueError(f"{part['id']}: USB 供电的外接信号需要公共地回路")
        elif ratings and not any(net != "GND" and pin in ratings for pin, net in pins.items()):
            raise ValueError(f"{part['id']}: 已声明电源输入，但没有接入正电源轨")
        elif ratings:
            # Backlight and logic are separate loads. Alternatives must be
            # explicitly documented as interchangeable inputs on this variant.
            alternatives = evidence.get("supplyAlternatives", [])
            if not isinstance(alternatives, list):
                raise ValueError("supplyAlternatives 必须逐组列出互斥输入")
            required = set(ratings)
            for group in alternatives:
                if (not isinstance(group, list) or len(group) < 2 or not all(isinstance(p, str) for p in group)
                        or len(set(group)) != len(group) or not set(group) <= required
                        or sum(pins.get(p) in ratings[p] for p in group) != 1):
                    raise ValueError(f"{part['id']} · 同一组可替代供电输入只能选一个")
                required.difference_update(group)
            for pin in required:
                if pins.get(pin) not in ratings[pin]:
                    raise ValueError(f"{part['id']}.{pin} · 必需电源未接或电压错误，请核对本款模块的主供电和背光")
        for pin in power_labels - set(outputs):
            if pins.get(pin) == "GND" or (part.get("powerVia") != "USB" and pin not in ratings and not part.get("onboard")):
                raise ValueError(f"{part['id']}.{pin} · 电源端子不能接地或缺少输入规格")
        if any(pin in outputs or (pin in ground and net != "GND") or
               (pin in ratings and net == "GND") for pin, net in pins.items()):
            raise ValueError(f"{part['id']} · 输入、输出或地线方向错误")
        if not pins:
            continue
        needs_return = ratings or (part.get("powerVia") == "USB" and part["id"] in signal_parts)
        if needs_return and ("GND" not in pins.values() or (ground and not any(pins.get(pin) == "GND" for pin in ground))):
            raise ValueError(f"{part['id']}: include the device ground return from the ground rail")
        board = part.get("powerBoard", boards[0]["id"] if len(boards) == 1 else None)
        if board not in profiles:
            raise ValueError(f"{part['id']}: select a distribution board using powerBoard")
        spec = profiles[board]
        section = part.get("powerSection", 1)
        if type(section) is not int or not 1 <= section <= len(spec["railSections"]):
            raise ValueError(f"{part['id']}: unknown power rail section")
        for pin, net in pins.items():
            if pin not in part["pins"] or net not in OUTPUTS:
                raise ValueError(f"{part['id']}.{pin}: unknown supply terminal or voltage")
            if net != "GND" and (not has_power_source or not isinstance(ratings.get(pin), list) or net not in ratings[pin]):
                raise ValueError(f"{part['id']}.{pin}: confirm the selected voltage against this input's supplyInputs and power source reference")
            identity = pin.upper().replace(" ", "")
            marked = {"3V3":"3.3V", "3.3V":"3.3V", "5V":"5V", "+5V":"5V", "GND":"GND", "0V":"GND"}
            if identity in marked and marked[identity] != net:
                raise ValueError(f"{part['id']}.{pin}: rail conflicts with the pin voltage")
            base = part.get("groundRail" if net == "GND" else "positiveRail", RAIL[net])
            if base not in (("A-", "J-") if net == "GND" else ("A+", "J+")):
                raise ValueError("供电支路须选同极性的电源轨")
            dest = [board, rail_name(base, section, spec)]
            if base in spec.get("removedRails", []):
                raise ValueError(f"{part['id']}: 选用仍安装在板上的电源轨")
            if rail_nets.setdefault(tuple(dest), net) != net:
                raise ValueError(f"{board} {dest[1]} 不能同时接 5V 和 3.3V")
            if tuple(dest) not in endpoints:
                origin = origins.get(net, [SUPPLY, net])
                jumper(f"{net} " + ("电源轨跳线" if net in fed else "进线"), net, fed.get(net, origin), dest)
                fed[net] = dest
            if origins.get(net) != [part["id"], pin]:
                jumper(f"{part.get('short', part['name'])} {net}", net, dest, [part["id"], pin])
    if not (usb_supply and not fed) and ("GND" not in fed or not (usb_supply or {"5V", "3.3V"} & fed.keys())):
        raise ValueError("declare the circuit's supply input(s) and ground in powerPins")
    for b in boards:
        for section, groups in enumerate(b["spec"]["railSections"], 1):
            for base in ("A+", "A-", "J+", "J-"):
                rail = rail_name(base, section, b["spec"])
                used = endpoints[b["id"], rail]
                if used > 5 * groups:
                    raise ValueError(f"{b['id']} {rail}: insufficient sockets; select a larger or additional carrier")
    return wires


def hardware_rows(project):
    rows = project.get("hardwareList")
    if rows is not None and project.get("electrical") is not None:
        raise ValueError("新版实体实验由零件记录自动生成采购表，请移除手填 hardwareList，选购提示写在对应零件 purchaseNote")
    if rows is None:
        rows = []
        carrier_ids = {b["id"] for b in project["breadboards"]}
        for part in project["parts"]:
            if part["id"] == "bench-psu" or part["id"] in carrier_ids or "onboard" in part:
                continue
            quantity = str(part.get("quantity", ""))
            count = re.match(r"\s*×?\s*(\d+(?:\s*[块个根颗套只条片])?)", quantity)
            label = part.get("short") or part["name"]
            if count:
                label += " ×" + count[1].strip()
            variant = part.get("modelEvidence", {}).get("variant") or part.get("type") or part["name"]
            if project.get("electrical") is not None:
                if count and int(re.match(r"\d+", count[1])[0]) != 1:
                    raise ValueError("每件独立实物须单独建记录和分配插孔，不能只改数量")
                label = (part.get("short") or part["name"]) + " ×1"
                if part.get("purchaseNote"):
                    if not isinstance(part["purchaseNote"], str):
                        raise ValueError("purchaseNote 需要填写本款实物的选购提示")
                    variant += " · " + part["purchaseNote"]
            rows.append([label, variant])
        if project.get("electrical") is not None:
            rows.append(["USB 数据线 ×1", project["electrical"]["usbCable"]])
    if not isinstance(rows, list) or any(not isinstance(row, (list, tuple)) or len(row) != 2
                                         or not all(isinstance(cell,str) and cell.strip() for cell in row) for row in rows):
        raise ValueError("hardwareList: use two nonempty text cells per row")
    rows = [row for row in rows if not row[0].startswith(("面包板", "外置电源", "外部电源", "杜邦线"))]
    board_counts = {}
    for board in project["breadboards"]:
        spec = board["spec"]
        w, d, _ = spec.get("stockSizeMm", spec["sizeMm"])
        holes = spec["columns"] * 10 + sum(spec["railSections"]) * 20
        model = spec["model"] if board["profile"] in STANDARD_CARRIERS else f"{spec['model']} · {holes} 孔"
        label = f"{model} · {w:g} × {d:g} mm"
        board_counts[label] = board_counts.get(label, 0) + 1
    rows.extend([f"面包板 ×{quantity}", label] for label, quantity in board_counts.items())
    used = {w.get("net") for w in project["wires"] if w["from"][0] == SUPPLY}
    volts = " / ".join(v for v in ("5V", "3.3V") if v in used)
    if volts:
        if "electrical" in project:
            rails = project["electrical"]["rails"]
            volts = " / ".join(f"{v} 可用电流至少 {rails[v]['capacityMA']:g} mA" for v in ("5V", "3.3V") if v in used)
        rows.append(["外部电源 ×1", f"稳压输出 {volts} · GND"])
    elif "GND" in used:
        rows.append(["外部电源", "只接公共地"])
    if project.get("electrical") is not None:
        leads = sum(w["status"] == "confirmed" and w["from"][0] != SUPPLY for w in project["wires"])
        if leads:
            rows.append([f"杜邦线 ×{leads}", "2.54 mm · 面包板孔之间用公对公"])
        if used:
            rows.append([f"电源进线 ×{len(used)}", "面包板端用公头，另一端匹配所选电源"])
    else:
        rows.append(["杜邦线", "2.54 mm · 按图中端子选公头或母头"])
    return rows


def signal_parts(project):
    return {end[0] for w in project["wires"] if w["status"] == "confirmed" and w.get("kind") not in ("power", "ground")
            for end in (w["from"], w["to"])}


def select_layout(project):
    requested = project.get("breadboards")
    profiles = project.get("carrierProfiles", {})
    parts = [p for p in project["parts"] if "onboard" not in p]
    for part in parts:
        footprint(part)
    if requested is not None and requested != "auto":
        return board_layout(requested, profiles)
    for candidate in board_candidates(PROFILES, len(parts)):
        boards = board_layout(candidate, profiles)
        mounts = find_mounts(parts, project["wires"], boards)
        if mounts is None:
            continue
        distribution = {}
        for part in parts:
            nets = set(part.get("powerPins", {}).values())
            if not nets:
                continue
            # Keep voltage domains on distinct positive rails, including on joined boards.
            required = {part.get("positiveRail", RAIL.get(net)) for net in nets if net != "GND"}
            preferred = mounts[part["id"]]["board"]
            for board in sorted(boards, key=lambda b: b["id"] != preferred):
                removed = board["spec"].get("removedRails", [])
                ground = part.get("groundRail", "J-" if "A-" in removed else "A-")
                if ((part.get("powerBoard", board["id"]) == board["id"])
                        and not required.intersection(removed) and ("GND" not in nets or ground not in removed)):
                    distribution[part["id"]] = {"powerBoard": board["id"], "groundRail": ground}
                    break
            else:
                break
        else:
            for part in parts:
                part["mount"] = mounts[part["id"]]
                part.update(distribution.get(part["id"], {}))
            return boards
    raise ValueError("标准面包板和拼板未找到整组插脚、元件主体及跳线空孔都能容纳的布局。"
                     "核对此款排针朝向与尺寸，采用真实可插接的转接件，或提供已逐孔核对的拼板布局。")


def prepare_prototype(project):
    parts = project["parts"]
    check_dimensions(parts)
    boards = select_layout(project)
    project["breadboards"] = boards
    reserved = [SUPPLY] + [b["id"] for b in boards]
    if len(set(reserved)) != len(reserved) or set(reserved).intersection(p["id"] for p in parts):
        raise ValueError("supply, carrier and component IDs must be distinct")
    power = supply_wiring(parts, boards, signal_parts(project))
    supplied = {(p["id"], pin) for p in parts for pin in p.get("powerPins", {})}
    supplied.update((p["id"], pin) for p in parts for pin in p.get("railOutputs", {}).values())
    for p in parts:
        evidence = p.get("modelEvidence", {})
        for pin in p["pins"]:
            if (pin in evidence.get("supplyInputs", {}) or pin in evidence.get("supplyOutputs", []) or
                    re.fullmatch(r"(?:[ADP]?GND\d*|VSS|0V|VCC|VDD|VIN|VSYS|3V3|3\.3V|5V)", pin, re.I)):
                supplied.add((p["id"], pin))
    for w in project["wires"]:
        if w.get("status") != "confirmed":
            continue
        if (w.get("kind") in ("power", "ground") or any(
                isinstance(w.get(end), list) and (tuple(w[end]) in supplied or w[end][0] in reserved)
                for end in ("from", "to"))):
            raise ValueError(f"{w['id']}: declare supply branches in powerPins so each passes through a rail")
    project["wires"].extend(power)
    if any(w["from"][0] == SUPPLY for w in power):
        parts.append(dict(id=SUPPLY, name="外部电源", short="外部电源", type="5V / 3.3V / GND", pins=list(OUTPUTS)))
    for index, board in enumerate(boards, 1):
        parts.append(dict(id=board["id"], name=f"面包板 {index}", short=board["id"], type=board["spec"]["model"],
                          pins=[rail_name(rail, i+1, board["spec"]) for i in range(len(board["spec"]["railSections"]))
                                for rail in ("A+", "A-", "J+", "J-") if rail not in board["spec"].get("removedRails", [])]))
    check_i2c(project)
    check_electrical(project)
    project["hardwareList"] = hardware_rows(project)
    check_inventory_parts(project)


def check_prototype(project):
    """Check the embedded delivery, independently reconstructing expected rail connections."""
    boards = project.get("breadboards") or []
    if not boards:
        raise ValueError("the wiring page needs a documented breadboard and external distribution")
    bare = [{k: v for k, v in b.items() if k != "spec"} for b in boards]
    if boards != board_layout(bare, project.get("carrierProfiles", {})):
        raise ValueError("embedded breadboard dimensions disagree with the selected profile")
    ids = {SUPPLY, *(b["id"] for b in boards)}
    parts = [p for p in project["parts"] if p["id"] not in ids]
    check_dimensions(parts)
    for part in parts:
        if "onboard" not in part:
            footprint(part)
    expected = supply_wiring(parts, boards, signal_parts(project))
    source = next((p for p in project["parts"] if p["id"] == SUPPLY), {})
    external = {w["net"] for w in expected if w["from"][0] == SUPPLY}
    if external and (source.get("name") != "外部电源" or source.get("pins") != list(OUTPUTS)):
        raise ValueError("the off-board source must expose 5V, 3.3V and GND")
    if not external and source:
        raise ValueError("供电模块必须有可追踪的连线")
    supplied = {(p["id"], pin) for p in parts for pin in p.get("powerPins", {})}
    actual = [w for w in project["wires"] if w["status"] == "confirmed" and (
        w.get("kind") in ("power", "ground") or any(e[0] in ids or tuple(e) in supplied for e in (w["from"], w["to"])))]
    # Check actual source terminals independently of the routing algorithm.
    # A board pin substituted for the source used to leave a floating symbol.
    rails = {b["id"]: b["spec"] for b in boards}
    feeds = Counter()
    for w in actual:
        if w["from"][0] != SUPPLY:
            continue
        net = w["from"][1]
        board, rail = w["to"]
        if (board not in rails or w.get("net") != net or
                rail.split("·")[0] not in (("A-", "J-") if net == "GND" else ("A+", "J+"))):
            raise ValueError("外部电源端子须接到同极性的面包板电源轨")
        feeds[net] += 1
    if feeds != Counter({net: 1 for net in external}):
        raise ValueError("外部电源的每个使用端子必须各有一根跳线连到电源轨")
    if actual != expected:
        raise ValueError("the delivered supply wiring differs from the source → rail → load circuit")
    check_i2c(project)
    check_electrical(project)
    check_inventory_parts(project)
    if "electrical" in project and project["hardwareList"] != hardware_rows(dict(project, hardwareList=None)):
        raise ValueError("成品清单与实际零件或跳线数量不符")

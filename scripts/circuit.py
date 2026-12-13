"""Electrical checks shared by the design, generator, and delivered page."""
from collections import defaultdict
import json
import math
from pathlib import Path
import re

from firmware_delivery import esp_target

# Chip-level exclusions are a conservative floor. A carrier's documented
# routing can further reduce the set. See references/electrical.md.
# max GPIO, gaps, flash bus, default USB/JTAG and boot-sensitive pins
CHIPS = {
    "ESP32":    (39, {20, 24, 28, 29, 30, 31}, range(6, 12), {0, 2, 5, 12, 15}),
    "ESP32-S2": (46, set(range(22, 26)), range(26, 33), {0, 19, 20, 45, 46}),
    "ESP32-S3": (48, set(range(22, 26)), range(26, 33), {0, 3, 19, 20, 45, 46}),
    "ESP32-C2": (20, set(), range(12, 18), {8, 9, 11}),
    "ESP32-C3": (21, set(), range(12, 18), {2, 8, 9, 18, 19}),
    "ESP32-C6": (30, set(), range(24, 31), {4, 5, 8, 9, 12, 13, 15}),
    "ESP32-H2": (27, {7}, range(15, 22), {6, 8, 9, 25, 26, 27}),
    "ESP32-P4": (54, set(), (), {24, 25, 34, 35, 36, 37, 38}),
}
SPI = {"SCK", "MOSI", "MISO", "CS"}
SHARED = {"SCK", "MOSI", "MISO", "SCL", "SDA"}
ROLES = SHARED | {"CS", "RST", "DC", "TX", "RX", "BUTTON", "IN", "OUT", "ADC", "PWM", "OD"}
ALIAS = {"SCLK": "SCK", "CLK": "SCK", "SDI": "MOSI", "DIN": "MOSI", "SDO": "MISO",
         "RESET": "RST", "RES": "RST", "SS": "CS", "TXD": "TX", "RXD": "RX"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def controller(project):
    config = project.get("electrical") or {}
    part = config.get("controller") or (project.get("firmwareBuild") or {}).get("part")
    if part:
        return part
    for p in project["parts"]:
        if re.search(r"ESP[- ]?32", p.get("modelEvidence", {}).get("variant", ""), re.I):
            return p["id"]
    return None


def gpio_number(part, pin):
    match = re.fullmatch(r"(?:GPIO|IO|GP)?(\d+)", pin, re.I)
    mapped = part.get("modelEvidence", {}).get("codePins", {}).get(pin)
    if match:
        number = int(match[1])
        require(mapped is None or mapped == number or mapped == f"GPIO_NUM_{number}",
                f"{part['id']}.{pin} · 引脚编号与 codePins 冲突")
        return number
    if isinstance(mapped, str) and re.fullmatch(r"GPIO_NUM_\d+", mapped):
        return int(mapped.split("_")[-1])
    return mapped


def validate_pin(chip, number, role, board, rules):
    require(type(number) is int, "请在 codePins 记录信号对应的 GPIO 编号")
    maximum, missing, flash, special = CHIPS[chip]
    name = f"{chip} GPIO{number}"
    require(0 <= number <= maximum and number not in missing, name + " 无此可用引脚")
    require(number not in flash and number not in rules.get("reservedPins", []), name + " 与存储器或板载功能冲突")
    if chip == "ESP32-S3" and 33 <= number <= 37:
        octal = rules.get("octalMemory")
        require(octal is False and not re.search(r"R8|R16|octal|八线", board["modelEvidence"]["variant"], re.I),
                name + " 可能用于八线存储器，请换普通 GPIO")
    if (chip == "ESP32" and number >= 34) or (chip == "ESP32-S2" and number == 46):
        require(role in {"IN", "RX", "MISO", "ADC"}, name + " 仅可输入，不能输出或依靠内部上拉")
    if number in special or (chip == "ESP32" and number in (16, 17)):
        require(text(rules.get("pinReviews", {}).get(str(number))),
                name + " 涉及启动、下载或存储器，请优先换脚，确需使用时按本版电路核对并写明条件")
    if role == "ADC":
        require(number in rules.get("analogPins", []), name + " 需要核对本板 ADC 通道及量程")


def check_inventory_parts(project):
    """Detect conflicting manual inventories in older projects."""
    if not controller(project) or "electrical" in project:
        return
    rows = project["hardwareList"]
    mcu = next(p for p in project["parts"] if p["id"] == controller(project))
    expected = mcu["modelEvidence"]["variant"].upper()
    pattern = r"ESP32(?:[- ]?(?:[SCHP]\d+))?"
    chip = re.search(pattern, expected)
    inventory = " ".join(row[1] for row in rows).upper()
    listed = re.findall(pattern, inventory)
    if chip:
        key = lambda s: re.sub("[- ]", "", s)
        require(listed and all(key(item) == key(chip[0]) for item in listed),
                "采购表主控与已选 ESP32 款式不一致")
    for p in project["parts"]:
        variant = p.get("modelEvidence", {}).get("variant", "").upper()
        for model in re.findall(r"\b(?:ST77\d\d|SSD13\d\d|ILI9\d{3}|SH1106|BME280|BMP280|N\d+R\d+)\b", variant):
            require(model in inventory, f"采购表缺少本次已选型号 {model}")


def catalog():
    path = Path(__file__).resolve().parents[1] / "assets" / "parts.json"
    return json.loads(path.read_text(encoding="utf-8"))


def check_card(part, cards, chip, main, project):
    name = part.get("catalogId")
    if name is None:
        return {}
    require(isinstance(name, str) and name in cards, "未知的零件资料卡，请核对 catalogId")
    card, info = cards[name], part["modelEvidence"]
    key = part["id"]
    require(all(re.search(r"(?<![A-Za-z0-9])" + re.escape(t) + r"(?![A-Za-z0-9])", info["variant"], re.I)
                for t in card["match"]), key + " · 所选版本与资料卡不符")
    if "chip" in card:
        require(key == main and chip == card["chip"] and
                [r[4] for r in info.get("pinRowsMm", [])] == card["rows"], key + " · 芯片或排针数与资料卡不符")
    else:
        require(key != main and str(part.get("interface", "")).upper() == card["interface"],
                key + " · 接口与资料卡不符")
        for pin, voltage in card.get("requiredPower", {}).items():
            require(part.get("powerPins", {}).get(pin) == voltage, key + "." + pin + " · 核对该板的供电和上拉电压")
        if "address" in card:
            from i2c_wiring import address_of
            require(address_of(part.get("i2cAddress")) == address_of(card["address"]), key + " · 资料卡的固定地址不符")
        for pin, role in card.get("roles", {}).items():
            require(project["electrical"]["signals"].get(key + "." + pin, {}).get("role") == role,
                    key + "." + pin + " · 资料卡所需的引脚未连接或功能不符")
    return card


def check_budgets(parts, board, rules, wires):
    require(text(rules.get("usbCable")) and text(rules.get("source")),
            "请核对下载数据线、芯片和本版电路资料，填写 electrical.usbCable 和 source")
    required = defaultdict(set)
    for p in parts.values():
        for pin, voltage in p.get("powerPins", {}).items():
            if voltage != "GND":
                required[voltage].add(p["id"] + "." + pin)
    rails = rules.get("rails")
    require(isinstance(rails, dict) and set(rails) == set(required),
            "electrical.rails 须逐路覆盖所有实际正电源，纯 USB 加无源按键可用空对象")
    for net, loads in required.items():
        row = rails[net]
        require(isinstance(row, dict) and text(row.get("source")) and positive(row.get("capacityMA")),
                net + " · 请核对供电路径可用电流和依据")
        peaks = row.get("loadsMA")
        require(isinstance(peaks, dict) and set(peaks) == loads and all(positive(n) for n in peaks.values()),
                net + " · 请逐端子核对同时工作时的峰值电流 " + "、".join(sorted(loads)))
        total = sum(peaks.values())
        require(total <= row["capacityMA"], f"{net} · 合计峰值 {total:g} mA 超出可用 {row['capacityMA']:g} mA")
    require(type(rules.get("usbOnly", False)) is bool, "usbOnly 应填写 true 或 false")
    require(all(p is board or not (p.get("powerVia") == "USB" or p.get("railOutputs")) for p in parts.values()),
            "只有本次主控可以使用 USB 作为供电来源")
    require(board.get("powerVia") == "USB" or any(v != "GND" for v in board.get("powerPins", {}).values()),
            "主控缺少实际供电输入")
    if rules.get("usbOnly"):
        require(board.get("powerVia") == "USB" and not any(w["from"][0] == "bench-psu" for w in wires),
                "单 USB 方案仍依赖外部供电，请核对主板可用输出及余量")
    if board.get("railOutputs"):
        require(text(rules.get("regulatorReview")), "主板供电须记录扣除主控峰值之后的稳压余量和 USB 总预算")
        usb = rules.get("usbBudget")
        require(isinstance(usb, dict) and positive(usb.get("availableMA")) and positive(usb.get("boardPeakMA")),
                "请填写 USB 路径实际可用电流 availableMA 和主板自身峰值 boardPeakMA")
        # For direct and linear paths account conservatively for all concurrent loads.
        total = usb["boardPeakMA"] + sum(sum(rails[v]["loadsMA"].values()) for v in board["railOutputs"])
        require(total <= usb["availableMA"], f"USB 同时工作峰值 {total:g} mA 超过供电路径余量，请重新核算")


def terminal_role(part, pin):
    mode = str(part.get("interface", "")).upper()
    name = pin.strip().upper()
    if mode in ("I2C", "I²C"):
        return {"SDA": "SDA", "SDI": "SDA", "SCL": "SCL", "SCK": "SCL"}.get(name)
    if mode == "SPI" or re.search(r"ST77\d\d|ILI9\d{3}", part["modelEvidence"]["variant"], re.I):
        if name in ("SCL", "SDA"):
            return {"SCL": "SCK", "SDA": "MOSI"}[name]
    if name in ("TX", "TXD", "RX", "RXD"):
        return "RX" if name.startswith("T") else "TX"
    if name in ("DIN", "SDI", "SDO", "CLK") and mode != "SPI":
        return None
    role = ALIAS.get(name, name)
    return role if role in SHARED | {"CS", "DC", "RST"} else None


def connections(project):
    """Resolve the real net, including an I2C daisy chain, independent of wire direction."""
    main = controller(project)
    graph = defaultdict(set)
    for w in project["wires"]:
        if w["status"] != "confirmed" or w.get("kind") in ("power", "ground"):
            continue
        a, b = tuple(w["from"]), tuple(w["to"])
        require(b not in graph[a], f"{w['id']} · 两端已有同一根跳线")
        graph[a].add(b)
        graph[b].add(a)
    seen = set()
    for start in graph:
        if start in seen:
            continue
        todo, net = [start], set()
        while todo:
            node = todo.pop()
            if node not in net:
                net.add(node)
                todo.extend(graph[node] - net)
        seen.update(net)
        host = [p for p in net if p[0] == main]
        require(len(host) == 1, "同一信号网必须恰好有一个主控端子，请检查输出互连、漏接和共用总线")
        yield host[0], sorted(net - set(host))


def check_electrical(project):
    main = controller(project)
    if not main:
        return
    parts = {p["id"]: p for p in project["parts"] if "modelEvidence" in p}
    require(main in parts, "请指明本次实际安装的主控")
    board = parts[main]
    rules = project.get("electrical")
    strict = rules is not None
    rules = rules or {}
    signals = rules.get("signals", {})
    require(isinstance(signals, dict) and all(isinstance(x, dict) for x in signals.values()),
            "electrical.signals 须按外设.端子记录")
    board_card = {}
    if strict:
        chip = esp_target(rules.get("chip"))
        label = re.search(r"ESP32[- ]?([SCHP]\d+)", board["modelEvidence"]["variant"], re.I)
        if label:
            require(chip == "ESP32-" + label[1].upper(), "主控的具体型号与芯片目标不符")
        require(all(w["status"] == "confirmed" for w in project["wires"]), "请先解决未确定的连接，再生成装配")
        cards = catalog()
        for p in parts.values():
            card = check_card(p, cards, chip, main, project)
            if p is board:
                board_card = card
        check_budgets(parts, board, rules, project["wires"])
        for field in ("reservedPins", "analogPins"):
            values = rules.get(field, [])
            require(isinstance(values, list) and all(type(n) is int for n in values), f"{field} 须为 GPIO 数字列表")
        require(isinstance(rules.get("pinReviews", {}), dict), "pinReviews 须按 GPIO 编号记录")
    else:
        match = re.search(r"ESP32(?:-?[SCHP]\d+)?", board["modelEvidence"]["variant"], re.I)
        chip = esp_target(match[0]) if match else None
    used, physical, roles, spi = set(), set(), defaultdict(set), defaultdict(set)
    for host, devices in connections(project):
        num = gpio_number(board, host[1])
        require(num not in board_card.get("avoid", []), f"GPIO{num} 已由本款主板的板载功能占用")
        require(num not in physical, f"GPIO{num} 被不同别名重复分配")
        physical.add(num)
        net_roles = set()
        for key, pin in devices:
            require(key in parts, f"{key} · 板载信号应从所属开发板的实际端子引出")
            part = parts[key]
            endpoint = key + "." + pin
            actual = terminal_role(part, pin)
            record = signals.get(endpoint)
            if strict:
                require(isinstance(record, dict) and text(record.get("role")) and record["role"] in ROLES
                        and text(record.get("constant")) and re.fullmatch(r"[A-Za-z_]\w*", record["constant"]),
                        endpoint + " · 缺少信号功能、3.3 V 侧电平或引脚常量")
                role = record["role"]
                require(actual is None or role == actual, endpoint + " · 信号方向或功能与端子不符")
                require(record.get("volts") == 3.3, endpoint + " · 核对主控侧 3.3 V 逻辑，不允许高压信号直连")
                if role == "BUTTON":
                    groups = record.get("contacts")
                    returns = {k for k, v in part.get("powerPins", {}).items() if v == "GND"}
                    require(len(part.get("powerPins", {})) == 1 and isinstance(groups, list) and len(groups) == 2 and
                            all(isinstance(g, list) and g and all(text(n) for n in g) for g in groups) and
                            set(groups[0]).isdisjoint(groups[1]) and len(returns) == 1 and
                            any(pin in groups[i] and returns.issubset(groups[1-i]) for i in (0, 1)),
                            endpoint + " · 记录两组常通触点，松开信号与地须断开，按下才接地")
                if role in ("SDA", "SCL"):
                    require(any(b["controller"]["part"] == main and b["controller"][role.lower()] == host[1]
                                and any(d["part"] == key and d[role.lower()] == pin for d in b["devices"])
                                for b in project.get("i2cBuses", [])), endpoint + " · 缺少 I²C 总线和地址记录")
                used.add(endpoint)
            else:
                role = actual or "IN"
            if chip:
                validate_pin(chip, num, role, board, rules)
            net_roles.add(role)
            if role in SPI:
                spi[key].add(role)
            roles[key].add(role)
        require(len(net_roles) == 1 and (len(devices) == 1 or net_roles <= SHARED),
                f"GPIO{num} · 多个设备共用时只允许同一条总线的同类信号")
    if strict:
        require(used == set(signals), "有未实际连接的信号 " + "、".join(sorted(set(signals) - used)))
        for key, part in parts.items():
            if key == main or part.get("onboard"):
                continue
            mode = str(part.get("interface", "")).upper()
            require(roles[key] or (part.get("powerPins") and text(part.get("powerOnly"))),
                    key + " · 外设没有接入主控，纯电源附件应说明用途")
            if mode == "BUTTON" or re.search(r"轻触开关|按键|按钮|pushbutton", part["modelEvidence"]["variant"], re.I):
                require(roles[key] == {"BUTTON"} and len([k for k in used if k.startswith(key + ".")]) == 1,
                        key + " · 普通常开按键应只连接一个上拉输入和地")
            if mode in ("I2C", "I²C", "UART", "SPI") or roles[key] & (SHARED | {"RX", "TX"}):
                require(any(v != "GND" for v in part.get("powerPins", {}).values()), key + " · 有源模块未接主电源")
            if mode in ("I2C", "I²C"):
                require({"SCL", "SDA"} <= roles[key], key + " · I²C 需要数据线和时钟线")
            if mode == "SPI" or key in spi:
                require("SCK" in roles[key] and {"MOSI", "MISO"} & roles[key], key + " · SPI 时钟或数据不完整")
                require("CS" in roles[key] or (len(spi) == 1 and text(part.get("fixedSelect"))),
                        key + " · 需要独立片选，单个常选器件须核对固定片选")
            if mode == "UART":
                require({"TX", "RX"} <= roles[key] or (roles[key] & {"TX", "RX"} and text(part.get("simplex"))),
                        key + " · 串口收发不完整，单向通信须写明依据")
        for bus in project.get("i2cBuses", []):
            require(bus.get("pullupVoltage") == 3.3 and positive(bus.get("pullupOhms"))
                    and positive(bus.get("frequencyHz")) and positive(bus.get("maxHz"))
                    and bus["frequencyHz"] <= bus["maxHz"], "请核对 I²C 上拉电源、等效阻值和总线速率")

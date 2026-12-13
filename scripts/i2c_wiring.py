"""Check standard 7-bit I²C devices against the connected terminals in the actual wiring table."""
import ast
import re
from collections import defaultdict

from circuit import ALIAS, connections, controller, gpio_number, require, terminal_role


def address_of(value):
    if isinstance(value, str) and re.fullmatch(r"0[xX][0-9a-fA-F]{1,2}", value):
        value = int(value, 16)
    if type(value) is not int or not 0x08 <= value <= 0x77:
        raise ValueError(f"I²C 地址 {value!r}：请填写资料里的普通七位设备地址，例如 0x3C。")
    return value


def source_literal(file, name):
    """Read one top-level Python assignment or a single C/C++ declaration in a board configuration."""
    if file["path"].lower().endswith(".py"):
        values = []
        try:
            statements = ast.parse(file["text"]).body
        except SyntaxError as error:
            raise ValueError(f"{file['path']}：无法读取 Python 的 {name} 定义") from error
        for statement in statements:
            if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
                continue
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
            if not any(isinstance(target, ast.Name) and target.id == name for target in targets):
                continue
            value = statement.value
            if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "const" and len(value.args) == 1 and not value.keywords:
                value = value.args[0]
            if isinstance(value, ast.Constant) and type(value.value) is int:
                values.append(value.value)
            else:
                values.append(None)
    else:
        token = r"(0[xX][0-9a-fA-F]+[uUlL]*|[0-9]+[uUlL]*|[A-Za-z_]\w*)"
        decl = (r"^[ \t]*(?:#[ \t]*define[ \t]+" + name + r"[ \t]+|"
                r"(?:(?:static|inline|const|constexpr|unsigned|int|long|u?int\d+_t|gpio_num_t|auto)[ \t]+)*"
                + name + r"[ \t]*=[ \t]*)" + token + r"[ \t]*;?[ \t]*(?:(?://|#)[^\n]*)?$")
        code = re.sub(r"/\*.*?\*/", " ", file["text"], flags=re.S)
        values = re.findall(decl, code, re.M)
    if len(values) != 1 or values[0] is None:
        raise ValueError(f"{file['path']}：{name} 需要唯一的直接常量定义，复杂表达式须另行核对")
    value = values[0]
    if isinstance(value, str) and value[0].isdigit():
        digits = value.rstrip("uUlL")
        base = 16 if digits.lower().startswith("0x") else 8 if digits.startswith("0") else 10
        return int(digits, base)
    return value


def check_source_constants(project):
    """Compare declared literal pin/address settings in teaching sources with the actual project endpoints."""
    parts = {p["id"]: p for p in project["parts"]}
    buses = {b["id"]: b for b in project.get("i2cBuses", [])}
    terminals = {tuple(w[side]) for w in project["wires"] if w["status"] == "confirmed" for side in ("from", "to")}
    bound, addresses = {}, set()
    for file in project.get("files", []):
        bindings = file.get("sourceConstants", [])
        if not isinstance(bindings, list):
            raise ValueError(f"{file['path']}：sourceConstants 须列出需与接线对应的常量")
        for binding in bindings:
            if not isinstance(binding, dict) or not isinstance(binding.get("name"), str) or not re.fullmatch(r"[A-Za-z_]\w*", binding["name"]):
                raise ValueError(f"{file['path']}：请给出引脚或地址常量名")
            name = binding["name"]
            bus = buses.get(binding["bus"]) if isinstance(binding.get("bus"), str) else None
            if "device" in binding:
                devices = [d for d in (bus or {}).get("devices", []) if d["part"] == binding["device"]]
                if len(devices) != 1:
                    raise ValueError(f"{name}：请指定该总线上的一个实际外设")
                expected = address_of(devices[0]["address"])
                addresses.add((bus["id"], binding["device"]))
            else:
                terminal = binding.get("terminal")
                if bus and binding.get("line") in ("sda", "scl"):
                    port = bus["controller"]
                    terminal = [port["part"], port[binding["line"]]]
                if not isinstance(terminal, list) or len(terminal) != 2 or not all(isinstance(key, str) for key in terminal) or tuple(terminal) not in terminals:
                    raise ValueError(f"{name}：请指定实际接线的端子或总线")
                part, pin = terminal
                if name in bound and bound[name] != tuple(terminal):
                    raise ValueError(f"{name} 同名常量对应多个引脚")
                bound[name] = tuple(terminal)
                expected = parts[part].get("modelEvidence", {}).get("codePins", {}).get(pin)
                if expected is None:
                    gpio = re.fullmatch(r"(?:GPIO|IO|GP)([0-9]+)", pin, re.I)
                    if not gpio:
                        raise ValueError(f"{part}.{pin}：请在 codePins 记录该板型资料对应的代码编号")
                    expected = int(gpio[1])
            value = source_literal(file, name)
            if isinstance(expected, str) and re.fullmatch(r"GPIO_NUM_[0-9]+", expected):
                expected = int(expected.split("_")[-1])
            if type(expected) is int and isinstance(value, str) and re.fullmatch(r"GPIO_NUM_[0-9]+", value):
                value = int(value.split("_")[-1])
            if value != expected:
                if "device" in binding and type(value) is int:
                    value, expected = f"0x{value:02X}", f"0x{expected:02X}"
                raise ValueError(f"{file['path']}：{name} 在源码中为 {value}，本次接线或地址要求 {expected}")
    main = controller(project)
    if not main or not project.get("files"):
        return
    rules = project.get("electrical")
    if rules is not None:
        for bus in buses.values():
            for device in bus["devices"]:
                require((bus["id"], device["part"]) in addresses,
                        f"{device['part']} · 缺少与实际源码对应的 I²C 地址常量")
    by_terminal = defaultdict(set)
    for name, terminal in bound.items():
        by_terminal[terminal].add(name)
    roles = defaultdict(set)
    numbers = defaultdict(set)
    for host, peers in connections(project):
        names = by_terminal[host]
        require(names, f"{host[0]}.{host[1]} · 未在 sourceConstants 登记实际使用的信号")
        for key, pin in peers:
            if rules is not None:
                record = rules["signals"][key + "." + pin]
                role = record["role"]
                require(record["constant"] in names, f"{key}.{pin} · 常量没有连接到对应主控引脚")
            else:
                role = terminal_role(parts[key], pin)
                # Earlier manifests have no explicit roles. Check only
                # unambiguous signal names in existing board headers.
                for name in names:
                    for token in name.upper().split("_"):
                        signal = ALIAS.get(token, token)
                        if signal in ("SCL", "SDA") and role in ("SCK", "MOSI"):
                            signal = {"SCL": "SCK", "SDA": "MOSI"}[signal]
                        if signal in ("SCK", "MOSI", "MISO", "CS", "DC", "RST", "SCL", "SDA"):
                            require(signal == role, f"{name} · 实际连接到了 {key}.{pin}，请核对信号功能")
            if role:
                roles[role].update(names)
                numbers[role].add(str(gpio_number(parts[main], host[1])))
    check_driver_calls(project, roles, numbers)


def check_driver_calls(project, roles, numbers):
    """Check simple Arduino master calls, not arbitrary C++ expressions."""
    checked = set()
    strict = "electrical" in project
    manual = set()
    if strict:
        for role in ("SCK", "MOSI", "MISO", "SDA", "SCL", "TX", "RX"):
            if len(numbers.get(role, ())) > 1:
                manual.add(role)
    for file in project["files"]:
        if not file["path"].lower().endswith((".cpp", ".cc", ".ino", ".h", ".hpp", ".c")):
            continue
        source = re.sub(r'//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"', ' ', file["text"], flags=re.S)
        if strict:
            for pin, mode in re.findall(r"\bpinMode\s*\(\s*(\w+)\s*,\s*(\w+)\s*\)", source):
                for role in ("BUTTON", "IN", "ADC", "RX", "MISO"):
                    if pin in roles.get(role, ()) or pin in numbers.get(role, ()):
                        require(not mode.startswith("OUTPUT") and (role != "BUTTON" or mode == "INPUT_PULLUP"),
                                f"{file['path']} · {pin} 是 {role}，不能配置成 {mode}")
        for method, args in re.findall(r"\b(SPI\d*|Wire\d*|Serial\d+)\s*\.\s*begin\s*\(([^();]*)\)", source):
            values = [s.strip() for s in args.split(",")]
            if method.startswith("SPI"):
                expected = ("SCK", "MISO", "MOSI", "CS")
            elif method.startswith("Wire"):
                expected = ("SDA", "SCL")
            else:
                values, expected = values[2:], ("RX", "TX")
            if not any(role in roles for role in expected):
                continue
            if not args.strip() or not values:
                manual.add(method)
                continue
            for role, value in zip(expected, values):
                if strict and not roles.get(role):
                    require(value == "-1", f"{file['path']} · {method}.begin 使用了未接线的 {role} 参数")
                if not roles.get(role) or (value == "-1" and role == "CS"):
                    continue
                require(value in roles[role] or value in numbers[role],
                        f"{file['path']} · {method}.begin 的 {role} 参数 {value} 与实际端子不符")
                checked.add(role)
            if strict and method.startswith("Wire"):
                speeds = {b["frequencyHz"] for b in project.get("i2cBuses", [])}
                if len(values) > 2 and values[2].isdigit():
                    require(int(values[2]) in speeds, "Wire.begin 时钟频率与已核对的总线不一致")
                else:
                    manual.add("I²C 速率")
    if strict:
        missing = (set(roles).intersection({"SCK", "MOSI", "MISO", "SCL", "SDA", "RX", "TX"}) - checked) | manual
        if missing:
            review = project["electrical"].get("driverReview")
            require(isinstance(review, str) and review.strip(),
                    "驱动未使用可直接识别的初始化参数，请核对实际驱动调用并填写 driverReview · " + "、".join(sorted(missing)))


def check_i2c(project):
    parts = {p["id"]: p for p in project["parts"]}
    declared = {key for key, p in parts.items() if "i2cAddress" in p or str(p.get("interface", "")).upper() in ("I2C", "I²C")}
    buses = project.get("i2cBuses", [])
    if not isinstance(buses, list):
        raise ValueError("i2cBuses 须列出各条实际使用的 I²C 总线。")
    if not buses and not declared:
        return

    parents = {}
    def net(pin):
        while pin in parents:
            pin = parents[pin]
        return pin

    for wire in project["wires"]:
        if wire["status"] == "confirmed":
            left, right = net(tuple(wire["from"])), net(tuple(wire["to"]))
            if left != right:
                parents[right] = left

    def port(record):
        if not isinstance(record, dict) or not isinstance(record.get("part"), str) or record["part"] not in parts:
            raise ValueError("I²C 接口须指向本项目的实际元件。")
        part = parts[record["part"]]
        if any(record.get(k) not in part["pins"] for k in ("sda", "scl")):
            raise ValueError(f"{part['id']}：请给出实物对应的 SDA 和 SCL 两个端子。")
        data, clock = (net((part["id"], record[k])) for k in ("sda", "scl"))
        if data == clock:
            raise ValueError(f"{part['id']}：SDA 与 SCL 相互短接。")
        return data, clock

    used_ids, assigned, occupied, roles = set(), set(), {}, {}
    rails = {net(("bench-psu", output)) for output in ("5V", "3.3V", "GND")}
    for bus in buses:
        if not isinstance(bus, dict) or not isinstance(bus.get("id"), str) or not bus["id"].strip() or bus["id"] in used_ids:
            raise ValueError("每条 I²C 总线需要独立的 id。")
        name = bus["id"]
        used_ids.add(name)
        controller = bus.get("controller")
        pair = port(controller)
        assigned.add(controller["part"])
        for wire_net, role in zip(pair, ("SDA", "SCL")):
            if wire_net in rails or roles.setdefault(wire_net, role) != role:
                raise ValueError(f"{name} {role}：信号线与电源、地或另一种总线信号短接。")
        devices = bus.get("devices")
        if not isinstance(devices, list) or not devices:
            raise ValueError(f"{name}：请列出已核对地址和针脚的 I²C 外设。")
        for dev in devices:
            actual = port(dev)
            part = parts[dev["part"]]
            if actual != pair:
                raise ValueError(f"{name} / {part['id']}：SDA 或 SCL 漏接、接反或接到了另一条总线。")
            address = address_of(dev.get("address"))
            if "i2cAddress" in part and address_of(part["i2cAddress"]) != address:
                raise ValueError(f"{part['id']}：总线地址与元件记录不一致。")
            slot = (*pair, address)
            if slot in occupied:
                raise ValueError(f"{name}：{part['id']} 与 {occupied[slot]} 在同一物理总线上使用重复地址 0x{address:02X}。")
            occupied[slot] = part["id"]
            assigned.add(part["id"])
    missing = sorted(declared - assigned)
    if missing:
        raise ValueError(f"请在 i2cBuses 中核对以下元件的 SDA、SCL 和地址：{', '.join(missing)}")

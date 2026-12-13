"""Derive code constants and standard Arduino bus calls from a reviewed circuit."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import sys

from circuit import catalog, connections, controller, gpio_number, require
from hardware_review import check_project_materials
from i2c_wiring import address_of
from model_evidence import check_model_evidence
from prepare_experiment import check_wiring
from prototype import prepare_prototype


def generate(data):
    main = controller(data)
    mcu = next(p for p in data["parts"] if p["id"] == main)
    signals = data["electrical"]["signals"]
    config, bindings, pins, roles = [], [], {}, defaultdict(set)
    calls, review = [], []

    def bind(name, value, **ref):
        require(name not in pins, name + " · 常量名重复")
        pins[name] = value
        config.append(f"constexpr int {name} = {value};")
        bindings.append(dict(name=name, **ref))

    for host, peers in connections(data):
        records = [signals[part + "." + pin] for part, pin in peers]
        names = {r["constant"] for r in records}
        require(len(names) == 1, f"{host[1]} · 共用总线应使用同一常量名")
        role, name = records[0]["role"], names.pop()
        bind(name, gpio_number(mcu, host[1]), terminal=list(host))
        roles[role].add(name)
        if role == "BUTTON":
            calls.append(f"pinMode({name}, INPUT_PULLUP);")
    buses = data.get("i2cBuses", [])
    for bus in buses:
        for dev in bus["devices"]:
            addr = re.sub("[^A-Z0-9_]", "_", dev["part"].upper())
            bind("ADDR_" + addr, hex(address_of(dev["address"])), bus=bus["id"], device=dev["part"])
        if len(buses) == 1:
            first = bus["devices"][0]
            sda, scl = [signals[first["part"] + "." + first[k]]["constant"] for k in ("sda", "scl")]
            calls.append(f'Wire.begin({sda}, {scl}, {bus["frequencyHz"]});')
    if len(buses) > 1:
        review.append("多条 I²C 总线，分别核实控制器、地址使用和驱动初始化")
    if "SCK" in roles:
        keys = ("SCK", "MISO", "MOSI", "CS")
        if all(len(roles[key]) <= 1 for key in keys):
            args = ", ".join(next(iter(roles[k]), "-1") for k in keys)
            calls.append(f"SPI.begin({args});")
        else:
            review.append("多路 SPI 或多个片选，逐路核实总线、初始化和片选时序")
    if roles["TX"] or roles["RX"]:
        review.append("串口请按模块资料填写波特率、格式和主控 RX、TX 顺序")
    return {"constants": config, "sourceConstants": bindings, "setup": calls, "manual": review}


def plan(path):
    path = path.resolve()
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    require(data.get("view") == "experiment" and isinstance(data.get("electrical"), dict),
            "生成引脚配置前需要本次 ESP32 experiment 和 electrical")
    check_wiring(data)
    check_project_materials(data, path)
    prepare_prototype(data)
    check_wiring(data)
    check_model_evidence(data["parts"], data["wires"])
    return generate(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", nargs="?", type=Path)
    parser.add_argument("--catalog", action="store_true")
    args = parser.parse_args()
    if bool(args.manifest) == args.catalog:
        parser.error("请选择 --catalog 查看资料卡，或提供 experiment.json")
    try:
        print(json.dumps(catalog() if args.catalog else plan(args.manifest), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as error:
        sys.exit("引脚配置未生成 · " + str(error))

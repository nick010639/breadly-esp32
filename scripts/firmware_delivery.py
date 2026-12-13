"""Validate the firmware bytes actually embedded in a workbench, including ESP-IDF app partitions."""
import base64
import hashlib
from functools import reduce
from operator import xor
from struct import unpack_from

# Targets of the standard workbench, as defined by esptool.
ESP_LAYOUTS = {"ESP32": (0, 0x1000), "ESP32-S2": (2, 0x1000), "ESP32-S3": (9, 0),
               "ESP32-C3": (5, 0), "ESP32-C2": (12, 0), "ESP32-C6": (13, 0),
               "ESP32-H2": (16, 0), "ESP32-P4": (18, 0x2000)}


def esp_target(chip):
    name = chip.strip().upper() if isinstance(chip, str) else ""
    compact = {target.replace("-", ""): target for target in ESP_LAYOUTS}
    name = compact.get(name, name)
    if name not in ESP_LAYOUTS:
        raise ValueError(f"ESP 串口烧录尚未适配芯片 {chip!r}。请选择该板型实际支持的交付方式。")
    return name


def valid_esp_image(data, chip_id):
    if len(data) < 32 or data[0] != 0xe9 or not 1 <= data[1] <= 16 or unpack_from("<H", data, 12)[0] != chip_id:
        return False
    pos, checksum = 24, 0xef
    for _ in range(data[1]):
        if pos + 8 > len(data):
            return False
        length = unpack_from("<I", data, pos + 4)[0]
        pos += 8
        if pos + length > len(data):
            return False
        checksum = reduce(xor, data[pos:pos+length], checksum)
        pos += length
    end = (pos // 16 + 1) * 16
    if end > len(data) or data[end-1] != checksum:
        return False
    return data[23] == 0 or (data[23] == 1 and hashlib.sha256(data[:end]).digest() == data[end:end+32])


def check_firmware(images, chip, capacity=None, partition_offset=0x8000):
    if not images:
        raise ValueError("固件未就绪：必须编译并内嵌本项目的完整固件。")
    chip = esp_target(chip)
    regions = []
    last_end = 0
    for image in sorted(images, key=lambda item: item["offset"]):
        start = image["offset"]
        data = base64.b64decode(image.get("bytes", ""), validate=True)
        if not data or hashlib.sha256(data).hexdigest() != image.get("sha256"):
            raise ValueError("内嵌固件为空或 SHA-256 与发布记录不一致。")
        if type(start) is not int or start < last_end or start % 4096 or (capacity and start+len(data) > capacity):
            raise ValueError("固件地址或容量与目标配置不符。")
        regions.append((start, memoryview(data)))
        last_end = start + len(data)

    def at(address):
        for start, data in regions:
            if start <= address < start + len(data):
                return data[address-start:]
        return b""

    chip_id, boot_address = ESP_LAYOUTS[chip]
    if not valid_esp_image(at(boot_address), chip_id):
        raise ValueError("缺少本板型的有效启动镜像。")
    if type(partition_offset) is not int or partition_offset <= boot_address or partition_offset % 4096:
        raise ValueError("请按本次构建填写有效的分区表地址。")
    table = at(partition_offset)[:0xc00]
    has_app = False
    for row in range(0, len(table) - 31, 32):
        signature = table[row:row+2]
        if signature == b"\xeb\xeb":
            if hashlib.md5(table[:row]).digest() != table[row+16:row+32]:
                raise ValueError("分区表校验失败。")
            break
        if signature != b"\xaa\x50":
            if table[row:row+32] != b"\xff" * 32:
                raise ValueError("构建地址上的分区表无效。")
            break
        if table[row+2] == 0:
            address, size = unpack_from("<II", table, row+4)
            if address >= partition_offset+4096 and valid_esp_image(at(address)[:size], chip_id):
                has_app = True
    if has_app:
        return
    raise ValueError("缺少分区表指向的有效应用程序，不能发布仅含引导程序的页面。")

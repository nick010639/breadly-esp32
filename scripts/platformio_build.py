"""Build the selected ESP firmware and collect the flash layout exported by PlatformIO."""
import configparser
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile

from firmware_delivery import esp_target
from hardware_review import local_file
from build_inputs import file_hash, snapshot


class CompilerUnavailable(ValueError):
    pass


class CacheUnavailable(CompilerUnavailable):
    pass


def platformio_command(explicit=None):
    selected = explicit or os.environ.get("WORKBENCH_PLATFORMIO")
    if selected:
        executable = shutil.which(selected) or (selected if Path(selected).is_file() else None)
        if not executable:
            raise ValueError("找不到指定的 PlatformIO 可执行文件：" + selected)
        return [str(Path(executable).resolve())]
    executable = shutil.which("pio") or shutil.which("platformio")
    if executable:
        return [executable]
    if importlib.util.find_spec("platformio"):
        return [sys.executable, "-m", "platformio"]
    directories = [os.environ.get("PLATFORMIO_CORE_DIR"), Path.home() / ".platformio"]
    for directory in filter(None, directories):
        suffix = "Scripts/platformio.exe" if os.name == "nt" else "bin/platformio"
        executable = Path(directory) / "penv" / suffix
        if executable.is_file():
            return [str(executable)]
    raise CompilerUnavailable("制作端未找到 PlatformIO，可用 --platformio 指定已安装的程序")


def build_environment(config_path, selected):
    config = configparser.RawConfigParser(strict=False)
    try:
        config.read(config_path, encoding="utf-8-sig")
    except configparser.Error as exc:
        raise ValueError(f"{config_path} 配置有误。{exc}") from exc
    if selected:
        return selected  # PlatformIO also resolves environments defined by extra_configs.
    defaults = config.get("platformio", "default_envs", fallback="").replace(",", " ").split()
    names = defaults or [name[4:] for name in config.sections() if name.startswith("env:")]
    if len(names) != 1:
        raise ValueError("按已确认的板型用 --environment 指定本次 PlatformIO 环境")
    return names[0]


def selected_board(root, manifest, options):
    source = local_file(root, manifest.get("hardwareReview", "hardware-review.json"))
    items = json.loads(source.read_text(encoding="utf-8-sig"))["items"]
    candidates = {p["id"]: items[p["id"]] for p in manifest["parts"]
                  if p["id"] in items and items[p["id"]].get("chip") and items[p["id"]].get("flashBytes")}
    part = options.get("part")
    if not part and len(candidates) == 1:
        part = next(iter(candidates))
    if part not in candidates:
        raise ValueError("按本批开发板资料填写 firmwareBuild.part，并核对 chip 和 flashBytes")
    item = candidates[part]
    return {"part": part, "target": item["variant"], "chip": esp_target(item["chip"]),
            "flashBytes": item["flashBytes"], "usb": options.get("usb") or item.get("usb") or "开发板的 USB 下载接口"}


def build_images(metadata, environment, project_dir, read_binary):
    info = metadata[environment]
    extra = info["extra"]
    def address(value):
        return int(value, 0) if isinstance(value, str) else int(value)
    records = [(address(img["offset"]), project_dir / img["path"]) for img in extra["flash_images"]]
    records.append((address(extra["application_offset"]), (project_dir / info["prog_path"]).with_suffix(".bin")))
    images = []
    tables = []
    for offset, path in sorted(records, key=lambda rec: rec[0]):
        if path.suffix.lower() != ".bin":
            raise ValueError(f"烧录布局中出现非二进制镜像：{path.name}")
        data = read_binary(path)
        if data.startswith(b"\xaa\x50"):
            tables.append(offset)
        images.append((offset, data))
    if len(tables) != 1:
        raise ValueError("此次构建没有导出唯一的 ESP 分区表和写入地址")
    return images, tables[0]


def compiler_start_failure(env, chip, packages=()):
    if os.name != "nt" or not chip:
        return ""
    core = env.get("PLATFORMIO_CORE_DIR")
    package_dir = env.get("PLATFORMIO_PACKAGES_DIR") or (Path(core) / "packages" if core else None)
    if not package_dir:
        return ""
    target = chip.lower().replace("-", "")
    name = "xtensa-" + target + "-elf-g++.exe" if target in {"esp32", "esp32s2", "esp32s3"} else "riscv32-esp-elf-g++.exe"
    candidates = [p for p in Path(package_dir).glob("toolchain-*/bin/" + name)
                  if not packages or p.parent.parent.name.split("@", 1)[0] in packages]
    errors = []
    for compiler in candidates:
        try:
            subprocess.run([str(compiler), "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6)
            return ""  # At least one candidate starts. Keep the compiler's original diagnostic.
        except OSError as exc:
            code = getattr(exc, "winerror", None)
            if code not in (193, 216, 623):
                return ""
            errors.append(f"{compiler.name} --version · WinError {code}")
        except subprocess.TimeoutExpired:
            return ""
    return errors[0] if errors else ""


def compile_images(command, project_dir, environment, temp, env, *, wsl=None, chip=None):
    metadata = temp / "metadata.json"
    if wsl:
        def linux_path(path):
            value = subprocess.check_output(wsl + ["wslpath", "-a", "-u", str(path)], encoding="utf-8")
            return PurePosixPath(value.strip())
        project_dir = linux_path(project_dir)
        output = linux_path(metadata)
        command = wsl + ["env", "PLATFORMIO_BUILD_DIR=" + str(linux_path(temp) / "linux-build"), *command]
        def read_binary(path):
            return subprocess.check_output(wsl + ["cat", "--", str(path)])
    else:
        output = metadata
        read_binary = Path.read_bytes
    args = ["--project-dir", str(project_dir), "--environment", environment]
    # PlatformIO orders these as dependencies. Leave buildprog last so the
    # verified ELF is also packaged into the image on a clean first build.
    build = command + ["run", *args, "--target", "checkprogsize", "--target", "buildprog"]
    unavailable = ""
    first_error = ""
    target_error = ""
    toolchains = set()
    last_line = ""
    cache_error = ""
    package = ""
    try:
        with subprocess.Popen(build, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors="replace") as process:
            for line in process.stdout:
                print(line, end="", flush=True)
                message = line.strip()
                if message and not message.startswith("=="):
                    last_line = message
                if "manager: installing " in message.casefold():
                    package = message.split(":", 1)[-1].strip()
                tool = re.match(r"^-\s+(toolchain-[\w-]+)\s+@", message)
                if tool:
                    toolchains.add(tool.group(1))
                if not target_error and re.match(r"^\*\*\*\s+\[.+\]\s+Error\b", message, re.I):
                    target_error = message
                if (not first_error and "traceback" not in message.casefold()
                        and re.search(r"\berror\s*:|\w+(?:Error|Exception):|undefined reference|could not (?:find|install|resolve)|fatal:", message, re.I)):
                    first_error = message
                if (re.search(r"permission denied|access is denied|winerror 5", message, re.I)
                        and re.search(r"platforms\.lock|packages\.lock|appstate\.json|[\\/]\.cache[\\/]", message, re.I)):
                    cache_error = message
                if any(t in line.casefold() for t in ("cannot execute the specified program", "winerror 623",
                       "dll 重定位", "系统无法执行指定的程序", "cannot execute binary file", "exec format error")):
                    unavailable = line.strip()
            if process.wait():
                if cache_error:
                    raise CacheUnavailable(cache_error)
                if unavailable:
                    launch = compiler_start_failure(env, chip, toolchains) if not wsl else ""
                    detail = " · ".join(filter(None, (target_error, launch or unavailable.rstrip("."))))
                    raise CompilerUnavailable(detail)
                if target_error and not first_error and not wsl:
                    launch = compiler_start_failure(env, chip, toolchains)
                    if launch:
                        raise CompilerUnavailable(f"{target_error} · {launch}")
                cause = first_error or target_error or last_line or f"PlatformIO 退出码 {process.returncode}"
                if re.search(r"httpclienterror|connectionerror|proxyerror|could not resolve host|read timed out|sslerror", cause, re.I):
                    if package:
                        cause = f"{cause} ({package})"
                    action = "恢复软件包源的访问，或选用已安装该版本的本地 PlatformIO 环境，然后续跑。"
                elif re.search(r"permission denied|access is denied|permissionerror", cause, re.I):
                    action = "请将报错路径指向当前用户可读写的位置后续跑。"
                elif re.search(r"no such file|unknownpackage|library|dependency|packageexception", cause, re.I):
                    action = "核对报错中的文件或库，并修正项目依赖后重试。"
                else:
                    action = "按首条错误修正对应源码或配置后重试。"
                raise ValueError(f"固件编译失败 · {cause}\n{action}")
    except FileNotFoundError as exc:
        raise CompilerUnavailable(str(exc)) from exc
    except OSError as exc:
        if getattr(exc, "winerror", None) in (193, 216, 623):
            raise CompilerUnavailable(str(exc)) from exc
        raise
    result = subprocess.run(command + ["project", "metadata", *args, "--json-output", "--json-output-path", str(output)],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
    if result.returncode:
        raise ValueError(f"PlatformIO 烧录布局导出失败 · {result.stderr.strip() or result.returncode}")
    try:
        info = json.loads(metadata.read_text(encoding="utf-8-sig"))
        return build_images(info, environment, project_dir, read_binary)
    except (KeyError, TypeError, OSError) as exc:
        raise ValueError(f"无法读取本次 PlatformIO 构建产生的完整烧录布局：{exc}") from exc


def running_wsl_platformio():
    """Use only an already running user distribution with its own installed compiler frontend."""
    executable = shutil.which("wsl.exe") if sys.platform == "win32" else None
    if not executable:
        return None
    try:
        listed = subprocess.run([executable, "--list", "--running", "--quiet"], capture_output=True, timeout=10)
        if listed.returncode:
            return None
        codec = "utf-16-le" if b"\x00" in listed.stdout else "utf-8"
        names = listed.stdout.decode(codec, errors="replace").strip("\ufeff").splitlines()
        for name in names:
            distro = name.strip()
            if not distro or distro.startswith("docker-desktop"):
                continue
            prefix = [executable, "--distribution", distro, "--exec"]
            lookup = 'command -v pio || command -v platformio || { test -x "$HOME/.platformio/penv/bin/pio" && printf "%s" "$HOME/.platformio/penv/bin/pio"; }'
            found = subprocess.run(prefix + ["sh", "-c", lookup], capture_output=True, encoding="utf-8", timeout=10)
            if not found.returncode and found.stdout.strip().startswith("/"):
                return prefix, [found.stdout.strip()]
    except (OSError, subprocess.TimeoutExpired):
        return None
    return None


def build_release(manifest, project, *, platformio=None, environment=None):
    root = manifest.parent
    manifest_digest = file_hash(manifest)
    raw = json.loads(manifest.read_text(encoding="utf-8-sig"))
    options = raw.get("firmwareBuild", {})
    if not isinstance(options, dict):
        raise ValueError("firmwareBuild 须记录本次实物板的构建选项")
    configs = [entry["path"] for entry in project["files"] if Path(entry["path"]).name.lower() == "platformio.ini"]
    config_name = options.get("config") or (configs[0] if len(configs) == 1 else None)
    if not config_name or config_name not in configs:
        raise ValueError("请在 files 列出本次 platformio.ini，并指明其中的构建配置。原生工具链使用 --native-build。")
    config = local_file(root, config_name)
    env_name = build_environment(config, environment or options.get("environment"))
    flash = selected_board(root, raw, options)
    sources = {entry["path"]: entry["sha256"] for entry in project["files"]}
    inputs = snapshot(root, config_name, env_name, project["files"])
    with tempfile.TemporaryDirectory(prefix="bench-pio-") as temp:
        temp = Path(temp)
        env = dict(os.environ, PLATFORMIO_BUILD_DIR=str(temp / "build"))
        print("编译", flash["target"], "·", env_name, flush=True)
        try:
            command = platformio_command(platformio)
            cli = Path(command[0]).resolve()
            if cli.parent.parent.name == "penv":
                env.setdefault("PLATFORMIO_CORE_DIR", str(cli.parent.parent.parent))
            try:
                images, table = compile_images(command, config.parent, env_name, temp, env, chip=flash["chip"])
            except CacheUnavailable as cache_error:
                candidates = (root / "pio-core", root / ".platformio", root / ".workbench-pio")
                cache = next((d for d in candidates if (d / "platforms").is_dir()), candidates[-1])
                if env.get("PLATFORMIO_CORE_DIR") and Path(env["PLATFORMIO_CORE_DIR"]).resolve() == cache.resolve():
                    raise
                print(f"PlatformIO 缓存不可写，改用项目内的 {cache} 重试。", flush=True)
                local_env = dict(env, PLATFORMIO_CORE_DIR=str(cache), PLATFORMIO_BUILD_DIR=str(temp / "cache-retry-build"))
                for name in ("PLATFORMIO_PLATFORMS_DIR", "PLATFORMIO_PACKAGES_DIR", "PLATFORMIO_CACHE_DIR"):
                    local_env.pop(name, None)
                try:
                    images, table = compile_images(command, config.parent, env_name, temp, local_env, chip=flash["chip"])
                except CompilerUnavailable as retry:
                    raise CompilerUnavailable(f"{cache_error}\n已切换项目缓存 · {retry}") from retry
                except ValueError as retry:
                    if re.search(r"HTTPClientError|ConnectionError|ProxyError|SSL[Ee]rror|read timed out", str(retry), re.I):
                        failure = compiler_start_failure(env, flash["chip"])
                        if failure:
                            raise CompilerUnavailable(f"项目内缓存重试 · {retry}\n本地已有工具链 · {failure}") from retry
                    raise ValueError(f"已切换到项目内缓存 {cache}。{retry}") from retry
        except CompilerUnavailable as exc:
            alternative = running_wsl_platformio()
            if not alternative:
                raise CompilerUnavailable(f"{exc}。未找到可用的备用环境。"
                                          "请在能运行该板型 PlatformIO 工具链的终端执行下方续跑命令。") from exc
            prefix, command = alternative
            print("本地编译器无法启动，正在已运行的 WSL 中构建同一项目。", flush=True)
            try:
                images, table = compile_images(command, config.parent, env_name, temp, os.environ.copy(), wsl=prefix)
            except (OSError, ValueError, subprocess.SubprocessError) as retry:
                raise ValueError(f"本机工具链无法启动 · {exc}\n已切换到 WSL，仍未完成 · {retry}") from retry
    for name, before in sources.items():
        if hashlib.sha256(local_file(root, name).read_bytes()).hexdigest() != before:
            raise ValueError(name + " 在编译期间发生变化，请重新构建")
    if inputs != snapshot(root, config_name, env_name, project["files"]):
        raise ValueError("工程输入在编译期间发生变化，请重新构建")
    flash.update(buildInputs=inputs, sourceManifest=manifest.name, manifestSha256=manifest_digest)
    if environment:
        flash["environmentOverride"] = environment
    return save_release(root, raw, flash, sources, images, table)


def save_release(root, raw, flash, sources, images, table):
    # A new release owns its images independently of earlier successful builds.
    folder = Path(tempfile.mkdtemp(prefix="workbench-firmware-", dir=root))
    release = root / (folder.name + ".json")
    try:
        flash.update(sourceHashes=sources, partitionTableOffset=table, images=[])
        for offset, data in images:
            binary = folder / f"0x{offset:x}.bin"
            binary.write_bytes(data)
            flash["images"].append({"path": binary.relative_to(root).as_posix(), "offset": offset,
                                    "sha256": hashlib.sha256(data).hexdigest()})
        raw["flash"] = flash
        raw.pop("delivery", None)
        release.write_text(json.dumps(raw, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        from prepare_experiment import prepare
        prepare(release)  # Validate target, hashes, partition table and application before returning the receipt.
    except BaseException:
        if release.exists():
            release.unlink()
        for binary in folder.glob("*.bin"):
            binary.unlink()
        folder.rmdir()
        raise
    return release


def build_native_release(manifest, project, command):
    root = manifest.parent
    manifest_digest = file_hash(manifest)
    raw = json.loads(manifest.read_text(encoding="utf-8-sig"))
    options = raw.get("firmwareBuild") or {}
    if not isinstance(options, dict):
        raise ValueError("firmwareBuild 须记录本项目的原生源码目录。")
    source = options.get("nativeSource")
    if not isinstance(source, str) or not source or (root / source).resolve() == root:
        raise ValueError("firmwareBuild.nativeSource 须指向独立的原生固件源码目录，构建输出放在该目录外。")
    environment = options.get("environment") or "native"
    if not isinstance(environment, str):
        raise ValueError("firmwareBuild.environment 须填写原生构建环境名称。")
    inputs = snapshot(root, source, environment, project["files"], native=True)
    files = {entry["path"]: entry["sha256"] for entry in project["files"]}
    flash = raw.get("flash")
    images = flash.get("images") if isinstance(flash, dict) else None
    if not isinstance(images, list) or not images:
        raise ValueError("在本项目 flash.images 声明原生构建输出的相对路径及写入地址。")
    expected = []
    paths, offsets = set(), set()
    for image in images:
        if (not isinstance(image, dict) or not isinstance(image.get("path"), str) or not image["path"]
                or Path(image["path"]).anchor or type(image.get("offset")) is not int
                or image["offset"] < 0 or image["offset"] % 4096):
            raise ValueError("flash.images 每项须包含相对镜像路径 path 和以 4096 字节对齐的整数 offset。")
        path = (root / image["path"]).resolve()
        if root not in path.parents or (root / source).resolve() in path.parents or path.is_dir():
            raise ValueError("原生镜像使用项目内独立输出目录。")
        if path in paths or image["offset"] in offsets:
            raise ValueError("flash.images 含重复的输出路径或写入地址。")
        paths.add(path)
        offsets.add(image["offset"])
        expected.append((image["offset"], path, path.stat().st_mtime_ns if path.is_file() else None))
    first_error = last_line = ""
    with subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace") as process:
        for line in process.stdout:
            print(line, end="", flush=True)
            if line.strip():
                last_line = line.strip()
                if not first_error and re.search(r"(?:fatal |\b)error\b|^\*\*\*|错误", last_line, re.I):
                    first_error = last_line
        if process.wait():
            raise ValueError(f"原生编译退出码 {process.returncode} · {first_error or last_line or command[0]}")
    if snapshot(root, source, environment, project["files"], native=True) != inputs:
        raise ValueError("原生工程输入在编译期间发生变化，请重新构建")
    records = []
    for address, path, timestamp in expected:
        if not path.is_file() or path.stat().st_mtime_ns == timestamp:
            raise ValueError(f"本次原生构建未产生 {path.name}，请使用工具链的完整构建目标。")
        records.append((address, path.read_bytes()))
    flash.update(buildInputs=inputs, sourceManifest=manifest.name, manifestSha256=manifest_digest)
    return save_release(root, raw, flash, files, sorted(records), flash.get("partitionTableOffset", 0x8000))

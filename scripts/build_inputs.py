"""Identify project-owned build inputs independently of the files shown in the code tab."""
import hashlib
import json
import os
from pathlib import Path


SOURCE_SUFFIXES = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".s", ".asm", ".inc", ".inl",
                   ".ipp", ".tpp", ".ino", ".rs", ".ld", ".lds", ".cmake", ".ini", ".csv", ".py", ".lock"}
SOURCE_DIRS = {"src", "main", "include", "lib", "libs", "components", "managed_components", "boards", "variants", "data"}
BUILD_OUTPUT = {".pio", ".workbench", ".workbench-pio", "pio-core", "pio-home", ".platformio", ".venv", ".cache",
                "local-build-tools", "node_modules", "model-views", "build", "dist"}


def file_hash(path):
    with path.open("rb") as stream:
        result = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
        return result.hexdigest()


def snapshot(root, config, environment, files, *, native=False):
    """Native builds fingerprint a dedicated source tree; PlatformIO always re-evaluates its external dependencies."""
    base = (root / config).resolve()
    if not native:
        base = base.parent
    if not base.is_dir() or not (base == root or root in base.parents):
        raise ValueError("构建输入目录须在本项目内。")
    inputs = {entry["path"]: file_hash(root / entry["path"]) for entry in files}
    def walk_error(error):
        raise error
    for folder, dirs, leaves in os.walk(base, onerror=walk_error):
        folder = Path(folder)
        rel = folder.relative_to(base)
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        if not native and not rel.parts:
            dirs[:] = [d for d in dirs if d not in BUILD_OUTPUT and not d.startswith("workbench-firmware-")]
        if native and any((folder / name).resolve() != folder / name for name in dirs):
            raise ValueError("原生构建输入含链接目录，请把编译使用的依赖放入本项目的源码树。")
        for name in leaves:
            path = folder / name
            if not (native or (rel.parts and rel.parts[0] in SOURCE_DIRS) or path.suffix.lower() in SOURCE_SUFFIXES
                    or name.startswith(("sdkconfig", "Kconfig", "CMakeLists", "Makefile"))):
                continue
            if not path.is_file() or root not in path.resolve().parents:
                raise ValueError("构建输入不在本项目中：" + str(path))
            inputs[path.relative_to(root).as_posix()] = file_hash(path)
    digest = hashlib.sha256(json.dumps(inputs, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return dict(version=1, kind="native" if native else "platformio", config=config, environment=environment,
                files=len(inputs), sha256=digest)


def verify_snapshot(root, flash, files):
    build = flash.get("buildInputs")
    if not isinstance(build, dict) or build.get("version") != 1 or build.get("kind") not in ("native", "platformio"):
        raise ValueError("旧固件缺少整套构建输入记录，请重新编译。")
    config, environment = build.get("config"), build.get("environment")
    if not isinstance(config, str) or not config or not isinstance(environment, str) or not environment:
        raise ValueError("固件构建记录缺少源码位置或所选环境，请重新编译。")
    actual = snapshot(root, config, environment, files, native=build["kind"] == "native")
    if actual != build:
        raise ValueError("工程中的源码、头文件、配置或依赖已变化，请重新编译。")
    name = flash.get("sourceManifest")
    if not isinstance(name, str) or Path(name).name != name:
        raise ValueError("缺少本次源项目清单，请重新编译。")
    manifest = (root / name).resolve()
    if root not in manifest.parents or not manifest.is_file() or file_hash(manifest) != flash.get("manifestSha256"):
        raise ValueError("原项目清单或选定的构建环境已变化，请按当前项目重新编译。")

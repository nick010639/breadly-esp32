"""Shared header for the bench, standalone part viewer and custom project renderers."""
from html import escape
from pathlib import Path

STYLE = Path(__file__).resolve().parents[1] / "assets" / "physical-bench" / "shell.css"


def render_hardware_table(rows):
    cells = []
    if not isinstance(rows, list) or not rows:
        raise ValueError("hardwareList needs at least one purchase item")
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) != 2 or not all(
                isinstance(value, str) and value.strip() for value in row):
            raise ValueError("each hardwareList row needs a use/quantity and a model/keyword")
        cells.append("<tr>" + "".join(f"<td>{escape(value.strip())}</td>" for value in row) + "</tr>")
    return ('<table class="bench-bom" aria-label="硬件清单"><thead><tr>'
            '<th scope="col">用途与数量</th><th scope="col">推荐型号 / 购买关键词</th>'
            '</tr></thead><tbody>' + "".join(cells) + "</tbody></table>")


def render_header(title, *, navigation="", actions="", view=None):
    title = escape(title, quote=True)
    mode = view or ("experiment" if navigation else "model")
    if mode not in ("experiment", "model", "hardware"):
        raise ValueError("unknown workbench header type")
    menu = f'<nav class="bench-nav" aria-label="实验导航">{navigation}</nav>' if navigation else ""
    trailing = f'<div class="bench-actions">{actions}</div>' if actions else ""
    return (f'<header class="bench-bar" data-bench-view="{mode}">'
            '<div class="bench-identity"><strong class="bench-brand">Made by <em>Z</em></strong>'
            '<span class="bench-divider" aria-hidden="true">|</span>'
            '<strong class="bench-name">AI硬件试验台</strong>'
            f'<h1 class="bench-title" title="{title}">{title}</h1></div>{menu}{trailing}</header>')


def requires_firmware(project):
    run = project.get("run") or {}
    if not isinstance(run, dict):
        raise ValueError("run 须包含项目的运行方式")
    if project.get("flash") is not None or "firmwareBuild" in project or run.get("kind") == "firmware":
        return True
    files = project.get("files", [])
    configs = [f for f in files if Path(f["path"]).name.lower() in ("platformio.ini", "sdkconfig")]
    primary = [f["path"].lower() for f in files if not f.get("secondary")]
    if (any(path.endswith(".ino") for path in primary) or any(not f.get("secondary") for f in configs)
            or (configs and any(path.endswith((".c", ".cc", ".cpp", ".ino")) for path in primary))):
        return True
    if run.get("kind") in ("script", "host", "circuit"):
        return False
    method = run.get("method", "").lower()
    return any(token in method for token in ("arduino", "esp-idf", "烧录", "platformio")) or any(
        f["path"].lower().endswith((".ino", "platformio.ini", "sdkconfig")) for f in project.get("files", []))


def navigation_for(project, extra=""):
    items = [("hardware", "硬件清单"), ("wiring", "互动接线")]
    if project.get("files"):
        items.append(("code", "代码"))
    run = project.get("run") or {}
    firmware = requires_firmware(project)
    if run or project.get("checks") or firmware:
        kind = "firmware" if firmware else run.get("kind")
        if not kind and not run:
            kind = "circuit"
        label = {"firmware": "烧录", "circuit": "验证"}.get(kind, "运行与状态")
        items.append(("run", label))
    return "".join('<button type="button" data-tab="{}"{}>{}</button>'.format(
        key, ' aria-current="page"' if key == "wiring" else "", label) for key, label in items) + extra

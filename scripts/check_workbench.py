"""Capture and exercise the first view of an offline WebGL electronics workbench."""
import argparse
import json
import math
import re
import os
import shutil

from firmware_delivery import check_firmware
from page_shell import requires_firmware
from prototype import check_prototype
from model_evidence import check_model_evidence
from mounting import FIT_MM, field_holes, footprint, rotate_xz
from hardware_review import EXAMPLE, MATERIAL_RECEIPTS, local_file
from build_workbench import inline_script
from i2c_wiring import check_source_constants
from prepare_experiment import check_review_receipt
from io import BytesIO
from pathlib import Path
import sys


def changed_fraction(first, second):
    from PIL import Image, ImageChops

    a = Image.open(BytesIO(first)).convert("RGB")
    b = Image.open(BytesIO(second)).convert("RGB")
    if a.size != b.size:
        raise ValueError("canvas dimensions changed during orbit")
    hist = ImageChops.difference(a, b).convert("L").histogram()
    return sum(hist[15:]) / (a.width * a.height)


def frame(page):
    page.evaluate("document.fonts.ready.then(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))))")


def check_delivered_model(page, manifest):
    root = manifest.resolve().parent
    review = json.loads(local_file(root, "model-review.json").read_text(encoding="utf-8-sig"))
    model = local_file(root, review.get("modelFile", "models.js"))
    script = page.locator("script#bench-model-factory")
    if (script.count() != 1 or script.get_attribute("src") or
            script.text_content() != inline_script(model.read_text(encoding="utf-8-sig"))):
        raise ValueError("最终 HTML 内的模型与本次实物对照使用的模型不同")
    labels = {key: item["printedLabels"] for key, item in review["parts"].items() if item.get("printedLabels")}
    if labels:
        problems = page.evaluate("""expected => {
          const project=JSON.parse(document.querySelector("script#experiment").textContent);
          const assembly=project.view==="experiment" ? makeAssembly(BenchParts,project).parts : null;
          const model=assembly ? null : makeModel(BenchParts,project);
          const errors=[];
          for(const [id,records] of Object.entries(expected)){
            const root=assembly ? assembly[id]?.mesh : project.parts.filter(p=>!p.onboard).length===1 ? model : model.getObjectByName(id);
            if(!Array.isArray(records) || !root){errors.push(id);continue;}
            const actual=[];
            root.traverseVisible(obj=>{if(obj.userData.benchText)actual.push(obj)});
            for(const mark of records){
              const found=actual.filter(obj=>obj.name===mark?.mesh);
              if(!mark?.text || found.length!==1 || found[0].userData.benchText!==mark.text)
                errors.push(id+" "+(mark?.mesh || "")+" "+(mark?.text || ""));
            }
          }
          return errors
        }""", labels)
        if problems:
            raise ValueError("成品模型的可见丝印与本次照片不一致：" + "、".join(problems))


# Observe the view matrix used to draw the delivered scene, including pages
# with their own Three.js controls. The page does not need a testing API.
VIEW_PROBE = """() => {
    const views = new WeakMap();
    window.readBenchView = canvas => views.get(canvas);
    for (const type of [window.WebGLRenderingContext, window.WebGL2RenderingContext]) {
        if (!type) continue;
        const proto = type.prototype, locations = new WeakSet();
        const locate = proto.getUniformLocation, upload = proto.uniformMatrix4fv;
        proto.getUniformLocation = function(program, name) {
            const location = locate.call(this, program, name);
            if (location && name === 'viewMatrix') locations.add(location);
            return location;
        };
        proto.uniformMatrix4fv = function(location, transpose, data, offset = 0) {
            if (locations.has(location) && !this.getParameter(this.FRAMEBUFFER_BINDING))
                views.set(this.canvas, Array.prototype.slice.call(data, offset, offset + 16));
            return upload.apply(this, arguments);
        };
    }
}"""


def check_right_drag(page, canvas, box):
    def read():
        return canvas.evaluate("el => window.readBenchView(el)")

    initial = read()
    if not initial:
        raise ValueError("could not verify the wiring camera's view matrix")
    before = canvas.screenshot()
    x, y = box["x"] + box["width"] * .5, box["y"] + box["height"] * .5
    dx, dy = box["width"] * .08, box["height"] * .07
    page.mouse.move(x, y)
    page.mouse.down(button="right")
    page.mouse.move(x + dx, y + dy, steps=6)
    page.mouse.up(button="right")
    frame(page)
    moved = read()
    shift = [moved[i] - initial[i] for i in (12, 13, 14)]
    if (max(abs(moved[i] - initial[i]) for i in range(12)) > 1e-5
            or shift[0] <= 0 or shift[1] >= 0
            or abs(shift[2]) > .001 * max(shift[0], -shift[1])
            or changed_fraction(before, canvas.screenshot()) < .001):
        raise ValueError("right-drag must pan the wiring view horizontally and vertically without orbit or zoom")


def check_mounted_parts(page, project):
    """Read the actual seating shown by the live assembly, including unconnected parts."""
    holes = list(field_holes(project["breadboards"]))
    board_ids = {h.board for h in holes}
    occupied = set()
    buttons = page.locator("#part-list button")
    note = page.locator("#part-list + .bench-wiring-note")
    for i, part in enumerate(project["parts"]):
        if part["id"] in board_ids or part["id"] == "bench-psu" or "onboard" in part:
            continue
        button = buttons.nth(i)
        button.click()
        label = note.inner_text() if note.is_visible() else ""
        lines = label.removeprefix("元件插脚 · ")
        first_board = next((b for b in sorted(board_ids, key=len, reverse=True) if lines.startswith(b+" ")), None)
        if not label.startswith("元件插脚 · ") or not first_board:
            raise ValueError(f"{part['id']} 没有插在面包板上")
        ranges = lines[len(first_board)+1:].split(" / ")
        first = re.split("[、–]", ranges[0])[0].removeprefix(first_board + " ")
        anchor = next((h for h in holes if h.board == first_board and h.address == first), None)
        turn = int(note.get_attribute("data-quarter-turns") or 0)
        if turn not in range(4) or ("mount" in part and turn != part["mount"].get("turn", 0)):
            raise ValueError(f"{part['id']} 的装配朝向与孔位表不符")
        pegs = [rotate_xz(x, z, turn) for x, z in footprint(part)]
        if anchor is None or len(ranges) != len(part["modelEvidence"]["pinRowsMm"]):
            raise ValueError(f"{part['id']} 的排针缺少真实孔号")
        seated = []
        for x, z in pegs:
            px, pz = anchor.x + x-pegs[0][0], anchor.z + z-pegs[0][1]
            h = next((h for h in holes if math.hypot(h.x-px, h.z-pz) < FIT_MM), None)
            if h is None or (h.board, h.address) in occupied:
                raise ValueError(f"{part['id']} 插脚悬空或与其他元件重孔")
            occupied.add((h.board, h.address))
            seated.append(h)
        start = 0
        for row, shown in zip(part["modelEvidence"]["pinRowsMm"], ranges):
            count = row[4]
            ends = [seated[start]] if count == 1 else [seated[start], seated[start+count-1]]
            addresses = re.split("[、–]", shown)
            if len(ends) != len(addresses) or any(
                a != h.board+" "+h.address and not (h.board == first_board and a == h.address)
                for a, h in zip(addresses, ends)
            ):
                raise ValueError(f"{part['id']} 的排针跨度与实物不符")
            start += count
        button.click()
    return {board+" "+address for board, address in occupied}


def check_rail_sockets(page, project, occupied):
    rows = page.locator("[data-wire-id]").evaluate_all(
        "nodes => Object.fromEntries(nodes.map(n => [n.dataset.wireId, [n.dataset.fromSocket,n.dataset.toSocket]]))")
    boards = {b["id"]: b["spec"] for b in project["breadboards"]}
    for w in project["wires"]:
        if w.get("status") != "confirmed":
            continue
        for i, (part, pin) in enumerate((w["from"], w["to"])):
            socket = rows.get(w["id"], [None, None])[i] or ""
            if part == "bench-psu":
                continue
            if part not in boards:
                owner, _, address = socket.rpartition(" ")
                match = re.fullmatch(r"[A-J]([1-9][0-9]*)", address)
                if owner not in boards or not match or int(match[1]) > boards[owner]["columns"] or socket in occupied:
                    raise ValueError(f"{w['id']}: {part} {pin} 的跳线需要独立可用的面包板信号孔")
                occupied.add(socket)
                continue
            prefix = f"{part} {pin}#"
            sections = boards[part]["railSections"]
            section = int(pin.split("·")[-1]) if len(sections) > 1 else 1
            index = socket[len(prefix):]
            if (not socket.startswith(prefix) or not index.isdigit() or not 1 <= int(index) <= sections[section-1] * 5
                    or socket in occupied):
                raise ValueError(f"{w['id']}: each power jumper needs a distinct physical socket on {part} {pin}")
            occupied.add(socket)


def check_header(page, expected_view=None):
    bar = page.locator("header.bench-bar")
    if bar.count() != 1 or not bar.is_visible():
        raise ValueError("missing shared Made by Z header")
    brand, divider, lab, title = (bar.locator(c) for c in (".bench-brand", ".bench-divider", ".bench-name", ".bench-title"))
    if brand.inner_text().strip() != "Made by Z" or divider.inner_text().strip() != "|" or lab.inner_text().strip() != "AI硬件试验台" or not title.inner_text().strip():
        raise ValueError("header must read Made by Z, separator, then project title")
    pos = [loc.bounding_box() for loc in (brand, divider, lab, title)]
    if any(not box for box in pos) or not pos[0]["x"] < pos[1]["x"] < pos[2]["x"]:
        raise ValueError("brand and platform identity must be visible in order")
    if pos[3]["x"] <= pos[2]["x"] and pos[3]["y"] < pos[2]["y"] + pos[2]["height"] - 1:
        raise ValueError("brand, divider and project title must be visible in order")
    view = bar.get_attribute("data-bench-view")
    def font_size(element):
        return element.evaluate("node=>parseFloat(getComputedStyle(node).fontSize)")
    compact = page.viewport_size["width"] <= 620
    width = page.viewport_size["width"]
    expected = (28, 18, 16)
    if any(abs(font_size(node) - px) > .15 for node, px in zip((brand, lab, title), expected)):
        raise ValueError("header type differs from the shared template")
    for field, family in ((brand, "Georgia"), (lab, "Segoe UI"), (title, "Segoe UI")):
        actual = field.evaluate("node => getComputedStyle(node).fontFamily.split(',')[0].replaceAll('\"','').trim()")
        if actual != family:
            raise ValueError("header font family differs from the shared template")
    if view not in ("model", "experiment", "hardware") or (expected_view and expected_view != view):
        raise ValueError("unexpected page type: " + str(view))
    if view != "experiment":
        if page.locator("nav, [data-tab]").count():
            raise ValueError("a standalone component should open directly, with no navigation")
    else:
        buttons = bar.locator("nav button:visible")
        labels = [s.strip() for s in buttons.all_inner_texts()]
        active = bar.locator('nav [aria-current="page"]')
        if any(abs(font_size(item) - 14) > .15 for item in buttons.all()):
            raise ValueError("navigation type differs from the shared template")
        if labels[:2] != ["硬件清单", "互动接线"] or active.count() != 1 or active.inner_text().strip() != "互动接线":
            raise ValueError("invalid experiment navigation or initial tab")
        if "代码" in labels and labels.index("代码") != 2:
            raise ValueError("the source tab belongs after the wiring tab")
        if compact:
            for button in buttons.all():
                box = button.bounding_box()
                if not box or box["x"] < -1 or box["x"] + box["width"] > width + 1:
                    raise ValueError("a mobile tab is clipped or offscreen")
        if page.viewport_size["width"] > 1100:
            nav = bar.locator("nav").bounding_box()
            if not nav or nav["x"] < pos[3]["x"] + pos[3]["width"] - 1:
                raise ValueError("navigation should follow the project title on desktop")
        if width > 1100:
            panel = page.locator("#panel, .inspector").first
            for selector, size in [("h2", 16), ("#part-list button,.module-grid strong", 14),
                                   ("#part-list small,.module-grid small", 13)]:
                field = panel.locator(selector).first
                if field.count() and abs(font_size(field) - size) > .15:
                    raise ValueError("wiring sidebar type differs from the shared template")
    return view


def check_final_firmware(page, required, manifest):
    data = page.locator("script#experiment")
    project = json.loads(data.text_content()) if data.count() else {}
    tab = page.locator(".bench-nav").get_by_role("button", name="烧录", exact=True)
    if not (required or requires_firmware(project) or tab.count()):
        return
    if not tab.count():
        raise ValueError("需烧录的项目缺少烧录入口。")
    flash = project.get("flash") or {}
    images = flash.get("images")
    chip = flash.get("chip")
    legacy = page.locator("script#firmware-data")
    if not images and legacy.count():
        payload = json.loads(legacy.text_content())
        images = payload.get("parts")
        chip = payload.get("chip") or chip
        if not chip and page.locator("#flash-confirm").count() and "ESP32-S3" in page.locator("#flash-confirm").text_content():
            chip = "ESP32-S3"
    check_firmware(images, chip, flash.get("flashBytes"), flash.get("partitionTableOffset", 0x8000))
    if manifest:
        from prepare_experiment import prepare
        expected, _ = prepare(manifest)
        target = expected.get("flash") or {}
        def records(items):
            return sorted((i["offset"], i["sha256"]) for i in items)
        if (target.get("chip") != chip or target.get("flashBytes") != flash.get("flashBytes")
                or target.get("partitionTableOffset", 0x8000) != flash.get("partitionTableOffset", 0x8000)
                or records(target.get("images", [])) != records(images)):
            raise ValueError("最终 HTML 中的固件与本项目构建记录不一致。")
    tab.click()
    section = page.locator("section#run:visible")
    button = section.get_by_role("button", name="烧录固件", exact=True)
    if button.count() != 1 or not button.is_enabled() or not button.is_visible():
        raise ValueError("最终页面需要可点击的「烧录固件」按钮，请用支持 Web Serial 的桌面 Chromium 验收")
    if not page.evaluate("!!navigator.serial && window.isSecureContext"):
        raise ValueError("验收浏览器没有可用的 Web Serial 接口")
    # Intercept only the native picker. The delivered click handlers and byte verification run normally.
    page.evaluate("""() => {
      const api=navigator.serial, previous=Object.getOwnPropertyDescriptor(api,"requestPort");
      window.benchPickerCalls=0;
      Object.defineProperty(api,"requestPort",{configurable:true,value:async()=>{
        window.benchPickerCalls++;
        throw new DOMException("Test cancelled before opening any port","NotFoundError");
      }});
      window.restoreBenchPicker=()=>previous?Object.defineProperty(api,"requestPort",previous):delete api.requestPort;
    }""")
    try:
        button.click()
        confirm = page.get_by_role("dialog").get_by_role("button", name="确认并选择串口", exact=True)
        confirm.click(timeout=10000)
        page.wait_for_function("window.benchPickerCalls === 1", timeout=5000)
        section.get_by_text("已取消选择设备。", exact=True).wait_for(timeout=5000)
    finally:
        page.evaluate("window.restoreBenchPicker()")
    page.locator(".bench-nav").get_by_role("button", name="互动接线", exact=True).click()
    print("烧录页：内嵌镜像、按钮、选串口和取消流程已验证。")


def check_inventory(page, project, standalone=False):
    table = page.get_by_role("table", name="硬件清单")
    if table.locator("th").all_inner_texts() != ["用途与数量", "推荐型号 / 购买关键词"]:
        raise ValueError("hardware inventory must use the two shared column headers")
    rows = table.locator("tbody tr").all()
    if not rows or any(len(row.locator("td").all()) != 2 for row in rows):
        raise ValueError("each inventory item needs exactly two cells")
    actual = [row.locator("td").all_text_contents() for row in rows]
    if actual != [[cell.strip() for cell in row] for row in project["hardwareList"]]:
        raise ValueError("采购清单显示的数量或型号与项目不一致")
    parent = "main" if standalone else "section"
    if table.inner_text().strip() != table.locator(f"xpath=ancestor::{parent}[1]").inner_text().strip():
        raise ValueError("unexpected content outside the inventory table")


def check_experiment_tabs(page, project):
    nav = page.locator(".bench-nav")
    nav.get_by_role("button", name="硬件清单", exact=True).click()
    check_inventory(page, project)
    if nav.get_by_role("button", name="代码", exact=True).count():
        nav.get_by_role("button", name="代码", exact=True).click()
        source = page.locator("#code pre:visible").first
        if not source.inner_text().strip() or abs(source.evaluate("e=>parseFloat(getComputedStyle(e).fontSize)") - 14) > .15:
            raise ValueError("source text needs the shared 14 px code style")
        stops = page.locator("#guide .stop")
        if stops.count():
            stops.last.click()
            number = stops.last.locator("small").inner_text().lstrip("L")
            if page.locator("#source .active .ln").inner_text() != number:
                raise ValueError("代码导读没有跳到对应源码行")
    if nav.get_by_role("button", name="烧录与状态", exact=True).count():
        raise ValueError("the firmware tab label must be 烧录")
    flash = nav.get_by_role("button", name="烧录", exact=True)
    if flash.count():
        flash.click()
        section = page.get_by_role("button", name="烧录固件", exact=True).locator("xpath=ancestor::section[1]")
        if section.locator("dt").all_inner_texts() != ["目标板", "USB 接口"] or not section.get_by_role("status").first.is_visible():
            raise ValueError("the flash panel needs target, USB port, action and status")
        if section.locator("#steps li:visible").all_text_contents() != project.get("run", {}).get("steps", []):
            raise ValueError("烧录页没有显示本项目的上手步骤")
        checks = project.get("checks", [])
        for selector, field in (("strong", "action"), ("article > p", "expect"), ("details p", "ifFailed")):
            rows = section.locator("#checks " + selector + ("" if field == "ifFailed" else ":visible"))
            if rows.all_text_contents() != [x[field] for x in checks if x.get(field)]:
                raise ValueError(f"实物自检没有显示 {field}")
        if checks:
            box = section.locator("#checks input").first
            box.check()
            if f"1 / {len(checks)}" not in section.locator("#test-progress").inner_text():
                raise ValueError("实物自检的进度没有更新")
            box.uncheck()
        opener = section.locator("#flash-open")
        if opener.count() and opener.is_enabled():
            opener.click()
            page.locator("#flash-start:enabled").wait_for(timeout=10000)
            page.locator("#flash-cancel").click()
    nav.get_by_role("button", name="互动接线", exact=True).click()


def check_walkthrough(page, project, mobile):
    if mobile:
        page.locator("#mobile-panel").click()
    start, card = page.locator("#walk-start"), page.locator("#walk-card")
    # Inspect the actual mounted parts, cables and connectors in the rendered scene.
    # Use a one-frame observer in the test browser only.
    page.evaluate("""() => {
        const proto=BenchThree.Scene.prototype, prev=proto.onBeforeRender;
        proto.onBeforeRender=function(...args){
            proto.onBeforeRender=prev;
            window.walkScene=this;
            return prev.apply(this,args);
        };
    }""")
    start.click(timeout=4500)
    frame(page)
    if not card.is_visible():
        raise ValueError("无法打开分步搭建")
    # Exercise every step; reading current DOM socket labels avoids baking
    # the initial board positions into the guide.
    result = page.evaluate("""() => {
        const card=document.querySelector('#walk-card'), next=document.querySelector('#walk-next');
        const steps=card.querySelector('progress').max, wires=[], parts=[], meshes=[];
        const data=JSON.parse(document.querySelector('#experiment').textContent);
        const feeds=new Set(data.wires.filter(w=>w.from[0]==='bench-psu').map(w=>w.id));
        window.walkScene.traverse(mesh=>{if(mesh.userData.wire)meshes.push(mesh)});
        const verify=(ids,installed=parts)=>{
            const wanted=new Set([...data.breadboards.map(b=>b.id), ...installed]);
            if(ids.some(id=>feeds.has(id)))wanted.add('bench-psu');
            const visible=new Set();
            window.walkScene.traverseVisible(m=>{if(m.userData.part)visible.add(m.userData.part)});
            for(const p of data.parts){
                if(visible.has(p.id)!==wanted.has(p.onboard||p.id))
                    throw Error("搭建步骤中的元件显示不符 · "+p.id);
            }
            const expected=new Set(ids), seen=new Set();
            for(const mesh of meshes){
                const id=mesh.userData.wire;
                if(mesh.visible!==expected.has(id))
                    throw Error("搭建步骤显示的线或插头不符 · "+id);
                if(mesh.visible && !mesh.userData.sleeve)seen.add(id);
            }
            if(seen.size!==expected.size)throw Error("缺少本步的跳线");
        };
        if(!steps || steps>4096)throw Error("分步搭建计数无效");
        verify([]);
        for(let i=1;i<steps;i++){
            next.click();
            const detail=card.querySelector('.walk-detail').textContent;
            if(card.dataset.part){
                if(wires.length)throw Error("插元件时不应提前接线");
                parts.push(card.dataset.part);
                if(!detail.includes("元件插脚"))throw Error("分步搭建缺少插脚孔位");
                verify([]);
                document.querySelector('#walk-prev').click();
                verify([],parts.slice(0,-1));
                next.click();
            }
            if(card.dataset.wire){
                const row=document.querySelector('#wire-list [aria-pressed=true]');
                if(!row || row.dataset.wireId!==card.dataset.wire ||
                   [row.dataset.fromSocket,row.dataset.toSocket].some(s=>s&&!detail.includes(s)))
                    throw Error("分步搭建的接线或孔位不一致");
                wires.push(row.dataset.wireId);
                if(wires.length===1||feeds.has(card.dataset.wire)){
                    verify(wires);
                    document.querySelector('#walk-prev').click();
                    verify(wires.slice(0,-1));
                    next.click();
                }
            }
            verify(wires);
        }
        return {parts,wires};
    }""")
    board_ids = {b["id"] for b in project["breadboards"]}
    ids = [p["id"] for p in project["parts"] if p["id"] not in board_ids | {"bench-psu"} and not p.get("onboard")]
    controller = (project.get("electrical", {}).get("controller") or project.get("firmwareBuild", {}).get("part")
                  or project.get("flash", {}).get("part"))
    ids.sort(key=lambda key: key != controller)
    if result["parts"] != ids or sorted(result["wires"]) != sorted(w["id"] for w in project["wires"] if w["status"] == "confirmed"):
        raise ValueError("分步搭建漏掉零件或接线")
    page.locator("#walk-prev").click()
    if project.get("flash"):
        page.locator("#walk-next").click()
        page.locator("#walk-next").click()
        if not page.locator("#flash-open").is_visible():
            raise ValueError("搭建结束后没有打开烧录与自检")
        page.locator(".bench-nav").get_by_role("button", name="互动接线", exact=True).click()
    else:
        card.get_by_role("button", name="退出", exact=True).click()
        if mobile:
            page.locator("#mobile-panel").click()
    if not page.evaluate("""() => {
        let visible=true;
        window.walkScene.traverse(m=>{if((m.userData.wire||m.userData.part)&&!m.visible)visible=false});
        delete window.walkScene;
        return visible;
    }"""):
        raise ValueError("退出搭建后未恢复完整装配")


def check_wire_selection(page, project, mobile=False):
    check_walkthrough(page, project, mobile)
    if not project["wires"] or not page.locator("#wire-list").count():
        return
    if mobile:
        page.locator("#mobile-panel").click()
    row = page.locator("#wire-list button").first
    row.click()
    if row.get_attribute("aria-pressed") != "true" or row.get_attribute("data-focus") != "focus":
        raise ValueError("点选接线后未突出显示该线")
    if page.locator("#wire-list button:not([aria-pressed=true]):not([data-focus=muted])").count():
        raise ValueError("选择接线后其余接线没有淡化")
    if any(row.get_attribute(a) for a in ("data-from-socket", "data-to-socket")) and not row.locator(".socket-pair").text_content():
        raise ValueError("选择接线后缺少面包板孔位")
    page.locator("#reset").click()
    if page.locator("#wire-list button:not([data-focus=rest])").count():
        raise ValueError("复位没有清除接线选择")
    if not mobile and page.locator("#fullscreen").count():
        toggle = page.locator("#fullscreen")
        toggle.click()
        page.wait_for_function("document.fullscreenElement || document.querySelector('#workspace.is-expanded')")
        toggle.click()
        page.wait_for_function("!document.fullscreenElement && !document.querySelector('#workspace.is-expanded')")


def check_model_facts(page):
    button = page.get_by_role("button", name="模型资料", exact=True)
    if not button.count():
        return
    button.click()
    panel = page.locator("#" + button.get_attribute("aria-controls"))
    box = panel.bounding_box()
    width = page.viewport_size["width"]
    if not box or box["x"] < -1 or box["x"] + box["width"] > width + 1:
        raise ValueError("model information is clipped at this viewport width")
    page.keyboard.press("Escape")
    if panel.is_visible() or button.get_attribute("aria-expanded") != "false":
        raise ValueError("model information should close with Escape")


def inspect(page, canvas_selector):
    fallback = page.locator("#render-note:visible")
    if fallback.count():
        raise ValueError("the 3D scene failed to start: " + (fallback.get_attribute("data-reason") or fallback.inner_text().strip()))
    surfaces = page.locator(canvas_selector).all()
    visible = [(s, s.bounding_box()) for s in surfaces if s.is_visible()]
    if not visible:
        raise ValueError("no visible canvas on the initial tab")
    canvas, bounds = max(visible, key=lambda item: item[1]["width"] * item[1]["height"])
    if not canvas.evaluate("el => !!(el.getContext('webgl2') || el.getContext('webgl'))"):
        raise ValueError("the main canvas has no WebGL context")
    return canvas, bounds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument("--capture", required=True, type=Path)
    parser.add_argument("--browser", help="optional path to an installed Chromium or Chrome")
    parser.add_argument("--canvas", default="canvas")
    parser.add_argument("--view", choices=("experiment", "model", "hardware"), help="expected page type")
    parser.add_argument("--require-firmware", action="store_true", help="require the flash tab and embedded application")
    parser.add_argument("--wiring-preview", action="store_true", help="inspect an explicitly labelled wiring preview only")
    parser.add_argument("--manifest", type=Path, help="compare the delivered firmware to the current project build")
    parser.add_argument("--hardware-manifest", type=Path, help="check the finished page against this project's component references")
    args = parser.parse_args()
    page_path = args.html.resolve()
    if page_path.suffix.lower() not in {".html", ".htm"} or not page_path.is_file():
        parser.exit(2, "Pass the standalone HTML file that will be delivered to the user.\n")
    try:
        from playwright.sync_api import sync_playwright
        from PIL import Image  # Required for pixel comparison.
    except ImportError:
        parser.exit(2, "当前 Python 缺少网页验收依赖，请使用该 Python 安装 playwright 和 pillow 后续跑。\n")
    args.capture.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as playwright:
            candidates = [os.getenv("WORKBENCH_BROWSER"), shutil.which("chromium"), shutil.which("google-chrome"),
                          playwright.chromium.executable_path, "C:/Program Files/Google/Chrome/Application/chrome.exe",
                          "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                          "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
            binary = args.browser or next((path for path in candidates if path and Path(path).is_file()), None)
            if not binary or (not Path(binary).is_file() and not shutil.which(binary)):
                raise ValueError("找不到验收浏览器。用 --browser 指向已安装的桌面 Chrome 或 Edge 后续跑。")
            browser = playwright.chromium.launch(executable_path=binary, headless=True,
                args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
            context = browser.new_context(viewport={"width": 1440, "height": 900}, offline=True)
            context.add_init_script("(" + VIEW_PROBE + ")()")
            page = context.new_page()
            errors, external = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            bundled_preview = page_path == EXAMPLE.with_name("preview.html")
            page.on("request", lambda request: external.append(request.url)
                    if request.url.startswith(("http://", "https://")) or (
                        request.url.startswith("file:") and request.url != page_path.as_uri() and not bundled_preview) else None)
            page.goto(page_path.as_uri(), wait_until="load")
            frame(page)
            if args.wiring_preview:
                declared = json.loads(page.locator("script#experiment").text_content()).get("delivery")
                if (args.require_firmware or declared != "wiring-preview"
                        or page.get_by_role("button", name="固件待编译", exact=True).count() != 1
                        or page.locator("#flash-open, #firmware-data").count()):
                    raise ValueError("仅验收用户明确索取的接线预览。完整实验仍需编译及烧录入口")
            else:
                check_final_firmware(page, args.require_firmware, args.manifest or args.hardware_manifest)
            view = check_header(page, args.view)
            embedded = page.locator("script#experiment")
            if embedded.count() != 1:
                raise ValueError("embed the checked project data in script#experiment")
            project = json.loads(embedded.text_content())
            material_manifest = args.hardware_manifest or args.manifest
            if (project.get("hardwareVerification") or {}).get("kind") in MATERIAL_RECEIPTS and not material_manifest:
                raise ValueError("验收实物项目时，请用 --hardware-manifest 指向对应的 experiment.json。")
            check_review_receipt(project, material_manifest)
            if (project.get("hardwareVerification") or {}).get("kind") in MATERIAL_RECEIPTS:
                check_delivered_model(page, material_manifest)
            if view != project.get("view"):
                raise ValueError("页面类型与项目不一致")
            if view == "hardware":
                for width, height, capture in [(1440, 900, "initial"), (390, 844, "mobile"), (320, 740, "narrow")]:
                    page.set_viewport_size({"width": width, "height": height})
                    frame(page)
                    check_header(page, view)
                    check_inventory(page, project, standalone=True)
                    if page.evaluate("document.documentElement.scrollWidth > innerWidth+2"):
                        raise ValueError("horizontal overflow in shopping list")
                    page.screenshot(path=args.capture / (capture + ".png"))
                if errors or external:
                    raise ValueError(f"page errors={errors}; external requests={external}")
                print("hardware | standalone offline purchase list | desktop, mobile and narrow layouts verified")
                return 0
            if view == "experiment":
                check_prototype(project)
                check_source_constants(project)
            check_model_evidence(project["parts"], project["wires"])
            canvas, box = inspect(page, args.canvas)
            if box["width"] < 1440 * .60 or box["height"] < 900 * .70 or box["y"] > 900 * .16:
                raise ValueError("the first-view canvas does not occupy the main desktop working area")
            page.screenshot(path=args.capture / "initial.png")
            before = canvas.screenshot()
            # Orbit from clear tabletop near the edge to avoid selecting a component.
            x, y = box["x"] + box["width"] * .12, box["y"] + box["height"] * .24
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + box["width"] * .15, y + box["height"] * .10, steps=12)
            page.mouse.up()
            frame(page)
            difference = changed_fraction(before, canvas.screenshot())
            page.screenshot(path=args.capture / "orbited.png")
            if difference < .012:
                raise ValueError(f"orbit did not appreciably change the scene ({difference:.1%} changed)")
            if view == "experiment":
                check_rail_sockets(page, project, check_mounted_parts(page, project))
                check_right_drag(page, canvas, box)
                check_experiment_tabs(page, project)
                check_wire_selection(page, project)
            page.set_viewport_size({"width": 390, "height": 844})
            page.reload(wait_until="load")
            frame(page)
            check_header(page, view)
            inspect(page, args.canvas)
            if page.evaluate("document.documentElement.scrollWidth > innerWidth+2"):
                raise ValueError("horizontal overflow on mobile")
            page.screenshot(path=args.capture / "mobile.png")
            if view == "model":
                check_model_facts(page)
            else:
                check_experiment_tabs(page, project)
                check_wire_selection(page, project, mobile=True)
            if errors or external:
                raise ValueError(f"page errors={errors}; external requests={external}")
            browser.close()
            pan_result = " | right-drag pan verified" if view == "experiment" else ""
            print(f"{view} | Made by Z header | Offline WebGL | orbit changed {difference:.1%} of canvas pixels{pan_result} | desktop and mobile captured")
            return 0
    except Exception as error:
        print(f"check failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

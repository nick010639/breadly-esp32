"""Render actual project parts next to their current reference images, before delivery."""
import argparse
import base64
import colorsys
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from hardware_review import MATERIAL_RECEIPTS, comparison_input, comparison_path, local_file, source_ref
from prepare_experiment import prepare

ASSETS = Path(__file__).resolve().parents[1] / "assets/physical-bench"


def open_reference(path, view):
    from PIL import Image, ImageOps, UnidentifiedImageError
    page = view.get("page", 1)
    if path.suffix.lower() == ".pdf":
        if not shutil.which("pdftoppm"):
            raise ValueError("请安装 Poppler 后用现有 PDF 的对应页生成对照图")
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "ref"
            subprocess.run(["pdftoppm", "-r", "144", "-f", str(page), "-l", str(page), "-singlefile",
                            "-png", str(path), str(out)], check=True, capture_output=True)
            with Image.open(out.with_suffix(".png")) as src:
                image = src.convert("RGB")
    else:
        try:
            with Image.open(path) as src:
                src.seek(page-1)
                image = ImageOps.exif_transpose(src).convert("RGB")
        except UnidentifiedImageError:
            if page != 1 or not shutil.which("ffmpeg"):
                raise ValueError("本机需要对应的图像解码器来读取已有附件 "+path.name)
            data = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-frames:v", "1",
                                   "-f", "image2pipe", "-vcodec", "png", "pipe:1"], capture_output=True, check=True)
            with Image.open(BytesIO(data.stdout)) as src:
                image = src.convert("RGB")
    box = view.get("crop")
    if box:
        if box[2] > image.width or box[3] > image.height:
            raise ValueError(path.name+" 的裁切超过了原图")
        image = image.crop(box)
    return image


def landmark_color(image, xy):
    from PIL import ImageStat
    x, y = xy[0]*image.width, xy[1]*image.height
    radius = max(2, min(image.size)*.018)
    patch = image.crop((max(0, int(x-radius)), max(0, int(y-radius)),
                        min(image.width, int(x+radius)+1), min(image.height, int(y+radius)+1)))
    return colorsys.rgb_to_hsv(*(value/255 for value in ImageStat.Stat(patch.convert("RGB")).median))


def comparison_png(original, render, view, signature):
    from PIL import Image, ImageDraw, ImageOps, PngImagePlugin
    page = Image.new("RGB", (1120, 560), "#f2f1ed")
    pen = ImageDraw.Draw(page)
    binary = base64.b64decode(render["image"].split(",", 1)[1], validate=True)
    with Image.open(BytesIO(binary)) as model:
        for mark, xy in zip(view["landmarks"], render["marks"]):
            if mark.get("color") and xy and all(0<=v<=1 for v in xy):
                h1,s1,_ = landmark_color(original, mark["xy"])
                h2,s2,_ = landmark_color(model, xy)
                gap = min(abs(h2-h1), 1-abs(h2-h1))
                if (s1>=.25 and (gap>.09 or s2<.18)) or (s1<.15 and s2>.40):
                    render["errors"].append(mark["mesh"]+" 的可辨识颜色与照片不同")
        for i, (im, points, title) in enumerate([
            (original, [p["xy"] for p in view["landmarks"]], "REFERENCE"),
            (model, render["marks"], "FINAL MODEL"),
        ]):
            image = ImageOps.contain(im.convert("RGB"), (530, 495), Image.Resampling.LANCZOS)
            x, y = i*560 + (560-image.width)//2, 30 + (510-image.height)//2
            page.paste(image, (x,y))
            pen.text((i*560+16, 12), title, fill="#252a2a")
            for n, point in enumerate(points, 1):
                if point is None:
                    continue
                px, py = x+point[0]*image.width, y+point[1]*image.height
                pen.ellipse((px-6,py-6,px+6,py+6), outline="#ff3f86", width=2)
                pen.text((px+7,py-13), str(n), fill="white", stroke_width=2, stroke_fill="#7e1440")
    info = PngImagePlugin.PngInfo()
    info.add_text("workbench-comparison", signature)
    out = BytesIO()
    page.save(out, format="PNG", pnginfo=info)
    return out.getvalue()


def capture(manifest, model, requested=None, browser_path=None):
    from playwright.sync_api import sync_playwright
    manifest = manifest.resolve()
    root = manifest.parent
    raw = json.loads(manifest.read_text(encoding="utf-8-sig"))
    record = json.loads(local_file(root, "model-review.json").read_text(encoding="utf-8-sig"))
    model = model.resolve() if model else local_file(root, record.get("modelFile", "models.js"))
    prepared, _ = prepare(manifest, model, for_model_review=True)
    if prepared.get("hardwareVerification", {}).get("kind") not in MATERIAL_RECEIPTS:
        raise ValueError("此命令用于本次实物项目")
    materials = local_file(root, raw.get("hardwareReview", "hardware-review.json"))
    items = json.loads(materials.read_text(encoding="utf-8-sig"))["items"]
    model_hash = hashlib.sha256(model.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    print("modelSha256", model_hash, flush=True)
    keys = [p["id"] for p in raw["parts"] if not p.get("onboard")]
    if requested and not set(requested).issubset(keys):
        raise ValueError("指定的零件不在本次实物清单中")
    errors, hashes = [], {}
    with sync_playwright() as pw:
        paths = [browser_path, os.getenv("WORKBENCH_BROWSER"), shutil.which("chromium"), shutil.which("google-chrome"),
                 "C:/Program Files/Google/Chrome/Application/chrome.exe", pw.chromium.executable_path]
        executable = next((s for s in paths if s and Path(s).is_file()), None)
        if not executable or (browser_path and not Path(browser_path).is_file()):
            raise ValueError("请用 --browser 指定已安装的 Chrome 或 Chromium")
        browser = pw.chromium.launch(executable_path=executable, headless=True,
                                     args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader"])
        page = browser.new_page(offline=True)
        for script in ["three-lighting.js","three-kit.min.js","model-tools.js","review-view.js"]:
            page.add_script_tag(content=(ASSETS/script).read_text(encoding="utf-8"))
        page.add_script_tag(content=model.read_text(encoding="utf-8-sig"))
        for key in requested or keys:
            item, decision = items[key], record.get("parts", {}).get(key, {})
            photos = sorted({source_ref(p, materials.parent, hashes, photo=True) for p in item["photos"]})
            signature = comparison_input(raw, key, model_hash, photos, item, decision)
            view = decision["view"]
            original = open_reference(local_file(materials.parent, view["photo"]), view)
            result = page.evaluate("args=>captureBenchPart(args)", {"project":prepared,"id":key,"view":view})
            image = comparison_png(original, result, view, signature)
            path = comparison_path(root, key, signature)
            path.parent.mkdir(exist_ok=True)
            draft = path.with_suffix(".draft.png")
            if result["errors"]:
                errors.extend(result["errors"])
                path = draft
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
                temp.write(image)
            try:
                os.replace(temp.name, path)
                if path != draft:
                    draft.unlink(missing_ok=True)
            finally:
                Path(temp.name).unlink(missing_ok=True)
            print(key, path, hashlib.sha256(image).hexdigest(), flush=True)
        browser.close()
    if errors:
        raise ValueError("\n".join(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("models", type=Path, nargs="?")
    parser.add_argument("--part", nargs="+")
    parser.add_argument("--browser")
    args = parser.parse_args()
    try:
        capture(args.manifest, args.models, args.part, args.browser)
    except (OSError, ValueError, RuntimeError, EOFError, ImportError, subprocess.SubprocessError) as exc:
        parser.exit(1, str(exc)+"\n")


if __name__ == "__main__":
    main()

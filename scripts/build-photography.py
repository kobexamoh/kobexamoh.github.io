"""Generate static gallery markup and WebP assets; the site needs no runtime build.

Run with a Python environment containing Pillow:
    python scripts/build-photography.py

Source JPEGs remain in photography/<category>/ and are excluded from Git.
Selection, descriptions and display order live in photography/gallery.json.
JPEGs omitted from the manifest remain local and are not included in the gallery.
After editing descriptions, use --html-only to refresh markup without encoding.
"""

import argparse
import html
import json
import re
from pathlib import Path
from urllib.parse import quote

from PIL import Image, ImageOps, features


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "photography"
OUTPUT = ROOT / "img" / "photography" / "webp"
START = "                    <!-- Photography gallery: start -->"
END = "                    <!-- Photography gallery: end -->"
SIZES = (
    "(min-width: 1400px) 300px, (min-width: 1200px) 390px, "
    "(min-width: 992px) 322px, (min-width: 768px) 316px, "
    "(min-width: 576px) 226px, calc(100vw - 72px)"
)


def build(html_only=False):
    if not features.check("webp"):
        raise RuntimeError("This Pillow installation needs WebP support.")
    categories = json.loads((SOURCE / "gallery.json").read_text())
    page = SOURCE / "index.html"
    before, remainder = page.read_text().split(START)
    _, after = remainder.split(END)
    lines = [START]
    total_bytes = 0
    image_count = 0
    destinations = set()

    # Validate the complete manifest before writing any generated files.
    sources = set()
    for category in categories:
        for entry in category["images"]:
            source = (SOURCE / category["id"] / entry["file"]).resolve()
            if not source.is_relative_to(SOURCE) or not source.is_file():
                raise ValueError(f"Missing or invalid source: {source.name}")
            if source in sources:
                raise ValueError("Every source needs exactly one entry.")
            sources.add(source)
    for category in categories:
        category_id = category["id"]
        title = html.escape(category["title"])
        folder = OUTPUT / category_id
        folder.mkdir(parents=True, exist_ok=True)
        lines.extend([
            f'                    <section class="photography-section mb-5" id="{category_id}" aria-labelledby="{category_id}-heading">',
            f'                        <h2 class="fs-4" id="{category_id}-heading">{title}</h2>',
            '                        <div class="photography-gallery">',
        ])
        for entry in category["images"]:
            source = SOURCE / category_id / entry["file"]
            stem = re.sub(r"[^a-z0-9]+", "-", source.stem.lower()).strip("-")
            variants = []
            with Image.open(source) as original:
                image = ImageOps.exif_transpose(original).convert("RGB")
                profile = original.info.get("icc_profile", b"")
                widths = sorted({min(width, image.width) for width in (480, 960, 1600)})
                for width in widths:
                    height = round(image.height * width / image.width)
                    destination = folder / f"{stem}-{width}w.webp"
                    if destination in destinations:
                        raise ValueError(f"Duplicate output name: {destination.name}")
                    destinations.add(destination)
                    if not html_only:
                        resized = image.resize((width, height), Image.Resampling.LANCZOS)
                        resized.save(destination, "WEBP", quality=78, method=6, icc_profile=profile)
                    with Image.open(destination) as check:
                        check.load()
                        if check.size != (width, height) or check.getexif() or check.info.get("xmp"):
                            raise ValueError(f"Invalid dimensions or metadata: {destination.name}")
                    total_bytes += destination.stat().st_size
                    url = "/" + quote(destination.relative_to(ROOT).as_posix())
                    variants.append((url, width, height))
            default = next((v for v in variants if v[1] >= 960), variants[-1])
            srcset = ", ".join(f"{url} {width}w" for url, width, _ in variants)
            loading = "eager" if image_count < 2 else "lazy"
            priority = ' fetchpriority="high"' if image_count == 0 else ""
            pending = ' data-alt-pending="true"' if not entry["alt"].strip() else ""
            lines.extend([
                '                            <div class="photography-image">',
                f'                                <img src="{default[0]}"',
                f'                                    srcset="{srcset}"',
                f'                                    sizes="{SIZES}"',
                f'                                    width="{default[1]}" height="{default[2]}"',
                f'                                    alt="{html.escape(entry["alt"], quote=True)}"',
                f'                                    loading="{loading}" decoding="async"{priority}{pending}>',
                '                            </div>',
            ])
            image_count += 1
        lines.extend(["                        </div>", "                    </section>"])
    lines.append(END)
    page.write_text(before + "\n".join(lines) + after)
    action = "Checked" if html_only else "Generated"
    print(f"{action} {len(destinations)} WebPs for {image_count} photographs.")
    print(f"All variants combined: {total_bytes / 1024**2:.2f} MiB.")
    pending_count = sum(not entry["alt"].strip() for category in categories for entry in category["images"])
    print(f"Descriptions awaiting Kobe's review in photography/gallery.json: {pending_count}.")
    print("JPEG sources are unchanged. Obsolete generated assets are never deleted automatically.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html-only", action="store_true", help="Reuse existing WebPs after editing image descriptions.")
    build(html_only=parser.parse_args().html_only)

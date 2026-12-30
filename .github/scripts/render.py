import json
import os
from datetime import datetime
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright
import requests

WIDTH, HEIGHT = 400, 300
ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "output"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# 嚴格 4 色盤：黑、白、紅、黃（可按你張貓狗日記版面微調）
PALETTE_RGB = [
    (0, 0, 0),        # 0: Black
    (255, 255, 255),  # 1: White
    (214, 39, 40),    # 2: Red
    (242, 183, 5),    # 3: Yellow
]


def load_schedule() -> dict:
    url = os.environ.get("GAS_JSON_URL", "").strip()
    if url:
        resp = requests.get(url, timeout=20)
        resp.raise_for_status()
        return resp.json()
    sample = ROOT / "data" / "sample_schedule.json"
    if sample.exists():
        return json.loads(sample.read_text(encoding="utf-8"))
    return {"events": []}


def build_html(data: dict) -> str:
    template = (ROOT / "templates" / "calendar.html").read_text(encoding="utf-8")
    now = datetime.now()
    payload = json.dumps(
        {
            "generated_at": now.strftime("%H:%M"),
            "date_str": now.strftime("%Y.%m"),
            "day": now.day,
            "weekday_en": now.strftime("%a").upper(),
            "events": data.get("events", [])[:5],
        },
        ensure_ascii=False,
    )
    return template.replace("__DATA_JSON__", payload)


def quantize_4color(img: Image.Image) -> tuple[Image.Image, bytes]:
    img = img.convert("RGB").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    pixels = img.load()
    out_img = Image.new("RGB", (WIDTH, HEIGHT))
    out_px = out_img.load()

    # 2-bit per pixel (4 pixels per byte): 00=Black, 01=White, 10=Red, 11=Yellow
    packed = bytearray()

    for y in range(HEIGHT):
        byte_val = 0
        bit_pos = 6
        for x in range(WIDTH):
            r, g, b = pixels[x, y]
            best_idx = 0
            best_dist = 10**9
            for idx, (pr, pg, pb) in enumerate(PALETTE_RGB):
                dist = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2
                if dist < best_dist:
                    best_dist = dist
                    best_idx = idx
            out_px[x, y] = PALETTE_RGB[best_idx]
            byte_val |= (best_idx & 0x03) << bit_pos
            if bit_pos == 0:
                packed.append(byte_val)
                byte_val = 0
                bit_pos = 6
            else:
                bit_pos -= 2

    return out_img, bytes(packed)


def main():
    data = load_schedule()
    html = build_html(data)
    tmp_html = OUT_DIR / "_temp.html"
    raw_png = OUT_DIR / "_raw.png"
    tmp_html.write_text(html, encoding="utf-8")

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
        page.goto(tmp_html.as_uri(), wait_until="networkidle")
        page.screenshot(path=str(raw_png), full_page=False)
        browser.close()

    q_img, packed_2bp = quantize_4color(Image.open(raw_png))
    q_img.save(OUT_DIR / "calendar_4color.png")
    (OUT_DIR / "calendar_2bp.bin").write_bytes(packed_2bp)

    tmp_html.unlink(missing_ok=True)
    raw_png.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

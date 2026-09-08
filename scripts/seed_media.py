#!/usr/bin/env python3
"""Generate Meridian PetroFab seed media: scanned inspection report PDF, P&ID PNG,
and a handwritten field note. Pure local rendering (no external calls)."""
import os
import random
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARIAL = "/System/Library/Fonts/Supplemental/Arial.ttf"
ARIAL_BD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
COMIC = "/System/Library/Fonts/Supplemental/Comic Sans MS.ttf"
OUT_A = os.path.join(ROOT, "workspace", "inputs", "demo_a")
OUT_C = os.path.join(ROOT, "media", "seed")
os.makedirs(OUT_A, exist_ok=True)
os.makedirs(OUT_C, exist_ok=True)


def font(path, size): return ImageFont.truetype(path, size)


def text(d, xy, s, f, fill=(15, 15, 15)):
    d.text(xy, s, font=f, fill=fill)


def scanify(img, angle=0.5, noise=6):
    """Rotate slightly, add gaussian noise and faint horizontal streaks -> 'scanned' look."""
    img = img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=255)
    arr = np.asarray(img).astype(np.int16)
    arr = arr + np.random.normal(0, noise, arr.shape)
    h, w = arr.shape[:2]
    for y in range(0, h, 5):
        if random.random() < 0.4:
            arr[y, :] = arr[y, :] - random.randint(2, 8)
    arr = np.clip(arr, 0, 255).astype(np.uint8)
    return Image.fromarray(arr)


def render_inspection_form():
    W, H = 1650, 2290
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    f = lambda s: font(ARIAL, s)
    fb = lambda s: font(ARIAL_BD, s)

    # outer border
    d.rectangle([30, 30, W - 30, H - 30], outline=(0, 0, 0), width=4)
    d.rectangle([42, 42, W - 42, H - 42], outline=(0, 0, 0), width=1)

    # header band
    d.rectangle([42, 42, W - 42, 190], fill=(24, 52, 88))
    text(d, (80, 58), "MERIDIAN PETROFAB LTD. — KOSIYA SITE (KS)", fb(44), (255, 255, 255))
    text(d, (80, 118), "INSPECTION REPORT  ·  EXTERNAL PRESSURE VESSEL", fb(30), (210, 225, 245))
    text(d, (80, 160), "Doc No: IR-V203-007", f(24), (200, 210, 230))

    # meta grid: two side-by-side columns of label/value rows
    def col(x0, rows):
        y = 230
        for label, value in rows:
            text(d, (x0, y), label.upper(), fb(21), (80, 80, 80))
            text(d, (x0, y + 30), value, f(27))
            y += 64
    col(80, [
        ("Vessel / Tag", "V-203 Secondary Reformer Feed Preheater"),
        ("Unit", "Secondary Reformer Unit (SRU)"),
        ("Service / Medium", "SRU Feed Preheat  ·  feed gas"),
        ("Material / CML basis", "SA-516 Gr.70 (shell 14.0, head 12.0)"),
        ("P&ID Ref", "KS-SRU-P&ID-2210 (Rev 4)"),
        ("Design t_min", "7.0 mm"),
    ])
    col(960, [
        ("Insulation", "Cellular glass, ~9 yrs"),
        ("Last external inspection", "2024-11"),
        ("Inspection type", "External UT — CUI survey"),
        ("Inspector", "R. Krishnamurthy"),
        ("Witness / Review", "D. Nair — Process Safety"),
        ("Classification", "Cat-C"),
    ])

    # classification stamp
    d.rectangle([W - 620, 620, W - 110, 740], outline=(178, 34, 34), width=3)
    text(d, (W - 600, 645), "CLASSIFICATION", fb(22), (178, 34, 34))
    text(d, (W - 600, 685), "Cat-C — DO NOT DEFER", fb(28), (178, 34, 34))

    # UT findings table
    ty = 790
    text(d, (80, ty), "UT THICKNESS FINDINGS (mm)", fb(26))
    ty += 46
    cols = [("CML", 140), ("Location", 660), ("t_orig", 150), ("t_min", 150), ("t_rem", 150), ("Status", 240)]
    x = 80
    top = ty
    d.rectangle([80, top, 1590, top + 58], fill=(230, 236, 244))
    for name, cw in cols:
        text(d, (x + 14, top + 14), name, fb(23))
        x += cw
    ty = top + 58
    data = [
        ("N4", "Top head — PSV nozzle", "14.0", "7.0", "12.8", "OK"),
        ("N7", "Lower shell — insulation penetration (CUI suspect)", "14.0", "7.0", "5.4", "BELOW t_min"),
        ("S1", "Shell mid-wall  180 deg", "14.0", "7.0", "11.9", "OK"),
        ("S2", "Shell mid-wall  300 deg", "14.0", "7.0", "10.1", "OK"),
        ("B1", "Bottom head", "12.0", "7.0", "10.4", "OK"),
    ]
    for i, r in enumerate(data):
        x = 80
        for j, (name, cw) in enumerate(cols):
            fill = (178, 34, 34) if (i == 1 and j == 4) else (15, 15, 15)
            tf = fb(23) if (i == 1) else f(23)
            text(d, (x + 14, ty + 14), r[j], tf, fill)
            x += cw
        d.line([80, ty, 1590, ty], fill=(210, 210, 210), width=1)
        ty += 58
    d.line([80, ty, 1590, ty], fill=(0, 0, 0), width=2)

    # observations
    ty += 36
    text(d, (80, ty), "OBSERVATIONS & RECOMMENDATIONS", fb(26)); ty += 50
    bullets = [
        "At CML N7 the insulation was removed and found WET (cellular glass, water ingress); active rusting and pitting",
        "over an approx 250 mm x 180 mm zone at the nozzle N7 shell penetration. Jacketing is damaged at the condensate",
        "drip path from KO-2211 which crosses the shell near N7 — likely the water ingress source.",
        "Lowest UT reading at N7 is 5.4 mm — BELOW t_min 7.0 mm (~24% loss of original 14.0 mm). Loss is localised to the",
        "N7 zone; all other CMLs remain above t_min. Fitness-for-service (API 579) assessment recommended for the N7 zone.",
        "Recommendation: Cat-C — do not defer. Plan shell repair / weld overlay at the earliest available unit window;",
        "renew insulation (hydrophobic), apply CUI-resistant coating; re-inspect nozzle penetrations N3 and N6.",
    ]
    for b in bullets:
        text(d, (80, ty), "•  " + b, f(24))
        ty += 44

    # signature block
    d.line([80, H - 320, 700, H - 320], fill=(0, 0, 0), width=1)
    text(d, (80, H - 300), "Inspected by: R. Krishnamurthy (Chief Engineer — Inspection)", f(22))
    d.line([880, H - 320, 1590, H - 320], fill=(0, 0, 0), width=1)
    text(d, (880, H - 300), "Reviewed by: D. Nair (Process Safety)   ·   Date: 28-AUG-2026", f(22))
    return img


def render_pid():
    W, H = 1800, 1150
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    f = lambda s: font(ARIAL, s)
    fb = lambda s: font(ARIAL_BD, s)
    BLUE, RED, GREEN = (20, 60, 160), (190, 30, 30), (20, 120, 60)
    text(d, (40, 22), "KS-SRU-P&ID-2210  (Rev 4) — V-203 FEED PREHEAT & CONDENSATE AREA", fb(30))

    # line from E-201 (left)
    d.line([40, 500, 210, 500], fill=BLUE, width=6)
    text(d, (48, 470), "14\"-P-2210-3CL4  (from E-201)", f(20), BLUE)
    # control valve FV-2214
    d.rectangle([210, 452, 300, 548], outline=(0, 0, 0), width=3)
    d.line([210, 500, 300, 500], fill=BLUE, width=6)
    text(d, (200, 415), "FV-2214", fb(22))
    # line continues to V-203 N1
    d.line([300, 500, 520, 500], fill=BLUE, width=6)
    # bypass
    d.line([210, 560, 210, 720, 470, 720, 470, 560], fill=BLUE, width=3)
    text(d, (220, 690), "bypass 2\"-P-2210-1CL2", f(18), BLUE)
    # V-203 vertical vessel
    xv, yv, vw, vh = 560, 260, 260, 560
    d.ellipse([xv, yv, xv + vw, yv + 70], outline=(0, 0, 0), width=4)          # top head
    d.rectangle([xv, yv + 35, xv + vw, yv + vh - 35], outline=(0, 0, 0), width=4)
    d.ellipse([xv, yv + vh - 35, xv + vw, yv + vh], outline=(0, 0, 0), width=4)  # bottom head
    # internal support rings (dashed-ish)
    for yy in (yv + 180, yv + 360, yv + 480):
        d.ellipse([xv + 6, yy, xv + vw - 6, yy + 14], outline=(150, 150, 150), width=2)
    text(d, (xv + 60, yv + 120), "V-203", fb(34))
    text(d, (xv + 40, yv + 160), "Feed Preheater", f(18))
    text(d, (xv + 30, yv + 330), "t_min 7.0", f(16))
    text(d, (xv + 20, yv + 360), "SA-516 Gr.70", f(16))
    # nozzle tags
    for (nx, ny, lbl) in [(xv + vw // 2 - 10, yv - 30, "N1"), (xv + vw - 24, yv + 40, "N4"),
                          (xv - 40, yv + vh // 2, "N7"), (xv + vw + 10, yv + vh // 2 + 60, "N5"),
                          (xv + vw // 2 - 10, yv + vh - 10, "N8")]:
        text(d, (nx, ny), lbl, fb(20), (0, 0, 0))
    # N1 inlet arrow already drawn reaching x=520 -> to vessel
    # KO-2211 knock-out drum
    xk, yk = 250, 120
    d.ellipse([xk, yk, xk + 150, yk + 260], outline=(0, 0, 0), width=3)
    text(d, (xk + 22, yk + 100), "KO-2211", fb(20))
    # inlet to KO
    d.line([40, 250, xk, 250], fill=BLUE, width=4)
    text(d, (45, 220), "from upstream", f(16), BLUE)
    # condensate drip from KO down to shell near N7
    d.line([xk + 150, yk + 220, xk + 330, yk + 220], fill=BLUE, width=4)
    d.line([xk + 330, yk + 220, xk + 330, yv + vh - 80], fill=BLUE, width=4)
    d.line([xk + 330, yv + vh - 80, xv - 6, yv + vh - 80], fill=BLUE, width=4)
    d.line([xv - 6, yv + vh - 80, xv - 6, yv + vh // 2 + 30], fill=BLUE, width=4)
    text(d, (xk + 300, yk + 225), "condensate drip 3\"-P-2210-9CL1", f(16), BLUE)
    # highlight CUI risk zone near N7
    d.ellipse([xv - 70, yv + vh // 2 - 40, xv - 6, yv + vh // 2 + 40], outline=RED, width=3)
    text(d, (xv - 200, yv + vh // 2 + 6), "CUI zone", fb(20), RED)
    # N5 condensate return out
    d.line([xv + vw, yv + vh // 2 + 90, xv + vw + 200, yv + vh // 2 + 90], fill=BLUE, width=5)
    text(d, (xv + vw + 10, yv + vh // 2 + 60), "3\"-P-2210-11CL1  condensate return", f(17), BLUE)
    # PSV-2217 on N4
    d.line([xv + vw // 2, yv - 40, xv + vw // 2, yv - 120], fill=(0, 0, 0), width=3)
    d.rectangle([xv + vw // 2 - 34, yv - 120, xv + vw // 2 + 34, yv - 70], outline=(0, 0, 0), width=3)
    text(d, (xv + vw // 2 - 120, yv - 175), "PSV-2217", fb(20))
    d.line([xv + vw // 2, yv - 190, xv + vw // 2 + 260, yv - 190], fill=(0, 0, 0), width=2)
    text(d, (xv + vw // 2 + 40, yv - 218), "relief to flare", f(17), (60, 60, 60))
    # N8 outlet
    d.line([xv + vw // 2, yv + vh, xv + vw // 2, yv + vh + 90], fill=RED, width=6)
    text(d, (xv + vw // 2 + 12, yv + vh + 50), "to reformer header  14\"-P-2210-5CL3", fb(20), RED)
    # footer legend
    text(d, (40, H - 60), "Legend:  process line ______    condensate __ __    relief _____    tag: boxed symbol", f(18), (90, 90, 90))
    return img


def render_handnote():
    W, H = 1500, 1150
    img = Image.new("RGB", (W, H), (250, 246, 238))
    d = ImageDraw.Draw(img)
    # ruled lines
    for y in range(120, H, 90):
        d.line([60, y, W - 60, y], fill=(176, 186, 205), width=2)
    d.rectangle([30, 30, W - 30, H - 30], outline=(120, 120, 120), width=3)
    text(d, (60, 55), "FIELD NOTE — Inspection Walkdown (V-203)", font(COMIC, 30), (90, 90, 90))
    ink = (30, 60, 180)
    text(d, (80, 150), "Divya —", font(COMIC, 74), ink)
    text(d, (80, 260), "V-203 N7 area. Removed jacketing today:", font(COMIC, 64), ink)
    text(d, (80, 360), "insulation is WET. Rust scale underneath.", font(COMIC, 64), ink)
    text(d, (80, 460), "UT reading 5.4 mm - too low, below t_min!!", font(COMIC, 64), ink)
    text(d, (80, 560), "Looks like CUI from the KO drip line.", font(COMIC, 64), ink)
    text(d, (80, 660), "Escalate as Cat-C. Recheck N3 & N6 too.", font(COMIC, 64), (190, 30, 30))
    text(d, (80, 820), "— R.K.", font(COMIC, 70), ink)
    text(d, (980, 940), "28 Aug 2026  09:40", font(COMIC, 40), (120, 120, 120))
    img = img.rotate(1.1, resample=Image.BICUBIC, fillcolor=(250, 246, 238))
    return img


def make_scan_pdf(png_path, pdf_path, page_w=640, page_h=880):
    import fitz  # PyMuPDF
    doc = fitz.open()
    page = doc.new_page(width=page_w, height=page_h)
    page.insert_image(fitz.Rect(20, 20, page_w - 20, page_h - 20), filename=png_path)
    doc.save(pdf_path)
    doc.close()


if __name__ == "__main__":
    random.seed(7); np.random.seed(7)
    form = scanify(render_inspection_form())
    fp_form = os.path.join(OUT_C, "IR-V203-007_scan.png")
    form.save(fp_form)
    pdf = os.path.join(OUT_A, "IR-V203-007_scan.pdf")
    make_scan_pdf(fp_form, pdf)
    pid = render_pid()
    pid.save(os.path.join(OUT_C, "KS-SRU-P&ID-2210.png"))
    hand = scanify(render_handnote(), angle=0.0, noise=3)
    hand.save(os.path.join(OUT_C, "field_note_V203.png"))
    print("Seeded:", fp_form, pdf, pid.size, hand.size)

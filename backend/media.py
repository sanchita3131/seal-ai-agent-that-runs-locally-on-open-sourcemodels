"""Multimodal ingestion helpers: turn PDF pages / images into base64 PNGs sized
for a local vision model. All local."""
from __future__ import annotations

import base64
import io
import os

from PIL import Image

import fitz  # PyMuPDF


def kind_of(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"):
        return "image"
    if ext == ".pdf":
        return "pdf"
    return "other"


def _b64(img: Image.Image, max_side: int = 1280) -> str:
    img = img.convert("RGB")
    img.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=86)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def images_of(path: str, max_pages: int = 3, max_side: int = 1280) -> list[dict]:
    """Return [{'b64':..,'label':..}] for a file."""
    k = kind_of(path)
    out = []
    if k == "image":
        with Image.open(path) as im:
            im.load()
        out.append({"b64": _b64(im, max_side), "label": os.path.basename(path)})
    elif k == "pdf":
        doc = fitz.open(path)
        for i, page in enumerate(doc):  # doc is a page iterator in current PyMuPDF
            if i >= max_pages:
                break
            pix = page.get_pixmap(matrix=fitz.Matrix(1.6, 1.6))
            im = Image.open(io.BytesIO(pix.tobytes("png")))
            out.append({"b64": _b64(im, max_side), "label": f"{os.path.basename(path)} p.{i+1}"})
        doc.close()
    else:
        # attempt plain image decode; else give up
        with Image.open(path) as im:
            im.load()
        out.append({"b64": _b64(im, max_side), "label": os.path.basename(path)})
    return out

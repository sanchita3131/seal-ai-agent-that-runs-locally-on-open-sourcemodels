"""Deliverable generation. Turns structured content decided by the model into
real files the organisation can use — Word approval notes per the MPL template
(SOP-202) and Excel reports. Pure python-docx/openpyxl, all local."""
from __future__ import annotations

import os

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

NAVY = RGBColor(0x18, 0x34, 0x58)
RED = RGBColor(0xB2, 0x22, 0x22)
GREY = RGBColor(0x60, 0x60, 0x60)

APPROVAL_FIELDS = [
    "title", "apn_no", "date", "plant", "site", "asset", "discipline",
    "originator", "classification",
    "background", "findings", "risk_safety", "risk_production", "risk_cost",
    "consequence", "action_scope", "action_duration", "cost_inr", "basis",
    "prepared_by", "checked_by",
]


def _shade(cell, hexcolor: str):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hexcolor)
    tcPr.append(shd)


def _heading(doc, text, size=13, color=NAVY, space=10):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(space)
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run(text)
    r.bold = True
    r.font.size = Pt(size)
    r.font.color.rgb = color
    return p


def build_approval_note(fields: dict, out_path: str) -> str:
    doc = Document()
    for section in doc.sections:
        section.top_margin = Cm(1.6)
        section.bottom_margin = Cm(1.4)
        section.left_margin = Cm(1.8)
        section.right_margin = Cm(1.8)

    # letterhead
    hr = doc.add_paragraph()
    hr.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = hr.add_run("MERIDIAN PETROFAB LTD.")
    r.bold = True
    r.font.size = Pt(20)
    r.font.color.rgb = NAVY
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r2 = sub.add_run("Refining  ·  Defence & Precision Fabrication   —   Site Kosiya (KS)")
    r2.font.size = Pt(9)
    r2.font.color.rgb = GREY

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r3 = t.add_run("APPROVAL NOTE — " + (fields.get("title") or "UNTITLED").upper())
    r3.bold = True
    r3.font.size = Pt(15)
    r3.font.color.rgb = RED

    # meta table
    meta = doc.add_table(rows=0, cols=4)
    meta.style = "Table Grid"
    meta.alignment = WD_TABLE_ALIGNMENT.CENTER
    pairs = [("APN No", fields.get("apn_no", "APN-2026-XXX")),
             ("Date", fields.get("date", "")),
             ("Plant/Unit", fields.get("plant", "")),
             ("Site", fields.get("site", "Kosiya (KS)")),
             ("Asset", fields.get("asset", "")),
             ("Discipline", fields.get("discipline", "Inspection")),
             ("Originator", fields.get("originator", "")),
             ("Classification", fields.get("classification", "Cat-B"))]
    row = meta.add_row()
    for i, (label, val) in enumerate(pairs[:4]):
        row.cells[i].text = f"{label}: {val}"
    row = meta.add_row()
    for i, (label, val) in enumerate(pairs[4:]):
        row.cells[i].text = f"{label}: {val}"
    for rw in meta.rows:
        for c in rw.cells:
            for p in c.paragraphs:
                for run in p.runs:
                    run.font.size = Pt(8.5)
    _heading(doc, "1. BACKGROUND / REASON")
    doc.add_paragraph(fields.get("background", ""))

    _heading(doc, "2. FINDINGS SUMMARY")
    findings = fields.get("findings") or []
    if findings and isinstance(findings, list):
        ft = doc.add_table(rows=1, cols=3)
        ft.style = "Table Grid"
        for j, h in enumerate(("Item", "Detail", "Evidence / ref")):
            ft.rows[0].cells[j].text = h
            _shade(ft.rows[0].cells[j], "1B3458")
            ft.rows[0].cells[j].paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            ft.rows[0].cells[j].paragraphs[0].runs[0].font.size = Pt(9)
        for f in findings[:8]:
            rr = ft.add_row()
            vals = [f.get("item", ""), f.get("detail", ""), f.get("evidence", "")]
            for j, v in enumerate(vals):
                rr.cells[j].text = str(v)
                for p in rr.cells[j].paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(8.5)
    else:
        doc.add_paragraph(str(fields.get("findings") or "See annexure."))

    _heading(doc, "3. RISK / IMPACT")
    for lbl in ("risk_safety", "risk_production", "risk_cost"):
        v = fields.get(lbl)
        if v:
            p = doc.add_paragraph(style="List Bullet")
            r = p.add_run(f"{lbl.split('_')[-1].capitalize()}: ")
            r.bold = True
            p.add_run(str(v))
    if fields.get("consequence"):
        p = doc.add_paragraph()
        r = p.add_run("Consequence if no action: ")
        r.bold = True
        p.add_run(str(fields["consequence"]))

    _heading(doc, "4. PROPOSED ACTION")
    if fields.get("action_scope"):
        p = doc.add_paragraph()
        r = p.add_run("Scope: ")
        r.bold = True
        p.add_run(str(fields["action_scope"]))
    for lbl, label in (("action_duration", "Duration"), ("cost_inr", "Indicative cost")):
        if fields.get(lbl):
            p = doc.add_paragraph(style="List Bullet")
            p.add_run(f"{label}: {fields[lbl]}")
    if fields.get("basis"):
        p = doc.add_paragraph()
        r = p.add_run("Reference standards / basis: ")
        r.bold = True
        p.add_run(str(fields["basis"]))

    _heading(doc, "5. RECOMMENDED APPROVAL LEVEL")
    doc.add_paragraph("Per SOP-202 approval matrix. Recommended by the originating "
                      "discipline and routed to the listed approver.")

    _heading(doc, "6. SIGN-OFF")
    so = doc.add_table(rows=3, cols=3)
    for j, lbl in enumerate(("Prepared by", "Checked by", "Approved by")):
        so.rows[0].cells[j].text = lbl
    vals = [fields.get("prepared_by", ""), fields.get("checked_by", ""), "GM — Engineering Services"]
    for j, v in enumerate(vals):
        so.rows[2].cells[j].text = v
    for rw in so.rows:
        for c in rw.cells:
            c.text and None
    # signature underscore line in col 0..2 row1
    for j in range(3):
        c = so.rows[1].cells[j]
        c.text = "_________________________________"

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    doc.save(out_path)
    return out_path


def build_xlsx(out_path: str, title: str, headers: list[str], rows: list[list], note: str = ""):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = (title or "Report")[:30]
    ws.append([title])
    ws["A1"].font = Font(bold=True, size=13, color="183458")
    if note:
        ws.append([note])
    ws.append([])
    ws.append(headers)
    for c, _ in enumerate(headers, start=1):
        ws.cell(row=ws.max_row, column=c).fill = PatternFill("solid", fgColor="1B3458")
        ws.cell(row=ws.max_row, column=c).font = Font(bold=True, color="FFFFFF")
    for row in rows:
        ws.append(list(row))
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[chr(64 + col)].width = 22
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    wb.save(out_path)
    return out_path


# --------------------------------------------------------------------------- #
# previews (text extraction for the dashboard artifact panel)
# --------------------------------------------------------------------------- #
def preview(path: str, n: int = 900) -> str:
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".docx":
            d = Document(path)
            parts = [p.text for p in d.paragraphs if p.text.strip()]
            for tb in d.tables:
                for row in tb.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
            return "\n".join(parts)[:n * 3]
        if ext == ".xlsx":
            from openpyxl import load_workbook
            wb = load_workbook(path, read_only=True)
            ws = wb.active
            lines = []
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i > 40:
                    break
                lines.append(" | ".join("" if v is None else str(v) for v in row))
            wb.close()
            return "\n".join(lines)[:n * 3]
        if ext in (".csv", ".md", ".txt", ".py"):
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()[:n * 3]
        # every other text-based file (code: cpp/c/h/sh/js/ts/html/css/json/sql,
        # config: yaml/yml/ini/toml/xml) previews as plain text too — reading it
        # as text always shows the real contents instead of an empty preview.
        if ext in (".cpp", ".cxx", ".cc", ".h", ".hpp", ".c", ".cs", ".java",
                   ".go", ".rs", ".rb", ".php", ".pl", ".sh", ".bash", ".zsh",
                   ".js", ".mjs", ".ts", ".tsx", ".jsx", ".html", ".htm", ".css",
                   ".scss", ".json", ".sql", ".yaml", ".yml", ".ini", ".cfg",
                   ".toml", ".xml", ".env", ".log", ".gitignore"):
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read()[:n * 3]
    except Exception as e:  # noqa: BLE001
        return f"(preview unavailable: {e})"
    return ""

"""Buat logbook kosong. Contoh: python make_template.py 2027-01-04 2027-03-31 --jam 08:00-16:00 --libur"""
import argparse
from datetime import date, timedelta
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.shared import Cm, Pt

HEADERS = ("No", "Tanggal", "Jam Masuk", "Jam Pulang", "Kegiatan", "Bukti")
WIDTHS = (1, 2.5, 1.8, 1.8, 4.7, 5.2)


def make(start, end, out, jam=("", ""), libur=False):
    doc = Document()
    doc.core_properties.author = ""
    doc.core_properties.comments = ""
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2)
    style = doc.styles["Normal"]
    style.font.name, style.font.size = "Times New Roman", Pt(12)
    doc.add_paragraph("LOGBOOK KEGIATAN").alignment = WD_ALIGN_PARAGRAPH.CENTER
    days = [start + timedelta(i) for i in range((end - start).days + 1)]
    rows = [HEADERS]
    for n, d in enumerate(days, 1):
        off = libur and d.weekday() >= 5
        rows.append((str(n), f"{d:%d/%m/%Y}", *(("", "") if off else jam), "Libur" if off else "", ""))
    table = doc.add_table(rows=len(rows), cols=len(HEADERS), style="Table Grid")
    table.autofit = False
    for row, values in zip(table.rows, rows):
        for cell, text, width in zip(row.cells, values, WIDTHS):
            cell.width = Cm(width)
            cell.paragraphs[0].text = text
            cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))  # ulangi judul tiap halaman
    doc.save(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Buat file logbook kosong")
    ap.add_argument("mulai", type=date.fromisoformat, help="YYYY-MM-DD")
    ap.add_argument("selesai", type=date.fromisoformat, help="YYYY-MM-DD")
    ap.add_argument("--jam", default="", help="jam bawaan, mis. 08:00-16:00")
    ap.add_argument("--libur", action="store_true", help="tandai Sabtu dan Minggu sebagai Libur")
    ap.add_argument("--out", default="Logbook.docx")
    a = ap.parse_args()
    if a.selesai < a.mulai:
        ap.error("tanggal selesai harus setelah tanggal mulai")
    if Path(a.out).exists():
        ap.error(f"{a.out} sudah ada, tidak ditimpa")
    masuk, _, pulang = a.jam.partition("-")
    make(a.mulai, a.selesai, a.out, (masuk, pulang), a.libur)
    print(f"Dibuat: {a.out}")

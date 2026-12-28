"""Isi Logbook.docx dengan aman: lock-check -> backup -> edit salinan -> validasi -> ganti atomik."""
import io, os, re, shutil, tempfile, zipfile
from datetime import date, datetime
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from PIL import Image

PHOTO_WIDTH_CM = 4.95
# Nomor kolom dihitung dari 1. Kolom selain tanggal dan kegiatan boleh 0 (tidak ada).
COLUMNS = {"tanggal": 2, "jam_masuk": 3, "jam_pulang": 4, "kegiatan": 5, "bukti": 6}
MAX_PX = 1600
KEEP_BACKUPS = 30
MONTHS = {m: i for i, names in enumerate((
    "januari january jan", "februari february feb", "maret march mar", "april apr", "mei may",
    "juni june jun", "juli july jul", "agustus august agu aug", "september sep", "oktober october okt oct",
    "november nov", "desember december des dec"), 1) for m in names.split()}
DATE_RE = re.compile(r"(?:[^\W\d]+\s*,?\s*)?(\d{1,2})\s*[/. -]\s*(\d{1,2}|[^\W\d]+)\s*[/. -]\s*(\d{4})")


def parse_date(text):
    """Kenali 09/09/2026, 9-9-2026, 9 September 2026, dan Rabu, 9 September 2026."""
    m = DATE_RE.fullmatch(text.strip())
    if not m:
        return None
    month = int(m[2]) if m[2].isdigit() else MONTHS.get(m[2].lower(), 0)
    try:
        return date(int(m[3]), month, int(m[1]))
    except ValueError:
        return None


class LogbookError(Exception):
    def __init__(self, status, msg=""):
        super().__init__(f"{status}: {msg}")
        self.status, self.msg = status, msg


def _is_locked(path: Path) -> bool:
    names = (f"~${path.name[2:]}", f"~${path.name}", f".~lock.{path.name}#")  # Word, Word, LibreOffice
    if any((path.parent / n).exists() for n in names):
        return True
    try:  # Word membuka dengan lock eksklusif tulis di Windows
        with open(path, "r+b"):
            return False
    except PermissionError:
        return True


def _backup(path: Path, backup_dir: Path) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    dst = backup_dir / f"{path.stem}_{datetime.now():%Y-%m-%d_%H%M%S_%f}{path.suffix}"
    shutil.copy2(path, dst)
    olds = sorted(backup_dir.glob(f"{path.stem}_*{path.suffix}"))
    for o in olds[:-KEEP_BACKUPS]:
        o.unlink(missing_ok=True)
    return dst


def _compress(data: bytes) -> bytes:
    im = Image.open(io.BytesIO(data))
    try:
        from PIL import ImageOps
        im = ImageOps.exif_transpose(im)
    except Exception:
        pass
    im = im.convert("RGB")
    im.thumbnail((MAX_PX, MAX_PX))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=82, optimize=True)
    return out.getvalue()


def _style_run(run, size=12):
    run.font.name = "Times New Roman"
    rpr = run._r.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    for a in ("w:ascii", "w:hAnsi", "w:cs"):
        rf.set(qn(a), "Times New Roman")
    run.font.size = Pt(size)


def _set_cell_text(cell, text):
    p = cell.paragraphs[0]
    runs = p.runs
    if runs:
        runs[0].text = text
        for r in runs[1:]:
            r._r.getparent().remove(r._r)
    else:
        r = p.add_run(text)
        _style_run(r)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER


def _cell_text(cell):
    return "\n".join(p.text for p in cell.paragraphs).strip()


def _find_row(table, date_str, cols):
    want, need = parse_date(date_str), max(cols.values())
    if want is None:
        return None
    for row in table.rows:
        cells = row.cells
        if len(cells) >= need and parse_date(cells[cols["tanggal"] - 1].text) == want:
            return row
    return None


def _count_pics(doc):
    return len(doc.element.body.findall(".//" + qn("w:drawing")))


def _snapshot(table):
    """Teks semua baris -> untuk memastikan baris lain tidak berubah."""
    return [tuple(c.text for c in r.cells) for r in table.rows]


def _put_photos(cell, photos, replace, width_cm):
    if replace:
        for p in cell.paragraphs:
            for r in p.runs:
                r._r.getparent().remove(r._r)
    for img in photos:
        target = next((p for p in cell.paragraphs
                       if not p.text.strip() and not p._p.findall(".//" + qn("w:drawing"))), None)
        if target is None:
            target = cell.add_paragraph()
        target.alignment = WD_ALIGN_PARAGRAPH.CENTER
        target.add_run().add_picture(io.BytesIO(img), width=Cm(width_cm))
    for p in cell.paragraphs[1:]:  # paragraf kosong sisa membuat baris membengkak
        if not p.text.strip() and not p._p.findall(".//" + qn("w:drawing")):
            p._p.getparent().remove(p._p)


def apply_entry(docx_path, entry, backup_dir=None, columns=None, table=1, photo_width_cm=PHOTO_WIDTH_CM):
    """entry: {date:'DD/MM/YYYY', jam_masuk?, jam_pulang?, kegiatan, photos:[bytes|path], mode:'auto'|'replace'|'append'}
    Return dict(status='ok'|..., backup=path). Raise LogbookError jika gagal; file asli tidak disentuh."""
    path = Path(docx_path)
    backup_dir = Path(backup_dir) if backup_dir else path.parent / "logbook_backup"
    mode = entry.get("mode", "auto")
    cols = {**COLUMNS, **(columns or {})}
    if cols["tanggal"] < 1 or cols["kegiatan"] < 1 or min(cols.values()) < 0:
        raise LogbookError("config", "nomor kolom tanggal dan kegiatan wajib diisi, mulai dari 1")
    if entry.get("photos") and not cols["bukti"]:
        raise LogbookError("config", "ada foto, tapi kolom bukti tidak diatur")
    if not path.exists():
        raise LogbookError("missing", str(path))
    if _is_locked(path):
        raise LogbookError("locked", "Logbook sedang dibuka di Word")

    photos = []
    for p in entry.get("photos", []):
        data = p if isinstance(p, (bytes, bytearray)) else Path(p).read_bytes()
        photos.append(_compress(bytes(data)))

    # edit salinan di folder yang sama (agar os.replace atomik di volume yang sama)
    fd, tmp = tempfile.mkstemp(prefix=".logbook_tmp_", suffix=".docx", dir=path.parent)
    os.close(fd)
    tmp = Path(tmp)
    try:
        shutil.copy2(path, tmp)
        doc = Document(str(tmp))
        if not 1 <= table <= len(doc.tables):
            raise LogbookError("config", f"tabel ke-{table} tidak ada di dokumen")
        tbl = doc.tables[table - 1]
        before_rows = _snapshot(tbl)
        before_pics = _count_pics(doc)
        row = _find_row(tbl, entry["date"], cols)
        if row is None:
            raise LogbookError("date_not_found", entry["date"])
        idx = [r._tr for r in tbl.rows].index(row._tr)
        cells = row.cells
        keg = cells[cols["kegiatan"] - 1]
        existing = _cell_text(keg)
        row_pics = len(cells[cols["bukti"] - 1]._tc.findall(".//" + qn("w:drawing"))) if cols["bukti"] else 0
        if existing and existing.lower() != "libur" and mode == "auto":
            raise LogbookError("conflict", f"Tanggal {entry['date']} sudah terisi: {existing[:80]}")
        if existing.lower() == "libur" and mode == "auto":
            raise LogbookError("conflict", f"Tanggal {entry['date']} bertanda Libur")

        for name in ("jam_masuk", "jam_pulang"):
            if entry.get(name) and cols[name]:
                _set_cell_text(cells[cols[name] - 1], entry[name])
        k = (entry.get("kegiatan") or "").strip()
        if k:
            if mode == "append" and existing:
                p = keg.add_paragraph()
                r = p.add_run(k); _style_run(r)
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            else:
                _set_cell_text(keg, k)
                for extra in keg.paragraphs[1:]:
                    extra._p.getparent().remove(extra._p)

        if photos:
            _put_photos(cells[cols["bukti"] - 1], photos, mode == "replace", photo_width_cm)
        # foto lama di baris ini boleh hilang hanya saat mode replace
        expected_pics = before_pics + len(photos) - (row_pics if mode == "replace" and photos else 0)

        doc.save(str(tmp))

        # ---- validasi ----
        chk = Document(str(tmp))
        after = _snapshot(chk.tables[table - 1])
        if len(after) != len(before_rows):
            raise LogbookError("validation", "jumlah baris berubah")
        for i, (a, b) in enumerate(zip(before_rows, after)):
            if i != idx and a != b:
                raise LogbookError("validation", f"baris {i} berubah")
        if _count_pics(chk) != expected_pics:
            raise LogbookError("validation", "jumlah gambar tidak sesuai")
        with zipfile.ZipFile(tmp) as z:
            if z.testzip() is not None:
                raise LogbookError("validation", "zip korup")

        bak = _backup(path, backup_dir)
        try:
            os.replace(tmp, path)
        except PermissionError:
            raise LogbookError("locked", "gagal mengganti file (dibuka di Word?)")
        return {"status": "ok", "backup": str(bak), "row_index": idx, "photos": len(photos)}
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def restore_latest(docx_path, backup_dir=None):
    path = Path(docx_path)
    backup_dir = Path(backup_dir) if backup_dir else path.parent / "logbook_backup"
    baks = sorted(backup_dir.glob(f"{path.stem}_*{path.suffix}"))
    if not baks:
        raise LogbookError("no_backup")
    if _is_locked(path):
        raise LogbookError("locked")
    _backup(path, backup_dir)  # simpan kondisi sekarang dulu
    tmp = path.with_name(f".logbook_undo_{path.name}")
    try:
        shutil.copy2(baks[-1], tmp)
        os.replace(tmp, path)
    except PermissionError:
        raise LogbookError("locked", "gagal mengganti file (dibuka di Word?)")
    finally:
        tmp.unlink(missing_ok=True)
    return str(baks[-1])

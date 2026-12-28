"""python -m unittest (tanpa n8n, Telegram, atau logbook asli)"""
import io, json, tempfile, threading, unittest
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from docx import Document
from PIL import Image

import agent
from logbook_core import LogbookError, apply_entry, parse_date, restore_latest
from make_template import make


def img():
    b = io.BytesIO()
    Image.new("RGB", (300, 200), "red").save(b, "PNG")
    return b.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.f = self.dir / "Logbook.docx"
        make(date(2027, 1, 1), date(2027, 1, 5), self.f, ("08:00", "16:00"), libur=True)

    def row(self, n, f=None):
        r = Document(str(f or self.f)).tables[0].rows[n]
        return [c.text for c in r.cells], len(r._tr.findall(".//{*}drawing"))

    def fails(self, status, entry, **kw):
        with self.assertRaises(LogbookError) as e:
            apply_entry(self.f, entry, **kw)
        self.assertEqual(e.exception.status, status)


class Core(Base):
    def test_dates(self):
        for t in ("09/09/2026", "9-9-2026", "9 September 2026", "Rabu, 9 September 2026", "9 Sep 2026"):
            self.assertEqual(parse_date(t), date(2026, 9, 9), t)
        for t in ("", "Tanggal", "31/02/2026", "9/9", "9 foo 2026"):
            self.assertIsNone(parse_date(t), t)

    def test_fill_conflict_append_replace_undo(self):
        e = {"date": "01/01/2027", "kegiatan": "Belajar", "photos": [img(), img()]}
        apply_entry(self.f, e)
        self.assertEqual(self.row(1), (["1", "01/01/2027", "08:00", "16:00", "Belajar", "\n"], 2))
        self.fails("conflict", e)
        apply_entry(self.f, {**e, "kegiatan": "Lagi", "jam_masuk": "09:00", "photos": [img()], "mode": "append"})
        cells, pics = self.row(1)
        self.assertEqual((cells[2], cells[4], pics), ("09:00", "Belajar\nLagi", 3))
        apply_entry(self.f, {**e, "kegiatan": "Ganti", "photos": [img()], "mode": "replace"})
        cells, pics = self.row(1)
        self.assertEqual((cells[4], pics), ("Ganti", 1))
        restore_latest(self.f)
        self.assertEqual(self.row(1)[1], 3)
        self.assertEqual(list(self.dir.glob(".logbook_*")), [])

    def test_refusals_leave_file_untouched(self):
        before = self.f.read_bytes()
        self.fails("conflict", {"date": "02/01/2027", "kegiatan": "x"})  # Sabtu, Libur
        self.fails("date_not_found", {"date": "05/05/2030", "kegiatan": "x"})
        self.fails("config", {"date": "01/01/2027", "photos": [img()]}, columns={"bukti": 0})
        self.fails("config", {"date": "01/01/2027", "kegiatan": "x"}, table=2)
        for lock in ("~$gbook.docx", ".~lock.Logbook.docx#"):
            (self.dir / lock).touch()
            self.fails("locked", {"date": "01/01/2027", "kegiatan": "x"})
            (self.dir / lock).unlink()
        self.assertEqual(self.f.read_bytes(), before)

    def test_other_layout(self):
        d = Document()
        t = d.add_table(rows=2, cols=2)
        t.cell(1, 0).text = "Jumat, 1 Januari 2027"
        f = self.dir / "lain.docx"
        d.save(f)
        cols = {"tanggal": 1, "kegiatan": 2, "jam_masuk": 0, "jam_pulang": 0, "bukti": 0}
        apply_entry(f, {"date": "01/01/2027", "kegiatan": "Rapat", "jam_masuk": "09:00"}, columns=cols)
        self.assertEqual(self.row(1, f)[0], ["Jumat, 1 Januari 2027", "Rapat"])


class EndToEnd(Base):
    def test_pull_fill_report_once(self):
        done = []
        entry = {"group_key": "m1", "chat_id": "1", "kind": "entry", "tanggal": "04/01/2027",
                 "kegiatan": "Tes", "file_ids": ["a"], "mode": "append"}

        class H(BaseHTTPRequestHandler):
            def send(self, body, code=200):
                self.send_response(code)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/file/"):
                    self.send(img())
                elif "/getFile" in self.path:
                    self.send(b'{"result": {"file_path": "x.png"}}')
                elif self.headers["X-Agent-Token"] == "rahasia":
                    self.send(json.dumps({"entries": [entry]}).encode())
                else:
                    self.send(b"", 403)

            def do_POST(self):
                done.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send(b"{}")

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        url = f"http://127.0.0.1:{srv.server_port}"
        old = agent.TELEGRAM, agent.LOG, agent.STATE
        self.addCleanup(lambda: agent.__dict__.update(zip(("TELEGRAM", "LOG", "STATE"), old)))
        agent.TELEGRAM, agent.LOG, agent.STATE = url, self.dir / "agent.log", self.dir / "state.json"
        cfg = {"bot_token": "123:abc", "webhook_base": url, "agent_token": "rahasia", "docx_path": str(self.f)}
        agent.run_once({**cfg, "agent_token": "salah"})
        self.assertEqual(done, [])
        agent.run_once(cfg)
        agent.run_once(cfg)  # n8n mengirim entri yang sama: tidak boleh terisi dua kali
        cells, pics = self.row(4)
        self.assertEqual((cells[4], pics), ("Tes", 1))
        self.assertEqual([d["status"] for d in done], ["ok", "ok"])
        agent.log("error https://api.telegram.org/bot123:abc-X/getFile")
        self.assertNotIn("123:abc", agent.LOG.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

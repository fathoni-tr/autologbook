"""Agent laptop: tarik entri dari n8n, isi file Word secara aman, laporkan hasil. Dijalankan tiap menit."""
import json, os, re, time
from datetime import datetime
from pathlib import Path

import httpx
import yaml

BASE = Path(__file__).parent
from logbook_core import apply_entry, restore_latest, LogbookError

LOG = BASE / "agent.log"
STATE = BASE / "state.json"
TELEGRAM = "https://api.telegram.org"


def log(msg):
    msg = re.sub(r"/bot\d+:[\w-]+", "/bot<token>", str(msg))  # pesan error httpx memuat URL lengkap
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    if LOG.exists() and LOG.stat().st_size > 1_000_000:
        LOG.replace(LOG.with_suffix(".log.1"))
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(s):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s), encoding="utf-8")
    tmp.replace(STATE)


def report(cfg, entry, status, message):
    r = httpx.post(
        f"{cfg['webhook_base'].rstrip('/')}/webhook/autologbook/done",
        headers={"X-Agent-Token": cfg["agent_token"]},
        json={"group_key": entry["group_key"], "chat_id": entry.get("chat_id"),
              "status": status, "message": message},
        timeout=30,
    )
    r.raise_for_status()


def _retry(fn, tries=4):
    for i in range(tries):
        try:
            return fn()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def download_photos(cfg, file_ids):
    out = []
    tok = cfg["bot_token"]
    tmo = httpx.Timeout(45.0, connect=30.0)
    for fid in file_ids:
        def go(fid=fid):
            r = httpx.get(f"{TELEGRAM}/bot{tok}/getFile", params={"file_id": fid}, timeout=tmo)
            r.raise_for_status()
            path = r.json()["result"]["file_path"]
            f = httpx.get(f"{TELEGRAM}/file/bot{tok}/{path}", timeout=tmo)
            f.raise_for_status()
            return f.content
        out.append(_retry(go))
    return out


def process(cfg, e, state):
    gk = e["group_key"]
    docx = Path(cfg["docx_path"]).expanduser()
    bdir = Path(cfg["backup_dir"]).expanduser() if cfg.get("backup_dir") else None
    if gk in state:  # sudah diproses; hanya laporan yang sebelumnya gagal
        report(cfg, e, state[gk]["status"], state[gk]["message"])
        state[gk]["reported"] = True
        save_state(state)
        return
    if e.get("kind") == "undo":
        try:
            bak = restore_latest(docx, bdir)
            status, msg = "ok", f"Undo: logbook dikembalikan dari {Path(bak).name}"
        except LogbookError as le:
            if le.status == "locked":
                log("undo: Logbook sedang dibuka, coba lagi nanti")
                return
            status, msg = "error", f"Undo gagal: {le.status}"
    else:
        try:
            photos = download_photos(cfg, e.get("file_ids") or [])
            res = apply_entry(docx, {
                "date": e["tanggal"], "jam_masuk": e.get("jam_masuk") or "", "jam_pulang": e.get("jam_pulang") or "",
                "kegiatan": e.get("kegiatan") or "", "photos": photos, "mode": e.get("mode") or "auto",
            }, backup_dir=bdir, columns=cfg.get("columns"), table=cfg.get("table", 1),
                photo_width_cm=cfg.get("photo_width_cm", 4.95))
            status, msg = "ok", f"{e['tanggal']} terisi: {(e.get('kegiatan') or '')[:80]} ({res['photos']} foto)"
        except LogbookError as le:
            if le.status == "locked":
                log(f"{gk}: Logbook sedang dibuka di Word, coba lagi nanti")
                return
            if le.status == "conflict":
                status, msg = "conflict", le.msg
            elif le.status == "date_not_found":
                status, msg = "error", f"Tanggal {e['tanggal']} tidak ada di tabel logbook"
            else:
                status, msg = "error", f"Gagal ({le.status}): {le.msg}"
        except Exception as ex:  # jaringan/Telegram: coba lagi siklus berikut
            log(f"{gk}: error sementara {ex!r}")
            return
    log(f"{gk}: {status} - {msg}")
    if status != "conflict":
        state[gk] = {"status": status, "message": msg, "at": time.time(), "chat_id": e.get("chat_id"), "reported": False}
        save_state(state)
    report(cfg, e, status, msg)
    if gk in state:
        state[gk]["reported"] = True
        save_state(state)


def single_instance():
    """Kunci dilepas OS saat proses selesai. None = agent lain masih berjalan."""
    f = open(BASE / "agent.lock", "w")
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except OSError:
        f.close()
        return None


def run_once(cfg):
    state = {k: v for k, v in load_state().items() if time.time() - v.get("at", 0) < 7 * 86400}
    for gk, v in list(state.items()):  # kirim ulang laporan yang gagal terkirim
        if not v.get("reported", True):
            try:
                report(cfg, {"group_key": gk, "chat_id": v.get("chat_id")}, v["status"], v["message"])
                v["reported"] = True
                save_state(state)
            except Exception as ex:
                log(f"{gk}: ulang laporan gagal {ex!r}")
    try:
        r = httpx.get(f"{cfg['webhook_base'].rstrip('/')}/webhook/autologbook/pull",
                      headers={"X-Agent-Token": cfg["agent_token"]}, timeout=30)
        r.raise_for_status()
        entries = r.json().get("entries", [])
    except Exception as ex:
        log(f"pull error: {ex!r}")
        return
    for e in entries:
        try:
            process(cfg, e, state)
        except Exception as ex:
            log(f"{e.get('group_key')}: gagal {ex!r}")


if __name__ == "__main__":
    lock = single_instance()
    if lock:
        run_once(yaml.safe_load((BASE / "config.yaml").read_text(encoding="utf-8")))

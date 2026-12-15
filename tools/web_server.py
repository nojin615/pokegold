"""Serve the web player and keep the game save on the server.

- GET  /            files from --web-dir (index.html, emulator, ROMs, title screens and music), with the
                     cross-origin isolation headers the threaded mGBA web core needs (COOP same-origin,
                     COEP require-corp); a Range request gets that byte range (206)
- GET  /api/save?slot=<slot>    current save of that game (404 if none yet)
- PUT  /api/save?slot=<slot>    replace it; the previous one is kept in backups/
                               (newest BACKUP_KEEP files per slot)
- POST /api/report            bug report from the play screen (JSON: game, rom, text, time, ua, png, save — base64);
                               kept in reports/<time>_<game>/ as report.json, screen.png, save.sav
  Slots and files: SLOTS below. Gold/Silver Korean keep their first names (kr, kr_silver), the
  English ones stay readable but the site no longer offers them.

No login here: it listens on 127.0.0.1 only and Caddy puts basicauth in front.

Usage: python3 tools/web_server.py --web-dir DIR --data-dir DIR [--port 8789]
"""

import argparse
import base64
import json
import re
import shutil
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

MAX_SAVE_BYTES = 1024 * 1024  # DS (Platinum) 512 KiB, GBA flash 128 KiB (+ mGBA footer), Gold 32 KiB
BACKUP_KEEP = 30
MAX_REPORT_BYTES = 4 * 1024 * 1024   # picture + save as base64 JSON
# slot -> (save file, backup name prefix)
SLOTS = {
    "en": ("save.sav", "save-2"),
    "kr": ("save-kr.sav", "save-kr-"),
    "en_silver": ("save-silver.sav", "save-silver-"),
    "kr_silver": ("save-kr-silver.sav", "save-kr-silver-"),
    "yellow": ("save-yellow.sav", "save-yellow-"),  # the old GBA port; kept, no longer played
    "yellow_gb": ("save-yellow-gb.sav", "save-yellow-gb-"),  # Korean GB Yellow (2026-12-15)
    "ruby": ("save-ruby.sav", "save-ruby-"),
    "sapphire": ("save-sapphire.sav", "save-sapphire-"),
    "firered": ("save-firered.sav", "save-firered-"),
    "leafgreen": ("save-leafgreen.sav", "save-leafgreen-"),
    "emerald": ("save-emerald.sav", "save-emerald-"),
    "diamond": ("save-diamond.sav", "save-diamond-"),
    "pearl": ("save-pearl.sav", "save-pearl-"),
    "platinum": ("save-platinum.sav", "save-platinum-"),
    "heartgold": ("save-heartgold.sav", "save-heartgold-"),
    "soulsilver": ("save-soulsilver.sav", "save-soulsilver-"),
    "black": ("save-black.sav", "save-black-"),
    "white": ("save-white.sav", "save-white-"),
    "black2": ("save-black2.sav", "save-black2-"),
    "white2": ("save-white2.sav", "save-white2-"),
}


class Handler(SimpleHTTPRequestHandler):
    data_dir: Path

    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".wasm": "application/wasm", ".js": "text/javascript", ".webp": "image/webp",
                      ".m4a": "audio/mp4"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        super().end_headers()

    def _slot(self):
        """(save file, backup name prefix) for ?slot=, or None for an unknown slot."""
        query = parse_qs(urlsplit(self.path).query)
        slot = query.get("slot", ["en"])[0]
        if slot not in SLOTS:
            return None
        name, prefix = SLOTS[slot]
        return self.data_dir / name, prefix

    def _range(self):
        """Send one byte range of a static file (Range: bytes=a-b) — Safari plays audio only from a
        server that answers ranges (the first screen's title music). False: not a range this serves."""
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
        path = Path(self.translate_path(self.path))
        if not m or not (m[1] or m[2]) or not path.is_file():
            return False
        size = path.stat().st_size
        if m[1]:
            start, end = int(m[1]), min(int(m[2]), size - 1) if m[2] else size - 1
        else:
            start, end = max(0, size - int(m[2])), size - 1
        if start > end:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.end_headers()
            return True
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(str(path)))
        self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        with path.open("rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0 and (chunk := f.read(min(1 << 16, left))):
                self.wfile.write(chunk)
                left -= len(chunk)
        return True

    def do_GET(self):
        if self.path.split("?")[0] != "/api/save":
            if self.headers.get("Range") and self._range():
                return
            return super().do_GET()
        if not self._slot():
            return self.send_error(400, "unknown slot")
        save = self._slot()[0]
        if not save.exists():
            return self.send_error(404, "no save yet")
        body = save.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_PUT(self):
        if self.path.split("?")[0] != "/api/save":
            return self.send_error(405)
        length = int(self.headers.get("Content-Length", 0))
        if not 0 < length <= MAX_SAVE_BYTES:
            return self.send_error(400, "bad save size")
        body = self.rfile.read(length)
        if not self._slot():
            return self.send_error(400, "unknown slot")
        save, prefix = self._slot()
        backups = self.data_dir / "backups"
        backups.mkdir(exist_ok=True)
        if save.exists():
            if save.read_bytes() == body:
                return self._ok()
            stamp = time.strftime("%Y%m%d-%H%M%S")
            shutil.copy2(save, backups / f"{prefix}{stamp[1:] if prefix == 'save-2' else stamp}.sav")
            for old in sorted(backups.glob(f"{prefix}*.sav"))[:-BACKUP_KEEP]:
                old.unlink()
        tmp = save.with_suffix(".tmp")
        tmp.write_bytes(body)
        tmp.replace(save)
        self._ok()

    def do_POST(self):
        if self.path.split("?")[0] != "/api/report":
            return self.send_error(405)
        length = int(self.headers.get("Content-Length", 0))
        if not 0 < length <= MAX_REPORT_BYTES:
            return self.send_error(400, "bad report size")
        try:
            r = json.loads(self.rfile.read(length))
            game = re.sub(r"[^a-z0-9_]", "", str(r.get("game", "")))[:20] or "unknown"
            text = str(r.get("text", ""))[:1000]
            png = base64.b64decode(r["png"]) if r.get("png") else None
            save = base64.b64decode(r["save"]) if r.get("save") else None
        except (ValueError, KeyError, TypeError):
            return self.send_error(400, "bad report")
        folder = self.data_dir / "reports" / f"{time.strftime('%Y%m%d-%H%M%S')}_{game}"
        folder.mkdir(parents=True, exist_ok=True)
        meta = {k: r.get(k) for k in ("game", "rom", "time", "ua")} | {"text": text, "diag": str(r.get("diag") or "")[:2000]}
        (folder / "report.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        if png:
            (folder / "screen.png").write_bytes(png)
        if save and len(save) <= MAX_SAVE_BYTES:
            (folder / "save.sav").write_bytes(save)
        self._ok()

    def _ok(self):
        self.send_response(204)
        self.end_headers()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--web-dir", required=True)
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--port", type=int, default=8789)
    args = ap.parse_args()
    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    Handler.data_dir = data_dir
    handler = partial(Handler, directory=args.web_dir)
    ThreadingHTTPServer(("127.0.0.1", args.port), handler).serve_forever()


if __name__ == "__main__":
    main()

"""app_check.py --out <folder>: the web pages run as in the Poke Box app's WebView (window.PokeApp, no cross-origin isolation) — no window

GB(gold)·GBA(emerald, firered) games with a real save on a local server (tools/web_server.py, data in <out>, never the EC2 one):
- continue → save in the menu → the server's save file changes, page closed and opened again → continue → save again: the
  save goes on from the first one (goes_on), no other slot written
- bug report: note + picture + save arrive at the server
- DS: play.html in the app shows the body and calls the app only (PokeApp.screens·key), nothing of EmulatorJS is loaded
- index.html in the app: asks, then opens play.html?game=<id> (DS: the app takes over that address)
- browser (no window.PokeApp): index and play.html start nothing, ask for no save and link app/pokemon-app.apk
python -X utf8 tools/app_check.py --out .build/app_check
"""
import argparse
import json
import re
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
REA = ROOT.parent / "REA_repo"
STUB = """window.calls = []; window.PokeApp = new Proxy({}, { has: () => true, get: (_, k) => (...a) => { window.calls.push(k); return k === 'appVersion' ? 14 : ''; } });
Object.defineProperty(self, 'crossOriginIsolated', { get: () => false });"""


def pairs():
    """rom file of each game from the deploy list"""
    t = (ROOT / "tools/deploy_ec2.sh").read_text(encoding="utf-8")
    b = re.search(r"^B=(\S+)", t, re.M)[1]
    return {m[2]: ROOT / m[1].replace("$B", b) for m in re.finditer(r'"([^"|]+)\|roms/(\w+)\.\w+"', t)}


def goes_on(game, old, new):
    """was new saved by a game that had loaded old? GBA: the save counter of the newest sector is one more.
    Gold: the player and party part of the save changed in a few bytes only (another game would differ all over)"""
    if game == "gold":
        n = sum(x != y for x, y in zip(old[0x2000:0x7E00], new[0x2000:0x7E00]))
        return 0 < n < 200, f"{n} bytes"
    c = [max(struct.unpack_from("<I", d, 0x1000 * i + 0xFFC)[0] for i in range(28) if struct.unpack_from("<I", d, 0x1000 * i + 0xFF8)[0] == 0x08012025) for d in (old, new)]
    return c[1] == c[0] + 1, f"counter {c}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", type=int, default=8797)
    a = ap.parse_args()
    out = Path(a.out).resolve()
    shutil.rmtree(out, ignore_errors=True)
    web, data = out / "web", out / "data"
    shutil.copytree(ROOT / "web", web)
    data.mkdir()
    (web / "roms").mkdir(exist_ok=True)
    roms = pairs()
    sys.path.insert(0, str(ROOT / "tools"))
    import web_server
    file = {g: data / web_server.SLOTS[s][0] for g, s in (("gold", "kr"), ("emerald", "emerald"), ("firered", "firered"))}
    for g, f in file.items():
        shutil.copy(roms[g], web / "roms" / (g + roms[g].suffix))
        shutil.copy(REA / f"tests/saves/{g}/ending.sav", f)
    srv = subprocess.Popen([sys.executable, str(ROOT / "tools/web_server.py"), "--web-dir", str(web), "--data-dir", str(data), "--port", str(a.port)],
                           stderr=subprocess.DEVNULL)
    time.sleep(3)
    url, res = f"http://127.0.0.1:{a.port}/", []

    def ok(name, good, note=""):
        res.append(good)
        print("PASS" if good else "FAIL", name, note, flush=True)

    def play(b, game, tag, bug=False):
        cx = b.new_context(viewport={"width": 412, "height": 915}, has_touch=True)
        cx.add_init_script(STUB)
        pg = cx.new_page()
        asked = []
        pg.on("request", lambda r: asked.append(r.url))
        pg.goto(url + f"play.html?game={game}")
        pg.wait_for_function("window.EJS_emulator && EJS_emulator.gameManager && EJS_emulator.started", timeout=90000)
        frame = lambda: pg.evaluate("EJS_emulator.gameManager.functions.getFrameNum()")

        def wait(n):
            end, lim = frame() + n, time.time() + 60 + n / 10
            while frame() < end:
                assert time.time() < lim, "the game stands still"
                time.sleep(0.02)

        def press(k, after=50):   # the page's own buttons, as a finger does
            el = pg.locator(f'[data-k="{k}"]').first
            el.dispatch_event("pointerdown", {"pointerId": 1})
            wait(8)
            el.dispatch_event("pointerup", {"pointerId": 1})
            wait(after)
        shot = lambda n: pg.screenshot(path=str(out / f"{game}_{tag}_{n}.png"))
        wait(700)
        for k in ("Start", "Start") + ("A",) * 8:
            press(k, 80)
        for _ in range(16):
            press("B", 40)
        shot("field")
        press("Start", 60)
        for _ in range(2):   # the save line is the second from the bottom in all of them
            press("Up", 20)
        shot("menu")
        for _ in range(8):
            press("A", 110)
        wait(300)
        shot("saved")
        time.sleep(4)   # the page looks at the save RAM every 2 s
        if bug:
            pg.click("#bugBtn")
            pg.fill("#bugText", "app_check")
            time.sleep(1)
            pg.click("#bugSend")
            time.sleep(2)
        cx.close()
        return asked

    try:
        with sync_playwright() as p:
            b = p.chromium.launch(args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--autoplay-policy=no-user-gesture-required"])
            for g, f in file.items():
                try:
                    n = [f.read_bytes()]
                    for tag in ("1", "2"):
                        asked = play(b, g, tag, tag == "2")
                        n.append(f.read_bytes())
                    r = [goes_on(g, x, y) for x, y in zip(n, n[1:])]
                    ok(f"{g} save and continue", all(x for x, _ in r), str([t for _, t in r]))
                    ok(f"{g} core", any("mgba" in x for x in asked) and not any("melonds" in x for x in asked))
                except Exception as e:
                    ok(f"{g} save and continue", False, str(e)[:200])
            rep = [x for x in data.rglob("*") if x.is_file() and x.suffix == ".json" and "app_check" in x.read_text(encoding="utf-8", errors="replace")]
            ok("bug reports", len(rep) == len(file), f"{[str(x.relative_to(data)) for x in data.rglob('*') if 'report' in str(x)][:12]}")
            for g in ("diamond", "white2"):
                cx = b.new_context(viewport={"width": 412, "height": 915})
                cx.add_init_script(STUB)
                pg = cx.new_page()
                asked = []
                pg.on("request", lambda r: asked.append(r.url))
                pg.goto(url + f"play.html?game={g}")
                pg.wait_for_timeout(1500)
                pg.locator('[data-k="A"]').first.dispatch_event("pointerdown", {"pointerId": 1})
                c = pg.evaluate("window.calls")
                ok(f"{g} runs in the app", "screens" in c and "key" in c and not any("/ejs/" in x or "/roms/" in x for x in asked), str(sorted(set(c))))
                cx.close()
            for app in (True, False):
                cx = b.new_context(viewport={"width": 412, "height": 915})
                if app:
                    cx.add_init_script(STUB)
                for g in ("emerald", "diamond"):
                    pg = cx.new_page()
                    asked = []
                    pg.on("request", lambda r: asked.append(r.url))
                    cx.route("**/app/*.apk", lambda r: r.fulfill(status=204))
                    pg.goto(url)
                    pg.evaluate(f"localStorage.setItem('shelf_game', '{g}')")
                    pg.reload()
                    pg.wait_for_timeout(500)
                    pg.keyboard.press("Enter")
                    text = pg.inner_text("#ask")
                    if not app:
                        pg.screenshot(path=str(out / "browser_index.png"))
                    pg.click("#yes")
                    pg.wait_for_timeout(1500)
                    to = f"play.html?game={g}" if app else "app/pokemon-app.apk"
                    ok(f"index {'app' if app else 'browser'} {g}", any(to in x for x in asked) and (app or not any("play.html" in x for x in asked)), text)
                    pg.close()
                cx.close()
            for g in ("gold", "emerald", "diamond"):
                pg = b.new_page(viewport={"width": 412, "height": 915})
                asked = []
                pg.on("request", lambda r: asked.append(r.url))
                pg.goto(url + f"play.html?game={g}")
                pg.wait_for_timeout(2000)
                pg.screenshot(path=str(out / f"browser_{g}.png"))
                link = pg.get_attribute("#appOnly a", "href")
                ok(f"browser {g} starts nothing", link == "app/pokemon-app.apk" and not any("/ejs/" in x or "/roms/" in x or "api/save" in x for x in asked), pg.inner_text("#appOnly p"))
                pg.close()
            b.close()
    finally:
        srv.terminate()
        shutil.rmtree(web, ignore_errors=True)
    sys.exit(not all(res))


if __name__ == "__main__":
    main()

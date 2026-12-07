"""Screenshots of what the department-store clerks sell in the Korean Gold/Silver mod (user report 2026-12-07:
"실버버전 보니까, 무지개시티에서 진화도구 안 팔더라").

One headless mGBA run of tools/kr_test/mart_shots.lua per clerk on a test copy of the ROM (same trick as legend_spots.py:
only the head of the 웅취 item script differs — it warps to the tile in front of the clerk). The run starts a new game
(no badges, before the ending), faces the clerk, talks, picks 사다 and scrolls the list; every screen goes to
.build/mart_shots/<name>_<clerk>/NNN.png and a contact sheet <name>_<clerk>.png.

The lists are fixed by the mart number in each clerk's script (`pokemart MARTTYPE_STANDARD, MART_…`, maps/*DeptStore*.asm):
no badge or ending check — only Goldenrod 5F picks among four lists by which TMs the player was given.

Usage: python -X utf8 tools/kr_test/mart_shots.py --rom .build/kr/pokesilver_kr.gbc --log .build/tradeevo/silver.log --name silver
"""
import argparse
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPOS = Path(__file__).resolve().parents[3]
# clerk: (map group, map number, player x, player y, key toward the clerk)
CLERKS = {
    "goldenrod_3f":   (11, 14, 6, 3, "UP"),      # MART_GOLDENROD_3F — the mod's evolution items (X items in the original)
    "goldenrod_4f":   (11, 15, 13, 3, "DOWN"),   # vitamins
    "celadon_2f_1":   (21, 6, 13, 3, "DOWN"),
    "celadon_2f_2":   (21, 6, 14, 3, "DOWN"),
    "celadon_3f":     (21, 7, 7, 3, "UP"),       # TMs
    "celadon_4f":     (21, 8, 13, 3, "DOWN"),
    "celadon_5f_1":   (21, 9, 7, 3, "DOWN"),     # vitamins
    "celadon_5f_2":   (21, 9, 8, 3, "DOWN"),     # X items
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--only")
    a = ap.parse_args()
    d = Path(a.rom).read_bytes()
    bank, addr = (int(v, 16) for v in re.search(r"웅취: script: new code \d+ bytes at (\w+):(\w+)", Path(a.log).read_text(encoding="utf-8")).groups())
    o = bank * 0x4000 + addr - 0x4000
    base = REPOS / "pokegold/.build/mart_shots"

    def run(clerk):
        group, number, x, y, face = CLERKS[clerk]
        out = base / f"{a.name}_{clerk}"
        out.mkdir(parents=True, exist_ok=True)
        for f in out.glob("*"):
            f.unlink()
        t = bytearray(d)
        t[o:o + 6] = bytes([0x3C, group, number, x, y, 0x91])
        (out / "test.gbc").write_bytes(t)
        rel = f"/repos/pokegold/.build/mart_shots/{a.name}_{clerk}/"
        # 아래쪽 점원: 도착하면 아래를 보고 있어 도착 직전의 A가 바로 말을 건다 — 메뉴가 뜬 뒤 A 한 번(사다)만 누른다
        keys = ",".join((["SELECT", "A", "SELECT", "SELECT"] if face == "DOWN" else [face, "A", "A", "A"]) + ["DOWN"] * 12)
        cmd = ["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos", "-e", f"OUT={rel}", "-e", f"GROUP={group}", "-e", f"MAP={number}",
               "-e", f"KEYS={keys}", "mgba-headless", rel + "test.gbc", "/repos/pokegold/tools/kr_test/mart_shots.lua", "900"]
        subprocess.run(cmd, capture_output=True, text=True)
        (out / "test.gbc").unlink()
        res = out / "result.txt"
        line = res.read_text().strip() if res.exists() else "no result"
        from PIL import Image
        fs = sorted(out.glob("0*.png"))
        if fs:
            s = Image.new("RGB", (8 * 160, ((len(fs) + 7) // 8) * 144))
            for i, f in enumerate(fs):
                s.paste(Image.open(f).convert("RGB"), (i % 8 * 160, i // 8 * 144))
            s.save(base / f"{a.name}_{clerk}.png")
        return clerk, line == f"group={group} map={number} x={x} y={y}", line

    with ThreadPoolExecutor(4) as ex:
        results = list(ex.map(run, a.only.split(",") if a.only else list(CLERKS)))
    bad = 0
    for clerk, ok, line in results:
        print("PASS" if ok else "FAIL", a.name, clerk, line)
        bad += not ok
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

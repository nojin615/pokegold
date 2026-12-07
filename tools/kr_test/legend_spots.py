"""Screenshots of every legendary / mythical Pokémon's place in the Korean Gold/Silver mod (user request 2026-12-07).

Each spot is one headless mGBA run (REA_repo tools/mgba-headless image) of tools/kr_test/legend_spots.lua on a test copy
of the ROM. The copy differs from the tested ROM in 6 bytes only: the head of the 웅취 item script becomes
`warp <group>, <map>, <x>, <y>` / `end`, so using 웅취 from the bag moves the player to the tile below the legend.
Maps, objects, flags and the legend scripts are those of the tested ROM.

After the warp the Lua writes the map and coordinates read from RAM to result.txt (must equal the spot below, else FAIL),
takes spot.png, then faces up and presses A: the following frames show the cry text and the wild battle (species name),
which is the proof that the sprite on spot.png is that Pokémon. Burned Tower B1F (the three roaming beasts) is walked
into instead (MODE=walk: one step up onto the event tile).

Spots: object coordinates are those of the map event lists (English source maps/*.asm; kr_patch.py copies the mod's six
legends to the Korean maps), the player stands one tile below.

Usage: python -X utf8 tools/kr_test/legend_spots.py --rom .build/kr/pokegold_kr.gbc --log .build/tradeevo/gold.log --name gold
"""
import argparse
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPOS = Path(__file__).resolve().parents[3]            # C:/Users/nojin/repos (mounted at /repos)
# name: (map group, map number, legend x, legend y, mode)
SPOTS = {
    "articuno": (6, 4, 3, 4, "talk"),      # SeafoamGym
    "zapdos":   (7, 10, 18, 2, "talk"),    # PowerPlant
    "moltres":  (3, 82, 10, 54, "talk"),   # VictoryRoad
    "mewtwo":   (3, 68, 12, 10, "talk"),   # SilverCaveRoom3
    "mew":      (12, 3, 29, 24, "talk"),   # VermilionCity
    "celebi":   (3, 44, 9, 22, "talk"),    # IlexForest
    "lugia":    (3, 65, 9, 5, "talk"),     # WhirlIslandLugiaChamber (needs the Silver Wing)
    "hooh":     (15, 12, 9, 5, "talk"),   # TinTowerRoof (needs the Rainbow Wing)
    "beasts":   (3, 14, 9, 5, "walk"),   # BurnedTowerB1F: event tile (9,5) — Raikou (10,3), Entei (8,4), Suicune (7,2)
}


def run(rom, log, name, spot, sec):
    group, number, x, y, mode = SPOTS[spot]
    out = REPOS / "pokegold/.build/legend_spots" / f"{name}_{spot}"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*"):
        f.unlink()
    d = bytearray(Path(rom).read_bytes())
    bank, addr = (int(v, 16) for v in re.search(r"웅취: script: new code \d+ bytes at (\w+):(\w+)", Path(log).read_text(encoding="utf-8")).groups())
    o = bank * 0x4000 + addr - 0x4000
    d[o:o + 6] = bytes([0x3C, group, number, x, y + 1, 0x91])           # warp / end (Korean script numbering: end = $91)
    test = out / "test.gbc"
    test.write_bytes(d)
    rel = f"/repos/pokegold/.build/legend_spots/{name}_{spot}/"
    cmd = ["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos", "-e", f"OUT={rel}", "-e", f"GROUP={group}", "-e", f"MAP={number}",
           "-e", f"MODE={mode}", "mgba-headless", rel + "test.gbc", "/repos/pokegold/tools/kr_test/legend_spots.lua", str(sec)]
    subprocess.run(cmd, capture_output=True, text=True)
    test.unlink()
    res = out / "result.txt"
    if not res.exists():
        return spot, False, "no result (" + ", ".join(p.name for p in out.glob("no*.png")) + ")"
    line = res.read_text().strip()
    want = f"group={group} map={number} x={x} y={y + 1}"
    return spot, line == want and (out / "spot.png").exists(), f"{line} (want {want})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--only")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--sec", type=int, default=600)
    a = ap.parse_args()
    spots = a.only.split(",") if a.only else list(SPOTS)
    with ThreadPoolExecutor(a.jobs) as ex:
        results = list(ex.map(lambda s: run(a.rom, a.log, a.name, s, a.sec), spots))
    bad = 0
    for spot, ok, text in results:
        print(("PASS" if ok else "FAIL"), a.name, spot, text)
        bad += not ok
    print(f"{len(results) - bad}/{len(results)} passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

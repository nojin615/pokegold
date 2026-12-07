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

Battle check: wBattleMode (address found from the English build + .sym, --en) must become non-zero after talking
(battle.txt). Celebi shows only after the Elite Four (user decision 2026-12-07): `celebi` sets EVENT_BEAT_ELITE_FOUR
in RAM and wants the battle, `celebi_before` leaves it clear and wants no battle (the sprite must not be there).

Usage: python -X utf8 tools/kr_test/legend_spots.py --rom .build/kr/pokegold_kr.gbc --log .build/tradeevo/gold.log --name gold
"""
import argparse
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPOS = Path(__file__).resolve().parents[3]            # C:/Users/nojin/repos (mounted at /repos)
sys.path.insert(0, str(REPOS / "pokegold/tools"))
# name: (map group, map number, legend x, legend y, mode[, set the Elite Four flag, battle expected])
SPOTS = {
    "articuno": (6, 4, 3, 4, "talk"),      # SeafoamGym
    "zapdos":   (7, 10, 18, 2, "talk"),    # PowerPlant
    "moltres":  (6, 8, 8, 12, "talk"),     # CinnabarIsland, beside the Pokémon Center (moved from Victory Road 2026-12-07)
    "moltres_old": (3, 82, 10, 54, "talk", False, False),   # VictoryRoad: no longer there
    "mewtwo":   (3, 68, 12, 10, "talk"),   # SilverCaveRoom3
    "mew":      (12, 3, 29, 24, "talk"),   # VermilionCity
    "celebi":   (3, 44, 9, 22, "talk", True, True),          # IlexForest, after the Elite Four
    "celebi_before": (3, 44, 9, 22, "talk", False, False),   # before the Elite Four: not there
    "lugia":    (3, 65, 9, 5, "talk"),     # WhirlIslandLugiaChamber (needs the Silver Wing)
    "hooh":     (15, 12, 9, 5, "talk"),   # TinTowerRoof (needs the Rainbow Wing)
    "beasts":   (3, 14, 9, 5, "walk"),   # BurnedTowerB1F: event tile (9,5) — Raikou (10,3), Entei (8,4), Suicune (7,2)
}


def run(rom, log, name, spot, sec, ram):
    group, number, x, y, mode = SPOTS[spot][:5]
    elite, battle = SPOTS[spot][5:] if len(SPOTS[spot]) > 5 else (False, mode == "talk")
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
    flags, bmode, ev = ram
    extra = ["-e", f"BATTLE={bmode:04x}"] + (["-e", f"FLAG_AT={flags + ev // 8:04x}", "-e", f"FLAG_BIT={1 << (ev % 8):02x}"] if elite else [])
    cmd = ["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos", "-e", f"OUT={rel}", "-e", f"GROUP={group}", "-e", f"MAP={number}",
           "-e", f"MODE={mode}", *extra, "mgba-headless", rel + "test.gbc", "/repos/pokegold/tools/kr_test/legend_spots.lua", str(sec)]
    subprocess.run(cmd, capture_output=True, text=True)
    test.unlink()
    res = out / "result.txt"
    if not res.exists():
        return spot, False, "no result (" + ", ".join(p.name for p in out.glob("no*.png")) + ")"
    line = res.read_text().strip()
    want = f"group={group} map={number} x={x} y={y + 1}"
    got = (out / "battle.txt").read_text().strip() if (out / "battle.txt").exists() else "battle=?"
    ok = line == want and (out / "spot.png").exists() and (mode != "talk" or got == f"battle={int(battle)}")
    return spot, ok, f"{line} {got} (want {want}" + (f" battle={int(battle)})" if mode == "talk" else ")")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--only")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--sec", type=int, default=600)
    ap.add_argument("--en", help="pokegold or pokesilver (English build + .sym for the RAM addresses); default from --name")
    a = ap.parse_args()
    import kr_guide_data as D
    import kr_patch
    en_name = a.en or ("pokesilver" if "silver" in a.name else "pokegold")
    en = (REPOS / f"pokegold/{en_name}.gbc").read_bytes()
    sym = {p[1]: int(p[0].split(":")[1], 16) for p in (l.split() for l in (REPOS / f"pokegold/{en_name}.sym").read_text().splitlines())
           if len(p) == 2 and ":" in p[0] and not p[0].startswith(";")}
    kr = Path(a.rom).read_bytes()
    ram = (D.find_ram(en, kr, sym["wEventFlags"]), D.find_ram(en, kr, sym["wBattleMode"]),
           kr_patch.event_flag(REPOS / "pokegold", "EVENT_BEAT_ELITE_FOUR"))
    spots = a.only.split(",") if a.only else list(SPOTS)
    with ThreadPoolExecutor(a.jobs) as ex:
        results = list(ex.map(lambda s: run(a.rom, a.log, a.name, s, a.sec, ram), spots))
    bad = 0
    for spot, ok, text in results:
        print(("PASS" if ok else "FAIL"), a.name, spot, text)
        bad += not ok
    print(f"{len(results) - bad}/{len(results)} passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

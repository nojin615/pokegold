"""Trade evolution on level-up: run every case in headless mGBA and compare the party afterwards (user decision 2026-12-07:
a feature is confirmed by running it, not by reading the code).

Each case is one emulator run of tools/kr_test/tradeevo.lua (REA_repo tools/mgba-headless image): new game -> the player's
room -> one party mon written into memory -> Rare Candy from the bag (or a stone, or a battle) -> OUT/result.txt holds the
species, held item and level, which must equal the expected values below. Any mismatch exits 1.

Cases (species numbers are national dex numbers = Gen 2 internal ids):
  evolve    the 10 trade evolutions with one Rare Candy; item ones hold the item and it is used up
  battle    Machoke levels up in a battle (웅취 -> roaming Raikou Lv5) and evolves after it
  slowking  Slowpoke Lv40 holding the King's Rock -> Slowking, not Slowbro (the entries are swapped)
  stay      no item / wrong item / Everstone / an evolution stone used on Kadabra -> no evolution;
            Slowpoke Lv36 without the King's Rock -> Slowbro as in the original

Usage: python -X utf8 tools/kr_test/tradeevo.py --rom .build/tradeevo/gold.gbc --name gold [--only case,...] [--jobs 4]
"""
import argparse
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPOS = Path(__file__).resolve().parents[3]            # C:/Users/nojin/repos (mounted at /repos)
KINGS_ROCK, METAL_COAT, DRAGON_SCALE, UP_GRADE, EVERSTONE, MOON_STONE, RARE_CANDY = 0x52, 0x8F, 0x97, 0xAC, 0x70, 0x08, 0x20
EXP_LV10 = 700                                         # medium-slow: Machoke at Lv10 (560..741) — Lv10 so it obeys without badges

# name: (mode, species, level, held item, bag item, exp) -> (species, held item, level)
CASES = {
    "kadabra":            (("candy", 64, 20, 0, RARE_CANDY, 0), (65, 0, 21)),
    "machoke":            (("candy", 67, 30, 0, RARE_CANDY, 0), (68, 0, 31)),
    "graveler":           (("candy", 75, 30, 0, RARE_CANDY, 0), (76, 0, 31)),
    "haunter":            (("candy", 93, 30, 0, RARE_CANDY, 0), (94, 0, 31)),
    "poliwhirl_kingsrock": (("candy", 61, 30, KINGS_ROCK, RARE_CANDY, 0), (186, 0, 31)),
    "slowpoke_kingsrock": (("candy", 79, 20, KINGS_ROCK, RARE_CANDY, 0), (199, 0, 21)),
    "onix_metalcoat":     (("candy", 95, 20, METAL_COAT, RARE_CANDY, 0), (208, 0, 21)),
    "scyther_metalcoat":  (("candy", 123, 20, METAL_COAT, RARE_CANDY, 0), (212, 0, 21)),
    "seadra_dragonscale": (("candy", 117, 35, DRAGON_SCALE, RARE_CANDY, 0), (230, 0, 36)),
    "porygon_upgrade":    (("candy", 137, 20, UP_GRADE, RARE_CANDY, 0), (233, 0, 21)),
    "battle_machoke":     (("battle", 67, 10, 0, RARE_CANDY, EXP_LV10), (68, 0, None)),
    "slowpoke40_kingsrock": (("candy", 79, 40, KINGS_ROCK, RARE_CANDY, 0), (199, 0, 41)),
    "stay_onix_noitem":   (("candy", 95, 20, 0, RARE_CANDY, 0), (95, 0, 21)),
    "stay_scyther_wrongitem": (("candy", 123, 20, KINGS_ROCK, RARE_CANDY, 0), (123, KINGS_ROCK, 21)),
    "stay_machoke_everstone": (("candy", 67, 30, EVERSTONE, RARE_CANDY, 0), (67, EVERSTONE, 31)),
    "stay_kadabra_moonstone": (("stone", 64, 20, 0, MOON_STONE, 0), (64, 0, 20)),
    "slowpoke36_noitem_slowbro": (("candy", 79, 36, 0, RARE_CANDY, 0), (80, 0, 37)),
}


def run(rom, name, case, sec):
    (mode, species, level, item, bag, exp), want = CASES[case]
    out = REPOS / "pokegold/.build/tradeevo/run" / f"{name}_{case}"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*"):
        f.unlink()
    env = dict(OUT=f"/repos/pokegold/.build/tradeevo/run/{name}_{case}/", MODE=mode, SPECIES=species, LEVEL=level, ITEM=item,
               BAG=bag, EXP=exp)
    cmd = ["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos"]
    for k, v in env.items():
        cmd += ["-e", f"{k}={v}"]
    cmd += ["mgba-headless", "/repos/" + Path(rom).resolve().relative_to(REPOS).as_posix(), "/repos/pokegold/tools/kr_test/tradeevo.lua", str(sec)]
    subprocess.run(cmd, capture_output=True, text=True)
    res = out / "result.txt"
    if not res.exists():
        return case, False, "no result"
    line = res.read_text().strip()
    got = dict(p.split("=") for p in line.split()[1:])
    ok = int(got["species"]) == want[0] and int(got["item"]) == want[1] and (want[2] is None or int(got["level"]) == want[2])
    if want[2] is None:
        ok = ok and int(got["level"]) > level
    return case, ok, f"{line} (want species={want[0]} item={want[1]} level={want[2] or '>' + str(level)})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--only")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--sec", type=int, default=600)
    a = ap.parse_args()
    cases = a.only.split(",") if a.only else list(CASES)
    with ThreadPoolExecutor(a.jobs) as ex:
        results = list(ex.map(lambda c: run(a.rom, a.name, c, a.sec), cases))
    bad = 0
    for case, ok, text in results:
        print(("PASS" if ok else "FAIL"), a.name, case, text)
        bad += not ok
    print(f"{len(results) - bad}/{len(results)} passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

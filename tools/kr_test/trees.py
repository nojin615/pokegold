"""Headbutt and Rock Smash give a Pokémon every time, every species of the map's list as likely as another
(user decision 2026-12-07: "박치기/바위깨기 만남 100%로 하고, 모든 나무에서 피콘, 헤라크로스등 드문 나무에 나오는 포켓몬들이
나오도록 해", "빈 나무가 없게 해") — counted by playing, in the Korean Gold/Silver mod.

Each spot is one headless mGBA run (REA_repo tools/mgba-headless image) of tools/kr_test/trees.lua on a test copy of the
ROM. The copy differs from the tested ROM in 6 bytes only (as legend_spots.py): the head of the 웅취 item script becomes
`warp <group>, <map>, <x>, <y>` / `end`, so using 웅취 moves the player next to the tree or rock. The player then turns
to it, the emulator state is saved, and for every sample the state is loaded, the random bytes and the trainer ID are
rewritten and A is pressed through the real field script (박치기 할까요? → 예) until TreeMonEncounter / RockMonEncounter
has written the wild species (0 = nothing came out). The first A comes 0 … 255 frames after the load: the game's random
numbers add rDIV, and with only a few press times the list picker's redraws lean to one side (seen with 0 … 9 frames).

Tree class: the original game scores a tree by its tile and the trainer ID's last digit (GetTreeScore: rare / good /
bad = 80 / 50 / 10 percent, the rare class reads the second table). Every tree spot is sampled with three trainer IDs
that make this tree a bad, a good and a rare one (score() below — the same sum as GetTreeScore.CoordScore; on a ROM
that still calls GetTreeScore the coordinate score read from RAM must equal it, else FAIL), N samples each.

Expected (from the decision, not from the patch): the species of the map's set, common and rare table together, read
from the tested ROM's own TreeMons tables — forest set for the forest maps and for the towns whose trees were empty,
canyon set for the canyon maps, the Rock Smash table for rocks.
PASS for a spot: the player arrived at the spot, every sample met a Pokémon, the species met are exactly the expected
ones, each class met every species, and each species' share of all samples is within 0.5 … 1.5 times 1 / (number of species).
--expect old (the served build before this change): at least one tree spot and one rock spot must FAIL, else the test
does not tell the fix from the old build.

Usage: python -X utf8 tools/kr_test/trees.py --rom .build/kr/pokegold_kr.gbc --log <patch log> --name gold [--sheet <png>]
"""
import argparse
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPOS = Path(__file__).resolve().parents[3]            # C:/Users/nojin/repos (mounted at /repos)
sys.path.insert(0, str(REPOS / "pokegold/tools"))
FOREST, CANYON, ROCK = 1, 2, 3                          # TREEMON_SET_*
DELTA = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}
# name: (map group, map number, player x, player y, direction of the tree / rock, expected set, kind)
SPOTS = {
    "ilex_forest": (3, 44, 5, 7, "UP", FOREST, "tree"),         # forest set in the original
    "route29":     (24, 3, 6, 5, "UP", CANYON, "tree"),         # canyon set in the original
    "new_bark":    (24, 4, 3, 14, "DOWN", FOREST, "tree"),      # the five maps with trees that never gave anything
    "cherrygrove": (26, 3, 35, 2, "LEFT", FOREST, "tree"),
    "violet":      (10, 5, 37, 16, "LEFT", FOREST, "tree"),
    "ecruteak":    (4, 9, 5, 13, "DOWN", FOREST, "tree"),
    "mahogany":    (2, 7, 14, 3, "UP", FOREST, "tree"),
    "cianwood_rock": (22, 3, 8, 17, "UP", ROCK, "rock"),
    "route40_rock":  (22, 1, 12, 9, "UP", ROCK, "rock"),
}
CLASSES = ("bad", "good", "rare")


def score(x, y):
    """GetTreeScore.CoordScore of the tile at map coordinates (x, y): GetFacingTileCoord gives them + 4 (map border)"""
    d, e = x + 4, y + 4
    return (d * e + d + e) // 5 % 10


def tree_class(coord, trainer_id):
    v = (coord - trainer_id % 10) % 10
    return "rare" if v == 0 else "good" if v < 5 else "bad"


def run(a, spot, addr, expect):
    group, number, x, y, direction, _, kind = SPOTS[spot]
    out = REPOS / "pokegold/.build/trees" / f"{a.name}_{spot}"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*"):
        f.unlink()
    d = bytearray(Path(a.rom).read_bytes())
    bank, at = (int(v, 16) for v in re.search(r"웅취: script: new code \d+ bytes at (\w+):(\w+)", Path(a.log).read_text(encoding="utf-8")).groups())
    o = bank * 0x4000 + at - 0x4000
    d[o:o + 6] = bytes([0x3C, group, number, x, y, 0x91])              # warp / end (Korean script numbering: end = $91)
    (out / "test.gbc").write_bytes(d)
    coord = score(x + DELTA[direction][0], y + DELTA[direction][1])
    # one trainer ID per tree class (rocks have no class: three IDs all the same)
    ids = {c: next(i for i in range(1000, 1010) if tree_class(coord, i) == c) for c in CLASSES} if kind == "tree" else {"rock": 1000}
    rel = f"/repos/pokegold/.build/trees/{a.name}_{spot}/"
    n = a.n if kind == "tree" else 3 * a.n
    env = dict(OUT=rel, GROUP=group, MAP=number, DIR=direction, N=n, IDS=",".join(str(v) for v in ids.values()), SEED=a.seed,
               SHOT=int(a.expect == "new"), **{k: f"{v:04x}" for k, v in addr.items()})
    cmd = ["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos"]
    for k, v in env.items():
        cmd += ["-e", f"{k}={v}"]
    subprocess.run(cmd + ["mgba-headless", rel + "test.gbc", "/repos/pokegold/tools/kr_test/trees.lua", str(a.sec)], capture_output=True, text=True)
    (out / "test.gbc").unlink()
    res, sam = out / "result.txt", out / "samples.txt"
    want = f"group={group} map={number} x={x} y={y}"
    if not res.exists() or res.read_text().strip() != want or not sam.exists():
        return spot, False, "did not arrive: " + (res.read_text().strip() if res.exists() else ", ".join(p.name for p in out.glob("no*.png")))
    rows = [l.split() for l in sam.read_text().splitlines()]
    by_id = {v: k for k, v in ids.items()}
    why = []
    if len(rows) != n * len(ids):
        why.append(f"{len(rows)} samples of {n * len(ids)}")
    met, per = Counter(), {c: Counter() for c in ids}
    for tid, sp, lv, sc in rows:
        sp = -1 if sp == "timeout" else int(sp)
        per[by_id[int(tid)]][sp] += 1
        met[sp] += 1
        if kind == "tree" and addr["called_score"] and sp > 0 and int(sc) != coord:
            why.append(f"tree score in RAM {sc}, score() {coord}")
    total = sum(met.values())
    none = met[0] + met[-1]
    species = {k: v for k, v in met.items() if k > 0}
    if none:
        why.append(f"nothing came out {none} of {total}" + (f" ({met[-1]} no answer)" if met[-1] else ""))
    if set(species) != set(expect):
        why.append(f"species {sorted(species)} want {sorted(expect)}")
    for c, cnt in per.items():
        miss = sorted(set(expect) - set(cnt))
        if miss:
            why.append(f"{c}: never {miss}")
    for sp in expect:
        share = species.get(sp, 0) / max(1, total) * len(expect)
        if not 0.5 <= share <= 1.5:
            why.append(f"species {sp}: {species.get(sp, 0)} of {total}")
    if a.expect == "new" and not (out / "battle.png").exists():
        why.append("no battle screen")
    text = " ".join(f"{c}(ID {ids[c]}) {sum(v for k, v in cnt.items() if k > 0)}/{sum(cnt.values())}" for c, cnt in per.items())
    text += " | " + " ".join(f"{sp}:{species.get(sp, 0)}" for sp in sorted(set(expect) | set(species)))
    return spot, not why, text + (" | " + "; ".join(dict.fromkeys(why)) if why else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--expect", choices=("new", "old"), default="new")
    ap.add_argument("--only")
    ap.add_argument("--n", type=int, default=60, help="samples per tree class (rocks: three times this)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--sec", type=int, default=900)
    ap.add_argument("--sheet", help="write the spots' place and battle screens to this picture (spot order, two per spot)")
    ap.add_argument("--en", help="pokegold or pokesilver (English build + .sym for the RAM addresses); default from --name")
    a = ap.parse_args()
    import kr_guide_data as D
    import kr_patch
    en_name = a.en or ("pokesilver" if "silver" in a.name else "pokegold")
    en = (REPOS / f"pokegold/{en_name}.gbc").read_bytes()
    sym = {p[1]: int(p[0].split(":")[1], 16) for p in (l.split() for l in (REPOS / f"pokegold/{en_name}.sym").read_text().splitlines())
           if len(p) == 2 and ":" in p[0] and not p[0].startswith(";")}
    kr = Path(a.rom).read_bytes()
    lay = D.tree_layout(kr)
    r = kr_patch.Rom(kr)
    gs = r.find("GetTreeScore", "CD ?? ?? EA ?? ?? CD ?? ?? EA ?? ?? 4F FA ?? ?? 91 28 ?? 30 02 C6 0A FE 05")
    te = r.find("TreeMonEncounter", "AF EA ?? ?? EA ?? ?? 21 ?? ?? CD ?? ?? 30 ?? CD ?? ?? 30 ?? CD ?? ?? 30 ?? 3E ?? EA ?? ?? 3E 01")
    addr = dict(PID=D.find_ram(en, kr, sym["wPlayerID"]), BATTLE=D.find_ram(en, kr, sym["wBattleMode"]),
                SPECIES=kr[te + 2] | kr[te + 3] << 8, LEVEL=kr[te + 5] | kr[te + 6] << 8, SCORE=kr[gs + 4] | kr[gs + 5] << 8)
    addr["called_score"] = int(kr[lay["get_mon"]] == 0xE5)             # GetTreeMon still starts with push hl / call GetTreeScore
    expect = {}
    for st in (FOREST, CANYON):
        common, o2 = D.tree_list(kr, lay["sets"][st])
        expect[st] = {sp for _, sp, _ in common} | {sp for _, sp, _ in D.tree_list(kr, o2)[0]}
    expect[ROCK] = {sp for _, sp, _ in D.tree_list(kr, lay["sets"][ROCK])[0]}
    spots = a.only.split(",") if a.only else list(SPOTS)
    with ThreadPoolExecutor(a.jobs) as ex:
        results = list(ex.map(lambda s: run(a, s, addr, expect[SPOTS[s][5]]), spots))
    bad = Counter()
    for spot, ok, text in results:
        print(("PASS" if ok else "FAIL"), a.name, spot, text)
        bad[SPOTS[spot][6]] += not ok
    print(f"{len(results) - sum(bad.values())}/{len(results)} passed")
    if a.sheet:                                                        # every spot's place and battle screen on one picture
        from PIL import Image
        pngs = [REPOS / "pokegold/.build/trees" / f"{a.name}_{s}" / f for s in spots for f in ("spot.png", "battle.png")]
        pngs = [f for f in pngs if f.exists()]
        sheet = Image.new("RGB", (6 * 160, (len(pngs) + 5) // 6 * 144))
        for i, f in enumerate(pngs):
            sheet.paste(Image.open(f).convert("RGB"), (i % 6 * 160, i // 6 * 144))
        sheet.save(a.sheet)
    if a.expect == "old":
        told = all(bad[k] for k in {SPOTS[s][6] for s in spots})
        print("old build: the test fails on it" if told else "old build: the test does NOT tell it from the fix")
        sys.exit(0 if told else 1)
    sys.exit(1 if sum(bad.values()) else 0)


if __name__ == "__main__":
    main()

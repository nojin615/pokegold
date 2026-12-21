"""Every page of the 공략 menu in headless mGBA, to catch broken text (user report 2026-12-07: 전설과 환상 garbled in Silver).

Each case is one run of tools/kr_test/guide_pages.lua (new game -> the player's room -> memory writes -> START -> 공략 ->
item -> pages to the right). Per page the Lua saves a screenshot and the 20x18 screen tile map.

Cases
  legend_new       전설과 환상, new game (beasts not released)
  legend_roam1..6  전설과 환상 with the three beasts written into wRoamMon1..3 on roaming routes — the 16 roaming maps
                   (data/wild/roammon_maps.asm) are all covered. This is the state that was garbled: the page read the place
                   name out of a WildIndex record with the old record shape
  wild_<map>       이 맵 출현 on Route 29 / Ilex Forest / Union Cave 1F / Route 40 / the player's room (no wild Pokémon)
                   / Routes 32, 28, 42 (times of day, surf and the three rods on one map — the trimmed lists, user 12-07)
  goal             다음 목표
  dex              도감 안내, all pages of a new game (nothing caught)
  town_<map>       마을 소개 in New Bark / Cherrygrove / Violet / Goldenrod / Vermilion
  time             시간·요일

Check (FAIL on any): the run reached every page it was asked for, and on every page the window frame is whole — the tile
map's first and last columns and rows equal those of the same run's first page: a text that runs off its line or a wild
pointer overwrites the frame (the reported screen did). The texts themselves are read by eye on .build/guide_pages/<name>/<case>_sheet.png:
the Korean font is loaded tile by tile, so tile numbers do not tell which letter is shown.

Usage: python -X utf8 tools/kr_test/guide_pages.py --rom .build/kr/pokegold_kr.gbc --name gold [--only case,...]
"""
import argparse
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
REPOS = REPO.parent
ROAM = 0xDE17                       # Korean wRoamMon1Species (struct: species, level, group, number, HP, DVs — 7 bytes)
MAP = 0xDAFD                        # Korean wMapGroup, wMapNumber
RAIKOU = 0xF3
ROUTES = {29: (24, 3), 30: (26, 1), 31: (26, 2), 32: (10, 1), 33: (8, 6), 34: (11, 1), 35: (10, 2), 36: (10, 3), 37: (10, 4),
          38: (1, 12), 39: (1, 13), 42: (2, 5), 43: (9, 5), 44: (2, 6), 45: (5, 8), 46: (5, 9)}


def roam(routes):
    w = []
    for k, r in enumerate(routes):
        g, n = ROUTES[r]
        a = ROAM + 7 * k
        w += [(a, RAIKOU + k), (a + 1, 40), (a + 2, g), (a + 3, n), (a + 4, 80)]
    return w


def at(g, n):
    return [(MAP, g), (MAP + 1, n)]


# name: (menu item, pages, memory writes)
CASES = {"legend_new": (1, 3, [])}
for i, trio in enumerate([(29, 30, 31), (32, 33, 34), (35, 36, 37), (38, 39, 42), (43, 44, 45), (46, 29, 30)]):
    CASES[f"legend_roam{i + 1}"] = (1, 3, roam(trio))
for name, gm in (("route29", (24, 3)), ("ilex", (3, 44)), ("unioncave", (3, 29)), ("route40", (22, 1)), ("room", None),
                 ("route32", (10, 1)), ("route28", (19, 1)), ("route42", (2, 5))):   # grass by time + surf + rods
    CASES[f"wild_{name}"] = (0, 5, at(*gm) if gm else [])
CASES["goal"] = (2, 1, [])
CASES["dex"] = (3, 43, [])
for name, gm in (("newbark", (24, 4)), ("cherrygrove", (26, 3)), ("violet", (10, 5)), ("goldenrod", (11, 2)), ("vermilion", (12, 3))):
    CASES[f"town_{name}"] = (4, 4, at(*gm))
CASES["time"] = (5, 1, [])


def frame_of(path):
    rows = [l.split() for l in path.read_text().splitlines()]
    return rows[0], rows[-1], [r[0] for r in rows], [r[-1] for r in rows]


def sheet(out, pngs):
    from PIL import Image
    cols = min(8, len(pngs))
    s = Image.new("RGB", (cols * 160, ((len(pngs) + cols - 1) // cols) * 144))
    for i, f in enumerate(pngs):
        s.paste(Image.open(f).convert("RGB"), (i % cols * 160, i // cols * 144))
    s.save(out)


def run_case(case, base, name, rom):
    """one run -> (ok, text); key_items.py uses it too"""
    menu, pages, writes = CASES[case]
    out = base / case
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*"):
        f.unlink()
    rel = f"/repos/pokegold/.build/guide_pages/{name}/{case}/"
    cmd = ["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos", "-e", f"OUT={rel}", "-e", f"MENU={menu}", "-e", f"PAGES={pages}",
           "-e", "WRITES=" + ",".join(f"{x:04x}:{v:02x}" for x, v in writes), "mgba-headless", rom,
           "/repos/pokegold/tools/kr_test/guide_pages.lua", "600"]
    subprocess.run(cmd, capture_output=True, text=True)
    txts = sorted(out.glob("p*.txt"))
    if len(txts) != pages:
        return False, f"{len(txts)}/{pages} pages (stopped — crash or hang)"
    sheet(base / f"{case}_sheet.png", sorted(out.glob("p*.png")))
    first = frame_of(txts[0])
    bad = [t.stem for t in txts if frame_of(t) != first]
    return not bad, f"{pages} pages" + (f", frame broken on {', '.join(bad)}" if bad else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--only")
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    base = REPO / ".build/guide_pages" / a.name
    rom = "/repos/" + Path(a.rom).resolve().relative_to(REPOS).as_posix()

    def run(case):
        return case, *run_case(case, base, a.name, rom)

    cases = a.only.split(",") if a.only else list(CASES)
    with ThreadPoolExecutor(a.jobs) as ex:
        results = list(ex.map(run, cases))
    bad = 0
    for case, ok, text in results:
        print(("PASS" if ok else "FAIL"), a.name, case, text)
        bad += not ok
    print(f"{len(results) - bad}/{len(results)} passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

"""Compare wild guide percentages against ROM encounter tables in mGBA.

The names' displayed tiles are compared across caught states; the species and
candidate lists come from the ROM and the same section layout as the guide.
Screenshots and tile maps are retained under .build/wild_guide/.
"""
import argparse
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
REPOS = ROOT.parent
sys.path.insert(0, str(ROOT / "tools"))
import kr_charset
import kr_guide
import kr_guide_data as D
import wild_priority
from wild_priority_reference import probabilities

MAPS = {"route29": (24, 3), "route42": (2, 5)}


def pages_for(rom, map_name):
    grass, water = kr_guide.wild_tables_lv(rom, wild_priority.WILD)
    f = SimpleNamespace(species=D.species_names(ROOT), grass_lv=grass, water_lv=water,
                        fishgroup_of={(2, 5): 3})
    fish, times = kr_guide.fish_rods(ROOT)
    sections = kr_guide.wild_sections(f, *MAPS[map_name], "ROUTE", fish, times)
    names = kr_guide.mon_names(rom)
    enc = kr_guide.charmap(rom)
    pages = kr_guide.wild_pages(sections, enc("??"), names, enc, kr_charset.single_bytes(ROOT))
    # Verify all full fishing candidates against the ROM's own resolved tables.
    if map_name == "route42":
        cases, _ = wild_priority.candidates(rom)
        valid = {frozenset(case[3]) for case in cases if case[0].startswith("route42_")}
        for _, rows in sections:
            for sp, lo, hi, pct, candidates in rows:
                assert frozenset(candidates) in valid or any(
                    frozenset(candidates) == frozenset(x[1] for x in row)
                    for row in next(r[2:] for r in grass if r[:2] == MAPS[map_name]))
    return pages


def unpack(marks):
    pos, rows = 0, []
    while marks[pos]:
        n = marks[pos]; pos += 1
        candidates = tuple(marks[pos:pos+n]); pos += n
        count = marks[pos]; pos += 1
        for _ in range(count):
            line, species = marks[pos:pos+2]; pos += 2
            rows.append((line, species, candidates))
    assert pos == len(marks) - 1
    return sorted(rows)


def capture(args, map_name, state, caught, page_count):
    out = ROOT / ".build" / "wild_guide" / args.name / (map_name + "_" + state)
    out.mkdir(parents=True, exist_ok=True)
    for p in out.glob("p*.txt"): p.unlink()
    for p in out.glob("p*.png"): p.unlink()
    flags = wild_priority.bitmap(caught)
    group, number = MAPS[map_name]
    writes = [(0xDAFD, group), (0xDAFE, number)] + [(0xDCE1+i, v) for i, v in enumerate(flags)]
    rel = "/repos/" + out.relative_to(REPOS).as_posix() + "/"
    rompath = "/repos/" + Path(args.rom).resolve().relative_to(REPOS).as_posix()
    cmd = ["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos", "-e", f"OUT={rel}",
           "-e", "MENU=0", "-e", f"PAGES={page_count}", "-e",
           "WRITES=" + ",".join(f"{a:04x}:{v:02x}" for a, v in writes),
           "mgba-headless", rompath, "/repos/pokegold/tools/kr_test/guide_pages.lua", "600"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    paths = sorted(out.glob("p*.txt"))
    if result.returncode or len(paths) != page_count:
        raise RuntimeError(f"{map_name}/{state}: emulator failed or returned {len(paths)}/{page_count} pages: {result.stderr[-300:]}")
    return [[[int(x, 16) for x in line.split()] for line in p.read_text().splitlines()] for p in paths]


def check(map_name, state, caught, pages, frames, baseline):
    errors = []
    for index, ((_, _, marks), frame) in enumerate(zip(pages, frames), 1):
        if len(frame) != 18 or any(len(row) != 20 for row in frame):
            raise RuntimeError(f"{map_name}/{state} page {index}: malformed tilemap")
        for line, species, candidates in unpack(marks):
            row = 4 + 2 * line
            tiles = frame[row][15:19]
            rate = probabilities(candidates, caught)[species]
            expected = int(rate * 100)
            want = [0x7f] * (4-len(str(expected))) + [0xf6 + int(x) for x in str(expected)]
            if tiles != want:
                errors.append(f"page {index} line {line} species {species}: tiles {tiles}, expected {expected}")
            if baseline is not None:
                for y in (row-1, row):
                    if frame[y][2:7] != baseline[index-1][y][2:7]:
                        errors.append(f"page {index} line {line} species {species}: name tiles changed")
            if all(frame[row][x] == 0x7f and frame[row-1][x] == 0x7f for x in range(2, 7)):
                errors.append(f"page {index} line {line} species {species}: blank name")
            mark = frame[row][1]
            if mark != (0x60 if species in caught else 0x7f):
                errors.append(f"page {index} line {line} species {species}: mark {mark:02x}")
    return errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--name", choices=("gold", "silver"), required=True)
    ap.add_argument("--expect", choices=("new", "old"), default="new")
    args = ap.parse_args()
    rom = Path(args.rom).read_bytes()
    all_errors = []
    for map_name in MAPS:
        pages = pages_for(rom, map_name)
        species = sorted({sp for _, _, marks in pages for _, sp, _ in unpack(marks)})
        caught_sets = {"none": set(), "mixed": set(species[::2]), "all": set(species)}
        baseline = None
        for state, caught in caught_sets.items():
            frames = capture(args, map_name, state, caught, len(pages))
            errors = check(map_name, state, caught, pages, frames, baseline)
            if baseline is None: baseline = frames
            print(("FAIL " if errors else "PASS ") + f"{map_name} {state}: {len(pages)} pages")
            for error in errors: print("  " + error)
            all_errors.append((state, errors))
    if args.expect == "old":
        return 0 if any(state == "mixed" and errors for state, errors in all_errors) and not any(state != "mixed" and errors for state, errors in all_errors) else 1
    return 1 if any(errors for _, errors in all_errors) else 0


if __name__ == "__main__":
    sys.exit(main())

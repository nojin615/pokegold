"""Can the player WALK to each legendary / mythical Pokémon of the Korean Gold/Silver mod? (user 2026-12-07: the symbols must
not stand where the player cannot get to; a spot reached by teleporting does not count as checked.)

For every spot the route is a list of legs (map, target tile, key to hold on the target). The walkable grid of each map is
built from the English source (maps/<Name>.blk + the tileset's collision table + warp/object events — the Korean maps use
the same blocks, and the walk itself is the proof). reach.lua gets the grids, finds its own way with a breadth-first search
from wherever the player really stands, and holds the D-pad: nothing but the D-pad moves the player after the start.

What is not walked: the start. A test copy of the ROM (only the head of the 웅취 item script differs: `warp` to the start
tile) puts the player on the first leg's start tile, e.g. the road tile in front of a cave door. Written into memory: one
Lv100 party Pokémon, the 웅취 key item and both wings, and wRepelEffect every frame (no wild battles on the way).

Grid letters: . floor (also grass, ladder, door)  # wall  ~ water  v < > ledges  o object  e object with an event flag  W warp to another map
A leg may only step on '.', ledges in their direction, and its own target; same-map warps (ladders) jump to their exit.
The report line of each leg lists what the path crossed (g = tall grass tiles, hop = ledges) — water / cut trees are never
crossed, so a PASS means no HM was needed inside these maps (the walk is in the dark where the cave is dark: no Flash).

Usage: python -X utf8 tools/kr_test/reach.py --rom .build/kr/pokegold_kr.gbc --log .build/guide_fix/gold.log --name gold --en pokegold
       python -X utf8 tools/kr_test/reach.py --grid SilverCaveRoom1      (print a map's grid)
"""
import argparse
import re
import subprocess
import sys
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kr_guide_data as D  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
REPOS = REPO.parent
WALK = {"FLOOR", "TALL_GRASS", "LONG_GRASS", "LADDER", "CAVE", "DOOR", "STAIRCASE", "WARP_PANEL",
        "WARP_CARPET_DOWN", "WARP_CARPET_UP", "WARP_CARPET_LEFT", "WARP_CARPET_RIGHT"}
HOP = {"HOP_DOWN": "v", "HOP_LEFT": "<", "HOP_RIGHT": ">"}
DIRS = (("DOWN", 0, 1, "v"), ("UP", 0, -1, None), ("LEFT", -1, 0, "<"), ("RIGHT", 1, 0, ">"))

# spot: (start map, x, y), [(map, target x, target y, key held on the target or None)], legend tile
# The last leg ends next to the legend; its key (default UP) is the way the Lua faces before it talks.
WATER = {"lugia"}      # routes that may cross water
ROUTES = {
    "articuno": (("Route20", 38, 8), [("Route20", 38, 7, None), ("SeafoamGym", 3, 5, None)]),
    "zapdos":   (("Route10North", 3, 10), [("Route10North", 3, 9, None), ("PowerPlant", 18, 3, None)]),
    "moltres":  (("CinnabarIsland", 11, 12), [("CinnabarIsland", 8, 13, None)]),   # from the tile below the Pokémon Center door (11,11)
    "mewtwo":   (("Route28", 33, 6), [("Route28", 0, 12, "LEFT"), ("SilverCaveOutside", 18, 11, None), ("SilverCaveRoom1", 15, 1, None),
                                      ("SilverCaveRoom2", 11, 5, None), ("SilverCaveRoom3", 12, 11, None)]),
    "mew":      (("VermilionCity", 9, 6), [("VermilionCity", 29, 25, None)]),
    # Celebi: from the Route 34 gate door (1,5). From the Azalea side the only way to the shrine is the cut tree at (8,25)
    # (Cut — the original game's way through this forest; not walked here)
    "celebi":   (("IlexForest", 1, 6), [("IlexForest", 9, 23, None)]),
    # Lugia: from the ladder that comes down from the south-west island (13,31), across the water (Surf: the party Pokémon
    # knows it and the badges are set — the Lua answers the game's own Surf prompt), to the chamber door (7,25)
    "lugia":    (("WhirlIslandB2F", 12, 31), [("WhirlIslandB2F", 7, 25, None), ("WhirlIslandLugiaChamber", 9, 6, None)]),
    "hooh":     (("TinTower9F", 13, 6), [("TinTower9F", 7, 9, None), ("TinTowerRoof", 9, 6, None)]),   # beside the ladder from 8F (12,7)
}


class Maps:
    def __init__(self):
        self.const, self.dims, group, idx = {}, {}, 0, 0
        for line in (REPO / "constants/map_constants.asm").read_text().splitlines():
            if re.match(r"\s*newgroup\s", line):
                group, idx = group + 1, 0
            m = re.match(r"\s*map_const (\w+),\s*(\d+),\s*(\d+)", line)
            if m:
                idx += 1
                self.const[m.group(1)] = (group, idx)
                self.dims[m.group(1)] = (int(m.group(2)), int(m.group(3)))
        self.name = {}
        for m in re.finditer(r"map_attributes (\w+), (\w+),", (REPO / "data/maps/attributes.asm").read_text()):
            self.name[m.group(2)] = m.group(1)
        self.cname = {v: k for k, v in self.name.items()}
        self.tileset = dict(re.findall(r"\tmap (\w+), TILESET_(\w+),", (REPO / "data/maps/maps.asm").read_text()))
        self.cache = {}

    def get(self, name):
        if name in self.cache:
            return self.cache[name]
        c = self.cname[name]
        w, h = self.dims[c]
        ts = self.tileset[name].lower()
        ts = {"dark_cave": "cave"}.get(ts, ts)
        coll = [l.split(";")[0].replace("tilecoll", "").replace(" ", "").strip().split(",")
                for l in (REPO / f"data/tilesets/{ts}_collision.asm").read_text().splitlines() if "tilecoll" in l]
        blk = (REPO / f"maps/{name}.blk").read_bytes()
        rows = []
        for y in range(h * 2):
            row = ""
            for x in range(w * 2):
                t = coll[blk[(y // 2) * w + x // 2]][(y % 2) * 2 + x % 2]
                row += "." if t in WALK else HOP.get(t, "~" if t.startswith("WATER") else "#")
            rows.append(list(row))
        src = (REPO / f"maps/{name}.asm").read_text()
        warps = [(int(x), int(y), d, int(n)) for x, y, d, n in re.findall(r"warp_event\s+(-?\d+),\s*(-?\d+), (\w+), (\d+)", src)]
        jumps = {}
        for x, y, d, n in warps:
            if d == c:
                jumps[(x, y)] = warps[n - 1][:2]
            elif 0 <= y < h * 2 and 0 <= x < w * 2:
                rows[y][x] = "W"
        # objects: 'o' blocks; 'e' = has an event flag (hidden or gone depending on the story: item balls, the Farfetch'd
        # positions) — planned as floor, and the walk shows whether it really was free
        for line in src.splitlines():
            mo = re.match(r"\s*object_event\s+(-?\d+),\s*(-?\d+),.*,\s*(\S+)\s*$", line)
            if mo and 0 <= int(mo.group(2)) < h * 2 and 0 <= int(mo.group(1)) < w * 2:
                rows[int(mo.group(2))][int(mo.group(1))] = "o" if mo.group(3) == "-1" else "e"
        self.cache[name] = dict(group=self.const[c][0], number=self.const[c][1], w=w * 2, h=h * 2, rows=["".join(r) for r in rows],
                                jumps=jumps, grass={(x, y) for y in range(h * 2) for x in range(w * 2)
                                                    if coll[blk[(y // 2) * w + x // 2]][(y % 2) * 2 + x % 2] == "TALL_GRASS"})
        return self.cache[name]


def bfs(m, start, target, water=False):
    """Path start -> target on the grid (same rules as reach.lua); None if there is none."""
    def at(x, y):
        return m["rows"][y][x] if 0 <= x < m["w"] and 0 <= y < m["h"] else "#"
    prev, q = {start: None}, deque([start])
    while q:
        p = q.popleft()
        if p == target:
            out = []
            while p:
                out.append(p)
                p = prev[p]
            return out[::-1]
        for _, dx, dy, hop in DIRS:
            n = (p[0] + dx, p[1] + dy)
            c = at(*n)
            if c == hop and hop:
                n = (n[0] + dx, n[1] + dy)
                c = at(*n)
            if not (c in ".e" or n == target or (water and c == "~")):
                continue
            n = m["jumps"].get(n, n) if n != target else n
            if n not in prev:
                prev[n] = p
                q.append(n)
    return None


def lua_route(maps, legs, water):
    out = ["return {"]
    for i, (name, tx, ty, key) in enumerate(legs):
        m = maps.get(name)
        rows = list(m["rows"])
        if i == len(legs) - 1:                           # the legend's own tile is never floor
            dx, dy = {"LEFT": (-1, 0), "RIGHT": (1, 0), "DOWN": (0, 1)}.get(key, (0, -1))
            r = rows[ty + dy]
            rows[ty + dy] = r[:tx + dx] + "#" + r[tx + dx + 1:]
        jumps = ", ".join(f'["{x},{y}"] = {{{a}, {b}}}' for (x, y), (a, b) in m["jumps"].items())
        out.append(f'  {{ name = "{name}", g = {m["group"]}, m = {m["number"]}, w = {m["w"]}, h = {m["h"]}, tx = {tx}, ty = {ty}, '
                   f'water = {str(water).lower()}, key = {("%r" % key).replace(chr(39), chr(34)) if key else "nil"}, jumps = {{ {jumps} }}, rows = {{')
        out += [f'    "{r}",' for r in rows]
        out.append("  } },")
    out.append("}")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom")
    ap.add_argument("--log")
    ap.add_argument("--name")
    ap.add_argument("--en", help="pokegold or pokesilver (English build + .sym in the repo root)")
    ap.add_argument("--only")
    ap.add_argument("--grid")
    ap.add_argument("--sec", type=int, default=1500)
    a = ap.parse_args()
    maps = Maps()
    if a.grid:
        m = maps.get(a.grid)
        print(a.grid, m["group"], m["number"], m["jumps"])
        print("    " + "".join(str(x % 10) for x in range(m["w"])))
        for y, r in enumerate(m["rows"]):
            print(f"{y:3d} {r}")
        return
    d = Path(a.rom).read_bytes()
    bank, addr = (int(v, 16) for v in re.search(r"웅취: script: new code \d+ bytes at (\w+):(\w+)", Path(a.log).read_text(encoding="utf-8")).groups())
    o = bank * 0x4000 + addr - 0x4000
    en = (REPO / f"{a.en}.gbc").read_bytes()
    sym = {p[1]: int(p[0].split(":")[1], 16) for p in (l.split() for l in (REPO / f"{a.en}.sym").read_text().splitlines())
           if len(p) == 2 and ":" in p[0] and not p[0].startswith(";")}
    repel, badges = (D.find_ram(en, d, sym[k]) for k in ("wRepelEffect", "wJohtoBadges"))
    base = REPO / ".build/reach"

    def run(spot):
        (sname, sx, sy), legs = ROUTES[spot]
        s = maps.get(sname)
        out = base / f"{a.name}_{spot}"
        out.mkdir(parents=True, exist_ok=True)
        for f in out.glob("*"):
            f.unlink()
        (out / "route.lua").write_text(lua_route(maps, legs, spot in WATER), encoding="utf-8", newline="\n")
        t = bytearray(d)
        t[o:o + 6] = bytes([0x3C, s["group"], s["number"], sx, sy, 0x91])
        (out / "test.gbc").write_bytes(t)
        rel = f"/repos/pokegold/.build/reach/{a.name}_{spot}/"
        cmd = ["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos", "-e", f"OUT={rel}", "-e", f"REPEL={repel:04x}", "-e", f"BADGES={badges:04x}",
               "mgba-headless", rel + "test.gbc", "/repos/pokegold/tools/kr_test/reach.lua", str(a.sec)]
        subprocess.run(cmd, capture_output=True, text=True)
        (out / "test.gbc").unlink()
        res = out / "result.txt"
        line = res.read_text().strip() if res.exists() else "no result"
        last = maps.get(legs[-1][0])
        want = f"reached group={last['group']} map={last['number']} x={legs[-1][1]} y={legs[-1][2]}"
        from PIL import Image
        fs = sorted(out.glob("w_*.png")) + sorted(out.glob("t_*.png"))[:16]
        if fs:
            sh = Image.new("RGB", (10 * 160, ((len(fs) + 9) // 10) * 144))
            for i, f in enumerate(fs):
                sh.paste(Image.open(f).convert("RGB"), (i % 10 * 160, i // 10 * 144))
            sh.save(base / f"{a.name}_{spot}.png")
        return spot, line.startswith(want), line

    spots = a.only.split(",") if a.only else list(ROUTES)
    # the plan from the source grids (the Lua plans again from the real position)
    for spot in spots:
        (sname, sx, sy), legs = ROUTES[spot]
        pos = (sx, sy)
        for i, (name, tx, ty, key) in enumerate(legs):
            m = maps.get(name)
            if name != (sname if i == 0 else legs[i - 1][0]) or i == 0:
                pass
            path = bfs(m, pos, (tx, ty), spot in WATER) if pos else None
            if path:
                print(f"plan {spot} {name}: {pos} -> ({tx},{ty}) {len(path) - 1} steps, grass {sum(p in m['grass'] for p in path)}, water {sum(m['rows'][y][x] == '~' for x, y in path)}")
            else:
                print(f"plan {spot} {name}: start unknown or no path from {pos} to ({tx},{ty})")
            pos = None                                   # the next map's arrival tile is read from memory by the Lua
    with ThreadPoolExecutor(4) as ex:
        results = list(ex.map(run, spots))
    bad = 0
    for spot, ok, line in results:
        print("PASS" if ok else "FAIL", a.name, spot, line)
        bad += not ok
    print(f"{len(results) - bad}/{len(results)} passed; repel {repel:04x}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

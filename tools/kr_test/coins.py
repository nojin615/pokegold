"""Coins in the Korean Gold/Silver mod, played in headless mGBA (kr_patch.patch_coins, user 2027-01-01):
the Game Corner clerks of Goldenrod and Celadon fill the coin case to 65535 for 50.

One run of mart_shots.lua per case on a test copy of the ROM (웅취 warps to the clerk, see mart_shots.py). Judged by memory:
coins and money after the talk, and the five digits in the money-and-coins window (tile map row 4).
Screens go to .build/coins/<name>_<case>/.

Usage: python -X utf8 tools/kr_test/coins.py --rom <ROM> --log <kr_patch log> --name gold
"""
import argparse
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPOS = Path(__file__).resolve().parents[3]
GOLDENROD, CELADON = (11, 19, 3, 4), (21, 19, 5, 4)
TALK = ["UP", "A", "-", "A", "-", "A", "-", "-"]            # face, talk, two text pages, menu open
BUY = TALK + ["A", "-", "-", "A", "-", "B", "B", "B", "B", "B"]
NO = TALK + ["DOWN", "A", "-", "-", "B", "B", "B"]
# case: (place, keys, coins, money, coins after, money after)
CASES = {
    "empty": (GOLDENROD, BUY, 0, 3000, 65535, 2950),
    "part": (GOLDENROD, BUY, 6903, 3000, 65535, 2950),
    "over9999": (GOLDENROD, BUY, 20000, 3000, 65535, 2950),
    "just50": (GOLDENROD, BUY, 0, 50, 65535, 0),
    "poor49": (GOLDENROD, BUY, 0, 49, 0, 49),
    "last": (GOLDENROD, BUY, 65534, 3000, 65535, 2950),
    "full": (GOLDENROD, BUY, 65535, 3000, 65535, 3000),
    "no": (GOLDENROD, NO, 100, 3000, 100, 3000),
    "celadon": (CELADON, BUY, 6903, 3000, 65535, 2950),
}

# the two games with a forced win, so that the paid coins pass 9999 and stop at 65535:
# slots - wSlotMatched (C60D) kept at 0 (three sevens, 300 coins, bet 3); card flip - wCardFlipFaceUpCard (C5E9) kept at 0
# (Pikachu 1, the cell under the cursor at the start: 72 coins, costs 3)
SLOT = ((11, 19, 8, 8), ["LEFT", "A", "-", "A", "-", "-", "A", "-", "-", "-", "A", "-", "A", "-", "A"] + ["-"] * 12, "1:C60D=0", (1, 4, 9))
FLIP = ((11, 19, 14, 9), ["LEFT", "A", "-", "-", "A", "-", "-", "A", "-", "-", "-", "A", "-", "-", "A", "-", "-"] + ["-", "-", "-", "B"] * 4, "1:C5E9=0", (16, 14, 18))
for _n, _g, _win in (("slot", SLOT, 297), ("flip", FLIP, 69)):
    for _c in (9990, 20000, 65500):
        CASES[f"{_n}{_c}"] = (_g[0], _g[1], _c, 3000, min(_c + _win, 65535), 3000, _g[2], _g[3])

# a prize clerk (TM25, 5500 coins), the coin case's own text (bag: key items, 4th line), the man in Celadon who gives 18
CASES["prize"] = ((11, 19, 16, 4), ["UP", "A", "-", "A", "-", "A", "-", "A", "-", "A", "-", "-", "A", "-", "-"] + ["B", "-"] * 5, 20000, 3000, 14500, 3000, "", (2, 13, 17))
CASES["case"] = (GOLDENROD, ["START", "-", "A", "-", "-", "DOWN", "DOWN", "DOWN", "A", "-", "A", "-", "-", "-"], 65535, 3000, 65535, 3000, "", (16, 1, 18))
for _c, _e in ((20000, 20018), (65534, 65535), (65535, 65535)):
    CASES[f"gift{_c}"] = ((21, 19, 9, 10), ["LEFT"] + ["A", "-", "-"] * 7, _c, 3000, _e, 3000, None)


def digits(tiles, row, x0, x1):
    """number shown on tile map row (the digit tiles are F6-FF)"""
    return "".join(str(b - 0xF6) for b in tiles[row * 20 + x0:row * 20 + x1 + 1] if b >= 0xF6)


def run(a, d, o, case):
    (group, number, x, y), keys, coins, money, c2, m2, poke, (row, x0, x1) = (*CASES[case], *("", (4, 12, 17))[len(CASES[case]) - 6:])
    out = REPOS / f"pokegold/.build/coins/{a.name}_{case}"
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*"):
        f.unlink()
    t = bytearray(d)
    t[o:o + 6] = bytes([0x3C, group, number, x, y, 0x91])
    (out / "test.gbc").write_bytes(t)
    rel = f"/repos/pokegold/.build/coins/{a.name}_{case}/"
    env = dict(OUT=rel, GROUP=group, MAP=number, KEYS=",".join(keys), COINS=coins, MONEY=money, POKE=poke or "")
    subprocess.run(["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos", *[v for k, w in env.items() for v in ("-e", f"{k}={w}")],
                    "mgba-headless", rel + "test.gbc", "/repos/pokegold/tools/kr_test/mart_shots.lua", "900"], capture_output=True)
    (out / "test.gbc").unlink()
    if not (out / "state.txt").exists():
        return case, False, "no result"
    rows = [l.split() for l in (out / "state.txt").read_text().splitlines()]
    shown = [digits(bytes.fromhex(r[4]), row, x0, x1) for r in rows]
    end = (int(rows[-1][2]), int(rows[-1][3]))
    ok = rows[-1][1] == "END" and end == (c2, m2) and (poke is None or str(c2 if poke else coins) in shown)
    ok = ok and "9999" not in shown      # the coin case's description said 9999
    return case, ok, f"coins {coins} -> {end[0]} (want {c2}), money {money} -> {end[1]} (want {m2}), shown {sorted(set(shown))}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--only")
    a = ap.parse_args()
    d = Path(a.rom).read_bytes()
    bank, addr = (int(v, 16) for v in re.search(r"웅취: script: new code \d+ bytes at (\w+):(\w+)", Path(a.log).read_text(encoding="utf-8")).groups())
    with ThreadPoolExecutor(5) as ex:
        res = list(ex.map(lambda c: run(a, d, bank * 0x4000 + addr - 0x4000, c), a.only.split(",") if a.only else CASES))
    for case, ok, line in res:
        print("PASS" if ok else "FAIL", a.name, case, line)
    sys.exit(0 if all(r[1] for r in res) else 1)


if __name__ == "__main__":
    main()

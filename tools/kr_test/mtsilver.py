"""Can the player get to Mt. Silver in the Korean Gold/Silver mod? (user report 2026-12-07: "은빛산에 못 들어가는 것 같던데")

The way in is the Victory Road gate's west exit to Route 28. A black belt stands in the corridor at (7,5) until
EVENT_OPENED_MT_SILVER, which Prof. Oak sets in his lab when the player has all 16 badges (maps/OaksLab.asm,
maps/VictoryRoadGate.asm — the Korean maps and scripts are the original ones here, the mod does not touch them).

Each case is one headless mGBA run of tools/kr_test/mtsilver.lua on a test copy whose 웅취 item script is a warp
(nothing else differs from the tested ROM): `checkevent EVENT_OPENED_MT_SILVER / iftrue gate / warp Oak's Lab (4,3) / end /
gate: warp Victory Road gate (8,5) / end` ("chain"), or only the gate warp ("gate"). Badges are written into memory;
the flag is never written — only Oak's own script sets it. The gate is walked through with the D-pad, not warped past.

Cases -> expected result.txt:
  open16   16 badges: talk to Oak (flag 0 -> 1), 웅취 again -> gate, walk west and out the door -> Route 28 (19:1), one step below its door (33,5)
  oak15    15 badges (no Earth Badge): talk to Oak -> flag stays 0
  oak8     8 Johto badges only: talk to Oak -> flag stays 0
  closed   16 badges but Oak not talked to: gate -> the walk west stops at x=8 (black belt), talking shows his text

Usage: python -X utf8 tools/kr_test/mtsilver.py --rom .build/kr/pokegold_kr.gbc --log .build/tradeevo/gold.log --name gold --en pokegold
"""
import argparse
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kr_guide_data as D  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
REPOS = REPO.parent
OAK = (13, 6, 4, 3)        # OaksLab, the tile below Oak (4,2)
GATE = (23, 13, 8, 5)      # VictoryRoadGate, the tile east of the black belt (7,5)
# name: (rom kind, mode, gate after Oak, Johto badges, Kanto badges) -> expected result line
CASES = {
    "open16": (("chain", "oak", 1, 0xFF, 0xFF), "through oak_flag=1 group=19 map=1 x=33 y=6 flag=1"),
    "oak15":  (("chain", "oak", 0, 0xFF, 0x7F), "oak oak_flag=0 group=13 map=6 x=4 y=3 flag=0"),
    "oak8":   (("chain", "oak", 0, 0xFF, 0x00), "oak oak_flag=0 group=13 map=6 x=4 y=3 flag=0"),
    "closed": (("gate", "gate", 0, 0xFF, 0xFF), "blocked oak_flag=-1 group=23 map=13 x=8 y=5 flag=0"),
}


def sym_of(path):
    sym = {}
    for line in Path(path).read_text().splitlines():
        p = line.split()
        if len(p) == 2 and ":" in p[0] and not p[0].startswith(";"):
            sym[p[1]] = int(p[0].split(":")[1], 16)
    return sym


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--en", required=True, help="pokegold or pokesilver (English build + .sym in the repo root)")
    ap.add_argument("--only")
    ap.add_argument("--sec", type=int, default=900)
    a = ap.parse_args()
    d = bytearray(Path(a.rom).read_bytes())
    bank, addr = (int(v, 16) for v in re.search(r"웅취: script: new code \d+ bytes at (\w+):(\w+)", Path(a.log).read_text(encoding="utf-8")).groups())
    o = bank * 0x4000 + addr - 0x4000
    en, sym = (REPO / f"{a.en}.gbc").read_bytes(), sym_of(REPO / f"{a.en}.sym")
    flags, badges = (D.find_ram(en, bytes(d), sym[k]) for k in ("wEventFlags", "wJohtoBadges"))
    ev = D.consts(REPO, ["EVENT_OPENED_MT_SILVER"])["EVENT_OPENED_MT_SILVER"]
    gate_at = addr + 12
    heads = {  # checkevent $31 / iftrue $09 / warp $3c / end $91 (Korean numbering: +1 from opentext up)
        "chain": bytes([0x31, ev & 0xFF, ev >> 8, 0x09, gate_at & 0xFF, gate_at >> 8, 0x3C, *OAK, 0x91, 0x3C, *GATE, 0x91]),
        "gate": bytes([0x3C, *GATE, 0x91]),
    }
    base = REPO / ".build/mtsilver"
    base.mkdir(parents=True, exist_ok=True)

    def run(case):
        (kind, mode, gate, johto, kanto), want = CASES[case]
        out = base / f"{a.name}_{case}"
        out.mkdir(parents=True, exist_ok=True)
        for f in out.glob("*"):
            f.unlink()
        t = bytearray(d)
        t[o:o + len(heads[kind])] = heads[kind]
        (out / "test.gbc").write_bytes(t)
        rel = f"/repos/pokegold/.build/mtsilver/{a.name}_{case}/"
        env = dict(OUT=rel, MODE=mode, GATE=gate, JOHTO=johto, KANTO=kanto, BADGES=f"{badges:04x}",
                   FLAG_AT=f"{flags + ev // 8:04x}", FLAG_BIT=f"{1 << (ev % 8):02x}")
        cmd = ["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos"]
        for k, v in env.items():
            cmd += ["-e", f"{k}={v}"]
        cmd += ["mgba-headless", rel + "test.gbc", "/repos/pokegold/tools/kr_test/mtsilver.lua", str(a.sec)]
        subprocess.run(cmd, capture_output=True, text=True)
        (out / "test.gbc").unlink()
        res = out / "result.txt"
        line = res.read_text().strip() if res.exists() else "no result"
        return case, line == want, f"{line} (want {want})"

    cases = a.only.split(",") if a.only else list(CASES)
    with ThreadPoolExecutor(4) as ex:
        results = list(ex.map(run, cases))
    bad = 0
    for case, ok, text in results:
        print(("PASS" if ok else "FAIL"), a.name, case, text)
        bad += not ok
    print(f"{len(results) - bad}/{len(results)} passed; flags {flags:04x} event {ev} badges {badges:04x}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

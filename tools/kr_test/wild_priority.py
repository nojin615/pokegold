"""Sample the actual Korean ROM encounter loops in headless mGBA.

The test copy replaces the reset entry with a ROM0 driver and replaces each
loop's continuation with a return. Candidate tables come from the tested ROM;
only the surrounding game flow is bypassed. No deployed ROM is modified.
"""
import argparse
from collections import Counter
import math
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
REPOS = ROOT.parent
sys.path.insert(0, str(ROOT / "tools"))
import kr_guide
import kr_guide_data as D
import kr_patch as P
from wild_priority_reference import probabilities

# The game's Random adds rDIV, so calls close together are related and one species of a group leans by up to about 21
# percent of its share (n 4000; the served v2.3.21 leans the same way: 54/46 for two species). The caught group's share
# (caught / (2 x uncaught + caught), user decision 2026-12-16) and a single species are held to 4 sigma or this lean,
# whichever is wider — the group is no longer one separate Random: Route 42 good rod day (Goldeen 3 slots caught,
# Magikarp 1) gave Goldeen 1190-1235 of 4000 over four seeds against 1340 for an even Random (exact count over all
# 256 values), the duplicate-slot redraw's second Random following the first. State "two" (two species caught, the rest not — user report 12-16 Yellow Route 1) also
# needs every uncaught species drawn more often than every caught one.
RNG_LEAN = 0.25
WILD = 0x2AC1A
SITES = {"grass": (0x02A7B5, 0x02A7CB),
         "fish": (0x092825, 0x092832),
         "tree": (0x0BA529, 0x0BA536)}


def candidates(rom):
    grass, water = kr_guide.wild_tables_lv(rom, WILD)
    grass = {(g, n): [[sp for _, sp in slots] for slots in times] for g, n, *times in grass}
    water = {(g, n): [sp for _, sp in rows] for g, n, rows in water}
    cases = []
    for label, slots in (("route29_day", grass[24, 3][1]),
                         ("route29_night", grass[24, 3][2]),
                         ("unioncave_day", grass[3, 29][1]),
                         ("route42_surf", water[2, 5])):
        cases.append((label, "grass", bytes(x for sp in slots for x in (20, sp)), slots, 60 if label.endswith("surf") else 30, 1))
    layout = D.tree_layout(rom)
    for label, setid in (("ilex_headbutt", 1), ("cianwood_rock", 3)):
        rows, _ = D.tree_list(rom, layout["sets"][setid])
        cases.append((label, "tree", bytes(x for row in rows for x in row) + b"\xff", [row[1] for row in rows], 0, 1))
    # Route 42 uses FISHGROUP_LAKE (third FishGroups record).
    r = P.Rom(rom)
    o = r.find("FishGroups", "21 ?? ?? 19 19 19 19 19 19 19 CD ?? ?? E1 C1 F1 C9")
    bank = o // 0x4000
    table = bank * 0x4000 + (rom[o + 1] | rom[o + 2] << 8) - 0x4000
    # Obtain .TimeEncounter from the call z operand in the unchanged continuation.
    call = 0x092836
    assert rom[call] == 0xCC
    te = rom[call + 1] | rom[call + 2] << 8
    timecode = bank * 0x4000 + te - 0x4000
    assert rom[timecode:timecode + 4] == bytes([0x5e, 0x16, 0, 0x21])
    tfg = rom[timecode + 4] | rom[timecode + 5] << 8
    tfgo = bank * 0x4000 + tfg - 0x4000
    tod = rom[timecode + 11] | rom[timecode + 12] << 8
    for map_name, group_index in (("route42", 2), ("route40", 0)):
        for rod in range(3):
            pos = table + 7 * group_index + 1 + 2 * rod
            addr = rom[pos] | rom[pos + 1] << 8
            pos = bank * 0x4000 + addr - 0x4000
            entries = []
            while True:
                row = tuple(rom[pos:pos + 3]); entries.append(row); pos += 3
                if row[0] == 0xff: break
                assert len(entries) < 8, "unterminated fishing list"
            for time in (1, 2):
                slots = [sp if sp else rom[tfgo + 4 * lv + (2 if time == 2 else 0)] for _, sp, lv in entries]
                if any(sp == 0 for _, sp, _ in entries) or time == 1:
                    cases.append((f"{map_name}_rod{rod + 1}_" + ("night" if time == 2 else "day"), "fish", bytes(x for row in entries for x in row), slots, 0, time))
    for label, kind, data, slots, prob, time in cases:
        assert 1 < len(set(slots)) and 1 <= len(slots) <= 8, (label, slots)
        assert all(slots), (label, slots)
    return cases, tod


def test_rom(rom, kind):
    """Call the real picker and return immediately at its normal continuation."""
    out = bytearray(rom)
    start, back = SITES[kind]
    # These addresses and continuations are common to both Korean releases.
    if kind == "grass":
        assert out[start] == 0xe5 and out[back] == 0xe1
        out[back:back + 2] = bytes([0xe1, 0xc9])
    else:
        assert out[back] in (0x23, 0x2a)
        out[back] = 0xc9
    bank, entry = start // 0x4000, P.gb_addr(start)
    tail = len(out[:0x4000]) - len(out[:0x4000].rstrip(b"\0"))
    org = 0x4000 - tail
    code = P.asm([
        0xf3, 0x31, 0xff, 0xcf, 0xaf, 0xea, 0x80, 0xc0,
        "wait:", 0xfa, 0x80, 0xc0, 0xfe, 1, ("jr", 0x20, "wait"),
        # spin 1 ... 2048 rounds ($c082-$c083, about one full rDIV turn): a call at the same point of every frame
        # reads a regular rDIV sequence, and Random adds rDIV
        0x21, 0x82, 0xc0, 0x2a, 0x66, 0x6f, "spin:", 0x2b, 0x7c, 0xb5, ("jr", 0x20, "spin"),
        0x3e, bank, 0xd7, 0x21, 0x00, 0xc1, 0x11, 0x00, 0xc2,
        0xcd, *P.lo_hi(entry), 0x79 if kind == "grass" else 0x7d,
        0xea, 0x81, 0xc0, 0x3e, 2, 0xea, 0x80, 0xc0, ("jr", 0x18, "wait"),
    ], org)
    assert len(code) <= tail, (kind, len(code), tail)
    out[org:org + len(code)] = code
    out[0x100:0x104] = bytes([0xc3, *P.lo_hi(org), 0])
    return out


def bitmap(species):
    flags = bytearray(32)
    for sp in species: flags[(sp - 1) // 8] |= 1 << ((sp - 1) % 8)
    return flags


def run(args, rom, case, tod, state):
    label, kind, data, slots, prob, time = case
    distinct = sorted(set(slots))
    caught = set() if state == "none" else set(distinct if state == "all" else distinct[:2] if state == "two" else distinct[:1])
    expected = probabilities(slots, caught)
    out = ROOT / ".build" / "wild_priority" / args.name / (label + "_" + state)
    out.mkdir(parents=True, exist_ok=True)
    samples = out / "samples.txt"
    samples.unlink(missing_ok=True)
    (out / "test.gbc").write_bytes(test_rom(rom, kind))
    rel = "/repos/" + out.relative_to(REPOS).as_posix() + "/"
    env = dict(OUT=rel, N=args.n, SEED=args.seed, DATA=data.hex(), CAUGHT=bitmap(caught).hex(),
               PROB=prob, TOD=f"{tod:04x}", TIME=time)
    cmd = ["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos"]
    for k, v in env.items(): cmd += ["-e", f"{k}={v}"]
    result = subprocess.run(cmd + ["mgba-headless", rel + "test.gbc", "/repos/pokegold/tools/kr_test/wild_priority.lua", str(args.sec)], capture_output=True, text=True)
    if result.returncode or not samples.exists():
        raise RuntimeError(f"{label} {state}: emulator failed ({result.returncode}) {result.stderr[-400:]}")
    try:
        indexes = [int(x) for x in samples.read_text().splitlines()]
        values = [slots[x // (2 if kind == "grass" else 3)] if x % (2 if kind == "grass" else 3) == 0 and x // (2 if kind == "grass" else 3) < len(slots) else -1 for x in indexes]
    except ValueError as exc:
        raise RuntimeError(f"{label} {state}: malformed output {exc}") from exc
    counts = Counter(values)
    errors = []
    if len(values) != args.n or counts[-1]:
        raise RuntimeError(f"{label} {state}: samples {len(values)}/{args.n}; invalid slots {counts[-1]}")
    if caught and set(distinct) - caught:                # the decision itself: caught share C / (2U + C)
        share = sum(expected[sp] for sp in caught)
        got = sum(counts[sp] for sp in caught)
        if abs(got - args.n * float(share)) > max(4 * math.sqrt(args.n * float(share) * (1 - float(share))), RNG_LEAN * args.n * float(share)):
            errors.append(f"caught group: observed {got} of {args.n}, expected {args.n * float(share):.0f}")
        if state == "two" and min(counts[sp] for sp in distinct if sp not in caught) <= max(counts[sp] for sp in caught):
            errors.append("an uncaught species was not drawn more often than every caught one")
    for sp, rate in sorted(expected.items()):
        target = args.n * float(rate)
        sigma = math.sqrt(args.n * float(rate) * (1 - float(rate)))
        if abs(counts[sp] - target) > max(4 * sigma, RNG_LEAN * target):
            errors.append(f"species {sp}: observed {counts[sp]}, expected {target:.2f} (4 sigma {4*sigma:.2f})")
    return not errors, f"{label} {state}: " + ("; ".join(errors) if errors else " ".join(f"{sp}:{counts[sp]}" for sp in sorted(expected)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--name", choices=("gold", "silver"), required=True)
    ap.add_argument("--expect", choices=("new", "old"), default="new")
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=1214)
    ap.add_argument("--sec", type=int, default=300)
    args = ap.parse_args()
    if args.n < 1000: ap.error("--n must be at least 1000")
    rom = Path(args.rom).read_bytes()
    cases, tod = candidates(rom)
    results = []
    for case in cases:
        for state in ("none", "mixed", "two", "all") if len(set(case[3])) >= 4 else ("none", "mixed", "all"):
            ok, message = run(args, rom, case, tod, state)
            print(("PASS " if ok else "FAIL ") + message, flush=True)
            results.append((state, ok))
    if args.expect == "old":
        return 0 if any(state in ("mixed", "two") and not ok for state, ok in results) else 1
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())

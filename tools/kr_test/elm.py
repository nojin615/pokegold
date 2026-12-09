"""Prof. Elm's talk after the trade evolution talk was removed (user decision 2026-12-07): run his patched script in headless
mGBA with the story state written into memory and compare what he hands over.

Test copy: the 웅취 item script's head becomes `takeitem 웅취 / farsjump <ProfElmScript (웅취) + 1>` (after faceplayer), so
using 웅취 from the bag in the player's room runs Elm's talk (make_fossil_test.py's way; `--keep` leaves 웅취 in the bag).
Story state: event flags and badges by Korean RAM address (kr_guide_data.find_ram, constants by rgbasm).

Cases -> expected key items after the talk (0x19 웅취, 0x44 S.S. Ticket) and EVENT_GOT_SS_TICKET_FROM_ELM:
  badges8     8 badges, Master Ball and Everstone already given            -> nothing handed over, no ticket flag
  after_e4    + Elite Four beaten                                          -> S.S. Ticket, flag set
  ticket      + ticket already given, no 웅취                              -> 웅취
  ticket_ung  + 웅취 already in the bag                                    -> nothing more
Elm's call after the Elite Four (ElmPhoneCallerScript, SPECIALCALL_SSTICKET -> patch_elm_phone_ungchwi): a second test
copy whose 웅취 head is `takeitem 웅취 / opentext / farsjump <ElmPhoneCallerScript (웅취)>` (or without takeitem):
  phone       Elite Four beaten, no 웅취                                    -> 웅취 (given during the call)
  phone_ung   + 웅취 already in the bag                                    -> 웅취 once, not twice
Before the ending there is no call (only HallOfFame sets SPECIALCALL_SSTICKET) and the lab talk gives nothing (badges8).
Not run here: the call ringing by itself after the Hall of Fame (the player must step outside).
The screens (OUT/NNN.png) show the texts: no "통신 교환으로 진화" question in any case.

Usage: python -X utf8 tools/kr_test/elm.py --rom .build/tradeevo/gold.gbc --log .build/tradeevo/gold.log --name gold --en pokegold
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kr_guide_data as D  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
REPOS = REPO.parent
UNG, TICKET = 0x19, 0x44
EVENTS = ["EVENT_GOT_SS_TICKET_FROM_ELM", "EVENT_BEAT_ELITE_FOUR", "EVENT_GOT_MASTER_BALL_FROM_ELM", "EVENT_GOT_EVERSTONE_FROM_ELM"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--en", required=True, help="pokegold or pokesilver (English build + .sym in the repo root)")
    a = ap.parse_args()
    d = bytearray(Path(a.rom).read_bytes())
    txt = Path(a.log).read_text(encoding="utf-8")
    ub, ua = (int(x, 16) for x in re.search(r"웅취: script: new code \d+ bytes at (\w+):(\w+)", txt).groups())
    eb, ea = (int(x, 16) for x in re.search(r"ProfElmScript \(웅취\): new code \d+ bytes at (\w+):(\w+)", txt).groups())
    o = ub * 0x4000 + ua - 0x4000
    jump = bytes([0x04, eb, (ea + 1) & 0xFF, (ea + 1) >> 8])
    out_dir = REPO / ".build/tradeevo"
    roms = {}
    pb, pa = (int(x, 16) for x in re.search(r"ElmPhoneCallerScript \(웅취\): new code \d+ bytes at (\w+):(\w+)", txt).groups())
    pjump = bytes([0x48, 0x04, pb, pa & 0xFF, pa >> 8])                     # opentext / farsjump
    for kind, head in (("take", bytes([0x20, UNG, 0x01]) + jump), ("keep", jump),
                       ("phone", bytes([0x20, UNG, 0x01]) + pjump), ("phone_keep", pjump)):
        t = bytearray(d)
        t[o:o + len(head)] = head
        roms[kind] = out_dir / f"{a.name}_elm_{kind}.gbc"
        roms[kind].write_bytes(t)
    en = (REPO / f"{a.en}.gbc").read_bytes()
    sym = D.symbols(REPO / f"{a.en}.sym") if hasattr(D, "symbols") else None
    if sym is None:
        sym = {}
        for line in (REPO / f"{a.en}.sym").read_text().splitlines():
            p = line.split()
            if len(p) == 2 and ":" in p[0] and not p[0].startswith(";"):
                b, ad = p[0].split(":")
                sym[p[1]] = (int(b, 16), int(ad, 16))
    ram = {k: D.find_ram(en, bytes(d), sym[k][1]) for k in ("wEventFlags", "wJohtoBadges")}
    c = D.consts(REPO, EVENTS)

    def ev(name):
        return f"{ram['wEventFlags'] + c[name] // 8:04x}:{1 << (c[name] % 8):02x}"

    base = [f"{ram['wJohtoBadges']:04x}:ff", ev("EVENT_GOT_MASTER_BALL_FROM_ELM"), ev("EVENT_GOT_EVERSTONE_FROM_ELM")]
    e4, tk = ev("EVENT_BEAT_ELITE_FOUR"), ev("EVENT_GOT_SS_TICKET_FROM_ELM")
    cases = {   # name: (rom kind, memory writes, key items expected, ticket flag expected)
        "badges8": ("take", base, [], 0),
        "after_e4": ("take", base + [e4], [TICKET], 1),
        "ticket": ("take", base + [e4, tk], [UNG], 1),
        "ticket_ung": ("keep", base + [e4, tk], [UNG], 1),
        "phone": ("phone", base + [e4], [UNG], 0),
        "phone_ung": ("phone_keep", base + [e4], [UNG], 0),
    }
    bad = 0
    for case, (kind, writes, keys, flag) in cases.items():
        out = out_dir / "run" / f"{a.name}_elm_{case}"
        out.mkdir(parents=True, exist_ok=True)
        for f in out.glob("*"):
            f.unlink()
        cmd = ["docker", "run", "--rm", "-v", f"{REPOS.as_posix()}:/repos", "-e", f"OUT=/repos/pokegold/.build/tradeevo/run/{out.name}/",
               "-e", "WRITES=" + ",".join(writes), "-e", "FLAGS=" + tk, "mgba-headless",
               "/repos/pokegold/.build/tradeevo/" + roms[kind].name, "/repos/pokegold/tools/kr_test/elm.lua", "600"]
        subprocess.run(cmd, capture_output=True, text=True)
        res = out / "result.txt"
        line = res.read_text().strip() if res.exists() else "no result"
        want = "keyitems=" + ",".join(f"{k:02x}" for k in keys) + f" {tk}={flag}"
        ok = line == want
        bad += not ok
        print("PASS" if ok else "FAIL", a.name, case, line, f"(want {want})")
    print(f"{len(cases) - bad}/{len(cases)} passed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

"""웅취 문구(모든 판 같은 문구, 사용자 결정 12-09 — REA_repo reports/mod_unify.md 5절) bytes check for a built Gold/Silver ROM.

Reads the texts kr_patch.py wrote (addresses from its --log) and decodes them with the ROM's charmap:
  description, use, roaming-battle start, enemy in love (each turn), enemy immobilized; and the three `ld hl, <text>`
  sites must call a hook that loads the original text unless wBattleType is BATTLETYPE_ROAMING (5).
The screen run is tools/kr_test/tradeevo.py --only battle_machoke (웅취 -> roaming Raikou battle).

Usage: python -X utf8 tools/kr_test/ungchwi_text.py --rom .build/ung2/gold.gbc --log .build/ung2/gold.log
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import kr_charset  # noqa: E402

EXPECT = {
    "description": "오박사의 웅취, 매혹적이다.",
    "use": "오박사의 웅취를/가득 풍겼다!",
    "appear": "전설의 포켓몬 {name}이(가)/웅취에 홀려 나타났다!",
    "in love": "{user}은(는) 웅취에/빠졌다!",
    "immobile": "{user}은(는) 웅취에/빠져 움직일 수 없다!",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--log", required=True)
    a = ap.parse_args()
    d = Path(a.rom).read_bytes()
    log = Path(a.log).read_text(encoding="utf-8")
    double = kr_charset.hangul()
    double.update(kr_charset.SYMBOLS)
    b2 = {v: k for k, v in double.items()}
    b1 = {v: k for k, v in kr_charset.single_bytes(Path(__file__).resolve().parents[2]).items()}

    def at(name):
        b, x = (int(v, 16) for v in re.search(re.escape(name) + r": new code \d+ bytes at (\w+):(\w+)", log).groups())
        return b * 0x4000 + x - 0x4000 if b else x

    def decode(o, stop):
        s = []
        while d[o] not in stop:
            c = d[o]
            if c == 0x00 and s:
                o += 1
            elif c == 0x00:
                o += 1
            elif c == 0x50 and d[o + 1] == 0x01:
                s.append("{name}"); o += 5         # text_end / text_ram wEnemyMonNickname / text_start
            elif c == 0x54:
                s.append("{user}"); o += 1
            elif c in (0x4F, 0x5A, 0x5D, 0x51):
                s.append("/"); o += 1
            elif 1 <= c <= 0x0B and (c << 8 | d[o + 1]) in b2:
                s.append(b2[c << 8 | d[o + 1]]); o += 2
            else:
                s.append(b1.get(c, f"<{c:02x}>")); o += 1
        return "".join(s).replace("　", " ")

    got = {"description": decode(at("웅취: description"), (0x50,)),
           "use": decode(at("웅취: use text") + 1, (0x5E, 0x58, 0x57)),
           "appear": decode(at("roam text: appear"), (0x5F,)),
           "in love": decode(at("roam text: in love"), (0x5F,)),
           "immobile": decode(at("roam text: immobile"), (0x5F,))}
    bad = 0
    for k, want in EXPECT.items():
        ok = got[k] == want
        bad += not ok
        print(f"{'OK ' if ok else 'BAD'} {k}: {got[k]}" + ("" if ok else f"   (want {want})"))
    for k in ("appear", "in love", "immobile"):
        site = int(re.search(rf"roam text: {k}: (\w+) 21(\w\w)(\w\w) -> cd", log).group(1), 16)
        hook = at(f"roam text: {k} hook")          # file offset, in the bank of the site
        h = d[hook:hook + 13]
        new = at(f"roam text: {k}")
        ok = (hook // 0x4000 == site // 0x4000 and d[site] == 0xCD and d[site + 1] | d[site + 2] << 8 == hook % 0x4000 + 0x4000
              and h[0] == 0x21 and h[3] == 0xFA
              and h[6:9] == bytes([0xFE, 0x05, 0xC0]) and h[9] == 0x21 and h[10] | h[11] << 8 == new % 0x4000 + 0x4000)
        bad += not ok
        print(f"{'OK ' if ok else 'BAD'} {k} hook {site:06x} -> {hook // 0x4000:02x}:{hook % 0x4000 + 0x4000:04x}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

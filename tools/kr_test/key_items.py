"""필수 도구 얻는 곳(사용자 지시 2026-12-21)이 공략 화면에 그대로 나오는지 — 화면 픽셀을 ROM 글꼴과 맞춰 글자로 읽어 대조한다.

창 없는 docker mgba-headless로 guide_pages.lua를 돌린다. 경우
  town_<맵>   필수 도구를 주는 맵마다 마을 소개 첫 쪽들 — kr_guide.town_pages가 만든 글과 화면이 같아야 한다
  wild_<맵>   32·42번 도로, 담청시티 앞바다(40번 수로) 이 맵 출현 모든 쪽 — 낚싯대 셋·파도타기의 '받는 곳' 줄이 다 보여야 한다
  goal_<n>    다음 목표 모든 단계(앞 단계 플래그를 켜고 연다)
화면 대조: 한글·한글 부호 칸은 글꼴 16바이트가 똑같아야 하고, 한 바이트 글자(영문·숫자)는 빈칸인지 아닌지만 본다.

Usage: python -X utf8 tools/kr_test/key_items.py --rom .build/kr/pokegold_kr.gbc --name gold [--only case,...] [--shots 폴더]
"""
import argparse
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/kr_test")]
import guide_pages as P
import kr_charset
import kr_guide as G
import wild_priority

WILD = {"route32": "Route32", "route42": "Route42", "route40": "Route40"}
SHOTS = {"town_GoldenrodCity": 1, "town_OlivineCity": 1, "wild_route32": 0, "goal_22": 1}   # 캡처로 남길 쪽(0 = 모든 쪽)


def tokens(raw):
    """[[칸, ...], ...] 줄마다 — 칸은 한글 코드(int), '.'(한 바이트 글자), ' '(빈칸)"""
    lines, k = [[]], 0
    while k < len(raw):
        if 1 <= raw[k] <= 0x0B:
            lines[-1].append(raw[k] << 8 | raw[k + 1])
            k += 2
            continue
        if raw[k] == G.NEXT:
            lines.append([])
        else:
            lines[-1].append(" " if raw[k] == 0x7F else ".")
        k += 1
    return lines


def compare(png, rom, want):
    """want: [(첫 칸, 글자 줄(타일 행), 칸들)] — 어긋난 자리들"""
    im = Image.open(png).convert("L")
    bad = []
    for col, row, cells in want:
        for i, cell in enumerate(cells):
            box = im.crop(((col + i) * 8, (row - 1) * 8, (col + i + 1) * 8, (row + 1) * 8))
            px = list(box.get_flattened_data())
            paper = max(px)
            got = bytes(sum((px[y * 8 + x] < paper) << (7 - x) for x in range(8)) for y in range(16))
            if cell == " ":
                ok = not any(got)
            elif cell == ".":
                ok = any(got)
            else:
                ok = got == rom[kr_charset.FONT + cell * 16:kr_charset.FONT + cell * 16 + 16]
            if not ok:
                bad.append((row, col + i, cell if isinstance(cell, str) else f"{cell:04X}"))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True)
    ap.add_argument("--name", required=True, choices=("gold", "silver"))
    ap.add_argument("--only")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--shots")
    a = ap.parse_args()
    rom = Path(a.rom).read_bytes()
    stem = "poke" + a.name
    f = G.Facts(rom, wild_priority.WILD, ROOT / f"{stem}.gbc", ROOT / f"{stem}.sym", ROOT)
    enc, names, single = G.charmap(rom), G.mon_names(rom), kr_charset.single_bytes(ROOT)
    want = {}                                              # case -> [쪽마다 (제목, 본문)]
    towns = G.town_pages(f, names, enc, single)
    for m in ["GoldenrodCity", "OlivineCity"] + [m for *_, m, _ in f.keys]:
        lm = f.landmark_of[f.maps[m][:2]]
        if any(c[1] == lm for c in want.values()):
            continue
        want[f"town_{m}"] = ([(t, b) for t, b, _ in towns[lm]], lm)
        P.CASES[f"town_{m}"] = (4, len(towns[lm]), P.at(*f.maps[m][:2]))
    env, (fish, ftimes) = G.map_environments(ROOT), G.fish_rods(ROOT)
    for case, m in WILD.items():
        g, n = f.maps[m][:2]
        pages = G.wild_pages(G.wild_sections(f, g, n, env[m], fish, ftimes), f.place[f.landmark_of[(g, n)]], names, enc, single)
        body = b"".join(b for _, b, _ in pages)
        for method, (_, text) in G.METHOD_PLACE.items():
            assert enc(text) in body, f"{m}: {method} 받는 곳이 자료에 없음"
        want[f"wild_{case}"] = ([(t, b) for t, b, _ in pages], None)
        P.CASES[f"wild_{case}"] = (0, len(pages), P.at(g, n))
    flags = {}
    for k, ((kind, name), text) in enumerate(G.GOALS):
        want[f"goal_{k + 1}"] = ([(enc("다음 목표"), enc(text))], None)
        addr, mask = f.flag(kind, name)
        flags.setdefault(addr, 0)                          # 새 게임에서 이미 켜져 있는 플래그(은빛 산 레드)를 끈다
        P.CASES[f"goal_{k + 1}"] = (2, 1, sorted(flags.items()))
        flags[addr] = flags.get(addr, 0) | mask
    base = ROOT / ".build/guide_pages" / a.name
    rel_rom = "/repos/" + Path(a.rom).resolve().relative_to(P.REPOS).as_posix()

    def run(case):
        ok, text = P.run_case(case, base, a.name, rel_rom)
        if not ok:
            return case, text
        errors = []
        for k, (title, body) in enumerate(want[case][0]):
            png = base / case / f"p{k + 1:02d}.png"
            left = 1 if not case.startswith("goal") else GOAL_COL
            rows = [(TITLE_COL, 2, tokens(title)[0])] if not case.startswith("goal") else []
            rows += [(left, (GOAL_ROW if case.startswith("goal") else 4) + 2 * i, line) for i, line in enumerate(tokens(body))]
            errors += [(k + 1, *e) for e in compare(png, rom, rows)]
        if a.shots and case in SHOTS and not errors:
            out = Path(a.shots)
            out.mkdir(parents=True, exist_ok=True)
            for k in range(len(want[case][0])):
                if SHOTS[case] in (0, k + 1):
                    shutil.copyfile(base / case / f"p{k + 1:02d}.png", out / f"{a.name}_{case}_{k + 1}.png")
        return case, f"화면이 자료와 다름(쪽·행·칸·글자) {errors[:4]} 모두 {len(errors)}칸" if errors else ""

    cases = a.only.split(",") if a.only else list(want)
    with ThreadPoolExecutor(a.jobs) as ex:
        results = list(ex.map(run, cases))
    for case, error in results:
        print("FAIL" if error else "PASS", a.name, case, error or f"{len(want[case][0])}쪽")
    bad = sum(bool(e) for _, e in results)
    print(f"{len(results) - bad}/{len(results)} passed")
    sys.exit(1 if bad else 0)


GOAL_COL, GOAL_ROW, TITLE_COL = 2, 5, 2          # guide.asm PageGoal·제목 hlcoord

if __name__ == "__main__":
    main()

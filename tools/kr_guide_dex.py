"""도감 안내 자료 — 종마다 목록 한 줄과 상세 줄(tools/kr_guide.py가 부른다).

- 상세 차례: 야생(방법 머리 → 받는 곳 → 장소·Lv·확률) → 진화 → 그 밖(3세대·옐로 GB와 같음)
- 야생
  - 이 맵 출현과 같은 표(kr_guide.wild_sections, 줄이기 전)를 쓴다. 확률의 후보도 그 맵의 것이라 그 맵 화면과 값이 같다
  - 세 시간대에 다 나오는 종은 시간 없이 방법 이름만 쓰고 아침 값을 쓴다(이 맵 출현도 아침 아래 한 번만 나온다)
  - 한 장소에 맵이 여럿이면 후보가 가장 적은 맵(같으면 번호가 앞선 맵)의 확률, Lv는 그 장소 전체 범위, 일부 층에만 나오면 다음 줄에 층
  - 같은 방법 안에서는 확률이 높은 장소부터
  - 장소 이름이 여섯 칸을 넘으면 장소 줄과 'Lv … %' 줄로 나눈다(20칸)
- 층 글(floor_line)은 REA_repo tools/firered_guide/map_parts.py와 같은 규칙: 층·방향이 이름에 있는 맵만, 그 글이 그 종이 나오는 맵과 정확히 맞을 때만
- 진화: 이 ROM의 EvosAttacks 표(evo_table). 통신 진화는 레벨업으로 바뀌어 있다(kr_patch.patch_trade_evo_levelup)
- 그 밖: 박치기·바위깨기(kr_guide_data.tree_layout), 곤충채집, 맵 스크립트의 선물·고정·알, 화석 선물(kr_patch.patch_fossil_gift), 교환,
  전설·환상, 배회, 키우미집 알
"""
import re
from pathlib import Path

import kr_guide_data as D

WHERE = {  # 맵 스크립트 자리 가운데 town_npcs가 '건물'로만 아는 곳과 고정 포켓몬 자리(근거: maps/<맵>.asm)
    "ElmsLab": "공박사 연구소", "GoldenrodGameCorner": "게임코너", "CeladonGameCornerPrizeRoom": "게임코너 경품 교환소",
    "MountMortarB1F": "지하 1층", "Route35GoldenrodGate": "금빛시티 쪽 관문", "UnionCaveB2F": "지하 2층 (금요일)",
    "TeamRocketBaseB1F": "로켓단 아지트", "TeamRocketBaseB2F": "로켓단 아지트", "VermilionCity": "디그다의 굴 앞",
    "Route36": "물뿌리개를 쓰면", "LakeOfRage": "호수 한가운데", "RuinsOfAlphResearchCenter": "연구소 (세 화석)"}
PRIZES = {"GOLD": "SANDSHREW", "SILVER": "EKANS"}     # 금빛시티 게임코너: 이 판에는 없는 경품(GoldenrodGameCorner.asm checkver)
FOSSILS = ("OMANYTE", "KABUTO", "AERODACTYL")
FOSSIL_LEVEL = 5
METHOD_ORDER = ("풀숲", "동굴", "건물 안", "파도타기", "낡은낚싯대", "좋은낚싯대", "대단한낚싯대")
AREA = {"NW": "북서", "SW": "남서", "NE": "북동", "SE": "남동", "Outside": "바깥", "Inside": "안쪽", "Entrance": "입구"}


def evo_table(d):
    """{종: [(방식, 값들, 진화형)]} — 이 ROM의 표. 이상해씨 자료(Lv16 → 이상해풀) 바로 앞이 포인터 251개다"""
    hits = [i for i in range(0x40000, 0x44000) if d[i:i + 4] == b"\x01\x10\x02\x00"
            and d[i - 502] | d[i - 501] << 8 == 0x4000 + i % 0x4000]
    assert len(hits) == 1, f"EvosAttacks: {hits}"
    table, bank = hits[0] - 502, hits[0] // 0x4000
    out = {}
    for s in range(1, 252):
        o = bank * 0x4000 + (d[table + 2 * s - 2] | d[table + 2 * s - 1] << 8) - 0x4000
        rows = []
        while d[o]:
            n = 4 if d[o] == 5 else 3
            assert d[o] <= 5 and 1 <= d[o + n - 1] <= 251, (s, hex(o))
            rows.append((d[o], tuple(d[o + 1:o + n - 1]), d[o + n - 1]))
            o += n
        out[s] = rows
    return out


def evo_text(kind, args, enc, items):
    """진화 조건 글(4세대 dex_guide4.EVO와 같은 말투)"""
    if kind == 1:
        return enc(f"레벨 {args[0]}")
    if kind == 2:
        return items[args[0]] + enc(" 사용")
    if kind == 3:
        return enc("레벨업") if args[0] == 0xFF else items[args[0]] + enc(" 지니고\n레벨업")
    if kind == 4:
        return enc({1: "친밀도", 2: "친밀도(낮)", 3: "친밀도(밤)"}[args[0]])
    return enc({1: "공격 우세", 2: "방어 우세", 3: "공격 같음"}[args[1]] + f" 레벨 {args[0]}")


def floor_line(name_of, all_maps, mine):
    """그 장소의 맵 가운데 일부(mine)에만 나올 때의 층·방향 글, 없으면 None"""
    if mine >= all_maps:
        return None

    def key(m):
        k = re.search(r"(B?)(\d+)F(?=[A-Z]|$)", name_of[m])
        w = re.search(r"(NW|SW|NE|SE|Outside|Inside|Entrance)$", name_of[m])
        return ((-1 if k.group(1) else 1) * int(k.group(2)) if k else None), AREA[w.group(1)] if w else None
    keys = {m: key(m) for m in all_maps}
    want = {keys[m] for m in mine}
    if (None, None) in want or {m for m in all_maps if keys[m] in want} != mine:
        # 방향까지는 못 가려도 층이 정확히 맞으면 층만
        floors = {keys[m][0] for m in mine}
        if None in floors or {m for m in all_maps if keys[m][0] in floors} != mine:
            return None
        want = {(f, None) for f in floors}
    if all(f for f, _ in want):       # 한 층의 모든 방향이 들어 있으면 층만
        floors = {f for f, _ in want}
        if {m for m in all_maps if keys[m][0] in floors} == mine:
            want = {(f, None) for f in floors}
    out = []
    for sign, head in ((1, ""), (-1, "지하 ")):
        fl = sorted(abs(f) for f, w in want if w is None and f and f * sign > 0)
        while fl:
            n = 1
            while n < len(fl) and fl[n] == fl[0] + n:
                n += 1
            out.append(f"{head}{fl[0]}층" if n == 1 else f"{head}{fl[0]}-{fl[n - 1]}층")
            fl = fl[n:]
    for f, w in sorted((x for x in want if x[1]), key=str):
        out.append(w if f is None else f"{w} {'지하 ' if f < 0 else ''}{abs(f)}층")
    return "·".join(out)


def wild_places(f, sections_of, name_of):
    """{종: [(방법 글, 장소, 최저 Lv, 최고 Lv, 후보, 대표 맵, 층 글)]} 차례대로. sections_of: {맵: wild_sections(trim=False)}"""
    rows, has = {}, {}
    for m, sections in sections_of.items():
        for base in METHOD_ORDER:
            same = [(label, rs) for label, rs in sections if label == base or label.startswith(base + " ")]
            if not same:
                continue
            has.setdefault((f.landmark_of[m], base), set()).add(m)
            for sp in {r[0] for _, rs in same for r in rs}:
                mine = [(label, r) for label, rs in same for r in rs if r[0] == sp]
                times = {t for label, _ in mine for t in label[len(base):].strip().split("·") if t}
                if len(mine) == len(same) and (len(same) > 1 or not times) or times == {"아침", "낮", "밤"}:
                    label, r = mine[0]
                    rows.setdefault((sp, base, base, f.landmark_of[m]), []).append((m, r))
                else:
                    for label, r in mine:
                        rows.setdefault((sp, base, label, f.landmark_of[m]), []).append((m, r))
    out = {}
    order = lambda label: [("아침", "낮", "밤").index(t) for t in label.split(" ")[-1].split("·") if t in ("아침", "낮", "밤")]
    for (sp, base, label, lm), found in rows.items():
        m, r = min(found, key=lambda x: (len(x[1][3]), x[0]))
        out.setdefault(sp, []).append((METHOD_ORDER.index(base), order(label), len(r[3]), lm, label, min(x[1][1] for x in found),
                                       max(x[1][2] for x in found), r[3], m,
                                       floor_line(name_of, has[(lm, base)], {x[0] for x in found})))
    return {sp: [x[4:5] + (x[3],) + x[5:] for x in sorted(v)] for sp, v in out.items()}


def map_entries(f, version):
    """[(종 이름, 맵, 갈래, Lv 또는 None, 자리 글 또는 None)] — 맵 스크립트의 선물·고정·알(전설·배회·잡는 법 시범은 뺀다)"""
    where = {(r["map"], r["a"]): r["where"] for r in f.towns if r["kind"] in ("gift", "egg")}
    out = []
    for path in sorted((f.repo / "maps").glob("*.asm")):
        m = path.stem
        if m in D.NOT_A_SOURCE:
            continue
        for cmd, sp, lv in re.findall(r"^\s+(givepoke|giveegg|loadwildmon) (\w+), *(\w+)", path.read_text(encoding="utf-8"), re.M):
            if sp in D.ROAMERS or sp in {s for s, *_ in f.legends} or (m == "GoldenrodGameCorner" and sp == PRIZES[version]):
                continue
            kind = "고정" if cmd == "loadwildmon" else "알 선물" if cmd == "giveegg" else "경품" if "GameCorner" in m else "선물"
            entry = (sp, m, kind, int(lv) if lv.isdigit() else None, WHERE.get(m) or where.get((m, sp)))
            if entry not in out:
                out.append(entry)
    out += [("SHUCKLE", "ManiasHouse", "선물", 15, where[("ManiasHouse", "SHUCKLE")])]
    out += [(sp, "RuinsOfAlphResearchCenter", "선물", FOSSIL_LEVEL, WHERE["RuinsOfAlphResearchCenter"]) for sp in FOSSILS]
    return out


def contest_levels(repo):
    text = (Path(repo) / "data/wild/bug_contest_mons.asm").read_text(encoding="utf-8")
    return [(sp, int(a), int(b)) for sp, a, b in re.findall(r"^\s*db\s+\d+,\s*(\w+),\s*(\d+),\s*(\d+)", text, re.M)]


def build(f, names, enc, asc, items, version, sections_of, name_of, method_note, legend_rows):
    """({종: 목록의 장소 글}, {종: 상세 줄들}). 줄 모양은 kr_guide.GuideList. legend_rows: {종 번호: [자리·조건 줄]}"""
    import kr_guide as G
    sid = {s: i + 1 for i, s in enumerate(f.species)}
    wild = wild_places(f, sections_of, name_of)
    evo = evo_table(bytes(f.d))
    pre = {}
    for s, rows in evo.items():
        for kind, args, target in rows:
            pre.setdefault(target, (s, kind, args))
    place = lambda m: f.place[f.landmark_of[m]]
    lay = D.tree_layout(f.d)
    other = {}                                    # 종 -> [(머리, [줄])]
    short = {}                                    # 종 -> (차례, 목록 글)

    def tree_rows(maps, head, prio):
        found = {}
        for m, st in maps:
            for _, sp, lv in D.tree_list(f.d, lay["sets"][st])[0]:
                lo, hi = found.setdefault((sp, f.landmark_of[m]), (lv, lv))
                found[(sp, f.landmark_of[m])] = (min(lo, lv), max(hi, lv))
        for (sp, lm), (lo, hi) in sorted(found.items()):
            lines = other.setdefault(sp, {}).setdefault(head, [])
            lines.append(place_line(f.place[lm], lo, hi))
            short.setdefault(sp, (prio, squeeze(f.place[lm]) if head == "박치기" else enc(head)))

    def squeeze(raw):
        return raw.replace(b"\x7f", b"") if G.width(raw) > 6 else raw

    def pad(raw, w):
        return raw + b"\x7f" * (w - G.width(raw))

    def level(lo, hi):
        return asc("Lv" + (f"{lo}" if lo == hi else f"{lo}-{hi}"))

    def place_line(raw, lo, hi):
        return ("text", b"\x7f" + pad(raw, 7) + b"\x7f" + level(lo, hi))
    tree_sets = {(g, n): st for _, g, n, st in D.tree_map_rows(f.d, lay["maps"])}
    tree_rows([(m, tree_sets[m]) for m in f.trees], "박치기", 2)
    tree_rows([((g, n), st) for _, g, n, st in D.tree_map_rows(f.d, lay["rock_maps"]) if (g, n) in name_of], "바위깨기", 5)
    park = f.maps["NationalParkBugContest"][:2]
    for s, lo, hi in contest_levels(f.repo):
        other.setdefault(sid[s], {}).setdefault("곤충채집", []).append(place_line(place(park), lo, hi))
        short.setdefault(sid[s], (2, enc("곤충채집")))
    for s, m, kind, lv, where in map_entries(f, version):
        lines = other.setdefault(sid[s], {}).setdefault("그 밖", [])
        lines.append(("text", b"\x7f" + place(f.maps[m][:2]) + b"\x7f" + enc(kind) + (b"\x7f" + asc(f"Lv{lv}") if lv else b"")))
        if where:
            lines.append(("note", enc("  " + where)))
        short.setdefault(sid[s], (3, enc("선물" if kind == "알 선물" else kind)))
    for r in f.towns:
        if r["kind"] == "trade":
            sp = sid[r["b"]]
            lines = other.setdefault(sp, {}).setdefault("그 밖", [])
            lines += [("text", b"\x7f" + names[sid[r["a"]]][0] + enc(" 주고 교환")),
                      ("note", enc("  ") + place(f.maps[r["map"]][:2])), ("note", enc("  " + r["where"]))]
            short.setdefault(sp, (4, enc("교환")))
    for sp, lines in legend_rows.items():
        other.setdefault(sp, {}).setdefault("그 밖", []).extend(lines)
        short.setdefault(sp, (3, enc("전설")))
    for s in D.ROAMERS:
        other.setdefault(sid[s], {}).setdefault("그 밖", []).extend(
            [("text", enc(" 곳곳을 돌아다닌다")), ("note", enc("  불탄 탑 사건 뒤")), ("note", enc("  엔딩 후 웅취로 부른다"))])
        short[sid[s]] = (3, enc("배회"))
    can = set(wild) | set(other)
    while True:
        more = {sp for sp in range(1, 252) if sp not in can and ((sp in pre and pre[sp][0] in can) or any(t in can for *_, t in evo[sp]))}
        if not more:
            break
        can |= more
    assert len(can) == 251, sorted(set(range(1, 252)) - can)
    lists, details = {}, {}
    for sp in range(1, 252):
        lines, last = [], None
        for label, lm, lo, hi, candidates, m, floors in wild.get(sp, ()):
            if label != last:
                lines.append(("head", enc(label)))
                lines += [("note", raw) for raw in method_note(label)]
                last = label
            raw = f.place[lm]
            if G.width(raw) > 6:
                lines.append(("text", raw))
                raw = b""
            lines.append(("place", pad(raw, 7) + level(lo, hi), sp, candidates))
            if floors:
                lines.append(("note", enc(" " + floors)))
        for head in ("박치기", "바위깨기", "곤충채집"):
            if head in other.get(sp, {}):
                lines += [("head", enc(head))] + other[sp][head]
        evolved = ([("진화 전: ", *pre[sp])] if sp in pre else []) + [("진화: ", t, kind, args) for kind, args, t in evo[sp]]
        if evolved:
            lines.append(("head", enc("진화")))
        for head, target, kind, args in evolved:
            first, how = enc(" " + head) + names[target][0], evo_text(kind, args, enc, items).split(bytes([G.NEXT]))
            if len(how) == 1 and G.width(first) + 1 + G.width(how[0]) <= G.COLS:
                lines.append(("text", first + b"\x7f" + how[0]))
            else:
                lines += [("text", first)] + [("text", enc("  ") + h) for h in how]
        by_item = {args[0] for _, _, kind, args in evolved if kind == 2 or kind == 3 and args[0] != 0xFF}
        if by_item:      # 도구로 진화: 사는 곳 한 줄(다른 세대 공략과 같게)
            from kr_patch import EVO_MART_ITEMS   # 금빛시티 3층·무지개시티 5층 목록
            assert by_item <= set(EVO_MART_ITEMS), (sp, by_item)
            lines.append(("text", enc(" 도구: 금빛·무지개시티 백화점")))
        rest = other.get(sp, {}).get("그 밖", [])
        if sp not in wild and sp not in other and sp not in pre:     # 베이비: 진화형을 맡겨 알로만
            parent = next((t for *_, t in evo[sp] if t in wild or t in other), evo[sp][0][2])
            rest = [("text", enc(" 키우미집 알")), ("note", enc("  어버이 ") + names[parent][0])]
            short[sp] = (6, enc("알"))
        if rest:
            lines += [("head", enc("그 밖"))] + rest
        if sp in wild:
            where = squeeze(f.place[min(x[1] for x in wild[sp])])
        elif sp in short:
            where = short[sp][1]
        else:
            where = enc("진화")
        assert G.width(where) <= 6, sp
        lists[sp], details[sp] = where, lines
    return lists, details

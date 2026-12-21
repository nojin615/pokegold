"""Guide menu ('공략') for the Korean Gold/Silver mod — called by tools/kr_patch.py after the other patches.

- Korean ROM addresses are found from code patterns (each must match once, or all matches must agree):
  the options screen (Textbox, PlaceString, palettes, joypad), the START menu (item table, list builder,
  FadeToMenu/CloseSubmenu like the trainer card item) and the wild code (wMapGroup/wMapNumber, wTimeOfDay).
- Texts are Korean, encoded with tools/kr_charset.py (the ROM's own text encoding); Pokémon names are
  copied from the ROM's name table, so they are exactly the game's names.
- 이 맵 출현: lists made from the (already patched) wild tables of this ROM — grass per time of day, water;
  each name has a blank tile before it where the screen puts '■' once that species is caught (like the Emerald
  guide's mark — user 2026-11-17: a count like 3/5 does not say which ones).
- 전설과 환상: the legends met in map scripts (mod statics, 칠색조, 루기아) with their place and '끝' once their
  object's event flag is set (caught or defeated), and the three roaming beasts' current place (their map ->
  the place name of this ROM's landmark table), '불탄 탑 사건 뒤' before EVENT_RELEASED_THE_BEASTS.
- 다음 목표: GOALS below in story order — the first one whose event flag / badge bit is not set is shown. The items and HMs the step
  needs are listed under it as 'HM03 파도타기-인주시티' (user 2026-12-21; which HM a step needs: cut trees, boulders, whirlpools and
  waterfalls in the maps' collision data and SPRITE_BOULDER objects).
- 필수 도구: 마을 소개 first lines (kr_guide_data KEY_ITEMS) and a '받는 곳' line under 파도타기 and each rod in 이 맵 출현. 도감 안내 has
  one line per species, so it has no room for that line.
- 도감 안내: species not caught yet with where to get them (tools/kr_guide_data.py docstring).
- 시간·요일 (user 12-01 — mod feature 'change the in-game time and weekday', in the guide menu): shows the in-game weekday and
  time; 아침(7시)·낮(12시)·밤(22시) or the next weekday set through the game's own clock setting (InitTime) — the device clock
  stays, only the game's offsets change.
- Other facts (Korean RAM, constants, places, sources): tools/kr_guide_data.py.
- tools/kr_guide/guide.asm is assembled with rgbasm/rgblink in the pokegold-build Docker image; its two
  sections are copied into the free tail of bank 4 and into GUIDE_BANK, then three START menu spots are
  patched (item table pointer, the '가방' append, the '닫다' append).
"""
import re
import subprocess
import tempfile
from pathlib import Path

import kr_guide_data as D

HERE = Path(__file__).resolve().parent
GUIDE_BANK = 0x7D
SCGB_DIPLOMA = 8
LINE_TILES = 17                     # list column 2 .. 18 inside the frame
NEXT = 0x59                         # line break of the Korean text engine (the START menu descriptions use it; $4E is not one)
MAX_GRASS_LINES, MAX_WATER_LINES = 3, 1
GOAL_LINES = 6
DONE_COL = 16                       # guide.asm DONE_COL ('끝' on the legend page)
LEGEND_ORDER = ["ARTICUNO", "ZAPDOS", "MOLTRES", "MEWTWO", "MEW", "CELEBI", "HO_OH", "LUGIA"]

# (condition, text): event flag or badge, in story order (leader and item names as the Korean ROM writes them)
# 전설과 환상: 날개가 있어야 만나는 두 전설 아래 줄(사용자 지시 2026-11-24) — 판마다 받는 곳이 다르다(maps/PewterCity.asm·RadioTower5F.asm checkver:
# 회색시티 할아버지는 골드 은빛날개·실버 무지개날개, 라디오타워 국장은 골드 무지개날개·실버 은빛날개)
LEGEND_NOTES = {
    ("GOLD", "LUGIA"): ["은빛날개가 있어야 한다", "엔딩 뒤 회색시티 할아버지"],
    ("GOLD", "HO_OH"): ["무지개날개가 있어야 한다", "라디오타워 국장(로켓단 뒤)"],
    ("SILVER", "HO_OH"): ["무지개날개가 있어야 한다", "엔딩 뒤 회색시티 할아버지"],
    ("SILVER", "LUGIA"): ["은빛날개가 있어야 한다", "라디오타워 국장(로켓단 뒤)"],
    # 세레비는 사천왕을 이긴 뒤에만 나타난다(사용자 결정 2026-12-07 — kr_patch.py after_elite_four)
    ("GOLD", "CELEBI"): ["사천왕을 이긴 뒤 나타난다"],
    ("SILVER", "CELEBI"): ["사천왕을 이긴 뒤 나타난다"],
}
GOALS = [
    (("event", "EVENT_GOT_A_POKEMON_FROM_ELM"), "연두마을 공박사의\n연구소에서\n포켓몬을 받자"),
    (("event", "EVENT_GOT_MYSTERY_EGG_FROM_MR_POKEMON"), "30번 도로 북쪽 끝\n집에 심부름을 가자"),
    (("event", "EVENT_GAVE_MYSTERY_EGG_TO_ELM"), "받은 알을 연두마을\n공박사에게\n가져가자"),
    (("johto", "ZEPHYRBADGE"), "도라지시티 체육관\n관장 비상을 이기자"),
    (("event", "EVENT_CLEARED_SLOWPOKE_WELL"), "고동마을 야돈 우물의\n로켓단을 쫓아내자"),
    (("johto", "HIVEBADGE"), "고동마을 체육관\n관장 호일을 이기자"),
    (("event", "EVENT_GOT_HM01_CUT"), "너도밤나무 숲에서\n파오리를 찾아 주고\n풀베기를 받자"),
    (("johto", "PLAINBADGE"), "금빛시티 체육관\n관장 꼭두를 이기자\nHM01 풀베기-너도밤나무 숲"),
    (("event", "EVENT_FOUGHT_SUDOWOODO"), "금빛시티 꽃집에서\n꼬부기 물뿌리개를\n받아 36번 도로의\n나무에 뿌리자"),
    (("event", "EVENT_RELEASED_THE_BEASTS"), "인주시티 불탄 탑\n지하에 가 보자"),
    (("johto", "FOGBADGE"), "인주시티 체육관\n관장 유빈을 이기자"),
    (("event", "EVENT_GOT_HM03_SURF"), "인주시티 전통 무용수\n다섯을 모두 이기고\n파도타기를 받자"),
    (("johto", "STORMBADGE"), "41번 도로 바다를\n건너 진청시티\n체육관 관장 사도를\n이기자\nHM03 파도타기-인주시티\nHM04 괴력-담청시티"),
    (("event", "EVENT_JASMINE_RETURNED_TO_GYM"), "진청시티 약국에서\n비전 신약을 받아\n담청등대 꼭대기의\n규리에게 주자"),
    (("johto", "MINERALBADGE"), "담청시티 체육관\n관장 규리를 이기자"),
    (("event", "EVENT_CLEARED_ROCKET_HIDEOUT"), "분노의 호수에서\n목호를 만나고\n황토마을 로켓단\n아지트를 무찌르자\nHM03 파도타기-인주시티"),
    (("johto", "GLACIERBADGE"), "황토마을 체육관\n관장 류옹을 이기자"),
    (("event", "EVENT_CLEARED_RADIO_TOWER"), "금빛시티 라디오타워의\n로켓단을 쫓아내자\n지하의 열쇠-타워 5층\n카드키-금빛 지하창고"),
    (("johto", "RISINGBADGE"), "검은먹시티 체육관\n관장 이향을 이기고\n용의 굴 시험을\n마치자\nHM04 괴력-담청시티\nHM06 바다 회오리-황토마을"),
    (("event", "EVENT_BEAT_ELITE_FOUR"), "연두마을 동쪽\n27번 도로로 가서\n석영고원 사천왕과\n챔피언을 이기자\nHM03 파도타기-인주시티\nHM07 폭포오르기-얼음샛길"),
    (("event", "EVENT_GOT_SS_TICKET_FROM_ELM"), "연두마을 공박사에게\n승선 티켓을 받자\n(웅취는 전화로\n가방에 들어온다)"),
    (("kanto", "THUNDERBADGE"), "담청시티 항구에서\n쾌속선을 타고\n갈색시티 체육관\n관장 마티스를 이기자\n승선 티켓-공박사 연구소\nHM01 풀베기-너도밤나무 숲"),
    (("event", "EVENT_RETURNED_MACHINE_PART"), "발전소에 가 보고\n잃어버린 기계부품을\n찾아 주자\n기계부품-블루시티 체육관\nHM03 파도타기-인주시티"),
    (("kanto", "MARSHBADGE"), "노랑시티 체육관\n관장 초련을 이기자"),
    (("kanto", "RAINBOWBADGE"), "무지개시티 체육관\n관장 민화를 이기자\nHM01 풀베기-너도밤나무 숲"),
    (("kanto", "SOULBADGE"), "연분홍시티 체육관\n관장 도희를 이기자"),
    (("kanto", "CASCADEBADGE"), "블루시티 체육관\n관장 이슬을 이기자"),
    (("kanto", "BOULDERBADGE"), "회색시티 체육관\n관장 웅을 이기자"),
    (("kanto", "VOLCANOBADGE"), "쌍둥이섬 체육관\n관장 강연을 이기자\nHM03 파도타기-인주시티"),
    (("kanto", "EARTHBADGE"), "상록시티 체육관\n관장 그린을 이기자"),
    (("event", "EVENT_RED_IN_MT_SILVER"), "28번 도로 끝\n은빛 산 꼭대기의\n레드를 이기자\nHM05 플래시-모다피의 탑"),
]
GOAL_DONE = "모든 목표를 마쳤다!\n전설과 환상, 도감\n안내를 보자"
# wRoamMon1 comes from wRoamMon1MapGroup (struct: species, level, group, number, HP, DVs) — the species address
# alone also matches unrelated Korean code
RAM = ["wEventFlags", "wJohtoBadges", "wKantoBadges", "wPokedexCaught", "wRoamMon1MapGroup", "wStringBuffer1",
       "wMapGroup", "wTimeOfDay"]
ROAM_STRUCT = 7


def _ops(d, at, *offs):
    return [d[at + o] | d[at + o + 1] << 8 for o in offs]


def _find_all(d, pattern):
    rx = re.compile(b"".join(b"." if t == "??" else re.escape(bytes([int(t, 16)])) for t in pattern.split()), re.S)
    return [m.start() for m in rx.finditer(bytes(d))]


def _one(d, name, pattern):
    hits = _find_all(d, pattern)
    assert len(hits) == 1, f"{name}: {len(hits)} matches"
    return hits[0]


def find_symbols(d):
    s = {}
    o = _one(d, "options screen", "21 ac ff 7e f5 36 01 cd ?? ?? 21 ?? ?? 06 10 0e 12 cd ?? ?? 21 ?? ?? 11 ?? ?? cd ?? ??")
    s["ClearBGPalettes"], s["wTilemap"], s["Textbox"], s["PlaceString"] = _ops(d, o, 8, 11, 18, 27)
    o2 = _one(d, "options screen end", "3c e0 ?? cd ?? ?? 06 08 cd ?? ?? cd ?? ?? cd ?? ?? f0 ?? e6 0a")
    s["hBGMapMode"] = 0xFF00 | d[o2 + 2]
    s["WaitBGMap"], s["GetSGBLayout"], s["SetDefaultBGPAndOBP"], s["JoyTextDelay"] = _ops(d, o2, 4, 9, 12, 15)
    s["hJoyPressed"] = 0xFF00 | d[o2 + 18]
    s["hInMenu"] = 0xFFAC
    st = _find_all(d[0x10000:0x14000], "cd ?? ?? 3e ?? 21 ?? ?? cf cd ?? ?? 3e 00 c9")
    pairs = {tuple(_ops(d, 0x10000 + k, 1, 10)) for k in st}
    assert len(pairs) == 1, f"FadeToMenu/CloseSubmenu: {pairs}"
    s["FadeToMenu"], s["CloseSubmenu"] = pairs.pop()
    status = 0x4000 + st[0]                                   # first one = StartMenu_Status (item 3)
    tail = 0x10000 + _one(d[0x10000:0x14000], "menu list tail", "3e 05 cd ?? ?? 3e 06 cd ?? ?? 79 ea ?? ?? c9")
    s["AppendMenuList"] = _ops(d, tail, 3)[0]
    pack = 0x10000 + _one(d[0x10000:0x14000], "menu list pack", "20 05 3e 02 cd ?? ?? 21") + 2
    items = next(k for k in range(0x10000, 0x14000 - 54, 1) if _ops(d, k, 18)[0] == status
                 and all(0x4000 <= v < 0x8000 for v in _ops(d, k, *range(0, 54, 2))))
    items_gb = 0x4000 + items - 0x10000
    ref = [k for k in range(0x10000, 0x14000) if _ops(d, k, 0)[0] == items_gb]
    assert len(ref) == 1, f"START menu item table pointer: {len(ref)}"
    from collections import Counter
    mg = Counter()
    for m in re.finditer(rb"\xfa(.)(.)\x47\xfa(.)(.)\x4f", bytes(d), re.S):
        a1, a2 = m.group(1)[0] | m.group(2)[0] << 8, m.group(3)[0] | m.group(4)[0] << 8
        if a2 == a1 + 1 and 0xC000 <= a1 < 0xE000:
            mg[a1] += 1
    (s["wMapGroup"], n1), (_, n2) = mg.most_common(2)
    assert n1 >= 2 * n2, f"wMapGroup not clear: {mg.most_common(3)}"
    s["wMapNumber"] = s["wMapGroup"] + 1
    tods = {_ops(d, k, 1)[0] for k in _find_all(d, "fa ?? ?? 01 0e 00 cd")}
    assert len(tods) == 1, f"wTimeOfDay: {tods}"
    s["wTimeOfDay"] = tods.pop()
    # 시간·요일 page: the original clock setting (home/time.asm InitTimeOfDay / InitDayOfWeek / InitTime in a row —
    # wStringBuffer2 = weekday, hour, minute, second -> _InitTime sets the wStart* offsets) and GetWeekday (wCurDay mod 7)
    o = _one(d, "InitTimeOfDay", "af ea ?? ?? 3e 00 ea ?? ?? 18 ??")
    s["wStringBuffer2"] = _ops(d, o, 2)[0]
    w = o + 11                                                 # InitDayOfWeek
    assert d[w] == 0xCD and d[w + 18:w + 20] == b"\x18\x00" and d[w + 20] == 0x3E and d[w + 25] == 0xCF, "InitDayOfWeek / InitTime"
    s["UpdateTime"] = _ops(d, w, 1)[0]
    s["hHours"], s["hMinutes"], s["hSeconds"] = (0xFF00 | d[w + k] for k in (4, 9, 14))
    s["InitTime"] = w + 20
    s["GetWeekday"] = _one(d, "GetWeekday", "fa ?? ?? d6 07 30 fc c6 07 c9")
    return s, {"items": items, "items_ref": ref[0], "pack_site": pack, "exit_site": tail + 5}


def charmap(rom_bytes):
    import kr_charset
    double = kr_charset.hangul()
    double.update(kr_charset.SYMBOLS)
    single = kr_charset.single_bytes(HERE.parent)

    def enc(text):
        out = bytearray()
        for ch in text:
            if ch == "\n":
                out.append(NEXT)
            elif ch == " ":
                out.append(0x7F)
            elif ch in double and ch not in ("댜", "돐"):
                out += bytes([double[ch] >> 8, double[ch] & 0xFF])
            else:
                out.append(single[ch])
        return bytes(out)
    return enc


def mon_names(d):
    nb, na = d[0x35C3], d[0x35C4] | d[0x35C5] << 8
    o = nb * 0x4000 + na - 0x4000
    names = {}
    for i in range(1, 252):
        raw = bytes(d[o + 10 * (i - 1):o + 10 * i]).split(b"\x50")[0]
        width, k = 0, 0
        while k < len(raw):
            k += 2 if 1 <= raw[k] <= 0x0B else 1
            width += 1
        names[i] = (raw, width)
    return names


def wild_tables(d, start):
    """[(group, num, [morn], [day], [nite]) ...], [(group, num, [water])] — Johto grass, water, Kanto grass, water"""
    grass, water, o = [], [], start
    for kind in ("grass", "water", "grass", "water"):
        while d[o] != 0xFF:
            g, n = d[o], d[o + 1]
            if kind == "grass":
                sl = [d[o + 5 + 2 * k + 1] for k in range(21)]
                grass.append((g, n, sl[0:7], sl[7:14], sl[14:21]))
                o += 47
            else:
                water.append((g, n, [d[o + 3 + 2 * k + 1] for k in range(3)]))
                o += 9
        o += 1
    return grass, water


def wild_tables_lv(d, start):
    """like wild_tables with levels: [(group, num, [(level, species)] morn, day, nite)], [(group, num, [(level, species)])]"""
    grass, water, o = [], [], start
    for kind in ("grass", "water", "grass", "water"):
        while d[o] != 0xFF:
            g, n = d[o], d[o + 1]
            if kind == "grass":
                sl = [(d[o + 5 + 2 * k], d[o + 5 + 2 * k + 1]) for k in range(21)]
                grass.append((g, n, sl[0:7], sl[7:14], sl[14:21]))
                o += 47
            else:
                water.append((g, n, [(d[o + 3 + 2 * k], d[o + 3 + 2 * k + 1]) for k in range(3)]))
                o += 9
        o += 1
    return grass, water


def marked_list(species, names, enc):
    """distinct species, each after a blank tile for its caught mark -> (string, number of lines, species in order);
    no species -> '없음' (no blanks, no species bytes)

    The species bytes go right after the string's end mark: guide.asm DrawMarks walks the string as PlaceString
    drew it and, at the n-th blank ($7F, only used before names here), puts MARK_TILE when the n-th species is
    caught (8x16 text of a line at tile row r covers rows r-1 and r; the mark goes on row r). Positions are not
    stored — the guide bank has no room for them."""
    seen, lines, cur, w = [], [], bytearray(), 0
    for sp in species:
        if sp in seen or sp == 0:
            continue
        seen.append(sp)
        raw, width = names[sp]
        if w and w + 1 + width > LINE_TILES:
            lines.append(bytes(cur)); cur, w = bytearray(), 0
        cur.append(0x7F)
        cur += raw
        w += 1 + width
    if cur:
        lines.append(bytes(cur))
    return (bytes([NEXT]).join(lines), len(lines), seen) if lines else (enc("없음"), 1, [])


def db(b):
    return "\tdb " + ", ".join(f"${x:02X}" for x in b)


def width(raw):
    w, k = 0, 0
    while k < len(raw):
        k += 2 if 1 <= raw[k] <= 0x0B else 1
        w += 1
    return w


def check_lines(name, raw, most_lines, tiles=LINE_TILES):
    lines = raw.split(bytes([NEXT]))
    assert len(lines) <= most_lines and all(width(x) <= tiles for x in lines), f"{name}: too long for the page"


class Facts:
    """everything the pages need, from the source, the English build and this Korean ROM"""

    def __init__(self, d, wild_start, en_rom, en_sym, repo):
        self.repo, self.d = Path(repo), d
        self.en = Path(en_rom).read_bytes()
        self.sym = D.en_symbols(en_sym)
        self.ram = {k: D.find_ram(self.en, bytes(d), self.sym[k][1]) for k in RAM}
        self.species = D.species_names(self.repo)
        self.maps = D.map_table(self.repo)
        self.trees, self.rock = D.tree_species(self.repo, d, self.maps)
        names = set(self.species) | {lm for _, _, lm, _ in self.maps.values()} | {f for *_, f in self.maps.values()}
        names |= {c for (k, c), _ in GOALS} | {"EVENT_RELEASED_THE_BEASTS", "NUM_LANDMARKS"}
        self.legends = D.legends(self.repo, LEGEND_ORDER)
        names |= {f for *_, f in self.legends}
        self.towns = D.town_npcs(self.repo)
        names |= {r["a"] for r in self.towns if r["kind"] == "item"}
        self.keys = D.key_items(self.repo, "SILVER" if b"SLV" in self.en[0x134:0x144] else "GOLD")
        names |= {item for item, *_ in self.keys if item}
        self.C = D.consts(self.repo, names)
        self.place = D.landmark_names(self.en, self.sym, d, self.C["NUM_LANDMARKS"])
        self.landmark_of = {(g, n): self.C[lm] for g, n, lm, _ in self.maps.values()}
        self.fishgroup_of = {(g, n): self.C[f] for g, n, _, f in self.maps.values()}
        self.grass, self.water = wild_tables(d, wild_start)
        self.grass_lv, self.water_lv = wild_tables_lv(d, wild_start)

    def flag(self, kind, name):
        """(RAM address, mask) of an event flag or a badge"""
        if kind == "event":
            n = self.C[name]
            return self.ram["wEventFlags"] + n // 8, 1 << (n % 8)
        n = self.C[name] - (self.C["BOULDERBADGE"] if kind == "kanto" else 0)
        return self.ram["wJohtoBadges" if kind == "johto" else "wKantoBadges"], 1 << n


def dex_strings(f, names, enc):
    """species id -> raw string 'name where' (the earliest place among the location sources)"""
    sid = {s: i + 1 for i, s in enumerate(f.species)}
    best = {}                       # species id -> (landmark, priority, method)

    def offer(sp, mapid, prio, method):
        lm = f.landmark_of.get(mapid)
        if lm is None:
            return
        key = (lm, prio)
        if sp not in best or key < best[sp][:2]:
            best[sp] = (lm, prio, method)
    for g, n, *times in f.grass:
        for t in times:
            for sp in t:
                offer(sp, (g, n), 0, "")
    fish = D.fish_species(f.repo)
    for g, n, sl in f.water:
        for sp in sl:
            offer(sp, (g, n), 0, "")
        for s in fish.get(f.fishgroup_of.get((g, n)), ()):
            offer(sid[s], (g, n), 1, "낚시")
    for mapid, sps in f.trees:
        for sp in sps:
            offer(sp, mapid, 2, "박치기")
    for mname, cmd, s, _ in D.map_scripts(f.repo):
        if mname in D.NOT_A_SOURCE or s in D.ROAMERS or s not in sid:
            continue
        g, n, _, _ = f.maps[mname]
        offer(sid[s], (g, n), 3, {"loadwildmon": "만남", "givepoke": "선물", "giveegg": "알 선물"}[cmd])
    # fossil gift added by kr_patch.patch_fossil_gift (not in the source scripts)
    g, n, _, _ = f.maps["RuinsOfAlphResearchCenter"]
    for s in ("OMANYTE", "KABUTO", "AERODACTYL"):
        offer(sid[s], (g, n), 3, "선물")
    for mname, s in D.trades(f.repo):
        g, n, _, _ = f.maps[mname]
        offer(sid[s], (g, n), 4, "교환")
    g, n, _, _ = f.maps["NationalParkBugContest"]
    for s in D.contest_species(f.repo):
        offer(sid[s], (g, n), 2, "곤충채집")
    evos = D.evolutions(f.en, f.sym)
    pre = {}
    for a, outs in evos.items():
        for b in outs:
            pre.setdefault(b, a)
    rock = f.rock
    roam = {sid[s] for s in D.ROAMERS}
    # obtainable in this game: a direct source, or evolve an obtainable one, or breed an obtainable evolution
    can = set(best) | rock | roam
    while True:
        more = {sp for sp in range(1, 252) if sp not in can and (pre.get(sp) in can or any(e in can for e in evos[sp]))}
        if not more:
            break
        can |= more
    out = {}
    for sp in range(1, 252):
        name = names[sp][0]
        if sp in roam:
            parts = [name, enc("배회"), enc("웅취")]   # 사천왕 뒤 공박사 전화로 들어오는 웅취(kr_patch patch_elm_phone_ungchwi)
        elif sp in best:
            lm, _, method = best[sp]
            parts = [name, f.place[lm]] + ([enc(method)] if method else [])
        elif sp in rock:
            parts = [name, enc("바위깨기")]
        elif pre.get(sp) in can:
            parts = [name, names[pre[sp]][0], enc("진화")]
        elif any(e in can for e in evos[sp]):
            parts = [name, names[next(e for e in evos[sp] if e in can)][0], enc("알")]
        else:
            parts = [name, enc("통신 교환")]
        raw = b"\x7f".join(parts)
        if width(raw) > LINE_TILES:
            raw = b"\x7f".join([parts[0], parts[1].replace(b"\x7f", b"")] + parts[2:])
        assert width(raw) <= LINE_TILES, f"dex line too long: {sp}"
        out[sp] = raw
    return out


# ---- 이 맵 출현 table pages (user 2026-11-18/24: the same table as the 3rd/4th-generation guides) ----
WILD_LINES = 7                       # body lines per screen (rows 4, 6, ... 16; title on row 2)
WILD_COLS = 18                       # columns 1 .. 18 inside the frame
PCT_HEAD = "확률"                     # the Korean font has no '%': the method line says 확률 above the numbers
WALK_LABEL = {"ROUTE": "풀숲", "TOWN": "풀숲", "CAVE": "동굴", "DUNGEON": "동굴"}   # other maps (towers, ruins): 건물 안
TIMES = ("아침", "낮", "밤")


def map_environments(repo):
    """{MapName: ENVIRONMENT} (data/maps/maps.asm third field)"""
    text = (Path(repo) / "data/maps/maps.asm").read_text(encoding="utf-8")
    return {m.group(1): m.group(2) for m in re.finditer(r"^\s+map (\w+), \w+, (\w+),", text, re.M)}


def fish_rods(repo):
    """({fishgroup 1-based: [old, good, super]}, [time groups (day SPECIES, level, nite SPECIES, level)]) — each rod a list of
    (percent, SPECIES or ('time', n), level); an entry's chance is its cumulative percent minus the one before
    (data/wild/fish.asm — 'percent + 1' is rounding). The game picks evenly (kr_patch patch_even_fish_tree) — wild_sections shows that"""
    text = (Path(repo) / "data/wild/fish.asm").read_text(encoding="utf-8")
    table = re.findall(r"^\s*fishgroup [^,]+, (\.\w+),\s*(\.\w+),\s*(\.\w+)", text, re.M)
    blocks, cur, times, in_time = {}, None, [], False
    for line in text.splitlines():
        line = line.split(";")[0]
        m = re.match(r"(\.\w+):", line)
        if m:
            cur = blocks.setdefault(m.group(1), [])
            continue
        if line.startswith("TimeFishGroups:"):
            in_time, cur = True, None
            continue
        if in_time:
            m = re.match(r"\s*db (\w+),\s*(\d+),\s*(\w+),\s*(\d+)", line)
            if m:
                times.append((m.group(1), int(m.group(2)), m.group(3), int(m.group(4))))
            continue
        m = re.match(r"\s*db\s+(\d+) percent(?: \+ 1)?,\s*(?:time_group (\d+)|(\w+),\s*(\d+))", line)
        if m and cur is not None:
            cur.append((int(m.group(1)), ("time", int(m.group(2))) if m.group(2) else m.group(3), int(m.group(4) or 0)))
    out = {}
    for k, labels in enumerate(table, 1):
        rods = []
        for lb in labels:
            prev, rod = 0, []
            for thr, what, lv in blocks[lb]:
                rod.append((thr - prev, what, lv))
                prev = thr
            rods.append(rod)
        out[k] = rods
    return out, times


def wild_sections(f, g, n, env, fish, ftimes, trim=True):
    """[(label, [(species, min level, max level, percent, full candidates)])] in screen order.

    trim (user 2026-12-07 "페이지가 엄청 길더라고" — every release): lists that are the same are written once under a joined
    label (아침·낮, 낡은·좋은), a species that is in every time of day is written under the first one only (아침), and a
    species every rod catches under the first rod only (낡은낚싯대); a section left empty is dropped. So a species on the
    아침 lines may also be out at 낮·밤 — the user's choice. trim=False gives the full lists (tools/kr_test/wild_trim.py
    checks that no species is lost)"""
    sid = {s: i + 1 for i, s in enumerate(f.species)}
    grass = {(a, b): (m, dy, nt) for a, b, m, dy, nt in f.grass_lv}
    water = {(a, b): sl for a, b, sl in f.water_lv}
    out = []

    def even(slots):
        """Keep the full candidate set on each row before any display trimming."""
        rows = {}
        for lv, sp in slots:
            if sp:
                lo, hi = rows.get(sp, (lv, lv))
                rows[sp] = (min(lo, lv), max(hi, lv))
        candidates = tuple(rows)
        return [(sp, lo, hi, 100 // len(rows), candidates) for sp, (lo, hi) in rows.items()]

    def merge(entries):
        rows = {}
        for pct, sp, lv in entries:
            p0, lo, hi = rows.get(sp, (0, lv, lv))
            rows[sp] = (p0 + pct, min(lo, lv), max(hi, lv))
        return [(sp, lo, hi, p) for sp, (p, lo, hi) in rows.items()]

    def groups_of(names, lists, key=None):
        """[[names], list] — equal lists joined (trim: any two, else neighbours only); trim: a species of every group stays in the first"""
        groups = []
        for nm, rows in zip(names, lists):
            same = [q for q in (groups if trim else groups[-1:]) if (key or (lambda r: r))(q[1]) == (key or (lambda r: r))(rows)]
            if same:
                same[0][0].append(nm)
            else:
                groups.append([[nm], rows])
        return groups

    def drop_common(groups, species_of, strip):
        if trim and len(groups) > 1:
            common = set.intersection(*(species_of(q[1]) for q in groups))
            for q in groups[1:]:
                q[1] = strip(q[1], common)
        return groups

    def by_time(label, names, lists):
        """sections of one method over times of day; all equal -> just the label"""
        groups = groups_of(names, lists)
        if len(groups) == 1:
            return [(label, groups[0][1])]
        drop_common(groups, lambda rows: {r[0] for r in rows}, lambda rows, c: [r for r in rows if r[0] not in c])
        return [(f"{label} {'·'.join(ts)}", rows) for ts, rows in groups if rows]
    if (g, n) in grass:
        out += by_time(WALK_LABEL.get(env, "건물 안"), TIMES, [even(t) for t in grass[(g, n)]])
    if (g, n) in water:
        out.append(("파도타기", even(water[(g, n)])))
        rods = []
        for rod in fish.get(f.fishgroup_of.get((g, n)), ()):
            day, nite = [], []
            for _, what, lv in rod:
                pct = 0
                if isinstance(what, tuple):
                    ds, dl, ns, nl = ftimes[what[1]]
                    day.append((pct, sid[ds], dl))
                    nite.append((pct, sid[ns], nl))
                else:
                    day.append((pct, sid[what], lv))
                    nite.append((pct, sid[what], lv))
            # every distinct species of the rod (time groups resolved) has the same chance — kr_patch patch_even_fish_tree,
            # user report 2026-11-24
            rods.append(tuple([(sp, lo, hi, 100 // len(rows), tuple(r[0] for r in rows))
                               for sp, lo, hi, _ in rows] for rows in (merge(day), merge(nite))))
        groups = groups_of(("낡은", "좋은", "대단한"), rods)
        drop_common(groups, lambda dn: {r[0] for rows in dn for r in rows},
                    lambda dn, c: tuple([r for r in rows if r[0] not in c] for rows in dn))
        for rs, (d, nt) in groups:
            label = rs[0] + "낚싯대" if len(rs) == 1 else "·".join(rs)
            out += by_time(label, ("아침·낮", "밤"), [d, nt]) if d or nt else []
        if trim:                                 # a rod whose species are all under an earlier one keeps its label (where to get it)
            for rod in ("낡은", "좋은", "대단한")[:len(rods)]:
                if not any(rows and rod in rod_names(label) for label, rows in out):
                    out.append((f"{rod}낚싯대", []))
            order = ["낡은", "좋은", "대단한"]
            out.sort(key=lambda s: order.index(rod_names(s[0])[0]) if rod_names(s[0]) else -1)   # stable: rods in this order
    return [(label, rows) for label, rows in out if rows or (trim and rod_names(label))]


# where the thing that a method needs is given: method -> (item, text). The text is checked against KEY_ITEMS' map (check_method_places)
METHOD_PLACE = {"파도타기": ("HM_SURF", "인주시티 전통 무용장"), "낡은": ("OLD_ROD", "32번 도로 포켓몬센터"),
                "좋은": ("GOOD_ROD", "담청시티 서쪽 집"), "대단한": ("SUPER_ROD", "12번 도로 집")}


def rod_names(label):
    """['낡은', '좋은'] of '낡은·좋은 아침·낮', ['낡은'] of '낡은낚싯대 밤', [] of any other label"""
    first = label.split(" ")[0].replace("낚싯대", "")
    return [r for r in first.split("·") if r in ("낡은", "좋은", "대단한")]


def check_method_places(f, enc):
    for item, text in METHOD_PLACE.values():
        m, where = D.KEY_ITEMS[item]
        g, n, _, _ = f.maps[m]
        squeeze = lambda raw: raw.replace(b"\x7f", b"")
        assert squeeze(enc(text)).startswith(squeeze(f.place[f.landmark_of[(g, n)]])), text
        assert where.endswith(text.split(" ")[-1]), text


def method_lines(label, enc):
    """the '받는 곳' lines under a method label; a joined rod label names each rod"""
    methods = ["파도타기"] if label.startswith("파도타기") else rod_names(label)
    if len(methods) == 1:
        return [(methods[0], b"\x7f" + enc("받는 곳 " + METHOD_PLACE[methods[0]][1]))]
    return [(m, b"\x7f" + enc(f"{m} {METHOD_PLACE[m][1]}")) for m in methods]


def wild_pages(sections, place, names, enc, single):
    """[(title, body, marks)] — 7 body lines a screen; a screen that starts inside a method repeats its label first; a label
    is never alone on the last line. Species line: blank (caught mark) + name (5 tiles) + blank + 'Lv' level range (7) +
    percent right-aligned (4) = 18 tiles; label line: label + '확률' at the right end"""
    def asc(t):
        return bytes(single[c] for c in t)

    def pad(raw, w):
        return raw + b"\x7f" * (w - width(raw))
    lines = []                                   # (kind, raw, species, full candidates)
    told = set()                                 # 받는 곳 once per method (낡은낚싯대 아침·낮 / 밤)
    for label, rows in sections:
        head = enc(label)
        assert width(head) + 2 <= WILD_COLS, label
        lines.append(("head", pad(head, WILD_COLS - 2) + (enc(PCT_HEAD) if rows else b"\x7f\x7f"), None, ()))
        for method, raw in method_lines(label, enc):
            if method not in told:
                told.add(method)
                assert width(raw) <= WILD_COLS, method
                lines.append(("note", raw, None, ()))
        for sp, lo, hi, pct, candidates in rows:
            lv = asc("Lv" + (f"{lo}" if lo == hi else f"{lo}-{hi}"))
            p = asc(str(pct))
            raw = b"\x7f" + pad(names[sp][0], 5) + b"\x7f" + pad(lv, 7) + b"\x7f" * (4 - width(p)) + p
            assert width(raw) == WILD_COLS, (sp, lo, hi, pct)
            lines.append(("sp", raw, sp, candidates))
    screens, i = [], 0
    while i < len(lines):
        cur = []
        if lines[i][0] != "head":
            k = i
            while lines[k][0] != "head":
                k -= 1
            cur.append(lines[k])
        while i < len(lines) and len(cur) < WILD_LINES:
            if lines[i][0] == "head" and cur and len(cur) == WILD_LINES - 1:
                break
            cur.append(lines[i])
            i += 1
        screens.append(cur)
    out = []
    base = place + b"\x7f" + enc("출현")
    for k, cur in enumerate(screens):
        num = asc(f"{k + 1}/{len(screens)}")
        title = base if width(base) + 1 + width(num) <= WILD_COLS - 1 else place
        title = pad(title, WILD_COLS - 1 - width(num)) + num
        body = bytes([NEXT]).join(raw for _, raw, _, _ in cur)
        groups = {}
        for ln, (kind, _, sp, candidates) in enumerate(cur):
            if kind == "sp":
                assert 1 <= len(candidates) <= 8 and sp in candidates
                groups.setdefault(candidates, []).append((ln, sp))
        marks = b"".join(bytes([len(candidates), *candidates, len(entries)]) +
                         b"".join(bytes([ln, sp]) for ln, sp in entries)
                         for candidates, entries in groups.items()) + b"\x00"
        out.append((title, body, marks))
    return out


# 마을 소개(사용자 지시 2026-11-24): 지금 맵의 지역(랜드마크)에 있는 쓸모 있는 NPC(kr_guide_data.town_npcs) — 사람마다 두 줄(무엇 / 자리),
# 한 화면 세 사람. 이름은 이 ROM의 표(종 mon_names·도구 item_names), 관장·사천왕은 한국어판 이름(공략 다음 목표와 같은 표기)
TOWN_PER_SCREEN = 3
TOWN_TRAINERS = {"FALKNER": "비상", "BUGSY": "호일", "WHITNEY": "꼭두", "MORTY": "유빈", "CHUCK": "사도", "JASMINE": "규리",
                 "PRYCE": "류옹", "CLAIR": "이향", "BROCK": "웅", "MISTY": "이슬", "LT_SURGE": "마티스", "ERIKA": "민화",
                 "JANINE": "도희", "SABRINA": "초련", "BLAINE": "강연", "BLUE": "그린", "WILL": "일목", "KOGA": "독수",
                 "BRUNO": "시바", "KAREN": "카렌", "CHAMPION": "목호"}
TOWN_LABEL = {"mart": "상점", "leader": "관장 ", "elite": "사천왕 ", "champion": "챔피언 ", "namerater": "이름 평가",
              "daycare": "키우미집", "deleter": "기술 삭제", "kurt": "볼 만들기", "haircut": "이발(친밀도)", "egg": "알 선물"}


def item_names(d):
    """item id -> raw name (the NamesPointers item entry — kr_patch patch_ungchwi moves the table)"""
    b, a = d[0x35CC], d[0x35CD] | d[0x35CE] << 8
    o, out = b * 0x4000 + a - 0x4000, {}
    for i in range(1, 256):
        j = d.index(0x50, o)
        out[i] = bytes(d[o:j])
        o = j + 1
    return out


def town_pages(f, names, enc, single):
    """{landmark: [(title, body, marks)]}"""
    sid = {s: i + 1 for i, s in enumerate(f.species)}
    items = item_names(f.d)
    sp = lambda s: names[sid[s]][0]
    asc = lambda t: bytes(single[c] for c in t)
    by_lm = {}
    for item, name, m, where in f.keys:          # 필수 도구 first
        what = enc("필수 ") + (enc(name) if name else items[f.C[item]])
        if item in D.KEY_MOVES:
            what += b"\x7f" + enc(D.KEY_MOVES[item])
        assert width(what) <= WILD_COLS and width(enc("  " + where)) <= WILD_COLS, (item, name)
        by_lm.setdefault(f.landmark_of[f.maps[m][:2]], []).append((what, enc("  " + where)))
    key_names = {item for item, *_ in f.keys}
    for r in f.towns:
        if r["kind"] == "item" and r["a"] in key_names:
            continue
        if r["map"] not in f.maps:
            continue
        g, n, _, _ = f.maps[r["map"]]
        k, a, b = r["kind"], r["a"], r["b"]
        if k in ("leader", "elite", "champion"):
            if a not in TOWN_TRAINERS:      # a gym trainer fought by script (not the leader)
                continue
            what = enc(TOWN_LABEL[k]) + enc(TOWN_TRAINERS[a])
        elif k == "gift":
            what = enc("경품 " if "GameCorner" in r["map"] else "선물 ") + sp(a) + b"\x7f" + asc(f"Lv{b}")
        elif k == "item":
            what = enc("도구 ") + items[f.C[a]]
        elif k == "trade":
            what = enc("교환 ") + sp(a) + enc(" 주고 ") + sp(b)
        else:
            what = enc(TOWN_LABEL[k])
        where = enc("  " + (r["where"] or "이 근처"))
        assert width(what) <= WILD_COLS and width(where) <= WILD_COLS, r
        by_lm.setdefault(f.landmark_of[(g, n)], []).append((what, where))
    out = {}
    for lm, rows in by_lm.items():
        rows = list(dict.fromkeys(rows))
        screens = [rows[i:i + TOWN_PER_SCREEN] for i in range(0, len(rows), TOWN_PER_SCREEN)]
        pages = []
        for k, cur in enumerate(screens):
            num = asc(f"{k + 1}/{len(screens)}")
            title = f.place[lm] + b"\x7f" + enc("소개")
            title = title + b"\x7f" * (WILD_COLS - 1 - width(title) - width(num)) + num
            body = bytes([NEXT]).join(x for w in cur for x in w)
            pages.append((title, body, b"\x00"))
        out[lm] = pages
    return out


def build_wild(f, names, enc, banks):
    """WildIndex (guide bank: db group, number, BANK / dw page list) and wild_data.inc (page lists and strings packed into the
    given empty banks); maps with identical pages (cave floors with the same table) share one block"""
    import kr_charset
    single = kr_charset.single_bytes(HERE.parent)
    check_method_places(f, enc)
    env = map_environments(f.repo)
    name_of = {(g, n): m for m, (g, n, _, _) in f.maps.items()}
    fish, ftimes = fish_rods(f.repo)
    maps = list(dict.fromkeys([(g, n) for g, n, *_ in f.grass_lv] + [(g, n) for g, n, _ in f.water_lv]))
    blocks, label_of, index = [], {}, ["WildIndex:"]
    trim_log = []                                # per map: pages with the full lists -> pages written (wild_sections trim)
    for g, n in maps:
        args = (f, g, n, env.get(name_of.get((g, n)), ""), fish, ftimes)
        full, sections = wild_sections(*args, trim=False), wild_sections(*args)
        # trimming may move a species to an earlier section but never lose one, and never invent a line
        assert {r[0] for _, rows in full for r in rows} == {r[0] for _, rows in sections for r in rows}, (g, n)
        assert all(r in [x for _, rs in full for x in rs] for _, rows in sections for r in rows), (g, n)
        place = f.place[f.landmark_of[(g, n)]]
        pages = wild_pages(sections, place, names, enc, single)
        trim_log.append((g, n, name_of.get((g, n), "?"), len(wild_pages(full, place, names, enc, single)), len(pages)))
        key = tuple(pages)
        if key not in label_of:
            label_of[key] = f"WildPages{len(label_of)}"
            blocks.append((label_of[key], pages))
        index.append(f"\tdb ${g:02X}, ${n:02X}, BANK({label_of[key]})\n\tdw {label_of[key]}")
    index.append("\tdb $FF")
    # 마을 소개: every map of a landmark that has people points at that landmark's pages (same record shape as WildIndex)
    towns = town_pages(f, names, enc, single)
    for lm, pages in towns.items():
        blocks.append((f"TownPages{lm}", pages))
    index.append("TownIndex:")
    for g, n, lm, _ in sorted(f.maps.values()):
        lm = f.C[lm]
        if lm in towns:
            index.append(f"\tdb ${g:02X}, ${n:02X}, BANK(TownPages{lm})\n\tdw TownPages{lm}")
    index.append("\tdb $FF")
    out, bank_i, used = [], 0, 0x4000
    for lb, pages in blocks:
        size = 1 + 6 * len(pages) + sum(len(t) + len(b) + 2 + len(m) for t, b, m in pages)
        if used + size > 0x4000:
            assert bank_i < len(banks), "이 맵 출현: not enough empty banks"
            out.append(f'SECTION "KRWild{bank_i}", ROMX[$4000], BANK[${banks[bank_i]:02X}]')
            bank_i += 1
            used = 0
        used += size
        out.append(f"{lb}:\n\tdb {len(pages)}")
        for k in range(len(pages)):
            out.append(f"\tdw {lb}_t{k}, {lb}_b{k}, {lb}_m{k}")
        for k, (t, b, m) in enumerate(pages):
            out += [f"{lb}_t{k}:\n{db(t + bytes([0x50]))}", f"{lb}_b{k}:\n{db(b + bytes([0x50]))}", f"{lb}_m{k}:\n{db(m)}"]
    return "\n".join(index), "\n".join(out) + "\n", banks[:bank_i], (len(maps), sum(len(p) for _, p in blocks), trim_log)


def build_data(f, enc, wild_banks):
    names = mon_names(f.d)
    strings, label_of = [], {}

    def label(blob, tail=b""):
        """string (+ bytes after its end mark: the species of a marked list)"""
        key = blob + bytes([0x50]) + tail
        if key not in label_of:
            label_of[key] = f"GuideStr{len(label_of)}"
            strings.append(f"{label_of[key]}:\n{db(key)}")
        return label_of[key]
    lines = []
    # 전설과 환상
    sid = {s: i + 1 for i, s in enumerate(f.species)}
    lines.append("LegendTable:")
    silver = b"SLV" in f.en[0x134:0x144]
    for sp, mname, flag in f.legends:
        g, n, _, _ = f.maps[mname]
        text = names[sid[sp]][0] + b"\x7f" + f.place[f.landmark_of[(g, n)]]
        check_lines(sp, text, 1, DONE_COL - 3)
        addr, mask = f.flag("event", flag)
        lines.append(f"\tdb 0\n\tdw {label(text)}, ${addr:04X}\n\tdb ${mask:02X}")
        for note in LEGEND_NOTES.get(("SILVER" if silver else "GOLD", sp), ()):   # kind 2: a text-only line under it
            raw = enc("  " + note)
            check_lines(f"{sp} note", raw, 1)
            lines.append(f"\tdb 2\n\tdw {label(raw)}, 0\n\tdb 0")
    for k, sp in enumerate(D.ROAMERS):
        struct = f.ram["wRoamMon1MapGroup"] - 2 + ROAM_STRUCT * k
        lines.append(f"\tdb 1\n\tdw {label(names[sid[sp]][0])}, ${struct:04X}\n\tdb 0")
    lines.append("\tdb $FF")
    # where a roaming beast is now: the place name of every map with grass (roaming maps are routes with grass). The page used
    # to read the name out of the WildIndex record, whose shape changed with the table screen — garbage on the screen while a
    # beast was roaming (user report 2026-12-07)
    lines.append("RoamPlaces:")
    for g, n in sorted({(g, n) for g, n, *_ in f.grass_lv}):
        lines.append(f"\tdb ${g:02X}, ${n:02X}, 0\n\tdw {label(f.place[f.landmark_of[(g, n)]])}")
    lines.append("\tdb $FF")
    # 다음 목표
    lines.append("GoalTable:")
    for (kind, name), text in GOALS:
        raw = enc(text)
        check_lines(name, raw, GOAL_LINES)
        addr, mask = f.flag(kind, name)
        lines.append(f"\tdw ${addr:04X}\n\tdb ${mask:02X}\n\tdw {label(raw)}")
    check_lines("GOAL_DONE", enc(GOAL_DONE), GOAL_LINES)
    lines.append(f"\tdw 0, {label(enc(GOAL_DONE))}")
    # 도감 안내
    dex = dex_strings(f, names, enc)
    lines.append("DexStrings:\n" + "\n".join(f"\tdw {label(dex[sp])}" for sp in range(1, 252)))
    texts = {
        "TxtGuideTitle": "공략",
        "TxtMenuItems": "이 맵 출현\n전설과 환상\n다음 목표\n도감 안내\n마을 소개\n시간·요일",
        "TxtTimeTitle": "시간·요일",
        "TxtTimeNow": "지금",
        "TxtTimeItems": "아침으로 (7시)\n낮으로 (12시)\n밤으로 (22시)\n요일 바꾸기 (다음 날)",
        "TxtDay0": "일요일",
        "TxtDay1": "월요일",
        "TxtDay2": "화요일",
        "TxtDay3": "수요일",
        "TxtDay4": "목요일",
        "TxtDay5": "금요일",
        "TxtDay6": "토요일",

        "TxtTownTitle": "마을 소개",
        "TxtNoTown": "이곳에는 소개할\n사람이 없다",
        "TxtWildTitle": "이 맵 출현",
        "TxtNoWild": "야생 포켓몬이 없다",
        "TxtLegendTitle": "전설과 환상",
        "TxtDone": "끝",
        "TxtNotYet": "불탄 탑 사건 뒤",
        "TxtGoalTitle": "다음 목표",
        "TxtDexTitle": "도감 안내 (못 잡은 종)",
        "TxtDexAll": "모두 잡았다!",
    }
    released = f.flag("event", "EVENT_RELEASED_THE_BEASTS")
    out = ["DEF NUM_PAGES EQU 6", f"DEF RELEASED_ADDR EQU ${released[0]:04X}", f"DEF RELEASED_MASK EQU ${released[1]:02X}"]
    out += [f"{k}:\n{db(enc(v) + bytes([0x50]))}" for k, v in texts.items()]
    wild_index, wild_data, used_banks, counts = build_wild(f, names, enc, wild_banks)
    out += [wild_index] + lines + strings
    dex_where = {sp: dex[sp] for sp in range(1, 252)}
    return "\n".join(out) + "\n", wild_data, used_banks, counts, dex_where


def patch_guide(r, wild_start, en_rom, en_sym, repo):
    d = r.d
    syms, spots = find_symbols(d)
    enc = charmap(d)
    facts = Facts(d, wild_start, en_rom, en_sym, repo)
    for k in ("wMapGroup", "wTimeOfDay"):
        assert facts.ram[k] == syms[k], f"{k}: {facts.ram[k]:04X} != {syms[k]:04X}"
    free4 = 0x14000
    while d[free4 - 1] == 0:
        free4 -= 1
    free4 = (free4 + 0xF) & ~0xF
    assert 0x14000 - free4 >= 0x100, "bank 4: not enough free space"
    gb = GUIDE_BANK * 0x4000
    assert len(set(d[gb:gb + 0x4000])) == 1, f"bank {GUIDE_BANK:02X} is not free"
    items = spots["items"]
    orig = [d[items + k] | d[items + k + 1] << 8 for k in range(0, 54, 2)]
    inc = [f"DEF {k} EQU ${v:04X}" for k, v in syms.items()]
    inc += [f"DEF {k} EQU ${facts.ram[k]:04X}" for k in ("wStringBuffer1", "wPokedexCaught")]
    inc += [f"DEF FarCall EQU $08", f"DEF SCGB_DIPLOMA EQU {SCGB_DIPLOMA}", f"DEF GUIDE_BANK EQU ${GUIDE_BANK:02X}",
            f"DEF BANK4_FREE EQU ${0x4000 + free4 - 0x10000:04X}",
            "MACRO ORIGINAL_START_MENU_ITEMS", "\tdw " + ", ".join(f"${v:04X}" for v in orig), "ENDM",
            "MACRO GUIDE_ITEM_STRING", db(enc("공략") + b"\x50"), "ENDM",
            "MACRO GUIDE_ITEM_DESC", db(enc("출현 전설\n목표 안내") + b"\x50"), "ENDM"]
    # 이 맵 출현 pages: banks that are empty (all zero) in this ROM, from the top; FarPlaceString in bank 0's zero run
    wild_banks = [b for b in range(len(d) // 0x4000 - 1, 0x10, -1) if b != GUIDE_BANK and not any(d[b * 0x4000:(b + 1) * 0x4000])]
    home = re.search(rb"\x00{24,}", bytes(d[0x150:0x4000]))
    assert home, "bank 0: no free bytes for FarPlaceString"
    home_free = 0x150 + home.start() + 2
    getfar = _one(d, "GetFarByte", "ea ?? ?? f0 ?? f5 fa ?? ?? d7 7e ea ?? ?? f1 d7 fa ?? ?? c9")
    inc += [f"DEF GetFarByte EQU ${getfar:04X}", f"DEF hROMBank EQU $FF{d[getfar + 4]:02X}", f"DEF HOME_FREE EQU ${home_free:04X}"]
    data, wild_data, used_banks, (nmaps, npages, trim_log), dex = build_data(facts, enc, wild_banks)
    r.log.append(f"guide: 이 맵 출현 trim: {sum(a for *_, a, b in trim_log)} -> {sum(b for *_, a, b in trim_log)} pages over {len(trim_log)} maps")
    r.log += [f"guide: 이 맵 출현 trim {g}:{n} {m}: {a} -> {b}" for g, n, m, a, b in trim_log]
    import kr_charset
    dec = kr_charset.decoder({**kr_charset.hangul(), **kr_charset.SYMBOLS}, kr_charset.single_bytes(HERE.parent))
    end = bytes([0x50])
    r.log += [f"guide dex {sp:3}: " + dec(raw + end)[0].replace("　", " ") for sp, raw in dex.items()]
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "kr_syms.inc").write_text("\n".join(inc) + "\n", encoding="utf-8")
        (t / "guide_data.inc").write_text(data, encoding="utf-8")
        (t / "wild_data.inc").write_text(wild_data, encoding="utf-8")
        (t / "guide.asm").write_text((HERE / "kr_guide" / "guide.asm").read_text(encoding="utf-8"), encoding="utf-8")
        res = subprocess.run(["docker", "run", "--rm", "-v", f"{t}:/w", "-w", "/w", "pokegold-build", "sh", "-c",
                              "rgbasm -o guide.o guide.asm && rgblink -m guide.map -n guide.sym -o guide.gbc guide.o"],
                             capture_output=True, encoding="utf-8")
        assert res.returncode == 0, res.stderr[-3000:]
        out = (t / "guide.gbc").read_bytes()
        sym = {l.split()[1]: int(l.split()[0].split(":")[1], 16) for l in (t / "guide.sym").read_text().splitlines()
               if l and not l.startswith(";")}
    b4 = out[free4:0x14000]
    b4 = b4[:len(b4.rstrip(b"\x00")) or 1]
    assert all(x == 0 for x in d[free4:free4 + len(b4)])
    d[free4:free4 + len(b4)] = b4
    code = out[gb:gb + 0x4000].rstrip(b"\x00")
    d[gb:gb + len(code)] = code
    hb = out[home_free:0x4000].rstrip(b"\x00")
    assert not any(d[home_free:home_free + len(hb)])
    d[home_free:home_free + len(hb)] = hb
    for b in used_banks:
        blk = out[b * 0x4000:(b + 1) * 0x4000].rstrip(b"\x00")
        d[b * 0x4000:b * 0x4000 + len(blk)] = blk
    r.log.append(f"guide: 이 맵 출현 {nmaps} maps, {npages} pages in banks {', '.join(f'{b:02X}' for b in used_banks)}, "
                 f"FarPlaceString 00:{home_free:04X} ({len(hb)} bytes)")
    r.log.append(f"guide: bank 04:{0x4000 + free4 - 0x10000:04X} {len(b4)} bytes (items + hooks), bank {GUIDE_BANK:02X} {len(code)} bytes "
                 f"— " + ", ".join(f"{k} {v:04X}" for k, v in {**syms, **facts.ram}.items()))
    lo_hi = lambda v: [v & 0xFF, v >> 8]
    r.put("guide: START menu item table", spots["items_ref"], d[spots["items_ref"]:spots["items_ref"] + 2], lo_hi(sym["GuideMenuItems"]))
    r.put("guide: after 가방", spots["pack_site"], [0x3E, 0x02, 0xCD, *lo_hi(syms["AppendMenuList"])], [0xCD, *lo_hi(sym["GuidePackHook"])])
    r.put("guide: 닫다 only below 8 items", spots["exit_site"], [0x3E, 0x06, 0xCD, *lo_hi(syms["AppendMenuList"])], [0xCD, *lo_hi(sym["GuideExitHook"])])

"""Guide menu ('공략') for the Korean Gold/Silver mod — called by tools/kr_patch.py after the other patches.

- Korean ROM addresses are found from code patterns (each must match once, or all matches must agree):
  the options screen (Textbox, PlaceString, palettes, joypad), the START menu (item table, list builder,
  FadeToMenu/CloseSubmenu like the trainer card item) and the wild code (wMapGroup/wMapNumber, wTimeOfDay).
- Texts are Korean, encoded with tools/kr_charset.py (the ROM's own text encoding); Pokémon names are
  copied from the ROM's name table, so they are exactly the game's names.
- The five text pages are line lists (GuideList) drawn by one scrolling screen — same shape as the 3rd-generation guide and Yellow GB
  (user 2026-12-21: 공략은 모든 판 같게가 기본). guide.asm describes the format; pack_guide_lists puts them into empty banks.
- 이 맵 출현: heading per method, 받는 곳 under 파도타기 and each rod, then species with levels and the live chance (a species not
  caught yet weighs 2, a caught one 1); caught species have a red mark. From the (already patched) wild tables of this ROM.
- 전설·환상: the legends met in map scripts with level and place, '사라짐' when the encounter flag is set but the species was not
  caught; the three roaming beasts with the place where they are now, '불탄 탑 사건 뒤' before EVENT_RELEASED_THE_BEASTS.
- 다음 목표: GOALS below in story order — the first one whose event flag / badge bit is not set is shown. The items and HMs the step
  needs are listed under it as 'HM03 파도타기-인주시티' (user 2026-12-21; which HM a step needs: cut trees, boulders, whirlpools and
  waterfalls in the maps' collision data and SPRITE_BOULDER objects).
- 도감 안내: the species not caught yet and, per species, every way to get it (tools/kr_guide_dex.py).
- 마을 소개: 필수 도구 first (kr_guide_data KEY_ITEMS), then the people of the landmark.
- '%' is not in this ROM's font: its glyph goes into an empty font code (PERCENT_CODE), so the text engine loads it like any letter.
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
import kr_guide_dex as X

HERE = Path(__file__).resolve().parent
GUIDE_BANK = 0x7D
SCGB_DIPLOMA = 8
NEXT = 0x59                         # line break of the Korean text engine (the START menu descriptions use it; $4E is not one)
COLS, BODY_LINES = 20, 7            # guide.asm: a text line and the body lines of a screen
GLYPHS = 128                        # Hangul tiles the text engine can show at once (WRAM bank 2 $D000-$D0FF, 2 bytes each — 7F:41CB)
PERCENT_CODE = 0x0B6D               # an empty code after the font's symbols
PERCENT_GLYPH = bytes(8) + bytes([0x62, 0x64, 0x08, 0x10, 0x26, 0x46, 0x00, 0x00])
LEGEND_ORDER = ["ARTICUNO", "ZAPDOS", "MOLTRES", "MEWTWO", "MEW", "CELEBI", "HO_OH", "LUGIA"]
# These encounters are inside a specific part of the landmark rather than outdoors.
LEGEND_PLACE_SUFFIX = {"ARTICUNO": "체육관", "MEWTWO": "가장 안쪽", "HO_OH": "꼭대기", "LUGIA": "지하"}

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
GOALS = [   # (condition, heading (HeartGold's for the same step; Gold/Silver-only steps use the place), what to do)
    (("event", "EVENT_GOT_A_POKEMON_FROM_ELM"), "첫 포켓몬", "연두마을 공박사의\n연구소에서 받자"),
    (("event", "EVENT_GOT_MYSTERY_EGG_FROM_MR_POKEMON"), "포켓몬 할아버지", "30번 도로 북쪽 끝 집에\n심부름을 가자"),
    (("event", "EVENT_GAVE_MYSTERY_EGG_TO_ELM"), "공박사 연구소", "받은 알을 연두마을\n공박사에게 가져가자"),
    (("johto", "ZEPHYRBADGE"), "도라지시티 체육관", "관장 비상을 이기자"),
    (("event", "EVENT_CLEARED_SLOWPOKE_WELL"), "야돈의 우물", "고동마을 야돈 우물의\n로켓단을 쫓아내자"),
    (("johto", "HIVEBADGE"), "고동마을 체육관", "관장 호일을 이기자"),
    (("event", "EVENT_GOT_HM01_CUT"), "너도밤나무 숲", "파오리를 찾아 주고\n풀베기를 받자"),
    (("johto", "PLAINBADGE"), "금빛시티 체육관", "관장 꼭두를 이기자\nHM01 풀베기-너도밤나무 숲"),
    (("event", "EVENT_FOUGHT_SUDOWOODO"), "36번 도로", "금빛시티 꽃집에서\n꼬부기 물뿌리개를 받아\n36번 도로의 나무에\n뿌리자"),
    (("event", "EVENT_RELEASED_THE_BEASTS"), "불탄 탑", "인주시티 불탄 탑\n지하에 가 보자"),
    (("johto", "FOGBADGE"), "인주시티 체육관", "관장 유빈을 이기자"),
    (("event", "EVENT_GOT_HM03_SURF"), "파도타기", "인주시티 전통 무용수\n다섯을 모두 이기고\n파도타기를 받자"),
    (("johto", "STORMBADGE"), "진청시티 체육관", "41번 도로 바다를 건너\n관장 사도를 이기자\nHM03 파도타기-인주시티\nHM04 괴력-담청시티"),
    (("event", "EVENT_JASMINE_RETURNED_TO_GYM"), "등대의 아픈 전룡", "진청시티 약국에서\n비전 신약을 받아\n담청등대 꼭대기의\n규리에게 주자"),
    (("johto", "MINERALBADGE"), "담청시티 체육관", "관장 규리를 이기자"),
    (("event", "EVENT_CLEARED_ROCKET_HIDEOUT"), "황토마을 아지트", "분노의 호수에서 목호를\n만나고 황토마을 로켓단\n아지트를 무찌르자\nHM03 파도타기-인주시티"),
    (("johto", "GLACIERBADGE"), "황토마을 체육관", "관장 류옹을 이기자"),
    (("event", "EVENT_CLEARED_RADIO_TOWER"), "금빛시티 라디오타워", "로켓단을 쫓아내자\n지하의 열쇠-타워 5층\n카드키-금빛 지하창고"),
    (("johto", "RISINGBADGE"), "검은먹시티 체육관", "관장 이향을 이기고\n용의 굴 시험을 마치자\nHM04 괴력-담청시티\nHM06 바다 회오리-황토마을"),
    (("event", "EVENT_BEAT_ELITE_FOUR"), "포켓몬리그", "연두마을 동쪽 27번 도로로\n가서 석영고원 사천왕과\n챔피언을 이기자\nHM03 파도타기-인주시티\nHM07 폭포오르기-얼음샛길"),
    (("event", "EVENT_GOT_SS_TICKET_FROM_ELM"), "승선 티켓", "연두마을 공박사에게 받자\n(웅취는 전화로 가방에\n들어온다)"),
    (("kanto", "THUNDERBADGE"), "갈색시티 체육관", "담청시티 항구에서\n쾌속선을 타고\n관장 마티스를 이기자\n승선 티켓-공박사 연구소\nHM01 풀베기-너도밤나무 숲"),
    (("event", "EVENT_RETURNED_MACHINE_PART"), "발전소", "발전소에 가 보고 잃어버린\n기계부품을 찾아 주자\n기계부품-블루시티 체육관\nHM03 파도타기-인주시티"),
    (("kanto", "MARSHBADGE"), "노랑시티 체육관", "관장 초련을 이기자"),
    (("kanto", "RAINBOWBADGE"), "무지개시티 체육관", "관장 민화를 이기자\nHM01 풀베기-너도밤나무 숲"),
    (("kanto", "SOULBADGE"), "연분홍시티 체육관", "관장 도희를 이기자"),
    (("kanto", "CASCADEBADGE"), "블루시티 체육관", "관장 이슬을 이기자"),
    (("kanto", "BOULDERBADGE"), "회색시티 체육관", "관장 웅을 이기자"),
    (("kanto", "VOLCANOBADGE"), "쌍둥이섬 체육관", "관장 강연을 이기자\nHM03 파도타기-인주시티"),
    (("kanto", "EARTHBADGE"), "상록시티 체육관", "관장 그린을 이기자"),
    (("event", "EVENT_RED_IN_MT_SILVER"), "은빛 산", "28번 도로 끝 은빛 산\n꼭대기의 레드를 이기자\nHM05 플래시-모다피의 탑"),
]
GOAL_DONE = ("모든 목표를 마쳤다!", "전설·환상 쪽과\n도감 안내 쪽을 보자")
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
    # the scrolling pages: held directions, the attribute map, the glyph cache's 'free what is not on the screen', the palette
    # buffer in WRAM bank 0 (ClearPalettes fills wBGPals2 = wBGPals1 + $80), and the sound call
    # WaitBGMap sends no palettes; this one sends tiles and attributes together (home/tilemap.asm CGBOnly_CopyTilemapAtOnce)
    s["CopyTilemapAtOnce"] = _one(d, "CGBOnly_CopyTilemapAtOnce", "f0 ?? a7 28 b5 3b e5 f5 e5 f8 06 36 7f 2b 36 ?? 2b 36 ?? e1 f1 cd")
    s["hJoyLast"] = s["hJoyPressed"] + 2
    o = _one(d, "JoyTextDelay", "cd ?? ?? f0 ?? a7 f0 ?? 28 02 f0 ?? e0 ?? f0 ?? a7 28 06 3e 0f")
    assert d[o + 7] == s["hJoyPressed"] & 0xFF and d[o + 13] == s["hJoyLast"] & 0xFF, "hJoyLast"
    o = _one(d, "glyph attribute", "01 ?? ?? 09 cb de 01 ec ff 09 cb de")
    s["wAttrmap"] = s["wTilemap"] + _ops(d, o, 1)[0]
    s["FreeOldGlyphs"] = _one(d, "FreeOldGlyphs", "3b e5 f5 e5 f8 06 36 7f 2b 36 41 2b 36 80 e1 f1 cd ?? ?? 33 33 33 c9")
    o = _one(d, "ClearPalettes", "af e0 47 e0 48 e0 49 c9 21 ?? ?? 01 80 00 3e ff")
    s["wBGPals1"] = _ops(d, o, 9)[0] - 0x80
    s["PlaySFX"] = _one(d, "PlaySFX", "e5 d5 c5 f5 cd ?? ?? 30 ?? fa ?? ?? bb 38")
    s["GetWeekday"] = _one(d, "GetWeekday", "fa ?? ?? d6 07 30 fc c6 07 c9")
    return s, {"items": items, "items_ref": ref[0], "pack_site": pack, "exit_site": tail + 5}


def charmap(rom_bytes):
    import kr_charset
    double = kr_charset.hangul()
    double.update(kr_charset.SYMBOLS)
    double["%"] = PERCENT_CODE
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


def wild_tables_lv(d, start):
    """Johto grass, water, Kanto grass, water: [(group, num, [(level, species)] morn, day, nite)], [(group, num, [(level, species)])]"""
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


def db(b):
    return "\tdb " + ", ".join(f"${x:02X}" for x in b)


def width(raw):
    w, k = 0, 0
    while k < len(raw):
        k += 2 if 1 <= raw[k] <= 0x0B else 1
        w += 1
    return w


def check_width(name, raw, cols=COLS):
    assert NEXT not in raw and width(raw) <= cols, f"{name}: {width(raw)} columns"


class Facts:
    """everything the pages need, from the source, the English build and this Korean ROM"""

    def __init__(self, d, wild_start, en_rom, en_sym, repo):
        self.repo, self.d = Path(repo), d
        self.en = Path(en_rom).read_bytes()
        self.sym = D.en_symbols(en_sym)
        self.version = "SILVER" if b"SLV" in self.en[0x134:0x144] else "GOLD"
        self.ram = {k: D.find_ram(self.en, bytes(d), self.sym[k][1]) for k in RAM}
        self.species = D.species_names(self.repo)
        self.maps = D.map_table(self.repo)
        self.trees = D.tree_maps(self.repo, d, self.maps)
        names = set(self.species) | {lm for _, _, lm, _ in self.maps.values()} | {f for *_, f in self.maps.values()}
        names |= {c for (k, c), *_ in GOALS} | {"EVENT_RELEASED_THE_BEASTS", "NUM_LANDMARKS", "LANDMARK_PALLET_TOWN", "LANDMARK_SILVER_CAVE"}
        self.legends = D.legends(self.repo, LEGEND_ORDER)
        names |= {f for *_, f in self.legends}
        self.towns = D.town_npcs(self.repo)
        names |= {r["a"] for r in self.towns if r["kind"] == "item"}
        self.keys = D.key_items(self.repo, self.version)
        names |= {item for item, *_ in self.keys if item}
        self.C = D.consts(self.repo, names)
        self.place = D.landmark_names(self.en, self.sym, d, self.C["NUM_LANDMARKS"])
        self.landmark_of = {(g, n): self.C[lm] for g, n, lm, _ in self.maps.values()}
        self.fishgroup_of = {(g, n): self.C[f] for g, n, _, f in self.maps.values()}
        self.grass_lv, self.water_lv = wild_tables_lv(d, wild_start)

    def flag(self, kind, name):
        """(RAM address, mask) of an event flag or a badge"""
        if kind == "event":
            n = self.C[name]
            return self.ram["wEventFlags"] + n // 8, 1 << (n % 8)
        n = self.C[name] - (self.C["BOULDERBADGE"] if kind == "kanto" else 0)
        return self.ram["wJohtoBadges" if kind == "johto" else "wKantoBadges"], 1 << n


WALK_LABEL = {"ROUTE": "풀숲", "TOWN": "풀숲", "CAVE": "동굴", "DUNGEON": "동굴"}   # other maps (towers, ruins): 건물 안
TIMES = ("아침", "낮", "밤")


def map_environments(repo):
    """{MapName: ENVIRONMENT} (data/maps/maps.asm third field)"""
    text = (Path(repo) / "data/maps/maps.asm").read_text(encoding="utf-8")
    return {m.group(1): m.group(2) for m in re.finditer(r"^\s+map (\w+), \w+, (\w+),", text, re.M)}


def fish_rods(repo):
    """({fishgroup 1-based: [old, good, super]}, [time groups (day SPECIES, level, nite SPECIES, level)]) — each rod a list of
    (SPECIES or ('time', n), level). The table's percentages are left out: the game weighs species (kr_patch patch_even_fish_tree)"""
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
        m = re.match(r"\s*db\s+\d+ percent(?: \+ 1)?,\s*(?:time_group (\d+)|(\w+),\s*(\d+))", line)
        if m and cur is not None:
            cur.append((("time", int(m.group(1))) if m.group(1) else m.group(2), int(m.group(3) or 0)))
    out = {}
    for k, labels in enumerate(table, 1):
        rods = []
        for lb in labels:
            rods.append(blocks[lb])
        out[k] = rods
    return out, times


def wild_sections(f, g, n, env, fish, ftimes, trim=True):
    """[(label, [(species, min level, max level, full candidates)])] in screen order. The chance is not here: it depends on
    what is caught (guide.asm LineRate) and needs the full candidates even when lines are trimmed.

    trim: identical time lists share a label (아침·낮), a species in every time of day appears under the first time only,
    and a species found with all three rods appears under the old rod only. Rod labels remain separate even when empty.
    So a species on the 아침 lines may also be out at 낮·밤 — the user's choice. trim=False gives the full lists (guide_pages
    checks that no species is lost)"""
    sid = {s: i + 1 for i, s in enumerate(f.species)}
    grass = {(a, b): (m, dy, nt) for a, b, m, dy, nt in f.grass_lv}
    water = {(a, b): sl for a, b, sl in f.water_lv}
    out = []

    def even(slots):
        """one row per species, each with the full candidate set"""
        rows = {}
        for lv, sp in slots:
            if sp:
                lo, hi = rows.get(sp, (lv, lv))
                rows[sp] = (min(lo, lv), max(hi, lv))
        candidates = tuple(rows)
        return [(sp, lo, hi, candidates) for sp, (lo, hi) in rows.items()]

    def groups_of(names, lists):
        """[[names], list] — equal lists joined (trim: any two, else neighbours only); trim: a species of every group stays in the first"""
        groups = []
        for nm, rows in zip(names, lists):
            same = [q for q in (groups if trim else groups[-1:]) if q[1] == rows]
            if same:
                same[0][0].append(nm)
            else:
                groups.append([[nm], rows])
        return groups

    def by_time(label, names, lists):
        """sections of one method over times of day; all equal -> just the label"""
        groups = groups_of(names, lists)
        if len(groups) == 1:
            return [(label, groups[0][1])]
        if trim:
            common = set.intersection(*({r[0] for r in rows} for _, rows in groups))
            for q in groups[1:]:
                q[1] = [r for r in q[1] if r[0] not in common]
        return [(f"{label} {'·'.join(ts)}", rows) for ts, rows in groups if rows]
    if (g, n) in grass:
        out += by_time(WALK_LABEL.get(env, "건물 안"), TIMES, [even(t) for t in grass[(g, n)]])
    if (g, n) in water:
        out.append(("파도타기", even(water[(g, n)])))
        rods = []
        for rod in fish.get(f.fishgroup_of.get((g, n)), ()):
            day, nite = [], []
            for what, lv in rod:
                if isinstance(what, tuple):
                    ds, dl, ns, nl = ftimes[what[1]]
                    day.append((dl, sid[ds]))
                    nite.append((nl, sid[ns]))
                else:
                    day.append((lv, sid[what]))
                    nite.append((lv, sid[what]))
            # every distinct species of the rod (time groups resolved) has the same chance — kr_patch patch_even_fish_tree,
            # user report 2026-11-24
            rods.append((even(day), even(nite)))
        common = (set.intersection(*({r[0] for rows in dn for r in rows} for dn in rods))
                  if trim and len(rods) == 3 else set())
        for index, (rod, (day, night)) in enumerate(zip(("낡은", "좋은", "대단한"), rods)):
            if index:
                day = [r for r in day if r[0] not in common]
                night = [r for r in night if r[0] not in common]
            label = rod + "낚싯대"
            out.extend(by_time(label, ("아침·낮", "밤"), [day, night]) if day or night else [(label, [])])
    return [(label, rows) for label, rows in out if rows or (trim and rod_names(label))]


# where the thing that a method needs is given: method -> (item, text). The text is checked against KEY_ITEMS' map (check_method_places)
METHOD_PLACE = {"파도타기": ("HM_SURF", "인주시티 전통 무용장"), "낡은": ("OLD_ROD", "32번 도로 포켓몬센터"),
                "좋은": ("GOOD_ROD", "담청시티 서쪽 집"), "대단한": ("SUPER_ROD", "12번 도로 집")}


def rod_names(label):
    """['낡은'] of '낡은낚싯대 밤', [] of any other label"""
    return [r for r in ("낡은", "좋은", "대단한") if label.startswith(r + "낚싯대")]


def check_method_places(f, enc):
    for item, text in METHOD_PLACE.values():
        m, where = D.KEY_ITEMS[item]
        g, n, _, _ = f.maps[m]
        squeeze = lambda raw: raw.replace(b"\x7f", b"")
        assert squeeze(enc(text)).startswith(squeeze(f.place[f.landmark_of[(g, n)]])), text
        assert where.endswith(text.split(" ")[-1]), text


def method_note(label, enc):
    """the 받는 곳 line under a method heading ([] for methods that need nothing)"""
    methods = ["파도타기"] if label.startswith("파도타기") else rod_names(label)
    return [enc("받는 곳: " + METHOD_PLACE[m][1]) for m in methods]


class GuideList:
    """One page: a title and lines. A line is (kind, text, …):
    ("text" | "head" | "note", raw), ("mon" | "place", raw, species, candidates), ("legend", raw, flag address, mask, species),
    ("roam", raw, roam struct, species), ("progress", raw). repeat: 이 맵 출현 (a method's heading is drawn again on top)"""
    KINDS = {"text": 0, "head": 1, "note": 2, "mon": 3, "place": 4, "legend": 5, "roam": 6, "progress": 7}

    def __init__(self, title, lines, repeat=False, caught=False):
        self.title, self.lines, self.repeat, self.caught = title, lines, repeat, caught
        assert 1 <= len(lines) <= 255
        self.positions = next(p for p in range(len(lines)) if len(lines) - p + len(self.repeated(p)) <= BODY_LINES) + 1
        for line in lines:
            limit = {"mon": COLS - 6, "place": COLS - 6, "legend": COLS - 4}.get(line[0], COLS)
            check_width(line[0], line[1], limit)
        check_width("title", title, COLS - 11 if caught else COLS - (len(f"{self.positions}") * 2 + 2 if self.positions > 1 else 0))

    def repeated(self, top):
        """indices of the lines drawn again above line `top` (guide.asm RepeatHeading)"""
        if not self.repeat or self.lines[top][0] == "head":
            return []
        h = max(k for k in range(top) if self.lines[k][0] == "head")
        return [h] + ([h + 1] if h + 1 < top and self.lines[h + 1][0] == "note" else [])

    def screen(self, top):
        """indices of the lines on the screen at position `top`"""
        return (self.repeated(top) + list(range(top, len(self.lines))))[:BODY_LINES]

    def key(self):
        return self.title, tuple(self.lines), self.repeat, self.caught


def glyphs(raw):
    """the two-byte letters of a text"""
    out, k = set(), 0
    while k < len(raw):
        if 1 <= raw[k] <= 0x0B:
            out.add(raw[k] << 8 | raw[k + 1])
            k += 1
        k += 1
    return out


def check_glyphs(name, page, extra):
    """every screen of the list fits the glyph cache; extra: {line kind: letters the code adds}. Returns the largest count"""
    worst = 0
    for top in range(page.positions):
        seen = glyphs(page.title) | extra["help"]
        for k in page.screen(top):
            seen |= glyphs(page.lines[k][1]) | extra.get(page.lines[k][0], set())
        worst = max(worst, len(seen))
    assert worst <= GLYPHS, f"{name}: {worst} letters on one screen"
    return worst


def wild_list(sections, place, names, enc, single):
    """이 맵 출현 of one map; every species keeps its full probability candidates."""
    asc = lambda t: bytes(single[c] for c in t)
    title = place + b"\x7f" + enc("출현")
    lines = []
    for label, rows in sections:
        lines.append(("head", enc(label)))
        lines += [("note", raw) for raw in method_note(label, enc)]
        for sp, lo, hi, candidates in rows:
            assert 1 <= len(candidates) <= 8 and sp in candidates
            raw = names[sp][0] + b"\x7f" * (6 - names[sp][1]) + asc("Lv" + (f"{lo}" if lo == hi else f"{lo}-{hi}"))
            lines.append(("mon", raw, sp, candidates))
    if not lines:
        lines = [("text", enc(t)) for t in ("이 맵에는 야생 포켓몬이", "나오지 않는다.")]
    return GuideList(title, lines, repeat=bool(sections))


# 마을 소개(사용자 지시 2026-11-24): 지금 맵의 지역(랜드마크)에 있는 쓸모 있는 NPC(kr_guide_data.town_npcs) — 사람마다 두 줄(무엇 / 자리).
# 이름은 이 ROM의 표(종 mon_names·도구 item_names), 관장·사천왕은 한국어판 이름(공략 다음 목표와 같은 표기)
TOWN_TRAINERS = {"FALKNER": "비상", "BUGSY": "호일", "WHITNEY": "꼭두", "MORTY": "유빈", "CHUCK": "사도", "JASMINE": "규리",
                 "PRYCE": "류옹", "CLAIR": "이향", "BROCK": "웅", "MISTY": "이슬", "LT_SURGE": "마티스", "ERIKA": "민화",
                 "JANINE": "도희", "SABRINA": "초련", "BLAINE": "강연", "BLUE": "그린", "WILL": "일목", "KOGA": "독수",
                 "BRUNO": "시바", "KAREN": "카렌", "CHAMPION": "목호"}
TOWN_LABEL = {"mart": "상점", "leader": "관장 ", "elite": "사천왕 ", "champion": "챔피언 ", "namerater": "이름 평가",
              "daycare": "키우미집", "deleter": "기술 삭제", "kurt": "볼 만들기", "haircut": "이발(친밀도)", "egg": "알 선물"}

# 진화 도구 점원(kr_patch.patch_evo_mart): 맵 → 점원 자리. 금빛시티 3층은 점원이 하나라 상점 줄을 바꾸고, 무지개시티 5층은 왼쪽이 영양제라 한 줄 더한다
EVO_MART = {"GoldenrodDeptStore3F": None, "CeladonDeptStore5F": "백화점 5층 오른쪽 점원"}


def item_names(d):
    """item id -> raw name (the NamesPointers item entry — kr_patch patch_ungchwi moves the table)"""
    b, a = d[0x35CC], d[0x35CD] | d[0x35CE] << 8
    o, out = b * 0x4000 + a - 0x4000, {}
    for i in range(1, 256):
        j = d.index(0x50, o)
        out[i] = bytes(d[o:j])
        o = j + 1
    return out


def town_rows(f, names, enc, single):
    """Build each landmark's ordered (line kind, description, location) rows."""
    sid = {s: i + 1 for i, s in enumerate(f.species)}
    items = item_names(f.d)
    sp = lambda s: names[sid[s]][0]
    asc = lambda t: bytes(single[c] for c in t)
    by_lm = {}
    for item, name, m, where in f.keys:          # 필수 도구 first
        what = enc("필수: ") + (enc(name) if name else items[f.C[item]])
        if item in D.KEY_MOVES:
            what += b"\x7f" + enc(D.KEY_MOVES[item])
        by_lm.setdefault(f.landmark_of[f.maps[m][:2]], []).append(("head", what, enc("  " + where)))
    key_names = {item for item, *_ in f.keys}
    for r in f.towns:
        if r["kind"] == "item" and r["a"] in key_names:
            continue
        if r["map"] not in f.maps:
            continue
        g, n, _, _ = f.maps[r["map"]]
        k, a, b = r["kind"], r["a"], r["b"]
        if r["map"] == "GoldenrodGameCorner" and a == X.PRIZES[f.version]:
            continue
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
        if k == "mart" and r["map"] in EVO_MART:
            at = EVO_MART[r["map"]]
            rows = by_lm.setdefault(f.landmark_of[(g, n)], [])
            rows += [("text", what, where)] if at else []
            rows.append(("text", enc("상점 진화 도구"), enc("  " + at) if at else where))
            continue
        by_lm.setdefault(f.landmark_of[(g, n)], []).append(("text", what, where))
    return {lm: list(dict.fromkeys(rows)) for lm, rows in by_lm.items()}


def town_list(f, lm, rows, enc):
    lines = [x for kind, what, where in rows for x in ((kind, what), ("note", where))]
    return GuideList(f.place[lm] + b"\x7f" + enc("소개"), lines or [("text", enc(t)) for t in ("이곳에는 소개할", "사람이 없다.")])


def goal_lists(enc, asc):
    """a list per goal, then the 'all done' one"""
    tail = [("head", enc("지금까지")), ("progress", enc(" 배지   ") + asc("/16") + enc(" · 도감"))]
    return [GuideList(enc("다음 목표"), [("head", enc(head))] + [("text", enc(" " + t)) for t in text.split("\n")] + tail)
            for head, text in [(h, t) for _, h, t in GOALS] + [GOAL_DONE]]


def legend_places(f, enc):
    """{species id: [note lines]} — where a fixed legend is; '엔딩 후' for the places beyond the Elite Four (관동·은빛 산)"""
    sid = {s: i + 1 for i, s in enumerate(f.species)}
    out = {}
    for sp, mname, _ in f.legends:
        lm = f.landmark_of[f.maps[mname][:2]]
        place = enc("  ") + f.place[lm] + (enc(" " + LEGEND_PLACE_SUFFIX[sp]) if sp in LEGEND_PLACE_SUFFIX else b"")
        if lm >= f.C["LANDMARK_PALLET_TOWN"] or lm == f.C["LANDMARK_SILVER_CAVE"]:
            place += enc(" 엔딩 후")
        out[sid[sp]] = [("note", place)] + [("note", enc("  " + note)) for note in LEGEND_NOTES.get((f.version, sp), ())]
    return out


def legend_list(f, names, enc, asc):
    sid = {s: i + 1 for i, s in enumerate(f.species)}
    levels, places = D.legend_levels(f.repo, f.legends, f.version), legend_places(f, enc)
    lines = []
    for sp, _, flag in f.legends:
        lines.append(("legend", names[sid[sp]][0] + b"\x7f" + asc(f"Lv{levels[sp]}"), *f.flag("event", flag), sid[sp]))
        lines += places[sid[sp]]
    for k, sp in enumerate(D.ROAMERS):
        struct = f.ram["wRoamMon1MapGroup"] - 2 + ROAM_STRUCT * k
        lines.append(("legend", names[sid[sp]][0] + b"\x7f" + asc("Lv40"), struct, 0, sid[sp]))   # InitRoamMons: 40; mask 0 = never '사라짐' here
        lines.append(("roam", enc("  배회"), struct, sid[sp]))
    return GuideList(enc("전설·환상 잡음"), lines, caught=True)


def pack_guide_lists(blocks, banks):
    """rgbasm source of the lists [(label, GuideList)]: a list and everything it points at in one bank, equal lines and candidate
    lists once per bank -> (text, used banks)"""
    out, used_banks, used, known = [], [], 0x4000, {}
    for label, page in blocks:
        def records():
            """[(key, bytes with b'' where the candidates' address goes, candidates)]"""
            rows = [(None, page.title + b"\x50", None)]
            for line in page.lines:
                kind, raw = line[0], line[1] + b"\x50"
                head = bytes([GuideList.KINDS[kind]])
                if kind in ("mon", "place"):
                    rows.append((head + bytes([line[2]]), raw, bytes([len(line[3]), *line[3]])))
                elif kind in ("legend", "roam"):
                    rows.append((None, head + bytes([line[2] & 0xFF, line[2] >> 8, *line[3:]]) + raw, None))
                else:
                    rows.append((None, head + raw, None))
            return rows
        rows = records()

        def size():
            new = {}
            for r in rows:
                if r not in known:
                    new[r] = len(r[1]) + (0 if r[2] is None else len(r[0]) + 2)
                if r[2] is not None and r[2] not in known:
                    new[r[2]] = len(r[2])
            return 5 + 2 * len(page.lines) + sum(new.values())
        if used + size() > 0x4000:
            assert len(used_banks) < len(banks), "공략 자료: not enough empty banks"
            used_banks.append(banks[len(used_banks)])
            out.append(f'SECTION "KRWild{len(used_banks)}", ROMX[$4000], BANK[${used_banks[-1]:02X}]')
            used, known = 0, {}
        assert size() <= 0x4000, f"{label}: list exceeds a bank"
        used += size()
        refs, new = [], []
        for r in rows:
            if r[2] is not None and r[2] not in known:
                known[r[2]] = f"KRCand{len(used_banks)}_{len(known)}"
                new.append(f"{known[r[2]]}:\n{db(r[2])}")
            if r not in known:
                known[r] = f"KRLine{len(used_banks)}_{len(known)}"
                new.append(f"{known[r]}:\n" + (db(r[1]) if r[2] is None else f"{db(r[0])}\n\tdw {known[r[2]]}\n{db(r[1])}"))
            refs.append(known[r])
        out.append(f"{label}:\n\tdb {page.repeat | page.caught << 1}, {page.positions}, {len(page.lines)}")
        out.extend("\tdw " + ", ".join(refs[k:k + 12]) for k in range(0, len(refs), 12))
        out.extend(new)
    return "\n".join(out) + "\n", used_banks


def map_sections(f, trim):
    """{(group, number): wild_sections} of the maps with wild Pokémon"""
    env, name_of = map_environments(f.repo), {(g, n): m for m, (g, n, _, _) in f.maps.items()}
    fish, ftimes = fish_rods(f.repo)
    maps = dict.fromkeys([(g, n) for g, n, *_ in f.grass_lv] + [(g, n) for g, n, _ in f.water_lv])
    return {(g, n): wild_sections(f, g, n, env.get(name_of.get((g, n)), ""), fish, ftimes, trim) for g, n in maps}


def guide_pages(f, enc):
    """everything the guide shows -> dict(wild={map: GuideList}, town={landmark: GuideList}, goal=[…], legend, dex={species: GuideList},
    dex_rows={species: raw}, dex_all) — the build packs these and the emulator tests compare the screens with them"""
    import kr_charset
    single = kr_charset.single_bytes(HERE.parent)
    asc = lambda t: bytes(single[c] for c in t)
    names, items = mon_names(f.d), item_names(f.d)
    check_method_places(f, enc)
    name_of = {(g, n): m for m, (g, n, _, _) in f.maps.items()}
    assert len(name_of) == len(f.maps), "duplicate map id in guide index"
    full, trimmed = map_sections(f, False), map_sections(f, True)
    for m, sections in trimmed.items():
        # trimming may move a species to an earlier section but never lose one, and never invent a line
        assert {r[0] for _, rows in full[m] for r in rows} == {r[0] for _, rows in sections for r in rows}, m
        assert all(r in [x for _, rs in full[m] for x in rs] for _, rows in sections for r in rows), m
    wild = {(g, n): wild_list(trimmed.get((g, n), ()), f.place[f.landmark_of[(g, n)]], names, enc, single) for g, n in name_of}
    rows = town_rows(f, names, enc, single)
    town = {lm: town_list(f, lm, rows.get(lm, ()), enc) for lm in sorted(set(f.landmark_of.values()))}
    places, details = X.build(f, names, enc, asc, items, f.version, full, name_of, lambda label: method_note(label, enc), legend_places(f, enc))
    number = lambda sp: asc(f"No.{sp:03}") + b"\x7f"
    return dict(wild=wild, town=town, goal=goal_lists(enc, asc), legend=legend_list(f, names, enc, asc),
                dex={sp: GuideList(number(sp) + names[sp][0], details[sp]) for sp in details},
                dex_rows={sp: number(sp) + names[sp][0] + b"\x7f" * (6 - names[sp][1]) + places[sp] for sp in places},
                dex_all=GuideList(enc("도감 안내 못 잡음"), [("text", enc("모두 잡았다!"))]))


HELP = {"TxtHelpScroll": "위아래 키: 움직이기 A·B: 닫기", "TxtHelpClose": "A·B: 닫기", "TxtHelpDex": "A: 보기 B: 닫기"}


def build_data(f, enc, wild_banks):
    pages = guide_pages(f, enc)
    blocks, label_of = [], {}

    def add(page):
        """label of the list; equal lists (cave floors with the same table, maps without wild Pokémon) share one"""
        if page.key() not in label_of:
            label_of[page.key()] = f"GuideList{len(label_of)}"
            blocks.append((label_of[page.key()], page))
        return label_of[page.key()]
    ref = lambda page: f"\tdb BANK({add(page)})\n\tdw {add(page)}"
    at = lambda g, n, page: f"\tdb ${g:02X}, ${n:02X}, BANK({add(page)})\n\tdw {add(page)}"
    lines = ["WildIndex:"] + [at(g, n, page) for (g, n), page in sorted(pages["wild"].items())] + ["\tdb $FF"]
    lines += ["TownIndex:"] + [at(g, n, pages["town"][lm]) for (g, n), lm in sorted(f.landmark_of.items())] + ["\tdb $FF"]
    lines += ["LegendList:", ref(pages["legend"]), "DexAllList:", ref(pages["dex_all"])]
    legends = [line[4] for line in pages["legend"].lines if line[0] == "legend"]
    lines.append("LegendSpecies:\n" + db(bytes(legends + [0])))
    lines.append("GoalTable:")
    for ((kind, name), _, _), page in zip(GOALS, pages["goal"]):
        addr, mask = f.flag(kind, name)
        lines.append(f"\tdw ${addr:04X}\n\tdb ${mask:02X}\n{ref(page)}")
    lines.append(f"\tdw 0\n{ref(pages['goal'][-1])}")
    lines.append("DexIndex:")
    lines += [ref(pages["dex"][sp]) for sp in range(1, 252)]
    # where a roaming beast is now: the place name of every map with grass (roaming maps are routes with grass)
    lines.append("RoamPlaces:")
    roam_maps = sorted({(g, n) for g, n, *_ in f.grass_lv})
    roam_lm = sorted({f.landmark_of[m] for m in roam_maps})
    lines += [f"\tdb ${g:02X}, ${n:02X}, 0\n\tdw RoamPlace{f.landmark_of[(g, n)]}" for g, n in roam_maps] + ["\tdb $FF"]
    lines += [f"RoamPlace{lm}:\n{db(f.place[lm] + bytes([0x50]))}" for lm in roam_lm]
    for lm in roam_lm:
        check_width("roam place", f.place[lm], COLS - 9)
    texts = {
        "TxtGuideTitle": "공략",
        "TxtMenuItems": "이 맵 출현\n전설·환상\n다음 목표\n도감 안내\n마을 소개\n시간·요일",
        "TxtTimeTitle": "시간·요일",
        "TxtTimeNow": "지금",
        "TxtTimeItems": "아침으로\n낮으로\n밤으로\n다음 요일로",
        "TxtDay0": "일요일",
        "TxtDay1": "월요일",
        "TxtDay2": "화요일",
        "TxtDay3": "수요일",
        "TxtDay4": "목요일",
        "TxtDay5": "금요일",
        "TxtDay6": "토요일",
        **HELP,
        "TxtPercent": "%",
        "TxtDexTitle": "도감 안내 못 잡음",
        "TxtGone": "사라짐",
        "TxtGoneRoam": " 사라짐",
        "TxtNotYet": " 불탄 탑 사건 뒤",
        "TxtRoaming": " 배회",
        "TxtRoamNow": " 배회: 지금",
    }
    # letters on one screen: what the code adds to the lists' own text
    extra = {"help": glyphs(enc(HELP["TxtHelpScroll"])), "mon": glyphs(enc("%")), "place": glyphs(enc("%")), "legend": glyphs(enc("사라짐"))}
    worst = {}
    for label, page in blocks:
        n = check_glyphs(label, page, extra)
        kind = "roam" if page is pages["legend"] else "list"
        worst[kind] = max(worst.get(kind, 0), n)
    rows = pages["dex_rows"]
    for sp, raw in rows.items():
        check_width(f"dex row {sp}", raw, COLS - 1)
    base = glyphs(enc("도감 안내 못 잡음")) | glyphs(enc(HELP["TxtHelpDex"]))
    worst["dex rows"] = max(len(base.union(*(glyphs(rows[sp + k]) for k in range(BODY_LINES)))) for sp in range(1, 252 - BODY_LINES + 1))
    released = f.flag("event", "EVENT_RELEASED_THE_BEASTS")
    out = ["DEF NUM_PAGES EQU 6", f"DEF NUM_LEGENDS EQU {len(legends)}",
           f"DEF RELEASED_ADDR EQU ${released[0]:04X}", f"DEF RELEASED_MASK EQU ${released[1]:02X}"]
    out += [f"{k}:\n{db(enc(v) + bytes([0x50]))}" for k, v in texts.items()]
    data, used_banks = pack_guide_lists(blocks, wild_banks[1:])
    data += (f'SECTION "KRDexRows", ROMX[$4000], BANK[${wild_banks[0]:02X}]\nDexRows:\n'
             + "\n".join(f"\tdw DexRow{sp}" for sp in rows) + "\n"
             + "\n".join(f"DexRow{sp}:\n{db(raw + bytes([0x50]))}" for sp, raw in rows.items()) + "\n")
    return "\n".join(out + lines) + "\n", data, wild_banks[:1] + used_banks, pages, worst


def check_font_reload(d, close):
    # CloseSubmenu calls ReloadTilesetAndPalettes, whose two font wrappers reload
    # the standard and extra font tiles before restoring the field. Check the
    # Korean call sequence too; the English source alone is not evidence for it.
    assert d[close + 3] == 0xCD, "CloseSubmenu: missing tileset reload"
    reload = d[close + 4] | d[close + 5] << 8
    assert d[reload + 12] == d[reload + 15] == 0xCD, "font reload calls missing"
    fonts = [d[reload + offset + 1] | d[reload + offset + 2] << 8 for offset in (12, 15)]
    for addr in fonts:
        assert bytes(d[addr:addr + 3]) == b"\x3e\x3e\x21" and bytes(d[addr + 5:addr + 7]) == b"\xcf\xc9", "font reload wrapper changed"


def patch_guide(r, wild_start, en_rom, en_sym, repo):
    import kr_charset
    d = r.d
    syms, spots = find_symbols(d)
    check_font_reload(d, syms["CloseSubmenu"])
    enc = charmap(d)
    facts = Facts(d, wild_start, en_rom, en_sym, repo)
    levels = D.legend_levels(facts.repo, facts.legends, facts.version)
    r.log.append("guide: legend levels " + ", ".join(f"{sp}={levels[sp]}" for sp in LEGEND_ORDER))
    for k in ("wMapGroup", "wTimeOfDay"):
        assert facts.ram[k] == syms[k], f"{k}: {facts.ram[k]:04X} != {syms[k]:04X}"
    assert syms["wStringBuffer2"] - facts.ram["wStringBuffer1"] >= 19, "guide scratch: wStringBuffer1"
    font = kr_charset.FONT + 16 * PERCENT_CODE
    assert not any(d[font:font + 16]), "font: the code for % is not empty"
    d[font:font + 16] = PERCENT_GLYPH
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
    inc += [f"DEF {k} EQU ${facts.ram[k]:04X}" for k in ("wStringBuffer1", "wPokedexCaught", "wJohtoBadges", "wKantoBadges")]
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
    data, wild_data, used_banks, pages, worst = build_data(facts, enc, wild_banks)
    r.log.append(f"guide: {len(facts.maps)} maps in each guide index ({10 * len(facts.maps) + 2} bytes total)")
    r.log.append(f"guide: letters on one screen (at most {GLYPHS}): " + ", ".join(f"{k} {v}" for k, v in worst.items()))
    dec = kr_charset.decoder({**kr_charset.hangul(), **kr_charset.SYMBOLS, "%": PERCENT_CODE}, kr_charset.single_bytes(HERE.parent))
    text = lambda raw: dec(raw + b"\x50")[0].replace("　", " ")
    r.log += [f"guide {text(p.title)}: " + " / ".join(text(line[1]) for line in p.lines)
              for p in [pages["legend"], *pages["goal"], *pages["town"].values(), *pages["dex"].values()]]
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
    r.log.append(f"guide: bank {GUIDE_BANK:02X} remaining {0x4000 - len(code)} bytes")
    d[gb:gb + len(code)] = code
    hb = out[home_free:0x4000].rstrip(b"\x00")
    assert not any(d[home_free:home_free + len(hb)])
    d[home_free:home_free + len(hb)] = hb
    for b in used_banks:
        blk = out[b * 0x4000:(b + 1) * 0x4000].rstrip(b"\x00")
        d[b * 0x4000:b * 0x4000 + len(blk)] = blk
    r.log.append(f"guide: lists in banks {', '.join(f'{b:02X}' for b in used_banks)}, "
                 f"FarPlaceString 00:{home_free:04X} ({len(hb)} bytes)")
    r.log.append(f"guide: bank 04:{0x4000 + free4 - 0x10000:04X} {len(b4)} bytes (items + hooks), bank {GUIDE_BANK:02X} {len(code)} bytes "
                 f"— " + ", ".join(f"{k} {v:04X}" for k, v in {**syms, **facts.ram}.items()))
    lo_hi = lambda v: [v & 0xFF, v >> 8]
    r.put("guide: START menu item table", spots["items_ref"], d[spots["items_ref"]:spots["items_ref"] + 2], lo_hi(sym["GuideMenuItems"]))
    r.put("guide: after 가방", spots["pack_site"], [0x3E, 0x02, 0xCD, *lo_hi(syms["AppendMenuList"])], [0xCD, *lo_hi(sym["GuidePackHook"])])
    r.put("guide: 닫다 only below 8 items", spots["exit_site"], [0x3E, 0x06, 0xCD, *lo_hi(syms["AppendMenuList"])], [0xCD, *lo_hi(sym["GuideExitHook"])])


def main():
    """Build both guide ROMs in a separate directory through the normal patch pipeline."""
    import argparse
    import sys

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.parse_args()
    repo = HERE.parent
    output = repo / ".build" / "guide3"
    output.mkdir(parents=True, exist_ok=True)
    for version, base in (("gold", "baserom_kr.gbc"), ("silver", "baserom_kr_silver.gbc")):
        stem = "poke" + version
        cmd = [sys.executable, "-X", "utf8", str(HERE / "kr_patch.py"),
               "--base", str(repo / ".build" / "kr" / base),
               "--out", str(output / f"{version}.gbc"),
               "--en-rom", str(repo / f"{stem}.gbc"),
               "--en-sym", str(repo / f"{stem}.sym"),
               "--repo", str(repo), "--log", str(output / f"{version}.log")]
        subprocess.run(cmd, check=True, cwd=repo)


if __name__ == "__main__":
    main()

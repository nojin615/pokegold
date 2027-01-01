"""Port the mod (mod/rea-gold) to the official Korean Gold ROM (POKEMON_GLD AAUK) as binary patches.

The Korean ROM shares the English engine but every address moved, so each patch point is
found by a wildcard byte pattern (operands of calls/loads masked) that must match exactly once,
and the original bytes are checked before writing. RAM/ROM addresses used in new code are read
from the matched bytes or listed in KR below (all taken from the Korean ROM itself).

Patches:
- shiny: wild (forced-shiny branch for every wild battle; Unown retries stay normal so a locked
  I/V letter cannot loop forever), roaming init, gift mons (party and box), day-care eggs.
  Shiny DVs = random Atk with the shiny bit, Def/Spd/Spc 10 (genders stay mixed).
- breeding: the day-care's 'same Def/Spc DVs never breed' check is dropped (all shiny parents share those DVs).
- exp all: participants get full exp (no even split), alive non-egg non-participants get half.

New routines go into the zero-filled tail of the bank that calls them.

- 2nd stage: 5x exp and prize money, every ball catches, even species odds in grass/water, the other
  version's exclusives in spare wild slots, trade evolutions on level-up (patch_trade_evo_levelup). Korean Silver (AAXK)
  uses the same code addresses.
- Korean text (tools/kr_charset.py encoding, text box codes TX_* below): the legends' cry text.
- sure hit: the player's moves skip the accuracy roll (opponent moves, Protect, Fly/Dig, Lock-On, Dream Eater and
  substitute drain checks unchanged) — BattleCommand_CheckHit's X Accuracy check returns 'always hit' on the player's turn.
- exp text: the gained exp prints with 5 digits (5x exp passes 9999).
- guide menu: START menu '공략' (tools/kr_guide.py, Korean text with tools/kr_charset.py).
- caught mark: the wild battle HUD already puts tile $5D (9th tile of the exp bar graphics) at hlcoord 1,1 when the species
  is caught (DrawEnemyHUDBorder, same as English), but in the Korean HUD it is a thin 6x6 outline right above the box's
  left border and reads as part of the frame (user 2026-11-18: cannot tell caught wild mons) — redrawn as a bold 8x8 ball
  in black and white only (the HUD palette's middle colours are the HP bar's).

Usage: python -X utf8 tools/kr_patch.py --base .build/kr/baserom_kr.gbc --out .build/kr/pokegold_kr.gbc
       python -X utf8 tools/kr_patch.py --base .build/kr/baserom_kr_silver.gbc --out .build/kr/pokesilver_kr.gbc
"""

import argparse
import hashlib
import re
import subprocess
from pathlib import Path

import kr_guide_data as D
from kr_guide import NEXT, charmap, mon_names, patch_guide

# Korean text box codes (read from the Korean ROM's own texts: Elm, Lugia, Ho-Oh)
TX_START, TX_LINE, TX_PARA, TX_CONT, TX_DONE, TX_PLAYER = 0x00, 0x5A, 0x5C, 0x5D, 0x5E, 0x51
# legend cries in the style of the Korean ROM (Lugia 으갸아아!!, Ho-Oh 조오-!!); the English mod's texts are
# Gyaoo! (Articuno, Moltres), Gyaaas! (Zapdos — Lugia's English text), Mew! (Mewtwo, Mew), Biii! (Celebi)
LEGEND_CRY = {144: "갸오오!!", 145: "으갸아아!!", 146: "갸오오!!", 150: "뮤우!!", 151: "뮤우!!", 251: "삐이이!!"}
# 웅취 (3rd-generation mods' key item, user decision 2026-11-24: Elm gives it after the ending, roaming stays as is)
UNG_ITEM = 0x19                                  # ITEM_19: unused slot (name '?', no effect)
UNG_NAME = "웅취"
UNG_DESC = "오박사의 웅취, 매혹적이다."            # 모든 판 같은 문구(사용자 결정 12-09, REA_repo reports/mod_unify.md 5절), 한 줄
ELM_UNG = ["공박사『", TX_PLAYER, "군!", TX_LINE, "챔피언이 되었다며?", TX_PARA, "축하 선물로 내가 연구하던",
           TX_LINE, "웅취를 주마!"]
ELM_UNG_AFTER = ["공박사『풀숲에서 웅취를 쓰면", TX_LINE, "아직 돌아다니는 전설의", TX_CONT, "포켓몬이 바로 나타날 거야!"]
# Elm's call after the Elite Four (SPECIALCALL_SSTICKET) — 웅취 goes into the bag during the call (user decision 12-07)
ELM_UNG_PHONE = ["여보세요 ", TX_PLAYER, "군", TX_LINE, "챔피언이 되었다며?", TX_PARA, "축하 선물로 내가 연구하던",
                 TX_LINE, "웅취를 가방에 넣었단다", TX_PARA, "풀숲에서 웅취를 쓰면", TX_LINE, "아직 돌아다니는 전설의",
                 TX_CONT, "포켓몬이 바로 나타날 거야!", TX_PARA, "그리고 전해줄 물건이", TX_LINE, "있으니 연구소에 와주렴!"]
UNG_USE = ["오박사의 웅취를", TX_LINE, "가득 풍겼다!"]   # 모든 판 같은 문구(사용자 결정 12-09)
# roaming battle texts (same as the 3rd-generation mods, user decision 12-09); TX_USER = <USER>, battle texts end in TX_PROMPT
TX_USER, TX_PROMPT, TX_END, TX_RAM = 0x54, 0x5F, 0x50, 0x01
UNG_APPEAR = ["전설의 포켓몬 ", "@name", "이(가)", TX_LINE, "웅취에 홀려 나타났다!", TX_PROMPT]
UNG_INLOVE = [TX_USER, "은(는) 웅취에", TX_LINE, "빠졌다!", TX_PROMPT]
UNG_IMMOBILE = [TX_USER, "은(는) 웅취에", TX_LINE, "빠져 움직일 수 없다!", TX_PROMPT]
UNG_NONE = ["웅취에 끌려오는", TX_LINE, "포켓몬이 없다"]
UNG_NOT_HERE = ["여기서는 웅취를", TX_LINE, "쓸 수 없다"]
# fossil Pokémon gift (user decision 2026-11-24: get them without trading, from the start) — Ruins of Alph research center
FOSSILS = [0x8A, 0x8C, 0x8E]                    # Omanyte, Kabuto, Aerodactyl (names from the ROM: 암나이트·투구·프테라)
FOSSIL_LEVEL = 20
FOSSIL_TEXT = ["연구원『유적에서 나온 화석으로", TX_LINE, "되살린 포켓몬이란다", TX_PARA, "도감을 채우는 데", TX_LINE, "써 주렴!"]


def kr_text(r, parts):
    """text command data: start, Korean text (strings via kr_guide.charmap, bytes as they are, ints = control codes), done"""
    enc = charmap(r.d)
    body = b"".join(enc(x) if isinstance(x, str) else x if isinstance(x, bytes) else bytes([x]) for x in parts)
    return bytes([TX_START]) + body + bytes([TX_DONE])

BASE_SHA1 = {"c0ff3999e1093e1af59ef3eea3f1bfd7c1f18a65": "GOLD",     # POKEMON_GLD AAUK
             "cb22d7e03a74dc3a563fde6be8626626b2b392e7": "SILVER"}   # POKEMON_SLV AAXK (user-provided 2026-11-09)

# Korean ROM addresses (read from the code at the matched patch points)
KR = dict(
    Random=0x313B, BattleRandom=0x314E, CopyBytes=0x31C2,
    GiveExperiencePoints=0x6CC5,
    wPartyCount=0xDB1F, wPartySpecies=0xDB20, wPartyMon1HP=0xDB27 + 0x22,
    wBattleParticipantsNotFainted=0xCB4A, wGivingExperienceToExpShareHolders=0xCC05,
    wBackupEnemyMonBaseStats=0xCC06, wEnemyMonBaseStats=0xD1CC, wEnemyMonDVs=0xD1B2,
    wEggMonDVs=0xDDD8, wStringBuffer1=0xD036,
)
PARTYMON_STRUCT_LENGTH = 0x30
EGG = 0xFD
SHINY_SPDSPC = 0xAA
BASESTATS_LEN = 7

# free space: (file offset of first usable byte, end) at the zero tail of each bank
FREE = {0x03: 0xFA00, 0x05: 0x17800, 0x0D: 0x37FA0, 0x0F: 0x3FF10}  # 0x0D: the last 106 bytes of the battle-effects bank are zero (gold and silver)


def lo_hi(v):
    return [v & 0xFF, v >> 8]


def asm(items, origin):
    """Tiny assembler: items are ints (bytes), 'label:' strings, ('jr', op, label) or ('abs', label)."""
    labels, size = {}, 0
    for it in items:
        if isinstance(it, str):
            labels[it.rstrip(":")] = origin + size
        elif isinstance(it, tuple):
            size += 2
        else:
            size += 1
    out = []
    for it in items:
        if isinstance(it, str):
            continue
        if isinstance(it, tuple) and it[0] == "jr":
            rel = labels[it[2]] - (origin + len(out) + 2)
            assert -128 <= rel <= 127, it
            out += [it[1], rel & 0xFF]
        elif isinstance(it, tuple):
            out += lo_hi(labels[it[1]])
        else:
            out.append(it)
    return bytes(out)


def gb_addr(off):
    return off if off < 0x4000 else 0x4000 + off % 0x4000


class Rom:
    def __init__(self, data):
        self.d = bytearray(data)
        self.log = []
        self.free = dict(FREE)

    def find(self, name, pattern):
        rx = re.compile(b"".join(b"." if t == "??" else re.escape(bytes([int(t, 16)]))
                                 for t in pattern.split()), re.S)
        hits = [m.start() for m in rx.finditer(bytes(self.d))]
        assert len(hits) == 1, f"{name}: {len(hits)} matches"
        return hits[0]

    def put(self, name, off, expect, new):
        expect, new = bytes(expect), bytes(new)
        assert self.d[off:off + len(expect)] == expect, f"{name}: unexpected bytes at {off:06x}"
        assert len(new) <= len(expect), f"{name}: new code longer than original"
        new = new + bytes(len(expect) - len(new))  # pad with nop
        self.d[off:off + len(new)] = new
        self.log.append(f"{name}: {off:06x} {expect.hex()} -> {new.hex()}")

    def alloc(self, name, bank, code_fn):
        off = self.free[bank]
        code = code_fn(gb_addr(off))
        assert all(b == 0 for b in self.d[off:off + len(code)]), f"{name}: free space not empty"
        assert (off + len(code)) // 0x4000 == bank, f"{name}: bank {bank:02x} full"
        self.d[off:off + len(code)] = code
        self.free[bank] = off + len(code)
        self.log.append(f"{name}: new code {len(code)} bytes at {bank:02x}:{gb_addr(off):04x}")
        return gb_addr(off)


def shiny_bc(random):
    # call Random/BattleRandom / and $f0 / or $2a / ld b,a / ld c,$aa / ret
    return lambda org: bytes([0xCD, *lo_hi(random), 0xE6, 0xF0, 0xF6, 0x2A, 0x47, 0x0E, SHINY_SPDSPC, 0xC9])


def patch_shiny(r):
    battle_shiny = r.alloc("ShinyDVs (battle)", 0x0F, shiny_bc(KR["BattleRandom"]))
    call_bs = [0xCD, *lo_hi(battle_shiny)]

    # wild: make the forced-shiny branch unconditional and give it a random shiny Atk DV
    off = r.find("wild", "FE 07 20 06 06 EA 0E AA 18 08 CD 4E 31 47 CD 4E 31 4F")
    r.put("wild: always shiny", off + 2, [0x20, 0x06], [])
    r.put("wild: random shiny atk", off + 4, [0x06, 0xEA, 0x0E, 0xAA], call_bs)
    # Magikarp size retries jump back to the shiny entry (Unown retry stays on normal DVs)
    gen, shiny_entry = off + 10, off + 4
    for jr_off, op in ((0x3E897, 0x30), (0x3E8A5, 0x30), (0x3E8C1, 0x38)):
        old = r.d[jr_off + 1] - 256
        assert r.d[jr_off] == op and jr_off + 2 + old == gen, f"magikarp retry {jr_off:06x}"
        r.put("wild: magikarp retry shiny", jr_off, [op, old & 0xFF], [op, (shiny_entry - jr_off - 2) & 0xFF])

    # roaming: first DV init
    off = r.find("roam", "CD ?? ?? 23 CD 4E 31 32 4F CD 4E 31 77 47 18 ??")
    r.put("roam: shiny", off + 4, r.d[off + 4:off + 14],
          call_bs + [0x71, 0x2B, 0x70])  # ld [hl],c / dec hl / ld [hl],b

    # gift mons into the party (TryAddMonToParty, not in battle)
    gift_shiny = r.alloc("ShinyDVs (gift)", 0x03, shiny_bc(KR["Random"]))
    off = r.find("gift", "FA D3 D1 A7 20 ?? CD 3B 31 47 CD 3B 31 4F 78 12")
    r.put("gift: shiny", off + 6, r.d[off + 6:off + 14], [0xCD, *lo_hi(gift_shiny)])

    # gift mons sent to the box (GivePoke when the party is full): callfar LoadEnemyMon / call SendMonIntoBox
    off = r.find("gift box", "EA ?? ?? 21 ?? ?? 3E 0F CF CD ?? ?? D2 ?? ??")
    send = r.d[off + 10] | r.d[off + 11] << 8
    box_shiny = r.alloc("ShinyBoxGift", 0x03, lambda org: bytes([
        0xCD, *lo_hi(KR["Random"]), 0xE6, 0xF0, 0xF6, 0x2A, 0xEA, *lo_hi(KR["wEnemyMonDVs"]),
        0x3E, SHINY_SPDSPC, 0xEA, *lo_hi(KR["wEnemyMonDVs"] + 1),
        0xC3, *lo_hi(send)]))
    r.put("gift box: shiny", off + 9, r.d[off + 9:off + 12], [0xCD, *lo_hi(box_shiny)])

    # day-care eggs: at .SkipDVs (ld hl,wStringBuffer1) force shiny egg DVs first
    off = r.find("egg", "1A E6 07 47 7E E6 F8 80 77 21 36 D0 11 ?? ?? 01 0B 00")
    egg_shiny = r.alloc("ShinyEgg", 0x05, lambda org: bytes([
        0x21, *lo_hi(KR["wEggMonDVs"]), 0x7E, 0xE6, 0xF0, 0xF6, 0x2A, 0x22, 0x36, SHINY_SPDSPC,
        0x21, *lo_hi(KR["wStringBuffer1"]), 0xC9]))
    r.put("egg: shiny", off + 9, [0x21, 0x36, 0xD0], [0xCD, *lo_hi(egg_shiny)])


def patch_breed_dvs(r):
    # CheckBreedmonCompatibility .compute: call .CheckDVs / ld c,255 / jp z,.done — parents whose Def DV and low 3 Spc DV
    # bits match never breed (255 = incompatible in DayCare_InitBreeding). Every shiny mon here has Def 10 / Spc 10
    # (patch_shiny), so no two caught mons could ever make an egg (user report 11-30: Ditto + Clefairy, no egg) —
    # drop the jump; c is set again right after (254 same species / 128).
    off = r.find("breed dvs", "CD ?? ?? 0E FF CA ?? ?? FA ?? ?? 47 FA ?? ?? B8 0E FE")
    r.put("breed: shiny parents compatible", off + 5, r.d[off + 5:off + 8], [])


def patch_egg_fast(r):
    # Day-Care egg every 50 steps, always (user decision 11-30, every mod version). The map-change egg (v2.3.10) was dropped:
    # after taking an egg and walking into the Day-Care to swap mons, every map change made a new egg and the Day-Care man
    # kept handing eggs (user report 11-30). With steps, once an egg exists the rolls stop (MONS_COMPATIBLE_F is cleared)
    # until the egg is taken and DayCare_InitBreeding runs again.
    # wStepsToEgg counts down one per step (CountStep -> DayCareStep); the original sets it to a random 150-255 when breeding
    # starts and a random 0-255 after each roll, then rolls 4-31% by compatibility (4% for two mons caught by the player).
    # DayCare_InitBreeding .loop: call Random / cp 150 / jr c,.loop / ld [wStepsToEgg],a  -> ld a,50
    off = r.find("egg steps init", "CD ?? ?? FE 96 38 F9 EA")
    r.put("egg: first roll after 50 steps", off, r.d[off:off + 7], [0x3E, 50])
    # DayCareStep: dec [hl] / ret nz / call Random / ld [hl],a  -> next roll after 50 steps
    off = r.find("egg steps next", "35 C0 CD ?? ?? 77 21")
    r.put("egg: next roll after 50 steps", off + 2, r.d[off + 2:off + 6], [0x3E, 50, 0x77])
    # .okay: call Random / cp b / ret nc  -> the roll always makes an egg
    off = r.find("egg roll", "CD ?? ?? B8 D0 21 ?? ?? CB")
    r.put("egg: roll always succeeds", off, r.d[off:off + 5], [])


def patch_egg_hatch(r):
    # Any egg hatches within 50 steps of being received (user decision 12-22, every mod version, day-care and gift eggs, eggs
    # already in the party too). Original: CountStep calls DoEggStep once every 256 steps (wStepCount == $80); DoEggStep takes 1
    # off each egg's cycle count (the happiness byte, 5-120 by species) and stops at the first one that reaches 0.
    # CountStep: ld a,[wStepCount] / cp $80 / jr nz,.skip_egg / farcall DoEggStep  -> call it on every step
    off = r.find("egg hatch step", "FA ?? ?? FE 80 20 ?? 3E ?? 21 ?? ?? CF 20 ??")
    r.put("egg hatch: every step", off + 3, r.d[off + 3:off + 7], [])
    # DoEggStep: dec [hl] / jr nz,.next / ld a,1 / and a / ret  -> call EggHatchCap / jr nz,.next / dec a (0 -> nz) / ret
    # The cap is 46 before the first step: 46 steps for one egg, and five eggs together still finish by step 50 (each hatch
    # costs the eggs behind it one step). Same rule as gen 3 and 4 (REA_repo tools/platinum_kr/egg_hatch.py).
    off = r.find("DoEggStep", "11 ?? ?? 21 ?? ?? 0E 00 1A 13 FE FF C8 FE FD 20 ?? 35 20 04 3E 01 A7 C9") + 17
    cap = alloc_tail(r, "EggHatchCap", off // 0x4000, lambda org: bytes([
        0x7E, 0xFE, 46, 0x38, 0x02, 0x3E, 46, 0x3D, 0x77, 0xC9]))   # ld a,[hl] / cp 46 / jr c,+2 / ld a,46 / dec a / ld [hl],a / ret
    r.put("egg hatch: cap 46", off, r.d[off:off + 7], [0xCD, *lo_hi(cap), 0x20, 0x02, 0x3D, 0xC9])


def patch_sure_hit(r):
    # BattleCommand_CheckHit: call .XAccuracy / ret nz / ld a,BATTLE_VARS_MOVE_EFFECT / call GetBattleVar / cp EFFECT_ALWAYS_HIT / ret z
    off = r.find("sure hit", "CD ?? ?? C0 3E ?? CD ?? ?? FE ?? C8")
    xacc = r.d[off + 1] | r.d[off + 2] << 8
    # hBattleTurn from the accuracy load right after it: ld a,[wPlayerMoveStruct+MOVE_ACC] / ld b,a / ldh a,[hBattleTurn] / and a / jr z
    acc = r.find("sure hit turn", "FA ?? ?? 47 F0 ?? A7 28 ?? FA ?? ?? 47")
    assert 0 < acc - off < 0x20, "sure hit: accuracy load not right after"
    turn = r.d[acc + 5]
    # ldh a,[hBattleTurn] / and a / jr nz,.enemy / inc a (nz = hit) / ret / .enemy: jp .XAccuracy (X Accuracy as before)
    sure = r.alloc("SureHit", 0x0D, lambda org: bytes([0xF0, turn, 0xA7, 0x20, 0x02, 0x3C, 0xC9, 0xC3, *lo_hi(xacc)]))
    r.put("sure hit: player always hits", off, r.d[off:off + 3], [0xCD, *lo_hi(sure)])


def patch_exp(r):
    k = KR
    get_mons = r.alloc("GetExpAllMons", 0x0F, lambda org: asm([
        0xFA, *lo_hi(k["wPartyCount"]), 0x47,
        0x21, *lo_hi(k["wPartyMon1HP"]), 0x0E, 0x01, 0x16, 0x00,
        "loop:", 0x2A, 0xB6, 0x2B, ("jr", 0x28, "next"), 0x7A, 0xB1, 0x57,
        "next:", 0xCB, 0x21, 0xD5, 0x11, PARTYMON_STRUCT_LENGTH, 0x00, 0x19, 0xD1, 0x05, ("jr", 0x20, "loop"),
        0x21, *lo_hi(k["wPartySpecies"]), 0x0E, 0x01,
        "egg:", 0x2A, 0xFE, 0xFF, ("jr", 0x28, "done"), 0xFE, EGG, ("jr", 0x20, "not_egg"),
        0x79, 0x2F, 0xA2, 0x57,
        "not_egg:", 0xCB, 0x21, ("jr", 0x18, "egg"),
        "done:", 0xFA, *lo_hi(k["wBattleParticipantsNotFainted"]), 0x2F, 0xA2, 0x57, 0xC9,
    ], org))

    off = r.find("exp", "CD ?? ?? 28 0B 21 CC D1 06 07 CB 3E 23 05 20 FA")
    end = r.find("exp end", "CD C5 6C F1 EA 4A CB C9") + 8
    copy = lambda src, dst: [0x21, *lo_hi(src), 0x11, *lo_hi(dst), 0x01, BASESTATS_LEN, 0x00,
                             0xCD, *lo_hi(k["CopyBytes"])]
    new = asm([
        0xCD, *lo_hi(get_mons), 0xD5,
        *copy(k["wEnemyMonBaseStats"], k["wBackupEnemyMonBaseStats"]),
        0xAF, 0xEA, *lo_hi(k["wGivingExperienceToExpShareHolders"]),
        0xCD, *lo_hi(k["GiveExperiencePoints"]),
        0xD1, 0x7A, 0xA7, 0xC8,
        0xFA, *lo_hi(k["wBattleParticipantsNotFainted"]), 0xF5, 0x7A,
        0xEA, *lo_hi(k["wBattleParticipantsNotFainted"]),
        *copy(k["wBackupEnemyMonBaseStats"], k["wEnemyMonBaseStats"]),
        0x21, *lo_hi(k["wEnemyMonBaseStats"]), 0x06, BASESTATS_LEN,
        "halve:", 0xCB, 0x3E, 0x23, 0x05, ("jr", 0x20, "halve"),
        0x3E, 0x01, 0xEA, *lo_hi(k["wGivingExperienceToExpShareHolders"]),
        0xCD, *lo_hi(k["GiveExperiencePoints"]),
        0xF1, 0xEA, *lo_hi(k["wBattleParticipantsNotFainted"]), 0xC9,
    ], gb_addr(off))
    r.put("exp all", off, r.d[off:end], new)

    off = r.find("exp split", "FA ?? ?? A7 C0 CD 4E 6F AF EA")
    r.put("exp: no even split", off + 5, [0xCD, 0x4E, 0x6F], [])


def wild_slots(data, start):
    """Walk Johto grass/water and Kanto grass/water tables from start.
    Returns (end offset, offsets of the species bytes mix_wild.py may change)."""
    off, mixable = start, []
    for kind in ("grass", "water", "grass", "water"):
        while data[off] != 0xFF:
            if kind == "grass":
                slots = [off + 5 + t * 14 + s * 2 + 1 for t in range(3) for s in range(7)]
                mixable += [slots[t * 7 + s] for t in range(3) for s in (3, 4, 5)]
                off += 5 + 42
            else:
                mixable.append(off + 3 + 2 * 2 + 1)
                off += 3 + 6
        off += 1
    return off, set(mixable)


def patch_wild(r, en_rom, en_sym):
    """Copy the species that tools/mix_wild.py put into the rarer slots of the English build
    into the same slots of the Korean tables. Species and map ids are the same in both ROMs and
    the tables have the same maps in the same order, but the Korean data differs in 33 other bytes
    (some levels and version species), so only the mixed species bytes are copied and the rest of
    the Korean data is kept."""
    en = Path(en_rom).read_bytes()
    addr = next(int(l.split()[0][3:], 16) for l in open(en_sym, encoding="utf-8")
                if l.split()[1:] == ["JohtoGrassWildMons"])
    bank = next(int(l.split()[0][:2], 16) for l in open(en_sym, encoding="utf-8")
                if l.split()[1:] == ["JohtoGrassWildMons"])
    en_start = bank * 0x4000 + addr - 0x4000
    en_end, mixable = wild_slots(en, en_start)
    # first entry: map, rates and the first three morning slots are never mixed
    head = en[en_start:en_start + 5 + 6]
    kr_start = r.find("wild tables", " ".join(f"{b:02X}" for b in head))
    kr_end, _ = wild_slots(r.d, kr_start)
    assert kr_end - kr_start == en_end - en_start, "wild tables differ in size"
    shift = kr_start - en_start
    # same maps in the same order: compare each entry's map group/number
    maps_en = wild_maps(en, en_start)
    maps_kr = wild_maps(r.d, kr_start)
    assert maps_en == maps_kr, "wild tables list different maps"
    changed = 0
    for o in sorted(mixable):
        if r.d[o + shift] != en[o]:
            r.d[o + shift] = en[o]
            changed += 1
    r.log.append(f"wild: {kr_start:06x}-{kr_end:06x} {changed} mixed species copied from English build")


def wild_maps(data, start):
    off, maps = start, []
    for size in (47, 9, 47, 9):
        while data[off] != 0xFF:
            maps.append((data[off], data[off + 1]))
            off += size
        off += 1
    return maps


MAP_GROUP_POINTERS = (0x25, 0x40ED)  # same place in both ROMs
LEGEND_MAPS = {  # map: (group, number), as in constants/map_constants.asm
    "SeafoamGym": (6, 4), "PowerPlant": (7, 10), "CinnabarIsland": (6, 8),
    "SilverCaveRoom3": (3, 68), "VermilionCity": (12, 3), "IlexForest": (3, 44),
}


def map_events(d, group, number):
    """(file offset of the attributes, script bank, events offset, events size, object count)."""
    bank, ptrs = MAP_GROUP_POINTERS
    gp = d[bank * 0x4000 + ptrs - 0x4000 + 2 * (group - 1):][:2]
    hdr = bank * 0x4000 + (gp[0] | gp[1] << 8) - 0x4000 + 9 * (number - 1)
    at = d[hdr] * 0x4000 + (d[hdr + 3] | d[hdr + 4] << 8) - 0x4000
    sbank = d[at + 6]
    ev = sbank * 0x4000 + (d[at + 9] | d[at + 10] << 8) - 0x4000
    e = ev + 2
    e += 1 + 5 * d[e]
    e += 1 + 8 * d[e]
    e += 1 + 5 * d[e]
    objs = d[e]
    e += 1 + 13 * objs
    return at, sbank, ev, e - ev, objs


AFTER_ELITE_FOUR = {"IlexForest"}   # Celebi (user decision 2026-12-07: "세레비는 사천왕을 클리어 해야 나타나게 해.")
MAPCALLBACK_OBJECTS = 2
EVENT_TEMPORARY_UNTIL_MAP_RELOAD_8 = 7


def event_flag(repo, name):
    """Number of an event flag from constants/event_flags.asm (const / const_skip / const_next)."""
    n = 0
    for line in (Path(repo) / "constants/event_flags.asm").read_text(encoding="utf-8").splitlines():
        w = line.split(";")[0].split()
        if not w:
            continue
        if w[0] == "const_def":
            n = int(w[1]) if len(w) > 1 else 0
        elif w[0] == "const_next":
            n = int(w[1])
        elif w[0] == "const_skip":
            n += int(w[1]) if len(w) > 1 else 1
        elif w[0] == "const":
            if w[1] == name:
                return n
            n += 1
    raise AssertionError(name)


def after_elite_four(r, name, at, bank, legend):
    """The legend of this map shows only after the Elite Four, the way Lugia shows only with the Silver Wing
    (maps/WhirlIslandLugiaChamber.asm: a MAPCALLBACK_OBJECTS callback decides before the objects are loaded).

    The object's own flag (set = hidden) cannot say both "not yet" and "already fought", so the object is hidden by a
    temporary flag (the first eight event flags are cleared on every map load) and its old flag keeps meaning "fought":
    saves that already fought it keep it gone. The callback sets the temporary flag unless EVENT_BEAT_ELITE_FOUR is set
    and the fought flag is clear; the legend script sets the fought flag when the battle did not end in fleeing.
    The map had no scene scripts and no callbacks (00 00), so a new scripts header with the one callback is written."""
    repo = Path(__file__).resolve().parent.parent
    fought = legend[11] | legend[12] << 8
    assert fought == event_flag(repo, "EVENT_ILEX_FOREST_CELEBI"), f"{name}: legend flag {fought:x}"
    beat = event_flag(repo, "EVENT_BEAT_ELITE_FOUR")
    tmp = EVENT_TEMPORARY_UNTIL_MAP_RELOAD_8
    sp = bank * 0x4000 + (r.d[at + 7] | r.d[at + 8] << 8) - 0x4000
    assert r.d[sp:sp + 2] == b"\x00\x00", f"{name}: map already has scene scripts or callbacks"
    legend[11:13] = bytes(lo_hi(tmp))
    cb = r.alloc(f"{name}: legend after Elite Four callback", bank, lambda org: asm([
        0x31, *lo_hi(beat), 0x08, ("abs", "hide"),      # checkevent EVENT_BEAT_ELITE_FOUR / iffalse .hide
        0x31, *lo_hi(fought), 0x09, ("abs", "hide"),    # checkevent (fought) / iftrue .hide
        0x32, *lo_hi(tmp), 0x90,                        # clearevent (temporary) / endcallback
        "hide:", 0x33, *lo_hi(tmp), 0x90,               # setevent (temporary) / endcallback
    ], org))
    hdr = r.alloc(f"{name}: map scripts header", bank, lambda org: bytes([0, 1, MAPCALLBACK_OBJECTS, *lo_hi(cb)]))
    r.put(f"{name}: map scripts pointer", at + 7, r.d[at + 7:at + 9], lo_hi(hdr))


def patch_legends(r, en_rom):
    """Add the six legendary static encounters of the English build to the Korean maps.

    Map headers, script banks and event flag numbers are the same in both ROMs. For each map the
    Korean event list is copied to free space in the map's script bank with the English legend
    object (last object_event: position, sprite, palette, flag) appended, and the map attributes
    point to the new list. The legend script is the English one without its text box (the Korean
    ROM uses another text encoding): cry, wild battle, and the object disappears unless the
    player fled."""
    en = Path(en_rom).read_bytes()
    # The Korean script engine has one extra command, so commands from opentext ($47 in English)
    # up are numbered one higher. Checked on the Lugia script, whose English bytes are
    # 6a 47 4c .. .. 83 f9 00 8a 0f 49 33 18 03 18 09 (readvar $1c / ifequal $06 are unchanged).
    lugia_kr = r.find("script commands", "6B 48 4D ?? ?? 84 F9 00 8B 0F 4A 33 18 03 18 09")
    assert lugia_kr // 0x4000 == 0x47, "Lugia script not where expected"
    for name, (group, number) in LEGEND_MAPS.items():
        _, en_bank, en_ev, en_size, en_objs = map_events(en, group, number)
        at, bank, ev, size, objs = map_events(r.d, group, number)
        assert en_bank == bank and en_objs == objs + 1, f"{name}: maps differ"
        legend = bytearray(en[en_ev + en_size - 13:en_ev + en_size])
        script_en = en[bank * 0x4000 + (legend[9] | legend[10] << 8) - 0x4000:][:24]
        assert script_en[:3] == b"\x6a\x47\x4c" and script_en[5] == 0x83, f"{name}: legend script"
        species, level = script_en[6], script_en[13]
        r.free.setdefault(bank, bank * 0x4000 + 0x4000 - free_tail(r.d, bank) + 16)
        events = bytearray(r.d[ev:ev + size])
        if objs + 1 > MAX_MAP_OBJECTS:
            events, objs = item_ball_to_hidden(r, name, bank, events, objs)
        obj = objs + 2  # object_const_def starts at 2
        cry = r.alloc(f"{name}: legend cry text", bank, lambda org: kr_text(r, [LEGEND_CRY[species]]))
        script = r.alloc(f"{name}: legend script", bank, lambda org: asm([
            0x6B,                         # faceplayer
            0x48, 0x4D, *lo_hi(cry),      # opentext / writetext (cry text)
            0x84, species, 0x00,          # cry
            0x8B, 0x0F,                   # pause 15
            0x4A,                         # closetext
            0x5D, species, level,         # loadwildmon
            0x5F,                         # startbattle
            0x1C, 0x02,                   # readvar VAR_BATTLERESULT
            0x06, 0x02, ("abs", "fled"),  # ifequal DRAW, .fled
            *((0x33, *lo_hi(legend[11] | legend[12] << 8)) if name in AFTER_ELITE_FOUR else ()),   # setevent (fought)
            0x6E, obj,                    # disappear
            "fled:", 0x60, 0x91,          # reloadmapafterbattle / end
        ], org))
        if name in AFTER_ELITE_FOUR:
            after_elite_four(r, name, at, bank, legend)
        legend[9:11] = bytes(lo_hi(script))
        events[len(events) - 13 * objs - 1] += 1
        new_ev = r.alloc(f"{name}: events + legend", bank, lambda org: bytes(events + legend))
        r.put(f"{name}: events pointer", at + 9, r.d[at + 9:at + 11], lo_hi(new_ev))


MAX_MAP_OBJECTS = 14   # ReadObjectEvents copies into wMap2Object..wMap15Object; a 15th object lands in wObjectMasks and never shows
OBJECTTYPE_ITEMBALL, BGEVENT_ITEM = 1, 7


def item_ball_to_hidden(r, name, bank, events, objs):
    """Ilex Forest already has 14 objects, so the appended Celebi was the 15th and never appeared (user report 11-26,
    reproduced on the report save at the shrine). Its item ball (Revive) becomes a hidden item on the same tile with the
    same event flag (already picked stays picked): the ball object is dropped and a BGEVENT_ITEM bg_event is added."""
    e = 2
    e += 1 + 5 * events[e]                     # warps
    e += 1 + 8 * events[e]                     # coord events
    nbg = e
    e += 1 + 5 * events[e]                     # bg events
    first = e + 1
    for i in range(objs):
        o = first + 13 * i
        if events[o + 7] & 0x0F == OBJECTTYPE_ITEMBALL:
            break
    else:
        raise AssertionError(f"{name}: too many objects and no item ball to move")
    assert i == objs - 1, f"{name}: item ball is not the last object (later object numbers would shift)"
    ball = events[o:o + 13]
    item = r.d[bank * 0x4000 + (ball[9] | ball[10] << 8) - 0x4000]           # itemball: item, quantity
    data = r.alloc(f"{name}: hidden item (was item ball)", bank, lambda org: bytes([ball[11], ball[12], item]))
    bg = bytes([ball[1] - 4, ball[2] - 4, BGEVENT_ITEM, *lo_hi(data)])         # object y/x are stored +4
    r.log.append(f"{name}: item ball {item:02x} at {ball[2] - 4},{ball[1] - 4} -> hidden item (object limit)")
    out = events[:o] + events[o + 13:]
    out[nbg] += 1
    out = out[:first - 1] + bg + out[first - 1:]
    out[first - 1 + 5] -= 1                    # object count (moved 5 bytes by the new bg event)
    return out, objs - 1


def free_tail(d, bank):
    blk = d[bank * 0x4000:(bank + 1) * 0x4000]
    return len(blk) - len(bytes(blk).rstrip(b"\x00"))


# ---- mod 2nd stage (user request 2026-11-09): 5x exp / prize money, always-catch, even species odds,
# both versions' exclusives, trade evolutions on level-up. Korean Gold and Silver share every code address below
# (found by wildcard patterns, each matching exactly once in both ROMs).
KR2 = dict(
    Multiply=0x325C, Random=0x313B, hProduct=0xFFB5, hMultiplier=0xFFB9, wBattleReward=0xCB6C,
    GetFarByte=0x31D0, GetFarWord=0x31E4, GetPartyParamLocation=0x3B07, PlaySFX=0x3DEF, WaitSFX=0x3E21,
    EvolvePokemon=(0x10, 0x5E0B), wScriptVar=0xD230, wLinkMode=0xD0FD,
)
ENGINE_RISINGBADGE = 0x21


def alloc_tail(r, name, bank, code_fn, margin=4):
    """New code in the zero tail of any bank (keeps a small margin after the last non-zero byte)."""
    r.free.setdefault(bank, bank * 0x4000 + 0x4000 - free_tail(r.d, bank) + margin)
    return r.alloc(name, bank, code_fn)


def patch_exp5(r):
    m, k = KR2["Multiply"], KR2
    off = r.find("exp x5", "FA ?? ?? E0 ?? CD 5C 32 3E 07 E0 ?? 06 04 CD ?? ??")
    new = r.alloc("Exp x5", 0x0F, lambda org: bytes([0xCD, *lo_hi(m), 0x3E, 0x05, 0xE0, k["hMultiplier"] & 0xFF,
                                                     0xC3, *lo_hi(m)]))
    r.put("exp x5", off + 5, [0xCD, *lo_hi(m)], [0xCD, *lo_hi(new)])


def patch_money5(r):
    m, k = KR2["Multiply"], KR2
    off = r.find("prize x5", "21 ?? FF AF 22 22 22 FA ?? ?? 22 FA ?? ?? 77 CD 5C 32 21 ?? ?? AF 22 F0 ?? 22 F0 ?? 77 C9")
    p = k["hProduct"] & 0xFF
    new = alloc_tail(r, "Prize x5", off // 0x4000, lambda org: bytes([
        0xCD, *lo_hi(m), 0x3E, 0x05, 0xE0, k["hMultiplier"] & 0xFF, 0xCD, *lo_hi(m),
        0x21, *lo_hi(k["wBattleReward"]), 0xF0, p + 1, 0x22, 0xF0, p + 2, 0x22, 0xF0, p + 3, 0x77, 0xC9]))
    r.put("prize x5", off + 15, r.d[off + 15:off + 30], [0xC3, *lo_hi(new)])


def patch_catch(r):
    off = r.find("catch", "FA ?? ?? FE 01 CA ?? ?? FA ?? ?? 4F 21")
    r.put("catch: always", off + 3, r.d[off + 3:off + 8], [0xC3, r.d[off + 6], r.d[off + 7]])


# ---- mod parity (user request 2026-11-17): evolution item shop, like the 3rd/4th-generation mods ----
EVO_MART_ITEMS = [0x20,                                 # Rare Candy first (user 2027-01-01, every shipped game): 4800, the item's own price
                  0x16, 0x18, 0x17, 0x22, 0x08, 0xA9,   # Fire, Water, Thunder, Leaf, Moon, Sun stones
                  0x52, 0x8F, 0x97, 0xAC,               # King's Rock, Metal Coat, Dragon Scale, Up-Grade
                  0xC0,                                 # TM02 Headbutt (user 12-01: Headbutt TM for sale in the games where trees shake)
                  0xC7]                                 # TM08 Rock Smash (user 12-07: a TM here, not an HM, so it must be buyable;
                                                        # read as both stores — the 12-01 rule is "the same in both"). Its price is
                                                        # the item's own (the one Goldenrod 5F charges in the original)


def patch_evo_mart(r):
    """Goldenrod Dept. Store 3F (X items) sells evolution items and TM02 Headbutt instead (user 12-01: "not the vitamins like
    Taurine - turn the one-off stat boosters like X Accuracy into the evolution items", "I don't use those one-off items";
    until v2.3.13 it replaced 4F vitamins, which are back). The longer list goes to free space in the marts' bank and the
    Marts pointer is moved; the Moon Stone gets a price (it is 0 in the original)."""
    off = r.find("evo mart: 3F list", "07 34 35 33 31 2C 29 21 FF")   # X Speed/Special/Defend/Attack, Dire Hit, Guard Spec, X Accuracy
    v4 = r.find("evo mart: 4F list", "05 1B 1C 1D 1F 1A FF")
    bank, ga, g4 = off // 0x4000, gb_addr(off), gb_addr(v4)
    ptr = r.find("evo mart: pointer", f"{ga & 0xFF:02X} {ga >> 8:02X} {g4 & 0xFF:02X} {g4 >> 8:02X}")  # MartGoldenrod4F follows
    lst = bytes([len(EVO_MART_ITEMS), *EVO_MART_ITEMS, 0xFF])
    new = r.alloc("evo mart: list", bank, lambda org: lst)
    r.put("evo mart: pointer", ptr, r.d[ptr:ptr + 2], lo_hi(new))
    # Celadon Dept. Store 5F right clerk (X items) sells the same list (user 12-01: "with department stores in two regions, the
    # same in both"; approved 12-07) - the left clerk's vitamins stay. wCurMartItems holds 15 bytes: 13 items + end fit.
    c1 = r.find("evo mart: Celadon 5F vitamins", "05 1A 1B 1C 1D 1F FF")
    c2 = r.find("evo mart: Celadon 5F X items", "07 21 29 2C 31 33 34 35 FF")
    a1, a2 = gb_addr(c1), gb_addr(c2)
    cptr = r.find("evo mart: Celadon pointer", f"{a1 & 0xFF:02X} {a1 >> 8:02X} {a2 & 0xFF:02X} {a2 >> 8:02X}") + 2
    r.put("evo mart: Celadon pointer", cptr, r.d[cptr:cptr + 2], lo_hi(new))
    # item attributes: 7 bytes per item from item 1; Fire/Thunder/Water stones (0x16-0x18) cost 2100 (34 08)
    a = r.find("item attributes", "34 08 00 00 ?? ?? ?? 34 08 00 00 ?? ?? ?? 34 08 00 00 ?? ?? ??")
    moon = a - (0x16 - 0x08) * 7
    r.put("evo mart: moon stone price", moon, r.d[moon:moon + 2], lo_hi(2100))
    candy = a + (0x20 - 0x16) * 7
    assert r.d[candy:candy + 2] == bytes(lo_hi(4800)), "evo mart: Rare Candy price"


# ---- coins (user 2027-01-01): the coin case holds 65535 (2 bytes, shown in 5 digits) and the two Game Corner clerks
# (Goldenrod, Celadon - one shared std script) sell one thing: fill the case to 65535 for 50, instead of 50 for 1000 / 500 for 10000.
COIN_PRICE, COIN_MAX = 50, 0xFFFF


def patch_coins(r):
    # GiveCoins: the sum may pass 65535 (script giving 65535 to a part-filled case) - AddFunds returns the carry, then store FFFF
    o = r.find("coins: GiveCoins", "3E 02 11 2D D6 CD D2 62 3E 02 01 0A 63 CD 8A 62 38 0A 21 0A 63 2A 12 13 2A 12 37 C9 A7 C9 27 0F")
    r.put("coins: GiveCoins", o + 8, r.d[o + 8:o + 32], [0xD0, 0x3E, 0xFF, 0x12, 0x13, 0x12, 0x37, 0xC9])   # ret nc / ld a,$ff / store twice / scf / ret
    # the games stop paying at the cap: slots (de), card flip (wCoins)
    o = r.find("coins: slots cap", "7A FE 27 38 07 7B FE 0F 38 02 37 C9")
    r.put("coins: slots cap high", o + 2, [0x27], [0xFF])
    r.put("coins: slots cap low", o + 7, [0x0F], [0xFF])
    o = r.find("coins: card flip cap", "FA 2D D6 FE 27 38 0D 28 02 18 07 FA 2E D6 FE 0F 38 02 37 C9")
    r.put("coins: card flip cap high", o + 4, [0x27], [0xFF])
    r.put("coins: card flip cap low", o + 15, [0x0F], [0xFF])
    # five digits, one tile further left (slots: the tile after the number is free, so it keeps its place)
    for name, pat, at, x in (("case window", "11 2D D6 01 04 02 21 D6 C3 CD", 7, -1), ("money and coins window", "11 2D D6 01 04 02 21 FE C3 CD", 7, -1),
                             ("slots", "21 B9 C3 11 2D D6 01 04 82 CD", 1, 0), ("card flip", "21 EF C4 11 2D D6 01 04 82 CD", 1, -1)):
        o = r.find(f"coins: {name}", pat)
        d = r.d.index(bytes([0x01, 0x04]), o)
        r.put(f"coins: {name} digits", d + 1, [4], [5])
        r.put(f"coins: {name} place", o + at, r.d[o + at:o + at + 1], [r.d[o + at] + x])
    o = r.find("coins: case text", "09 2D D6 24 00 01 13 5E")   # text_decimal wCoins, 2, 4
    r.put("coins: case text digits", o + 3, [0x24], [0x25])
    enc = charmap(r.d)
    o = r.find("coins: case description", enc("9999개까지 지닐").hex(" "))   # item description: moved to the bank's tail (one letter longer)
    bank, s = o // 0x4000, r.d.rindex(0x50, 0, o) + 1
    text = bytes(r.d[s:r.d.index(0x50, o) + 1]).replace(enc("9999개"), enc(f"{COIN_MAX}개"))
    ptr = [i for i in range(bank * 0x4000, bank * 0x4000 + 0x200, 2) if r.d[i:i + 2] == bytes(lo_hi(gb_addr(s)))]
    assert len(ptr) == 1, "coins: case description pointer"
    r.put("coins: case description", ptr[0], lo_hi(gb_addr(s)), lo_hi(alloc_tail(r, "coins: case description", bank, lambda org: text)))
    # Celadon Game Corner: the man who gives 18 coins refuses only a full case (checkcoins 9998, have more)
    o = r.find("coins: Celadon 18 coins", "27 0E 27 06 00")
    r.put("coins: Celadon 18 coins", o + 1, [0x0E, 0x27], lo_hi(COIN_MAX - 1))
    # the clerks' std script: .Buy50 sells the fill, .Buy500 is gone, menu of two lines
    o = r.find("coins: clerk script", "06 01 4B 45 06 02 6E 45 03 9D 45 27 DD 26 06 00 97 45 24 00 00 03 E8 06 02 91 45 25 32 00 23 00 00 03 E8 "
               "86 85 22 00 4D 58 4F 54 03 38 45")
    bank, pt = o // 0x4000, lambda a: o - o % 0x4000 + a - 0x4000
    intro = bytes(r.d[pt(0x4F0D):pt(0x4F58)])       # ...동전 말입니까? / 50개 1000원 되겠습니다! / 동전을 구입하시겠습니까?
    bought = bytes(r.d[pt(0x4F58):pt(0x4F80)])      # 네! 감사합니다! / 동전 50개 받으세요!
    old1, old2 = enc("50개 1000원"), enc("50개 받")
    assert intro.count(old1) == 1 and bought.count(old2) == 1, "coins: clerk text"
    intro = intro.replace(old1, enc(f"{COIN_MAX}개 {COIN_PRICE}원"))
    bought = bought.replace(old2, enc(f"{COIN_MAX}개까지 받"))
    intro_at = alloc_tail(r, "coins: clerk intro text", bank, lambda org: intro)
    bought_at = alloc_tail(r, "coins: clerk bought text", bank, lambda org: bought)
    say = r.find("coins: clerk intro", "4D 0D 4F 0F 4F 00 50 A3 45 59 51 06 01")
    r.put("coins: clerk intro", say + 1, [0x0D, 0x4F], lo_hi(intro_at))
    r.put("coins: clerk script", o + 4, r.d[o + 4:o + 8], [0x03, *lo_hi(0x459D), 0x00])   # anything but line 1: cancel (the last byte is never read)
    buy = o + 11
    r.put("coins: clerk full check", buy + 1, [0xDD, 0x26], lo_hi(COIN_MAX - 1))
    r.put("coins: clerk price check", buy + 9, [0x00, 0x03, 0xE8], [0, 0, COIN_PRICE])
    r.put("coins: clerk gives", buy + 17, [0x32, 0x00], lo_hi(COIN_MAX))
    r.put("coins: clerk takes", buy + 21, [0x00, 0x03, 0xE8], [0, 0, COIN_PRICE])
    r.put("coins: clerk bought", buy + 29, [0x58, 0x4F], lo_hi(bought_at))
    m = pt(0x45A3)                                  # menu: box bottom row 12 -> 10, three lines -> two
    old = bytes(r.d[pt(0x45AB):pt(0x45AB) + 2])
    assert old == bytes([0x80, 3]), "coins: clerk menu data"
    line = enc(f"{COIN_MAX}개") + bytes([0x7F]) + enc(f"{COIN_PRICE}원") + b"\x50"
    quit_at = pt(0x45C7)
    end = bytes(r.d).index(b"\x50", quit_at) + 1
    menu = bytes([0x80, 2]) + line + bytes(r.d[quit_at:end])
    assert r.d[m + 3] == 0x0C, "coins: clerk menu box"
    r.put("coins: clerk menu box", m + 3, [0x0C], [0x0A])
    r.put("coins: clerk menu lines", pt(0x45AB), r.d[pt(0x45AB):end], menu)


# Route 29 grass: three repeated slots per time of day become the three Johto starters (like the 3rd/4th-generation
# mods' first-route starters, user request 2026-11-17). With the even-odds patch every distinct species is equally likely.
CHIKORITA, CYNDAQUIL, TOTODILE = 0x98, 0x9B, 0x9E


def patch_route29_starters(r):
    off = r.find("route29: grass slots",
                 "02 10 03 A1 03 10 02 A1 04 13 04 10 04 10 02 10 03 A1 03 10 02 A1 04 13 04 10 04 10 02 A3 03 A3 03 A3 02 13 04 13 04 A3 04 A3")
    # morn/day: [Pidgey, Sentret, Pidgey*, Sentret*, Rattata, Pidgey, Pidgey*] -> starters on the starred (repeated) slots
    for t in (0, 14):
        for slot, sp in ((2, CHIKORITA), (3, CYNDAQUIL), (6, TOTODILE)):
            o = off + t + 2 * slot + 1
            r.put(f"route29: slot {t // 14}.{slot}", o, r.d[o:o + 1], [sp])
    # nite: [Hoothoot, Hoothoot*, Hoothoot*, Rattata, Rattata, Hoothoot, Hoothoot*]
    for slot, sp in ((1, CHIKORITA), (2, CYNDAQUIL), (6, TOTODILE)):
        o = off + 28 + 2 * slot + 1
        r.put(f"route29: slot 2.{slot}", o, r.d[o:o + 1], [sp])


# Kanto Route 1 grass (reachable only after the Elite Four): the Kanto starters on repeated slots — the "other region's
# starters after the ending" of the 3rd/4th-generation mods (user request 2026-11-17). Data only: the even-odds bank has no
# room for an after-the-ending check, and Kanto itself is after the ending.
BULBASAUR, CHARMANDER, SQUIRTLE = 0x01, 0x04, 0x07


def patch_route1_kanto_starters(r):
    off = r.find("route1: grass slots",
                 "02 10 02 13 03 A1 03 10 06 A2 04 10 04 10 02 10 02 13 03 A1 03 10 06 A2 04 10 04 10 02 A3 02 13 03 13 03 A3 06 13 04 A3 04 A3")
    for t in (0, 14):   # morn/day: [Pidgey, Rattata, Sentret, Pidgey*, Furret, Pidgey*, Pidgey*]
        for slot, sp in ((3, BULBASAUR), (5, CHARMANDER), (6, SQUIRTLE)):
            o = off + t + 2 * slot + 1
            r.put(f"route1: slot {t // 14}.{slot}", o, r.d[o:o + 1], [sp])
    for slot, sp in ((2, BULBASAUR), (3, CHARMANDER), (6, SQUIRTLE)):   # nite: [Hoothoot, Rattata, Rattata*, Hoothoot*, Rattata, Hoothoot, Hoothoot*]
        o = off + 28 + 2 * slot + 1
        r.put(f"route1: slot 2.{slot}", o, r.d[o:o + 1], [sp])


# In-game trades give fixed DVs (NPCTrades, 32 bytes per trade: DVs at +14/+15) — made shiny like the 3rd-generation
# mods' traded Pokemon (user request 2026-11-17): Defense/Speed/Special 10, Attack the nearest shiny value (keeps it close
# to the original, so the gender the attack DV decides changes as little as possible).
SHINY_ATK = (2, 3, 6, 7, 10, 11, 14, 15)


# caught mark: black top, black band with a white ring button, white bottom with an outline
CAUGHT_BALL = [0b00111100, 0b01111110, 0b11100111, 0b11011011, 0b11100111, 0b10000001, 0b01000010, 0b00111100]


def patch_caught_ball(r):
    """LoadHPBar: ld de,ExpBarGFX; ld hl,vTiles2 tile $55; lb bc,BANK,9; call Get2bpp — the 9th tile ($5D) is the caught ball"""
    o = r.find("caught ball: LoadHPBar", "11 ?? ?? 21 50 95 01 09 ?? cd")
    src = int.from_bytes(r.d[o + 1:o + 3], "little")
    tile = r.d[o + 8] * 0x4000 + (src - 0x4000) + 8 * 16
    old = bytes.fromhex("00007878dcdcfcfc8484848478780000")
    r.put("caught ball: tile $5D", tile, old, b"".join(bytes([v, v]) for v in CAUGHT_BALL))


def patch_exp_digits(r):
    """'<n> 경험치를 얻었다!' (normal and boosted text, bank $64) prints wStringBuffer2 with 4 digits; with 5x exp the gain
    passes 9999 and the 5th digit came out as a broken tile (user report 2026-11-23) — 5 digits (the value is 2 bytes)."""
    import re
    hits = [m.start() for m in re.finditer(re.escape(bytes.fromhex("5a50094bd02400")), bytes(r.d))]
    assert len(hits) == 2 and all(h // 0x4000 == 0x64 for h in hits), hits
    for h in hits:
        r.put("exp text: 5 digits", h + 5, [0x24], [0x25])


# credits page of the Korean port (user 2026-11-24: like the REA GBA ports — FireRed credits.py, Emerald/Ruby build_*.py
# CREDITS_PAGE '한글화' / '박노진 책임연구원'). In English: the credits scene loads no Hangul font (Korean text came out as
# the scene's own tiles on screen), the ROM's credits strings are English, and the user named 'nojin.bak' either language
CREDITS_PAGE = ("KOREAN LOCALIZATION", "NOJIN.BAK")
CREDITS_CHARS = {" ": 0x7F, ".": 0xE8, **{chr(65 + i): 0x80 + i for i in range(26)}}   # the ROM's credits strings (A = $80)
CREDITS_TEXT_BANK_FREE = 0x7000   # moved script + page strings go to the strings bank from here (zero in both ROMs)


def patch_credits(r):
    """Ending credits: one more page (CREDITS_PAGE on lines 1·2, WAIT 12 like the staff pages) right before the Korean ROM's
    own last command $F8 (logo, then copyright and THE END).
    - The credits bank ($21) has 97 free bytes, so the script (292 bytes) cannot grow there: GetCreditsByte (27 bytes) is
      rewritten in place to read the script from the strings bank with GetFarByte, and the script (+6 bytes) is copied
      there. The strings pointer table ends where the bank's zero tail starts, so its two new entries go right after it.
    - Strings are placed by the ROM's own credits printer (ld a, <strings bank> / call) in its English charset (CREDITS_CHARS),
      centred on the 20-tile line with spaces like the ROM's own strings."""
    get = r.find("credits: GetCreditsByte", "E5 D5 FA ?? ?? 5F FA ?? ?? 57 21 ?? ?? 19 13 7B EA ?? ?? 7A EA ?? ?? 7E D1 E1 C9")
    bank = get // 0x4000
    pos = r.d[get + 3] | r.d[get + 4] << 8
    script = bank * 0x4000 + (r.d[get + 11] | r.d[get + 12] << 8) - 0x4000
    pt = r.find("credits: strings table", "21 ?? ?? 19 19 2A 56 5F F1")
    sbank_at = r.find("credits: strings bank", "01 28 00 CD ?? ?? 3E ?? CD ?? ??")
    assert pt // 0x4000 == bank and sbank_at // 0x4000 == bank
    sbank = r.d[sbank_at + 7]
    table = bank * 0x4000 + (r.d[pt + 1] | r.d[pt + 2] << 8) - 0x4000
    end = script
    while r.d[end] != 0xFF:
        end += 2 if r.d[end] in (0xFE, 0xFD, 0xFA) or r.d[end] < 0xF8 else 1
    old = bytes(r.d[script:end + 1])
    ids, k = set(), 0
    while k < len(old) - 1:
        if old[k] < 0xF8:
            ids.add(old[k])
        k += 2 if old[k] in (0xFE, 0xFD, 0xFA) or old[k] < 0xF8 else 1
    n = max(ids) + 1
    assert table + 2 * n == bank * 0x4000 + 0x4000 - free_tail(r.d, bank), "credits: strings table is not at the zero tail"
    at = old.rindex(bytes([0xFE, 0x0C, 0xF8])) + 2
    new_script = old[:at] + bytes([n, 1, n + 1, 2, 0xFE, 0x0C]) + old[at:]
    strs = [bytes(CREDITS_CHARS[c] for c in " " * ((20 - len(t)) // 2) + t) + b"\x50" for t in CREDITS_PAGE]
    off = sbank * 0x4000 + CREDITS_TEXT_BANK_FREE - 0x4000
    blob = new_script + b"".join(strs)
    assert not any(r.d[off:off + len(blob)]), "credits: strings bank space not empty"
    r.d[off:off + len(blob)] = blob
    s1 = CREDITS_TEXT_BANK_FREE + len(new_script)
    s2 = s1 + len(strs[0])
    r.log.append(f"credits: script {len(new_script)} bytes + page strings at {sbank:02x}:{CREDITS_TEXT_BANK_FREE:04x}")
    r.put("credits: strings table +2", table + 2 * n, bytes(4), bytes(lo_hi(s1) + lo_hi(s2)))
    r.put("credits: GetCreditsByte", get, r.d[get:get + 27], bytes([
        0xE5, 0xD5,                                    # push hl / push de
        0x21, *lo_hi(pos), 0x5E, 0x23, 0x56,           # ld hl, wCreditsPos / ld e, [hl] / inc hl / ld d, [hl]
        0x13, 0x72, 0x2B, 0x73, 0x1B,                  # inc de / ld [hl], d / dec hl / ld [hl], e / dec de
        0x21, *lo_hi(CREDITS_TEXT_BANK_FREE), 0x19,    # ld hl, script / add hl, de
        0x3E, sbank, 0xCD, *lo_hi(KR2["GetFarByte"]),  # ld a, strings bank / call GetFarByte
        0xD1, 0xE1, 0xC9]))                            # pop de / pop hl / ret


SPRITE_BIKER, SPRITE_FAIRY = 0x4A, 0x4D   # constants/sprite_constants.asm
SPRITE_TEACHER, SPRITE_MOLTRES = 0x29, 0x9E


def patch_outdoor_sprites(r):
    """Vermilion City Mew (legend object, SPRITE_FAIRY) showed as the player: outdoor maps load only their map group's
    11-sprite list (AddOutdoorSprites), and the Vermilion group's has no SPRITE_FAIRY — slot SPRITE_BIKER, which no outdoor
    map of the group uses (Route 6, Route 11, Vermilion City), becomes SPRITE_FAIRY (same as data/maps/outdoor_sprites.asm).
    Mewtwo is no longer outdoors (moved from Cerulean City to Silver Cave Room 3 — LEGEND_MAPS), so the Cerulean group
    (all 11 slots used by Route 4/9/24/25 and the city) stays as it is."""
    code = r.find("outdoor sprites: AddOutdoorSprites", "FA ?? ?? 3D 4F 06 00 21 8C 46 09 09")   # ld hl, OutdoorSprites (05:468C, same in both ROMs)
    table = (code // 0x4000) * 0x4000 + (r.d[code + 8] | r.d[code + 9] << 8) - 0x4000
    g = table + 2 * (12 - 1)   # MAPGROUP_VERMILION = 12
    lst = (code // 0x4000) * 0x4000 + (r.d[g] | r.d[g + 1] << 8) - 0x4000
    r.put("outdoor sprites: Vermilion SPRITE_BIKER -> SPRITE_FAIRY", lst + 8, [SPRITE_BIKER], [SPRITE_FAIRY])
    # Moltres on Cinnabar Island (moved from Victory Road, user decision 2026-12-07): the Cinnabar group's first slot
    # SPRITE_TEACHER is used by no outdoor map of the group (Route 19, 20, 21, Cinnabar Island)
    g = table + 2 * (6 - 1)    # MAPGROUP_CINNABAR = 6
    lst = (code // 0x4000) * 0x4000 + (r.d[g] | r.d[g + 1] << 8) - 0x4000
    r.put("outdoor sprites: Cinnabar SPRITE_TEACHER -> SPRITE_MOLTRES", lst, [SPRITE_TEACHER], [SPRITE_MOLTRES])


def patch_trade_shiny(r):
    t = r.find("trades: table", "00 60 42 ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? 37 66")
    for k in range(6):
        e = t + 0x20 * k
        atk = r.d[e + 14] >> 4
        atk = min(SHINY_ATK, key=lambda v: (abs(v - atk), -v))
        r.put(f"trades: {k} dvs", e + 14, r.d[e + 14:e + 16], [atk << 4 | 0xA, 0xAA])


def alloc_wild_caught_check(r):
    """Allocate the caught-status helper for the wild picker.

    Input C is a one-based species. Return Z for uncaught, NZ for caught;
    BC, DE and HL are preserved. The caller must exclude species zero.
    """
    caught = r.find("wild priority: CheckCaughtMon", "4F 21 ?? ?? 06 02 18 ?? 4F 21")
    assert caught < 0x4000, "wild priority: CheckCaughtMon must be callable from ROM0"
    return alloc_tail(r, "wild priority: caught helper", 0x44, lambda org: bytes([
        0xC5, 0xD5, 0xE5,  # push bc / de / hl
        0x79, 0x3D, 0xCD, *lo_hi(caught),  # ld a,c / dec a / call CheckCaughtMon
        0xE1, 0xD1, 0xC1, 0xC9,  # pop hl / de / bc / ret (flags preserved)
    ]))


def alloc_wild_picker(r, caught):
    """DE = stack species buffer, B = slot count; returns C = slot index.

    FarCall ($08) preserves returned BC and flags but clobbers A; HL is the
    target address, so DE carries the buffer. CheckCaughtMon's predef restores
    the ROM bank; the helper preserves BC, DE and HL and returns status in Z.
    """
    rnd = KR2["Random"]
    # An uncaught species weighs twice a caught one (user decision 2026-12-16 — the old 50/50 split between the two
    # groups made a caught species likelier than an uncaught one when few were caught). One Random byte picks
    # j in [0, 2B): slot j mod B, upper half j >= B; a caught slot from the upper half is redrawn. Then the
    # duplicate-slot redraw below keeps species (not slots) even. No second Random for the 1/2 (consecutive
    # Random calls are correlated — rDIV).
    return alloc_tail(r, "wild priority: picker", 0x44, lambda org: asm([
        0x62, 0x6B,                            # hl = buffer
        "pick:", 0xCD, *lo_hi(rnd), 0xE5, 0xD5, 0x5F, 0x16, 0x00,
        0x21, 0x00, 0x00, 0x78, 0x87, 0x4F,    # hl = 0 / c = 2B
        "multiply:", 0x19, 0x0D, ("jr", 0x20, "multiply"),
        0x7C, 0xD1, 0xE1,                      # a = j
        0x1E, 0x00, 0xB8, ("jr", 0x38, "low"), 0x90, 0x1C,   # e = upper half, a = j mod B
        "low:", 0x4F, 0xE5, 0xC5, 0x06, 0x00, 0x09, 0x4E, 0x51,
        0xCD, *lo_hi(caught), 0xC1, 0xE1,  # d=species, c=slot; status in a
        0xA7, ("jr", 0x28, "count"),
        0x7B, 0xA7, ("jr", 0x20, "pick"),     # caught and upper half: redraw
        "count:", 0xE5, 0xC5, 0x0E, 0x00,
        "count_loop:", 0x2A, 0xBA, ("jr", 0x20, "next"), 0x0C,
        "next:", 0x05, ("jr", 0x20, "count_loop"),
        0x79, 0xFE, 0x01, ("jr", 0x28, "single"),
        0xCD, *lo_hi(rnd),
        "mod:", 0xB9, ("jr", 0x38, "mod_done"), 0x91, ("jr", 0x18, "mod"),
        "mod_done:", 0xC1, 0xE1, 0xA7, ("jr", 0x20, "pick"), 0xC9,
        "single:", 0xC1, 0xE1, 0xC9,
    ], org))


def patch_even_odds(r, picker):
    """Copy grass/water species to the stack and use the caught-priority picker."""
    off = r.find("even odds", "E5 CD ?? ?? FE 64 30 F9 3C 47 62 6B 2A B8 30 03 23 18 F9 4E 06 00 E1")
    site, back = gb_addr(off + 1), gb_addr(off + 22)
    def rest(org):
        return asm([
            0x1A, 0xFE, 60, 0x06, 0x03, ("jr", 0x28, "sized"), 0x06, 0x07,
            "sized:", 0xE8, 0xF8, 0xF8, 0x08, 0x2A, 0x66, 0x6F, 0x23,
            0x54, 0x5D, 0xF8, 0x00, 0x48,
            "copy:", 0x1A, 0x22, 0x13, 0x13, 0x0D, ("jr", 0x20, "copy"),
            0xF8, 0x00, 0x54, 0x5D, 0x21, *lo_hi(picker), 0x3E, 0x44, 0xCF,
            0xE8, 0x08, 0x79, 0x87, 0x4F, 0x06, 0x00, 0xC3, *lo_hi(back),
        ], org)
    t = alloc_tail(r, "wild priority: grass/water", off // 0x4000, rest)
    r.put("even odds", off + 1, r.d[off + 1:off + 22], [0xC3, *lo_hi(t)])


def priority_list_pick(rnd, back, picker, terminal, key_items):
    """Copy resolved list species to a stack buffer, then return the selected entry."""
    if terminal == "last":
        count = ["cnt:", 0x2A, 0x23, 0x23, 0x04, 0x3C, ("jr", 0x20, "cnt")]
    else:
        count = ["cnt:", 0x7E, 0x3C, ("jr", 0x28, "cntd"), 0x23, 0x23, 0x23, 0x04, ("jr", 0x18, "cnt"), "cntd:"]
    return [
        0xE5, 0x06, 0x00, *count, 0x78, 0xA7, ("jr", 0x20, "nonempty"),
        0xE1, 0xC3, *lo_hi(back),
        "nonempty:", 0xE8, 0xF8, 0xF8, 0x00, 0x54, 0x5D,
        0xF8, 0x08, 0x2A, 0x66, 0x6F, 0x48,
        "copy:", 0xCD, ("abs", "key"), 0x12, 0x13, 0x23, 0x23, 0x23,
        0x0D, ("jr", 0x20, "copy"),
        0xF8, 0x00, 0x54, 0x5D, 0x21, *lo_hi(picker), 0x3E, 0x44, 0xCF,
        0xE8, 0x08, 0xE1, 0x79, 0x87, 0x81, 0x5F, 0x16, 0x00, 0x19,
        0xC3, *lo_hi(back), *key_items,
    ]


def even_list_pick(rnd, back, entry_size, terminal, key_level, picker):
    """Tree and rock list: choose a species by caught group, then a matching slot."""
    assert entry_size == 3 and not key_level
    return priority_list_pick(rnd, back, picker, terminal,
                              ["key:", 0xE5, 0x23, 0x7E, 0xE1, 0xC9])


def even_fish_pick(rnd, back, tfg, tod, picker):
    """Fishing: resolve time-group entries before choosing by caught species."""
    return priority_list_pick(rnd, back, picker, "last", [
        "key:", 0xE5, 0x23, 0x2A, 0xA7, ("jr", 0x20, "kr"), 0xD5, 0x5E, 0x16, 0x00,
        0x21, *lo_hi(tfg), 0x19, 0x19, 0x19, 0x19,
        0xFA, *lo_hi(tod), 0xE6, 0x03, 0xFE, 0x02, ("jr", 0x38, "kt"), 0x23, 0x23,
        "kt:", 0x7E, 0xD1, "kr:", 0xE1, 0xC9,
    ])


def patch_even_fish_tree(r, picker):
    """Apply caught-group priority to fishing and tree/rock lists.

    Time-group fishing entries are resolved to their current species first.
    The existing Bug-Catching Contest modification below is unchanged.
    """
    rnd = KR2["Random"]
    fish = r.find("Fish .loop", "CD 3B 31 BE 28 07 38 05 23 23 23 18 F6 23 2A 57 A7 CC")
    back = gb_addr(fish + 13)                                        # .ok: inc hl (hl = chance byte)
    te = fish + 18                                                   # call z, .TimeEncounter (operand)
    te = (fish // 0x4000) * 0x4000 + (r.d[te] | r.d[te + 1] << 8) - 0x4000
    assert r.d[te:te + 3] == bytes([0x5E, 0x16, 0x00]) and r.d[te + 3] == 0x21 and r.d[te + 10] == 0xFA, "fish .TimeEncounter"
    tfg, tod = r.d[te + 4] | r.d[te + 5] << 8, r.d[te + 11] | r.d[te + 12] << 8   # TimeFishGroups, wTimeOfDay
    t = alloc_tail(r, "even fishing", fish // 0x4000, lambda org: asm(even_fish_pick(rnd, back, tfg, tod, picker), org))
    r.put("even fishing", fish, r.d[fish:fish + 13], [0xC3, *lo_hi(t)])
    tree = r.find("SelectTreeMon .loop", "3E 64 CD ?? ?? 96 38 05 23 23 23 18 F8 2A FE FF")
    back = gb_addr(tree + 13)                                        # .ok: ld a,[hli] / cp -1
    t = alloc_tail(r, "even trees", tree // 0x4000, lambda org: asm(even_list_pick(rnd, back, 3, "end", False, picker), org))
    r.put("even trees", tree, r.d[tree:tree + 13], [0xC3, *lo_hi(t)])
    # Bug-Catching Contest (ChooseWildEncounter_BugContest, user decision 2026-11-24): ContestMons entries (percent, species,
    # min, max) are all different species, so a random entry is an even species pick
    bc = r.find("BugContest .loop", "CD 3B 31 FE C8 30 F9 CB 3F 21 ?? ?? 11 04 00 96 38 03 19 18 FA 23")
    cm = r.d[bc + 10] | r.d[bc + 11] << 8
    o, sps = (bc // 0x4000) * 0x4000 + cm - 0x4000, []
    while sum(r.d[o + 4 * len(sps)] for _ in [0]) and r.d[o + 4 * len(sps)] != 0xFF and sum(r.d[o + 4 * k] for k in range(len(sps))) < 100:
        sps.append(r.d[o + 4 * len(sps) + 1])
    assert len(sps) == len(set(sps)) and 1 < len(sps) <= 16 and sum(r.d[o + 4 * k] for k in range(len(sps))) == 100, sps
    got = gb_addr(bc + 21)                                           # .GotMon: inc hl
    t = alloc_tail(r, "even bug contest", bc // 0x4000, lambda org: asm([
        "pick:", 0xCD, *lo_hi(rnd), 0xE6, 0x0F, 0xFE, len(sps), ("jr", 0x30, "pick"),
        0x87, 0x87, 0x5F, 0x16, 0x00, 0x21, *lo_hi(cm), 0x19, 0xC3, *lo_hi(got),   # hl = ContestMons + 4 index
    ], org))
    r.put("even bug contest", bc, r.d[bc:bc + 21], [0xC3, *lo_hi(t)])


TREE_FILL_SET = 1                                # TREEMON_SET_FOREST: the set given to the maps whose trees were always empty


def patch_trees(r):
    """Headbutt and Rock Smash always give a Pokémon (user decision 2026-12-07: "박치기/바위깨기 만남 100%로 하고, 모든 나무에서
    피콘, 헤라크로스등 드문 나무에 나오는 포켓몬들이 나오도록 해", "빈 나무가 없게 해").
    - GetTreeMon jumps straight to SelectTreeMon with the set's first table: no tree score (bad / good / rare tree by the
      tile and the trainer ID: 10 / 50 / 80 percent) and no second table.
    - each set's two tables (common, rare) become the same list: the species of both, each once (this ROM's own tables, so
      Gold and Silver differ) — SelectTreeMon already picks every species of a list evenly (patch_even_fish_tree).
    - maps listed with a set that has no table (TREEMON_SET_NONE, TREEMON_SET_CITY — GetTreeMons returned nothing, the
      tree was always empty) get the forest set. The NONE / CITY label's own table (콘팡·캐이시·도나리·코일) is not used:
      the game never read it, and the user was told these trees get the forest list.
    - RockMonEncounter: the 40 percent roll is removed (maps without a Rock Smash table stay without encounters).
    Night sleep of the tree Pokémon (LoadEnemyMon.TreeMon) is unchanged (not chosen by the user).
    Maps with headbutt trees are all in TreeMonMaps (kr_guide_data.tree_maps checks it when the guide is built)."""
    lay = D.tree_layout(r.d)
    sets = sorted(k for k, o in lay["sets"].items() if 0 < k < len(lay["sets"]) - 2)
    rock = {st for _, _, _, st in D.tree_map_rows(r.d, lay["rock_maps"])}
    for st in sets:
        if st in rock:
            continue                                                 # one table only (TreeMonSet_Rock)
        o = lay["sets"][st]
        common, o2 = D.tree_list(r.d, o)
        rare, end = D.tree_list(r.d, o2)
        level = {}
        for _, sp, lv in common + rare:
            assert level.setdefault(sp, lv) == lv, f"tree set {st}: species {sp} at two levels"
        one = b"".join(bytes([100 // len(level), sp, lv]) for sp, lv in level.items()) + b"\xff"
        r.put(f"tree set {st}: both tables = {len(level)} species {list(level)}", o, r.d[o:end], one * 2)
    filled = 0
    for at, g, n, st in D.tree_map_rows(r.d, lay["maps"]):
        if st not in sets:
            r.put(f"tree map {g}.{n}: set {st} -> {TREE_FILL_SET}", at, [st], [TREE_FILL_SET])
            filled += 1
    assert TREE_FILL_SET in sets and TREE_FILL_SET not in rock and filled == 13, filled
    gm = lay["get_mon"]
    assert r.d[gm] == 0xE5 and r.d[gm + 1] == 0xCD and r.d[gm + 4] == 0xE1, "GetTreeMon: push hl / call GetTreeScore / pop hl"
    r.put("trees always", gm, r.d[gm:gm + 5], [0xC3, *lo_hi(lay["select"])])            # jp SelectTreeMon
    roll = lay["rock_roll"]
    assert r.d[roll:roll + 2] == bytes([0x3E, 10]) and r.d[roll + 2] == 0xCD and r.d[roll + 5:roll + 8] == bytes([0xFE, 4, 0x30]), "rock roll"
    r.put("rocks always", roll, r.d[roll:roll + 9], [])                                 # ld a,10 / call RandomRange / cp 4 / jr nc → nop


def patch_trade_evo_levelup(r):
    """Trade evolutions happen on level-up (user decision 2026-12-07: "그냥 레벨업하면 조건에 따라 바로 진화", "진화도구가 필요한경우
    지니고 레벨업하면 되고, 사천왕 클리어랑은 상관이 없게 해", "2는 야도킹 우선이지") — from the start of the game, the held item is
    used up as in a real trade, the Everstone still stops it.
    EvolveAfterBattle's .trade branch only went on while linked (wLinkMode); now it also goes on when not linked unless an
    evolution stone is being used (wForceEvolution — otherwise a stone used on Kadabra would evolve it). A real link trade is
    unchanged. Slowpoke's two entries are swapped so the King's Rock one is read first (the Lv37 Slowbro entry came first and
    would win at Lv37+); without the King's Rock that entry fails and the Slowbro one is read as before."""
    k = KR2
    link, bank = lo_hi(k["wLinkMode"]), k["EvolvePokemon"][0]
    off = r.find("trade evo: link check", f"FA {link[0]:02X} {link[1]:02X} A7 CA ?? ?? CD ?? ?? CA ?? ?? 2A 47 3C 28 ?? "
                                         f"FA {link[0]:02X} {link[1]:02X} FE 01")
    assert off // 0x4000 == bank
    # wForceEvolution from the loop head: ld a,[wLinkMode] / and a / jp nz / ld a,b / cp EVOLVE_ITEM / jp z / ld a,[wForceEvolution]
    f = r.find("trade evo: wForceEvolution", f"FA {link[0]:02X} {link[1]:02X} A7 C2 ?? ?? 78 FE 02 CA ?? ?? FA ?? ?? A7 C2")
    force = r.d[f + 14:f + 16]
    # Z = do not evolve: linked -> NZ; not linked -> NZ only when no stone is being used
    hook = alloc_tail(r, "TradeEvoOnLevelUp", bank, lambda org: bytes([
        0xFA, *link, 0xA7, 0xC0,                 # ld a,[wLinkMode] / and a / ret nz
        0xFA, *force, 0xA7, 0x20, 0x02,          # ld a,[wForceEvolution] / and a / jr nz,.no
        0x3C, 0xC9,                              # inc a / ret (NZ)
        0xAF, 0xC9]))                            # .no: xor a / ret (Z)
    r.put("trade evo: on level-up", off, [0xFA, *link, 0xA7], [0xCD, *lo_hi(hook)])
    slow = r.find("trade evo: Slowpoke entries", "01 25 50 03 52 C7 00")   # Lv37 Slowbro, trade King's Rock Slowking
    r.put("trade evo: Slowking first", slow, r.d[slow:slow + 6], [0x03, 0x52, 0xC7, 0x01, 0x25, 0x50])


def patch_elm_ungchwi(r):
    """Prof. Elm gives 웅취 after the ending: EVENT_GOT_SS_TICKET_FROM_ELM set (the ticket comes after the Elite Four) and
    none in the bag yet; otherwise his usual talk. (His trade evolution talk is gone — user decision 2026-12-07
    "이제 박사한테 말걸어도 통신진화 대화기능은 없애는거야"; see patch_trade_evo_levelup.)"""
    bank = 0x60
    elm = r.find("Elm script", "91 6B 48 31 24 00 09 ?? ?? 31 44 00 09 ?? ?? 31 7C 00 09 ?? ?? 34 21 00 09") + 1
    assert elm // 0x4000 == bank
    back = gb_addr(elm) + 5
    ung = alloc_tail(r, "Elm: 웅취 text", bank, lambda org: kr_text(r, ELM_UNG))
    ung_after = alloc_tail(r, "Elm: 웅취 after text", bank, lambda org: kr_text(r, ELM_UNG_AFTER))
    script = alloc_tail(r, "ProfElmScript (웅취)", bank, lambda org: asm([
        0x6B,                                        # faceplayer
        0x31, 0x24, 0x00,                            # checkevent EVENT_GOT_SS_TICKET_FROM_ELM
        0x08, ("abs", "no"),                         # iffalse .no
        0x21, UNG_ITEM,                              # checkitem 웅취
        0x09, ("abs", "no"),                         # iftrue .no
        0x48, 0x4D, *lo_hi(ung), 0x55,               # opentext / writetext / promptbutton
        0x9E, UNG_ITEM, 0x01,                        # verbosegiveitem 웅취
        0x4D, *lo_hi(ung_after), 0x54, 0x4A, 0x91,   # writetext / waitbutton / closetext / end
        "no:", 0x48, 0x31, 0x24, 0x00,               # opentext / checkevent EVENT_GOT_SS_TICKET_FROM_ELM
        0x04, bank, *lo_hi(back),                    # farsjump back to the original iftrue
    ], org))
    r.put("Elm: 웅취", elm, r.d[elm:elm + 5], [0x04, bank, *lo_hi(script)])
    patch_elm_phone_ungchwi(r)


def patch_elm_phone_ungchwi(r):
    """웅취 comes with Elm's call after the Elite Four (user decision 12-07, as the 3rd-generation mods: given after the
    ending, one text): HallOfFame sets SPECIALCALL_SSTICKET when the ticket was not given yet; ElmPhoneCallerScript's
    `ifequal SPECIALCALL_SSTICKET, .gift` now goes to a script that gives 웅취 (giveitem, no jingle) unless it is in the
    bag already and prints ELM_UNG_PHONE instead of the gift text (the ticket is still handed over in the lab).
    The lab talk of patch_elm_ungchwi stays for saves past that call without 웅취 (ticket given, none in the bag)."""
    at = r.find("ElmPhoneCallerScript", "1C 14 06 02 ?? ?? 06 03 ?? ?? 06 04 ?? ?? 06 05 ?? ?? 06 08 ?? ??")
    bank = at // 0x4000
    gift = r.d[at + 16] | r.d[at + 17] << 8
    g = bank * 0x4000 + gift - 0x4000
    assert r.d[g] == 0x4D and r.d[g + 3:g + 7] == bytes([0x9C, 0x00, 0x00, 0x91]), ".gift: writetext / specialphonecall / end"
    text = alloc_tail(r, "Elm phone: 웅취 text", bank, lambda org: kr_text(r, ELM_UNG_PHONE))
    script = alloc_tail(r, "ElmPhoneCallerScript (웅취)", bank, lambda org: asm([
        0x21, UNG_ITEM,                              # checkitem 웅취
        0x09, ("abs", "has"),                        # iftrue .has
        0x1F, UNG_ITEM, 0x01,                        # giveitem 웅취
        "has:", 0x4D, *lo_hi(text),                  # writetext
        0x9C, 0x00, 0x00, 0x91,                      # specialphonecall SPECIALCALL_NONE / end
    ], org))
    r.put("Elm phone: SSTICKET -> 웅취", at + 16, r.d[at + 16:at + 18], lo_hi(script))


SQUIRTBOTTLE = 0xAF


def patch_ungchwi(r):
    """웅취: the unused ITEM_19 becomes a key item (Squirtbottle's attributes). Used in grass (or a cave) where wild
    Pokémon appear, it starts a battle with the first roaming legend still roaming (wRoamMon1..3 species not 0 —
    the game clears the species once it is caught or defeated) at its roaming level, HP and DVs
    (BATTLETYPE_ROAMING, as CheckEncounterRoamMon does). Roaming itself is unchanged (user decision 2026-11-24).
    Elm gives it after the ending (patch_elm_ungchwi). Addresses come from the code that uses them."""
    d = charmap(r.d)
    # name: item names are packed 0x50-terminated strings read in order, so the whole table moves to bank 6C's tail
    np = 0x35C3 + 9                                               # NamesPointers: mon, move, (none), item
    assert bytes(r.d[np:np + 3]) == bytes([0x6C, 0x00, 0x40]), "item names pointer"
    start = 0x6C * 0x4000
    names, i = [], start
    for _ in range(0xFF):
        j = r.d.index(0x50, i)
        names.append(bytes(r.d[i:j + 1]))
        i = j + 1
    names[UNG_ITEM - 1] = d(UNG_NAME) + b"\x50"
    table = alloc_tail(r, "웅취: item names", 0x6C, lambda org: b"".join(names))
    r.put("웅취: item names pointer", np + 1, r.d[np + 1:np + 3], lo_hi(table))
    # description
    pd = r.find("PrintItemDescription", "D5 21 ?? ?? FA ?? ?? 3D 4F 06 00 09 09 3E ?? CD")
    db_, dt = r.d[pd + 14], r.d[pd + 2] | r.d[pd + 3] << 8
    desc = alloc_tail(r, "웅취: description", db_, lambda org: d(UNG_DESC) + b"\x50")
    e = db_ * 0x4000 + dt - 0x4000 + 2 * (UNG_ITEM - 1)
    r.put("웅취: description pointer", e, r.d[e:e + 2], lo_hi(desc))
    # attributes = Squirtbottle's (key item, can't toss, field use closes the bag)
    a = r.find("item attributes", "34 08 00 00 ?? ?? ?? 34 08 00 00 ?? ?? ?? 34 08 00 00 ?? ?? ??")
    at, sq = a + (UNG_ITEM - 0x16) * 7, a + (SQUIRTBOTTLE - 0x16) * 7
    r.put("웅취: attributes", at, r.d[at:at + 7], r.d[sq:sq + 7])
    # addresses
    die = r.find("_DoItemEffect", "FA ?? ?? EA ?? ?? CD ?? ?? CD ?? ?? 3E 01 EA ?? ?? FA ?? ?? 3D 21 ?? ?? EF C9")
    succeeded, effects = r.d[die + 15] | r.d[die + 16] << 8, r.d[die + 22] | r.d[die + 23] << 8
    assert die // 0x4000 == 3
    q = r.find("QueueScript", "F0 9F EA ?? ?? 7D EA ?? ?? 7C EA ?? ?? C9")
    ss = r.find("SweetScentEncounter", "3E ?? 21 ?? ?? CF 30 27 21 ?? ?? CB 56 20 14 3E ?? 21 ?? ?? CF 78 A7 28")
    can_b, can = r.d[ss + 1], r.d[ss + 3] | r.d[ss + 4] << 8
    flags2 = r.d[ss + 9] | r.d[ss + 10] << 8
    rate_b, rate = r.d[ss + 16], r.d[ss + 18] | r.d[ss + 19] << 8
    sweet = r.find("SweetScent script", "7C 0F ?? ?? 0E ?? ?? ?? 4D ?? ?? 54 0E")
    roam = r.find("CheckEncounterRoamMon", "E6 03 28 28 3D 21 ?? ?? 4F 06 00 3E 07 CD ?? ?? 7A BE 20 18 23 7B BE 20 13 "
                                           "2B 2B 2B 2A EA ?? ?? 7E EA ?? ?? 3E 05 EA ?? ?? E1 37 C9")
    roam1 = (r.d[roam + 6] | r.d[roam + 7] << 8) - 2                 # wRoamMon1Species (map group is +2)
    temp_sp, level, btype = (r.d[roam + 30] | r.d[roam + 31] << 8, r.d[roam + 34] | r.d[roam + 35] << 8,
                             r.d[roam + 39] | r.d[roam + 40] << 8)
    script_var = KR2["wScriptVar"]
    pick = alloc_tail(r, "웅취: pick roamer", 3, lambda org: asm([
        0x3E, can_b, 0x21, *lo_hi(can), 0xCF, ("jr", 0x30, "no"),      # farcall CanEncounterWildMon / jr nc
        0x21, *lo_hi(flags2), 0xCB, 0x56, ("jr", 0x20, "no"),          # bug contest
        0x3E, rate_b, 0x21, *lo_hi(rate), 0xCF, 0x78, 0xA7, ("jr", 0x28, "no"),   # GetMapEncounterRate: b = 0 → none
        0x21, *lo_hi(roam1), 0x0E, 0x03,
        "loop:", 0x7E, 0xA7, ("jr", 0x20, "found"), 0x11, 0x07, 0x00, 0x19, 0x0D, ("jr", 0x20, "loop"),
        0x3E, 0x02, 0xEA, *lo_hi(script_var), 0xC9,                    # 2: no roamer left
        "found:", 0xEA, *lo_hi(temp_sp), 0x23, 0x7E, 0xEA, *lo_hi(level),
        0x3E, 0x05, 0xEA, *lo_hi(btype),                               # BATTLETYPE_ROAMING
        0x3E, 0x01, 0xEA, *lo_hi(script_var), 0xC9,
        "no:", 0xAF, 0xEA, *lo_hi(script_var), 0xC9,                   # 0: not here
    ], org))
    t_use = alloc_tail(r, "웅취: use text", 3, lambda org: kr_text(r, UNG_USE))
    t_none = alloc_tail(r, "웅취: none text", 3, lambda org: kr_text(r, UNG_NONE))
    t_not = alloc_tail(r, "웅취: not here text", 3, lambda org: kr_text(r, UNG_NOT_HERE))
    script = alloc_tail(r, "웅취: script", 3, lambda org: asm([
        0x7C, *r.d[sweet + 1:sweet + 4],             # refreshmap / special UpdateTimePals (as Sweet Scent)
        0x0E, 3, *lo_hi(pick),                       # callasm pick
        0x08, ("abs", "not"),                        # iffalse .not
        0x06, 0x02, ("abs", "none"),                 # ifequal 2, .none
        0x4D, *lo_hi(t_use), 0x54,                   # writetext / waitbutton
        0x5F, 0x60, 0x91,                            # startbattle / reloadmapafterbattle / end
        "not:", 0x4D, *lo_hi(t_not), 0x54, 0x4A, 0x91,
        "none:", 0x4D, *lo_hi(t_none), 0x54, 0x4A, 0x91,
    ], org))
    effect = alloc_tail(r, "웅취: item effect", 3, lambda org: asm([
        0x21, *lo_hi(script), 0xCD, *lo_hi(gb_addr(q)),                 # ld hl, script / call QueueScript
        0x3E, 0x01, 0xEA, *lo_hi(succeeded), 0xC9,
    ], org))
    e = 3 * 0x4000 + effects - 0x4000 + 2 * (UNG_ITEM - 1)
    r.put("웅취: item effect pointer", e, r.d[e:e + 2], lo_hi(effect))


RUINS_RESEARCH_CENTER = (3, 28)                     # constants/map_constants.asm (DUNGEONS group)


def patch_roam_love(r):
    """Roaming legends (BATTLETYPE_ROAMING — 웅취 and chance meetings) are infatuated and stop fleeing, as in the 3rd-generation
    mods (user decision 11-30): TryEnemyFlee's head (ld a,[wBattleMode] / dec a / jr nz,.Stay) calls a routine that, in a roaming
    battle, sets SUBSTATUS_IN_LOVE on the enemy (the original Attract check then skips half its turns) and returns nz (stay)."""
    roam = r.find("roam love: CheckEncounterRoamMon", "E6 03 28 28 3D 21 ?? ?? 4F 06 00 3E 07 CD ?? ?? 7A BE 20 18 23 7B BE 20 13 "
                                                      "2B 2B 2B 2A EA ?? ?? 7E EA ?? ?? 3E 05 EA ?? ?? E1 37 C9")
    btype = r.d[roam + 39] | r.d[roam + 40] << 8
    brk = r.find("BreakAttraction", "21 ?? ?? CB BE 21 ?? ?? CB BE C9")
    enemy_sub1 = r.d[brk + 6] | r.d[brk + 7] << 8
    flee = r.find("TryEnemyFlee", "FA ?? ?? 3D 20 ?? FA ?? ?? CB 7F 20 ?? FA ?? ?? A7 20 ?? FA ?? ?? E6 27 20 ??")
    mode = r.d[flee + 1] | r.d[flee + 2] << 8
    new = r.alloc("roam love", 0x0F, lambda org: asm([
        0xFA, *lo_hi(btype), 0xFE, 0x05, ("jr", 0x20, "normal"),     # BATTLETYPE_ROAMING?
        0x21, *lo_hi(enemy_sub1), 0xCB, 0xFE, 0xF6, 0x01, 0xC9,       # set SUBSTATUS_IN_LOVE / or 1 (nz) / ret
        "normal:", 0xFA, *lo_hi(mode), 0x3D, 0xC9,                    # original: ld a,[wBattleMode] / dec a
    ], org))
    r.put("roam love: TryEnemyFlee head", flee, r.d[flee:flee + 4], [0xCD, *lo_hi(new)])
    return btype, enemy_sub1


def patch_roam_texts(r, btype, enemy_sub1):
    """Roaming battles (BATTLETYPE_ROAMING) print the 웅취 texts of the 3rd-generation mods: the start message
    (BattleStartMessage's `ld hl, WildPokemonAppearedText`) and the enemy's two infatuation texts (the enemy half of
    CheckEnemyTurn: `ld hl, InLoveWithText` / `ld hl, InfatuationText`). Each `ld hl, <text>` becomes a call to a
    routine in the same bank that loads the original text, or the 웅취 text when wBattleType is ROAMING; the new texts
    live in the battle text bank (0x40, where StdBattleTextbox prints from). Real Attract and other battles keep the
    original texts."""
    tb = 0x40
    def text(name, parts, ram=None):
        enc = charmap(r.d)
        body = b"".join(bytes([TX_END, *ram, TX_START]) if x == "@name" else enc(x) if isinstance(x, str) else bytes([x])
                        for x in parts)
        return alloc_tail(r, f"roam text: {name}", tb, lambda org: bytes([TX_START]) + body)

    def hook(name, off, bank, new_text):
        orig = r.d[off + 1:off + 3]
        code = alloc_tail(r, f"roam text: {name} hook", bank, lambda org: bytes(
            [0x21, *orig, 0xFA, *lo_hi(btype), 0xFE, 0x05, 0xC0, 0x21, *lo_hi(new_text), 0xC9]))
        r.put(f"roam text: {name}", off, r.d[off:off + 3], [0xCD, *lo_hi(code)])

    # BattleStartMessage: ld hl,PokemonFellFromTreeText / cp BATTLETYPE_TREE / jr z / ld hl,WildPokemonAppearedText / push hl
    st = r.find("WildPokemonAppearedText", "21 ?? ?? FE 08 28 03 21 ?? ?? E5 3E ?? 21 ?? ?? CF") + 7
    at = tb * 0x4000 + (r.d[st + 1] | r.d[st + 2] << 8) - 0x4000
    raw = bytes(r.d[at:at + 40])
    k = raw.index(TX_END) + 1
    assert raw[k] == TX_RAM, "WildPokemonAppearedText: text_ram after the first line"
    hook("appear", st, 0x0F, text("appear", UNG_APPEAR, ram=raw[k:k + 3]))
    # CheckEnemyTurn: ld a,[wEnemySubStatus1] / add a / jr nc / ld hl,InLoveWithText ... ld hl,InfatuationText
    e = r.find("enemy InLoveWithText", f"FA {enemy_sub1 & 0xFF:02X} {enemy_sub1 >> 8:02X} 87 30 ?? 21") + 6
    hook("in love", e, e // 0x4000, text("in love", UNG_INLOVE))
    f = r.d.index(bytes([0xFE, 0x80, 0x38, 0x0C, 0x21]), e) + 4
    assert f - e < 0x30, "enemy InfatuationText"
    hook("immobile", f, e // 0x4000, text("immobile", UNG_IMMOBILE))


HAPPINESS_START = 220   # user decision 11-30: every new Pokémon starts at 220 so the next level-up can evolve by friendship


def patch_happiness(r):
    """Every way a Pokémon is made starts its friendship at HAPPINESS_START (gift/trade/egg data, party and box, wild mon
    (caught keeps it), hatching (120), Friend Ball (200))."""
    h = HAPPINESS_START
    for name, pat, at, old in (
            ("party gift", "13 13 13 13 3E 46 12 13 AF 12", 4, 0x46),
            ("party", "05 20 FA E1 3E 46 12 13 AF 12", 4, 0x46),
            ("box", "05 20 FA 3E 46 12 13 AF 12 13 12", 3, 0x46),
            ("party slot", "CD ?? ?? 36 46 FA ?? ?? FE ?? 20", 3, 0x46),
            ("wild mon", "38 ?? 3E 46 EA ?? ?? FA", 2, 0x46),
            ("hatch", "C2 ?? ?? 36 78 D5", 3, 0x78),
            ("friend ball", "CD ?? ?? 3E C8 77 21", 3, 0xC8),
            ("friend ball box", "FE A4 20 05 3E C8 EA", 4, 0xC8)):
        off = r.find(f"happiness: {name}", pat)
        r.put(f"happiness {h}: {name}", off + at + 1, [old], [h])


def patch_fossil_gift(r):
    """The wandering scientist in the Ruins of Alph research center gives the fossil Pokémon not caught yet
    (Omanyte, Kabuto, Aerodactyl, one per talk, Lv FOSSIL_LEVEL) — in Gold/Silver they came only by trade.
    givepoke registers the species as caught, so the next talk gives the next one; with all three caught the
    original talk runs. The caught check is CheckCaughtMon (a = species - 1, nz = caught)."""
    at, bank, ev, size, objs = map_events(r.d, *RUINS_RESEARCH_CENTER)
    assert objs == 3, "research center objects"
    sci2 = ev + size - 13 * objs + 13 + 9            # 2nd object_event: script pointer
    orig = r.d[sci2] | r.d[sci2 + 1] << 8
    assert r.d[bank * 0x4000 + orig - 0x4000] == 0x6B, "scientist 2 script starts with faceplayer"
    caught = r.find("CheckCaughtMon", "4F 21 ?? ?? 06 02 18 ?? 4F 21")
    sv = KR2["wScriptVar"]
    pick = alloc_tail(r, "fossil gift: pick", bank, lambda org: asm(
        sum(([0x3E, sp - 1, 0xCD, *lo_hi(caught), 0x3E, sp, ("jr", 0x28, "give")] for sp in FOSSILS), [])
        + [0xAF, "give:", 0xEA, *lo_hi(sv), 0xC9], org))
    names = mon_names(r.d)
    texts = {sp: alloc_tail(r, f"fossil gift: {sp:02x} text", bank,       # every name ends in a vowel: 를
                            lambda org, n=names[sp][0]: kr_text(r, FOSSIL_TEXT + [TX_PARA, n, "를 받았다!"])) for sp in FOSSILS}
    items = [0x6B, 0x0E, bank, *lo_hi(pick),          # faceplayer / callasm pick
             0x08, *lo_hi(orig)]                       # iffalse original script (all three caught)
    for k, sp in enumerate(FOSSILS[:-1]):
        items += [0x06, sp, ("abs", f"f{k}")]          # ifequal species, .fk
    # the last species has no ifequal: its block must come first, right after the ifequals (it used to be the
    # Omanyte block, so with Omanyte and Kabuto caught Omanyte came again and Aerodactyl never — user report 11-26)
    order = [len(FOSSILS) - 1] + list(range(len(FOSSILS) - 1))
    for k, sp in ((k, FOSSILS[k]) for k in order):
        items += [f"f{k}:", 0x48, 0x4D, *lo_hi(texts[sp]), 0x55,   # opentext / writetext / promptbutton
                  0x2D, sp, FOSSIL_LEVEL, 0x00, 0x00,               # givepoke species, level
                  0x4A, 0x91]                                       # closetext / end
    script = alloc_tail(r, "fossil gift: script", bank, lambda org: asm(items, org))
    r.put("fossil gift: scientist script pointer", sci2, r.d[sci2:sci2 + 2], lo_hi(script))


def wild_species_offsets(data, start):
    """All species bytes of Johto grass/water and Kanto grass/water tables, in table order."""
    off, out = start, []
    for kind in ("grass", "water", "grass", "water"):
        while data[off] != 0xFF:
            if kind == "grass":
                out += [off + 5 + t * 14 + s * 2 + 1 for t in range(3) for s in range(7)]
                off += 5 + 42
            else:
                out += [off + 3 + s * 2 + 1 for s in range(3)]
                off += 3 + 6
        off += 1
    return off, out


def asm_species(text, version):
    """Species of every wild slot in an asm table file, for one version (IF DEF(_GOLD) / ELIF DEF(_SILVER))."""
    out, stack = [], []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("IF DEF(_"):
            stack.append(s == f"IF DEF(_{version})"); continue
        if s.startswith("ELIF DEF(_"):
            stack[-1] = s == f"ELIF DEF(_{version})"; continue
        if s == "ENDC":
            stack.pop(); continue
        if stack and not stack[-1]:
            continue
        m = re.match(r"db (\d+), (\w+)", s)
        if m:
            out.append(m.group(2))
    return out


WILD_FILES = ["data/wild/johto_grass.asm", "data/wild/johto_water.asm", "data/wild/kanto_grass.asm", "data/wild/kanto_water.asm"]


def patch_wild_src(r, en_rom, en_sym, version, repo, base_ref="origin/master"):
    """Copy every wild species the mod changed (tools/mix_wild.py: the other version's exclusives in spare
    slots) from the English build to the same slots of the Korean tables. Changed slots come from
    comparing the original tables at base_ref with the current ones (for this version), so the Korean
    data's own differences (33 bytes: some levels and version species) stay where nothing was changed."""
    en = Path(en_rom).read_bytes()
    line = next(l.split() for l in open(en_sym, encoding="utf-8") if l.split()[1:] == ["JohtoGrassWildMons"])
    bank, addr = (int(x, 16) for x in line[0].split(":"))
    en_start = bank * 0x4000 + addr - 0x4000
    en_end, en_offs = wild_species_offsets(en, en_start)
    head = en[en_start:en_start + 5 + 6]
    kr_start = r.find("wild tables", " ".join(f"{b:02X}" for b in head))
    kr_end, kr_offs = wild_species_offsets(r.d, kr_start)
    assert kr_end - kr_start == en_end - en_start and wild_maps(en, en_start) == wild_maps(r.d, kr_start)
    orig, cur = [], []
    for f in WILD_FILES:
        old = subprocess.run(["git", "-C", str(repo), "show", f"{base_ref}:{f}"], capture_output=True,
                             encoding="utf-8", check=True).stdout
        orig += asm_species(old, version)
        cur += asm_species((Path(repo) / f).read_text(encoding="utf-8"), version)
    assert len(orig) == len(cur) == len(en_offs), (len(orig), len(cur), len(en_offs))
    changed, moved = 0, set()
    for i, (a, b) in enumerate(zip(orig, cur)):
        if a != b:
            r.d[kr_offs[i]] = en[en_offs[i]]
            changed += 1
            moved.add(i)
    r.log.append(f"wild: {kr_start:06x}-{kr_end:06x} {changed} changed species copied from the English build")
    # The Korean tables put some version exclusives in other slots than the English ones (Korean Gold Route 45 has
    # Phanpy where English Gold has Teddiursa), so copying only the changed slots can repeat a species and drop the
    # other one (Teddiursa was nowhere in Korean Gold, Phanpy nowhere in Korean Silver — guide '통신 교환').
    # Only species of the English mod's wild data that are nowhere in the Korean wild data: in every time-of-day block
    # (grass 7 slots, water 3) of the English mod that has it, it goes into a repeated slot, copied slots first
    # (the Korean tables' own other differences from the English ones stay).
    blocks, pos = [], 0
    for f in WILD_FILES:
        n = len(asm_species((Path(repo) / f).read_text(encoding="utf-8"), version))
        size = 7 if "grass" in f else 3
        blocks += [range(pos + k, pos + k + size) for k in range(0, n, size)]
        pos += n
    absent = {en[o] for o in en_offs} - {r.d[o] for o in kr_offs}
    for blk in blocks:
        want = {en[en_offs[i]] for i in blk} & absent
        for sp in sorted(want - {r.d[kr_offs[i]] for i in blk}):
            have = [r.d[kr_offs[i]] for i in blk]
            spare = [i for k, i in enumerate(blk) if have.count(have[k]) > 1]
            assert spare, f"wild: no repeated slot for species {sp:02x}"
            i = next((i for i in spare if i in moved), spare[-1])
            r.put(f"wild: missing species {sp:02x}", kr_offs[i], r.d[kr_offs[i]:kr_offs[i] + 1], [sp])
            moved.discard(i)
    return kr_start


DIGLETTS_CAVE = (3, 75)              # map group, number (constants/map_constants.asm)
DIGLETTS_CAVE_RATE = 10 * 0xFF // 100  # 10 percent morn/day/nite (data/wild/kanto_grass.asm)


def patch_digletts_cave_rate(r, wild_start):
    """Diglett's Cave walking encounter rate 4/2/8 percent -> 10 percent at every time of day (user 2026-11-24: Diglett hardly
    ever appeared). patch_wild_src copies species only, so the rate bytes of the grass entry are set here."""
    o, kind = wild_start, 0
    while True:
        if r.d[o] == 0xFF:
            kind += 1
            assert kind < 3, "Diglett's Cave grass entry not found"
            o += 1
            continue
        if kind == 2 and (r.d[o], r.d[o + 1]) == DIGLETTS_CAVE:
            break
        o += 47 if kind in (0, 2) else 9
    r.put("Diglett's Cave: encounter rates", o + 2, r.d[o + 2:o + 5], [DIGLETTS_CAVE_RATE] * 3)


def fix_global_checksum(d):
    s = (sum(d) - d[0x14E] - d[0x14F]) & 0xFFFF
    d[0x14E], d[0x14F] = s >> 8, s & 0xFF


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--en-rom", help="English mod build of the same version (default pokegold.gbc / pokesilver.gbc)")
    ap.add_argument("--en-sym")
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parents[1]))
    ap.add_argument("--log")
    args = ap.parse_args()
    data = Path(args.base).read_bytes()
    version = BASE_SHA1.get(hashlib.sha1(data).hexdigest())
    assert version, "not the Korean Gold/Silver ROM this patch was made for"
    stem = "pokegold" if version == "GOLD" else "pokesilver"
    en_rom, en_sym = args.en_rom or f"{stem}.gbc", args.en_sym or f"{stem}.sym"
    r = Rom(data)
    patch_shiny(r)
    patch_breed_dvs(r)
    patch_egg_fast(r)
    patch_egg_hatch(r)
    patch_exp(r)
    patch_sure_hit(r)
    wild_start = patch_wild_src(r, en_rom, en_sym, version, args.repo)
    patch_digletts_cave_rate(r, wild_start)
    patch_legends(r, en_rom)
    patch_exp5(r)
    patch_money5(r)
    patch_catch(r)
    caught = alloc_wild_caught_check(r)
    picker = alloc_wild_picker(r, caught)
    patch_even_odds(r, picker)
    patch_even_fish_tree(r, picker)
    patch_trees(r)
    patch_trade_evo_levelup(r)
    patch_elm_ungchwi(r)
    patch_ungchwi(r)
    patch_roam_texts(r, *patch_roam_love(r))
    patch_happiness(r)
    patch_fossil_gift(r)
    patch_evo_mart(r)
    patch_coins(r)
    patch_route29_starters(r)
    patch_route1_kanto_starters(r)
    patch_trade_shiny(r)
    patch_caught_ball(r)
    patch_exp_digits(r)
    patch_credits(r)
    patch_outdoor_sprites(r)
    patch_guide(r, wild_start, en_rom, en_sym, args.repo)
    fix_global_checksum(r.d)
    Path(args.out).write_bytes(bytes(r.d))
    text = "\n".join(r.log) + "\n"
    if args.log:
        Path(args.log).write_text(text, encoding="utf-8")
    print(f"{len(r.log)} patches -> {args.out}")


if __name__ == "__main__":
    main()

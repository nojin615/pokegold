"""공략의 모든 화면을 진짜 키 입력으로 열어 글자·색·확률을 자료와 대조한다(창 없는 docker mgba-headless, guide_screens.lua).

묶음(--only 쉼표로 고름)
  menu    첫 메뉴와 시간·요일(시각·요일 바꾸기)
  wild    모든 맵의 이 맵 출현: 아래 키로 한 줄씩, 오른쪽 키로 한 화면씩 끝까지. 잡음 없음·일부·대부분 세 상태
  town    모든 지역의 마을 소개를 끝까지
  goal    다음 목표 모든 단계(앞 단계 플래그를 켜고)와 배지·도감 수
  legend  전설·환상: 새 게임, 사라짐, 잡음, 배회 셋(지금 있는 곳 - 풀숲 있는 모든 맵), 배회가 쓰러진 뒤
  dex     도감 안내 목록(커서·위치)과 251종 상세를 끝까지. 세 상태, 모두 잡은 때
  field   공략을 닫은 뒤 START 메뉴·필드의 화면·글꼴·팔레트가 열기 전과 같고 걸을 수 있는지
검사
  - 화면의 모든 칸(제목·위치 숫자·일곱 줄·안내)이 그 자리의 글·색과 같은지. 자료는 kr_guide.guide_pages, 확률은 wild_priority_reference(정확한 분수)
  - 아래 키로 모든 줄이, 오른쪽 키로 넘겨도 모든 줄이 보이는지. 파도타기·낚싯대 머리 바로 아래가 받는 곳인지(맨 아래 줄 빼고)
  - 후보 묶음이 이 ROM의 표에서 따로 읽은 것과 같은지(풀숲·파도타기 전부, 낚시는 42번 도로 - wild_priority), 도감 상세의 확률이 그 맵 화면과 같은지
Usage: python -X utf8 tools/kr_test/guide_screens.py --rom .build/guide3/gold.gbc --name gold [--only wild,dex] [--shots 폴더]
"""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPOS = ROOT.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "tools/kr_test")]
import kr_charset
import kr_guide as G
import wild_priority
from wild_priority_reference import probabilities

MAP, CAUGHT, ROOM = 0xDAFD, 0xDCE1, (24, 7)
TEXT, RED, GREEN = 0, 1, 2
BLANK = 0x7F


class Guide:
    def __init__(self, rom, name):
        self.rom = rom
        self.f = G.Facts(rom, wild_priority.WILD, ROOT / f"poke{name}.gbc", ROOT / f"poke{name}.sym", ROOT)
        self.enc = G.charmap(rom)
        self.single = kr_charset.single_bytes(ROOT)
        self.pages = G.guide_pages(self.f, self.enc)
        assert self.f.ram["wPokedexCaught"] == CAUGHT and self.f.ram["wMapGroup"] == MAP

    def cells(self, raw):
        out, k = [], 0
        while k < len(raw):
            if 1 <= raw[k] <= 0x0B:
                out.append(raw[k] << 8 | raw[k + 1])
                k += 2
            else:
                out.append(raw[k])
                k += 1
        return out

    def asc(self, t):
        return bytes(self.single[c] for c in t)

    def row(self, *parts, color=TEXT):
        """[(색, 칸)] 20칸 — parts: (첫 칸 또는 -끝 칸, 글, 색)"""
        line = [[color, BLANK] for _ in range(20)]
        for col, raw, *c in parts:
            cells = self.cells(raw)
            start = col if col >= 0 else 20 + col - len(cells) + 1
            for k, x in enumerate(cells):
                line[start + k] = [c[0] if c else color, x]
        return line

    def rate(self, line, caught):
        half = int(probabilities(line[3], caught)[line[2]] * 200)
        return self.asc(str(half // 2) + (".5" if half % 2 else "")) + self.enc("%")

    def line(self, line, st):
        kind, raw, *data = line
        caught = st["caught"]
        mark = lambda sp: [(0, b"\x60", RED)] if sp in caught else []
        if kind in ("text", "note", "head"):
            return self.row((0, raw), color={"text": TEXT, "note": GREEN, "head": RED}[kind])
        if kind == "mon":
            return self.row((1, raw), (-1, self.rate(line, caught)), *mark(data[0]))
        if kind == "place":
            return self.row((0, raw), (-1, self.rate(line, caught)))
        if kind == "legend":
            gone = data[2] not in caught and data[1] and st["ram"].get(data[0], 0) & data[1]
            return self.row((1, raw), *mark(data[2]), *([(17, self.enc("사라짐"))] if gone else []))
        if kind == "roam":
            text = raw
            if data[1] not in caught:
                released = self.f.flag("event", "EVENT_RELEASED_THE_BEASTS")
                if not st["ram"].get(released[0], 0) & released[1]:
                    text = self.enc("  불탄 탑 사건 뒤")
                elif not st["ram"].get(data[0], 0):
                    text = self.enc("  사라짐")
                else:
                    m = st["ram"][data[0] + 2], st["ram"][data[0] + 3]
                    text = self.enc("  배회: 지금 ") + self.f.place[self.f.landmark_of[m]]
            return self.row((0, text), color=GREEN)
        badges = sum(bin(st["ram"].get(self.f.ram[k], 0)).count("1") for k in ("wJohtoBadges", "wKantoBadges"))
        num = lambda n, w: b"\x7f" * (w - len(str(n))) + self.asc(str(n))
        return self.row((0, self.enc(" 배지 ") + num(badges, 2) + self.asc("/16") + self.enc(" · 도감 ") + num(len(caught), 3)))

    def screen(self, page, top, st):
        """아홉 줄(제목, 일곱 줄, 안내)"""
        title = [(0, page.title)]
        if page.caught:
            legends = [x[4] for x in page.lines if x[0] == "legend"]
            title.append((G.width(page.title) + 1, self.asc(f"{sum(s in st['caught'] for s in legends)}/{len(legends)}")))
        if page.positions > 1:
            title.append((-1, self.asc(f"{top + 1}/{page.positions}")))
        shown = [self.line(page.lines[k], st) for k in page.screen(top)]
        shown += [self.row()] * (7 - len(shown))
        return [self.row(*title, color=GREEN), *shown, self.row((0, self.enc(G.HELP["TxtHelpScroll" if page.positions > 1 else "TxtHelpClose"])))]

    def dex_screen(self, left, top, row):
        rows = [self.row((1, self.pages["dex_rows"][sp]), *([(0, b"\xed")] if k == row else [])) for k, sp in enumerate(left[top:top + 7])]
        rows += [self.row()] * (7 - len(rows))
        return [self.row((0, self.enc("도감 안내 못 잡음")), (-1, self.asc(f"{top + row + 1}/{len(left)}")), color=GREEN), *rows,
                self.row((0, self.enc(G.HELP["TxtHelpDex"])))]


class Run:
    """명령 파일을 만들며 D마다 기대 화면을 쌓는다"""

    def __init__(self, guide):
        self.g, self.steps, self.want, self.seen = guide, [], [], {}
        self.st = {"caught": set(), "ram": {}}

    def key(self, *keys):
        self.steps += [f"K {k}" for k in keys]

    def write(self, addr, *values):
        self.steps.append(f"W {addr:04x} " + " ".join(f"{v:02x}" for v in values))
        self.st["ram"].update({addr + k: v for k, v in enumerate(values)})

    def caught(self, species):
        self.st["caught"] = set(species)
        self.steps.append(f"W {CAUGHT:04x} " + " ".join(f"{v:02x}" for v in wild_priority.bitmap(species)))

    def expect(self, name, screen):
        self.steps.append(f"D {name.replace(' ', '_')}")
        self.want.append((name, screen))

    def open_guide(self):
        self.steps += ["P START", "P DOWN", "P A"]

    def list(self, name, page, down=True, enter="A", leave="B"):
        """열려 있는 메뉴에서 A로 들어가 끝까지 보고 B로 나온다"""
        lines = set()

        def look(top):
            self.expect(f"{name}@{top + 1}", self.g.screen(page, top, self.st))
            lines.update(page.screen(top))
        self.key(enter)
        look(0)
        last = page.positions - 1
        if down and last:
            for top in range(1, last + 1):
                self.key("DOWN")
                look(top)
            assert lines == set(range(len(page.lines))), f"{name}: 아래 키로 못 보는 줄"
            self.key("DOWN")                        # 끝에서는 그대로
            look(last)
            top, step = last, 5 if page.repeat else 7
            while top:
                before = set(page.screen(top)[len(page.repeated(top)):])
                top = max(0, top - step)
                self.key("LEFT")
                look(top)
                assert set(page.screen(top)) | before >= set(range(top, max(before) + 1)), f"{name}: 왼쪽 키가 줄을 건너뜀"
        lines.clear()
        top = 0
        lines.update(page.screen(0))
        while top < last:
            top = min(last, top + 7 - len(page.repeated(top)))
            self.key("RIGHT")
            look(top)
        assert lines == set(range(len(page.lines))), f"{name}: 오른쪽 키로 못 보는 줄"
        self.key(leave)

    def go(self, rom, out, script):
        script.write_text("\n".join(self.steps) + "\n", encoding="utf-8", newline="\n")
        rel = lambda p: "/repos/" + p.resolve().relative_to(REPOS).as_posix()
        out.unlink(missing_ok=True)
        res = subprocess.run(["docker", "run", "--rm", "-m", "2g", "-v", f"{REPOS.as_posix()}:/repos", "-e", f"SCRIPT={rel(script)}",
                              "-e", f"OUT={rel(out)}", "mgba-headless", rel(rom), "/repos/pokegold/tools/kr_test/guide_screens.lua", "3000"],
                             capture_output=True, text=True)
        text = out.read_text().splitlines() if out.exists() else []
        if not text or text[-1] != "E":
            return [f"끝까지 못 감: {text[-1] if text else ''} (코드 {res.returncode}) {res.stderr[-300:]}"], [], {}
        errors, frames, memory, k, n = [], [], {}, 0, 0
        while text[k] != "E":
            if text[k].startswith("M "):
                _, name, *rest = text[k].split()
                memory[name] = rest
                k += 1
                continue
            frames.append(int(text[k].split()[-1]))
            got, (name, want) = [r.split() for r in text[k + 1:k + 10]], self.want[n]
            for r, (a, b) in enumerate(zip(got, want)):
                if b is None:
                    continue
                if b[0][1] == 0x7C:                      # 테두리 화면: 타일 두 칸 글자의 위쪽 검사는 하지 않는다
                    a = [x.rstrip("!") for x in a]
                line = [f"{c:x}{x:04x}" if x > 0xFF else f"{c:x}{x:02x}" for c, x in b]
                if a != line:
                    errors.append(f"{name} 줄 {r}: 화면 {self.g.show(a)} / 자료 {self.g.show(line)}")
            k, n = k + 10, n + 1
        if n != len(self.want):
            errors.append(f"화면 {n}/{len(self.want)}")
        return errors, frames, memory


def show(self, cells):
    back = {v: k for k, v in {**kr_charset.hangul(), **kr_charset.SYMBOLS, "%": G.PERCENT_CODE}.items()}
    one = {v: k for k, v in reversed(list(self.single.items())) if ord(k) < 0x3000}
    out, colors = "", "".join(c[0] for c in cells)
    for c in cells:
        x = int(c.rstrip("!")[1:], 16)
        out += (back.get(x) if x > 0xFF else " " if x == BLANK else one.get(x)) or "?"
        out += "!" if c.endswith("!") else ""
    return f"'{out}' 색 {colors}"


Guide.show = show


def states(species):
    """잡음 없음·일부·대부분"""
    s = sorted(species)
    return {"없음": set(), "일부": set(s[::2]), "대부분": {x for k, x in enumerate(s) if k % 7}}


def wild(g, r):
    r.open_guide()
    for name, caught in states(range(1, 252)).items():
        r.caught(caught)
        seen = set()
        for m, page in sorted(g.pages["wild"].items()):
            r.write(MAP, *m)
            key = page.key()
            r.list(f"이 맵 출현 {m} 잡음 {name}", page, down=key not in seen)
            seen.add(key)
            for top in range(page.positions):       # 물 머리 아래는 받는 곳
                shown = page.screen(top)
                for a, b in zip(shown, shown[1:]):
                    label = page.lines[a][1]
                    if page.lines[a][0] == "head" and any(label.startswith(g.enc(t)) for t in ("파도타기", "낡은", "좋은", "대단한")):
                        assert page.lines[b] == ("note", next(iter(G.method_note(g_text(g, label), g.enc)))), (m, top)
    r.write(MAP, *ROOM)


def g_text(g, raw):
    back = {v: k for k, v in kr_charset.hangul().items()}
    return "".join(back.get(c, " ") if c > 0xFF else " " for c in g.cells(raw))


def town(g, r):
    r.open_guide()
    r.key(*["DOWN"] * 4)
    seen = set()
    for m, lm in sorted(g.f.landmark_of.items()):
        page = g.pages["town"][lm]
        r.write(MAP, *m)
        r.list(f"마을 소개 {m}", page, down=lm not in seen)
        seen.add(lm)
    r.write(MAP, *ROOM)


def goal(g, r):
    r.open_guide()
    r.key("DOWN", "DOWN")
    flags = {}
    for (kind, name), *_ in G.GOALS:                 # 새 게임에서 이미 켜져 있는 플래그(은빛 산 레드)를 끈다
        flags[g.f.flag(kind, name)[0]] = 0
    for addr in flags:
        r.write(addr, 0)
    for k, page in enumerate(g.pages["goal"]):
        r.caught(range(1, 1 + [0, 9, 10, 99, 100, 251][k % 6]))
        r.list(f"다음 목표 {k + 1}", page)
        if k < len(G.GOALS):
            addr, mask = g.f.flag(*G.GOALS[k][0])
            flags[addr] |= mask
            r.write(addr, flags[addr])


def legend(g, r):
    page, f = g.pages["legend"], g.f
    r.open_guide()
    r.key("DOWN")
    fixed = [x for x in page.lines if x[0] == "legend" and x[3]]
    for x in fixed:
        r.write(x[2], 0)
    released, mask = f.flag("event", "EVENT_RELEASED_THE_BEASTS")
    r.write(released, 0)
    r.list("전설 새 게임", page)
    flags = {}
    for x in fixed:
        flags[x[2]] = flags.get(x[2], 0) | x[3]
    flags[released] = flags.get(released, 0) | mask
    for addr, v in flags.items():
        r.write(addr, v)
    roam = [x for x in page.lines if x[0] == "roam"]
    for x in roam:
        r.write(x[2], 0, 0, 0, 0)
    r.list("전설 사라짐", page)
    for species in (fixed[1][4], roam[0][3]), [x[4] for x in fixed] + [x[3] for x in roam]:
        r.caught(species)
        r.list(f"전설 잡음 {len(species)}", page)
    r.caught(())
    maps = sorted({(a, b) for a, b, *_ in f.grass_lv})
    for k in range(0, len(maps), 3):
        for i, x in enumerate(roam):
            r.write(x[2], x[3], 40, *maps[(k + i) % len(maps)])
        r.list(f"전설 배회 {k // 3}", page, down=k == 0)


def dex(g, r):
    r.open_guide()
    r.key("DOWN", "DOWN", "DOWN")
    for name, caught in states(range(1, 252)).items():
        r.caught(caught)
        left = [sp for sp in range(1, 252) if sp not in caught]
        top, row = 0, 0

        def look():
            r.expect(f"도감 목록 {name} {top + row + 1}", g.dex_screen(left, top, row))

        def move(key, n):
            nonlocal top, row
            i = max(0, min(len(left) - 1, top + row + n))
            t = max(0, min(max(0, len(left) - 7), i - row))
            top, row = t, i - t
            r.key(key)
            look()
        r.key("A")
        look()
        for k, sp in enumerate(left):
            r.list(f"도감 {sp} 잡음 {name}", g.pages["dex"][sp], down=name == "없음")
            look()
            if k + 1 < len(left):
                move("DOWN", 1)
        move("DOWN", 1)
        while top + row:
            move("LEFT", -7)
        move("RIGHT", 7)
        move("RIGHT", 7)
        move("UP", -1)
        r.key("B")
    r.caught(range(1, 252))
    r.list("도감 모두 잡음", g.pages["dex_all"])


def field(g, r):
    r.steps += ["P START", "M menu0", "P B", "M field0", "P START", "P DOWN", "M item0", "P A"]
    for k in range(5):
        r.key("A", "RIGHT", "B", "DOWN")
    r.steps += ["P B", "M item1", "P UP", "M menu1", "P B", "M field1", "P LEFT", "P LEFT", "M walk"]


def menu(g, r):
    """첫 메뉴와 시간·요일(테두리 화면): 글과 커서, 시각 바꾸기 네 칸. 줄마다 테두리 안쪽만, 비교하지 않는 줄은 None"""
    items = ["이 맵 출현", "전설·환상", "다음 목표", "도감 안내", "마을 소개", "시간·요일"]
    days = [f"{x}요일" for x in "일월화수목금토"]
    frame = lambda *parts: g.row((0, b"\x7c"), (19, b"\x7c"), *parts)

    def first(cursor):
        rows = [frame((4, g.enc(t)), *([(2, b"\xed")] if k == cursor else [])) for k, t in enumerate(items)]
        r.expect(f"메뉴 {cursor + 1}", [None, None, *rows, None])

    def clock(name, cursor, day, time):
        texts = ["아침으로 (7시)", "낮으로 (12시)", "밤으로 (22시)", "요일 바꾸기 (다음 날)"]
        rows = [frame((4, g.enc(t)), *([(2, b"\xed")] if k == cursor else [])) for k, t in enumerate(texts)]
        now = frame((3, g.enc("지금")), (7, g.enc(days[day])), (13, g.asc(time[:2])), (15, b"\x9c"), (16, g.asc(time[3:])))
        r.expect(name, [None, None, now, None, *rows, None])
    r.open_guide()
    for k in range(6):
        first(k)
        r.key("DOWN")
    first(0)
    r.key("UP")
    first(5)
    r.key("A")
    for k, time in enumerate(("07:00", "12:00", "22:00")):
        r.key("A")
        clock(f"시간 {time}", k, 0, time)
        r.key("DOWN")
    for day in (1, 2, 3, 4, 5, 6, 0):
        r.key("A")
        clock(f"요일 {day}", 3, day, "22:00")
    r.key("B")
    first(5)


def data_checks(g):
    """후보 묶음을 이 ROM의 표에서 따로 읽은 것과, 도감 상세를 이 맵 출현과 대조"""
    raw = {}
    o = wild_priority.WILD
    for kind in ("grass", "water", "grass", "water"):
        while g.rom[o] != 0xFF:
            m, first, n, times = (g.rom[o], g.rom[o + 1]), o + (5 if kind == "grass" else 3), 7 if kind == "grass" else 3, 3 if kind == "grass" else 1
            for t in range(times):
                slots = [(g.rom[first + 2 * (t * n + k)], g.rom[first + 2 * (t * n + k) + 1]) for k in range(n)]
                raw.setdefault(m, []).append(slots)
            o = first + 2 * n * times
        o += 1
    fishing = [set(x[3]) for x in wild_priority.candidates(g.rom)[0] if x[0].startswith("route42_rod")]
    count = 0
    for m, slots in raw.items():
        rod = False
        for line in g.pages["wild"][m].lines:
            if line[0] == "head":
                rod = any(line[1].startswith(g.enc(t)) for t in ("낡은", "좋은", "대단한"))
            if line[0] != "mon":
                continue
            if rod:
                assert m != (2, 5) or set(line[3]) in fishing, (m, line)
                continue
            shown = set()
            for s in slots:
                if {sp for _, sp in s} == set(line[3]):
                    lv = [x for x, sp in s if sp == line[2]]
                    shown.add(g.asc(f"Lv{min(lv)}" + (f"-{max(lv)}" if max(lv) > min(lv) else "")))
            assert any(line[1].endswith(x) for x in shown), (m, line)
            count += 1
    places = 0
    for sp, page in g.pages["dex"].items():
        full = {}
        for m, sections in g.full.items():
            for _, rows in sections:
                for row in rows:
                    if row[0] == sp:
                        full.setdefault(g.f.landmark_of[m], set()).add(row[3])
        every = set().union(*full.values()) if full else set()
        for line in page.lines:
            if line[0] == "place":
                assert line[2] == sp and line[3] in every, (sp, line)
                places += 1
        assert bool(full) == any(line[0] == "place" for line in page.lines), sp
    return f"표와 같은 풀숲·파도타기 줄 {count}, 도감 상세 장소 줄 {places}"


PARTS = {"menu": menu, "wild": wild, "town": town, "goal": goal, "legend": legend, "dex": dex, "field": field}
SHOTS = {"wild_route32": (0, (10, 1), 0, 0), "wild_route32_end": (0, (10, 1), 9, 0), "legend": (1, None, 0, 0),
         "goal": (2, None, 0, 0), "dex_list": (3, None, 0, 0), "town_goldenrod": (4, (11, 2), 0, 0)}


def shots(g, rom, base, name, folder):
    """캡처: 3세대와 나란히 볼 화면"""
    r = Run(g)
    folder.mkdir(parents=True, exist_ok=True)
    rel = lambda n: "S /repos/" + (folder / f"{name}_{n}.png").resolve().relative_to(REPOS).as_posix()
    r.caught([19, 41, 129, 144])
    released, mask = g.f.flag("event", "EVENT_RELEASED_THE_BEASTS")
    r.open_guide()
    r.steps.append(rel("menu"))
    at = 0
    for n, (item, m, downs, _) in SHOTS.items():
        r.key(*["DOWN"] * (item - at))
        at = item
        if m:
            r.write(MAP, *m)
        if n == "goal":
            for (kind, flag), *_ in G.GOALS[:12]:
                a, v = g.f.flag(kind, flag)
                r.write(a, r.st["ram"].get(a, 0) | v)
        r.key("A", *["DOWN"] * downs)
        r.steps += ["N 10", rel(n)]
        if n == "dex_list":
            r.key("RIGHT", "RIGHT", "DOWN", "A")
            r.steps += ["N 10", rel("dex_detail")]
            r.key("B")
        r.key("B")
    r.write(MAP, *ROOM)
    r.key("DOWN", "A")
    r.steps += ["N 10", rel("time")]
    return r.go(rom, base / "shots.txt", base / "shots.steps")[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rom", required=True, type=Path)
    ap.add_argument("--name", required=True, choices=("gold", "silver"))
    ap.add_argument("--only", default=",".join(PARTS))
    ap.add_argument("--shots", type=Path)
    a = ap.parse_args()
    g = Guide(a.rom.read_bytes(), a.name)
    g.full = G.map_sections(g.f, False)
    base = ROOT / ".build/guide_screens" / a.name
    base.mkdir(parents=True, exist_ok=True)
    print("PASS 자료:", data_checks(g))
    bad = 0
    for part in a.only.split(","):
        r = Run(g)
        PARTS[part](g, r)
        errors, frames, memory = r.go(a.rom, base / f"{part}.txt", base / f"{part}.steps")
        if part == "field" and memory:
            for x in ("menu", "field", "item"):
                for what, p, q in zip(("팔레트", "글꼴", "화면"), memory[x + "0"], memory[x + "1"]):
                    if p != q:
                        errors.append(f"{x}: {what}가 열기 전과 다름")
            if memory["walk"][3] == memory["field1"][3]:
                errors.append("걸을 수 없음")
        timed = sorted(x for x in frames if x)
        note = f", 다시 그리기 {timed[len(timed) // 2]}프레임(가장 긴 것 {timed[-1]})" if timed else ""
        print("FAIL" if errors else "PASS", a.name, part, f"화면 {len(r.want)}{note}" + (f", 어긋남 {len(errors)}" if errors else ""))
        for e in errors[:8]:
            print("   ", e)
        bad += bool(errors)
    if a.shots:
        errors = shots(g, a.rom, base, a.name, a.shots)
        print("캡처", errors or a.shots)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()

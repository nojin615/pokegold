-- 전설·환상 자리 캡처(한국어판 골드·실버 개조, mgba-headless) — legend_spots.py가 자리마다 한 번씩 돌린다.
-- 시험 사본 ROM(웅취 스크립트 머리 = warp 맵·칸)에서: 새 게임 → 방(24,7) → 메모리에 파티 한 마리와 중요도구
--   (웅취·은빛날개·무지개빛날개)를 쓰고 START → 가방 → 중요도구 → 웅취 → 쓰다 → 그 맵 그 칸으로 이동
-- 도착(맵 번호 = GROUP·MAP)하면 OUT/result.txt에 맵·좌표를 적고 OUT/spot.png(자리 화면), 그 뒤 위를 보고 A(말 걸기 —
--   울음 대사·전투)를 누르며 30프레임마다 OUT/NNN.png. MODE=walk면 A 없이 위로 한 칸만 걷는다(불탄 탑 지하 이벤트 칸).
local OUT = os.getenv("OUT")
local GROUP, MAP = tonumber(os.getenv("GROUP")), tonumber(os.getenv("MAP"))
local MODE = os.getenv("MODE") or "talk"
-- FLAG_AT·FLAG_BIT: 파티를 쓸 때 함께 켤 이벤트 플래그(사천왕 클리어 — 세레비는 그 뒤에만 나온다), BATTLE: wBattleMode 주소
-- → OUT/battle.txt에 `battle=0|1`(말을 건 뒤 야생 전투가 열렸는가)
local FLAG_AT, FLAG_BIT = tonumber(os.getenv("FLAG_AT") or "", 16), tonumber(os.getenv("FLAG_BIT") or "", 16)
local BATTLE = tonumber(os.getenv("BATTLE") or "", 16)
local fought = 0
local K = C.GBA_KEY
local arrived, there, n = nil, nil, 0
local held = {}
local M = 0xDB27                                   -- 한국어판 wPartyMon1
local function press(k, f, len) emu:addKey(K[k]); held[K[k]] = f + (len or 6) end
local function cave() emu:write8(0xD140, 4); for i = 0, 3 do emu:write8(0xD202 + i, 25) end end   -- 웅취는 풀숲·동굴에서만 써진다
local function write()
  for i = 0, 47 do emu:write8(M + i, 0) end
  emu:write8(0xDB1F, 1); emu:write8(0xDB20, 0x9B); emu:write8(0xDB21, 0xFF)                        -- 브케인 Lv50
  emu:write8(M, 0x9B); emu:write8(M + 2, 0x21); emu:write8(M + 23, 35)
  emu:write8(M + 8, 0x01); emu:write8(M + 9, 0xE8); emu:write8(M + 10, 0x48)
  emu:write8(M + 21, 0xFF); emu:write8(M + 22, 0xFF); emu:write8(M + 27, 70); emu:write8(M + 31, 50)
  emu:write8(M + 35, 150); emu:write8(M + 37, 150)
  for i = 0, 4 do emu:write8(M + 39 + 2 * i, 100) end
  for _, a in ipairs({ 0xDC47, 0xDC89 }) do emu:write8(a, 0x01); emu:write8(a + 1, 0x01); emu:write8(a + 2, 0x50) end
  -- 중요도구: 웅취 0x19, 은빛날개 0x47, 무지개빛날개 0xB2(루기아·칠색조는 날개를 가졌을 때만 나타난다)
  emu:write8(0xD694, 3); emu:write8(0xD695, 0x19); emu:write8(0xD696, 0x47); emu:write8(0xD697, 0xB2); emu:write8(0xD698, 0xFF)
  emu:write8(0xDE17, 0xF3); emu:write8(0xDE18, 40)
  if FLAG_AT then emu:write8(FLAG_AT, emu:read8(FLAG_AT) | FLAG_BIT) end
  cave()
end
local seq = { {60, "B"}, {120, "B"}, {200, "WRITE"}, {260, "START"}, {300, "DOWN"}, {340, "A"}, {440, "RIGHT"}, {500, "RIGHT"},
              {580, "A"}, {660, "A"}, {760, "A"} }
callbacks:add("frame", function()
  local f = emu:currentFrame()
  for k, at in pairs(held) do if f >= at then emu:clearKey(k); held[k] = nil end end
  if not arrived then
    if f > 2000 and emu:read8(0xDAFD) == 24 and emu:read8(0xDAFE) == 7 then arrived = f; return end
    if f > 200 and f % 40 == 0 then press("A", f) end
    if f > 2000 and f % 300 == 150 then press("START", f) end
    if f > 20000 then emu:screenshot(OUT .. "noroom.png"); os.exit(0) end
    return
  end
  local t = f - arrived
  if not there then
    for _, s in ipairs(seq) do
      if s[1] == t then if s[2] == "WRITE" then write() else press(s[2], f) end end
    end
    if t >= 560 and t <= 900 then cave() end
    if t > 900 and emu:read8(0xDAFD) == GROUP and emu:read8(0xDAFE) == MAP then there = f end
    if t > 900 and t % 120 == 0 then press("A", f) end
    if t > 3000 then emu:screenshot(OUT .. "nowarp.png"); os.exit(0) end
    return
  end
  local u = f - there
  if u == 150 then
    local lg = io.open(OUT .. "result.txt", "w")
    lg:write(string.format("group=%d map=%d x=%d y=%d\n", emu:read8(0xDAFD), emu:read8(0xDAFE), emu:read8(0xDB00), emu:read8(0xDAFF)))
    lg:close()
    emu:screenshot(OUT .. "spot.png")
  end
  if u == 160 then press("UP", f, MODE == "walk" and 12 or 4) end
  if MODE == "talk" and u >= 220 and u <= 1000 and (u - 220) % 70 == 0 then press("A", f) end
  if u >= 180 and u % 30 == 0 then n = n + 1; emu:screenshot(string.format("%s%03d.png", OUT, n)) end
  if BATTLE and u > 220 and emu:read8(BATTLE) ~= 0 then fought = 1 end
  if u >= 1500 then
    if BATTLE then local lg = io.open(OUT .. "battle.txt", "w"); lg:write("battle=" .. fought .. "\n"); lg:close() end
    os.exit(0)
  end
end)

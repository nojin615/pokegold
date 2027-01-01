-- 상점 판매 목록 캡처(한국어판 골드·실버 개조, mgba-headless) — mart_shots.py가 점원마다 한 번씩 돌린다.
-- legend_spots.lua와 같은 방법(시험 사본: 웅취 = 그 맵 그 칸으로 이동)으로 점원 앞 칸에 선 뒤 KEYS(쉼표로 나눈 키, 70프레임 간격)를 누른다:
-- ITEMS·TMS(한국어판 wNumItems·wTMsHMs 주소)를 주면 끝날 때 가방 내용을 OUT/bag.txt에 적는다(사 보기 시험)
--   점원 쪽 방향키 → A(말 걸기) → A(사다) → DOWN…(목록 넘기기). 30프레임마다 OUT/NNN.png, 도착 맵·좌표는 OUT/result.txt
local OUT = os.getenv("OUT")
local GROUP, MAP = tonumber(os.getenv("GROUP")), tonumber(os.getenv("MAP"))
local KEYS = {}
for k in os.getenv("KEYS"):gmatch("[^,]+") do KEYS[#KEYS + 1] = k end
local K = C.GBA_KEY
-- coins.py용: COINS·MONEY(도착 뒤 넣을 동전·돈), POKE("키번호:주소=값;…" — 그 키를 누른 뒤로 매 프레임 쓴다), 키 "-"는 쉬기.
-- 키마다 그 직전의 돈·동전·화면 글자 칸(C3A0~)을 OUT/state.txt에 한 줄씩 적는다
local COINS, MONEY = tonumber(os.getenv("COINS") or ""), tonumber(os.getenv("MONEY") or "")
local POKE = {}
for k, a, v in (os.getenv("POKE") or ""):gmatch("(%d+):(%x+)=(%x+)") do POKE[#POKE + 1] = { tonumber(k), tonumber(a, 16), tonumber(v, 16) } end
local function rd(a, n) local v = 0; for i = 0, n - 1 do v = v * 256 + emu:read8(a + i) end; return v end
local function wr(a, n, v) for i = n - 1, 0, -1 do emu:write8(a + i, v % 256); v = v // 256 end end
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
    lg:write(string.format("group=%d map=%d x=%d y=%d"..string.char(10), emu:read8(0xDAFD), emu:read8(0xDAFE), emu:read8(0xDB00), emu:read8(0xDAFF)))
    lg:close()
  end
  if u == 100 and COINS then
    emu:write8(0xD694, 4); emu:write8(0xD698, 0x36); emu:write8(0xD699, 0xFF)                      -- 동전케이스
    wr(0xD62D, 2, COINS); wr(0xD626, 3, MONEY)
  end
  for _, p in ipairs(POKE) do if u >= 160 + 70 * (p[1] - 1) then emu:write8(p[2], p[3]) end end
  if u >= 160 and (u - 160) % 70 == 0 then
    local k = KEYS[(u - 160) // 70 + 1]
    if COINS then
      local lg, s = io.open(OUT .. "state.txt", "a"), {}
      for i = 0, 359 do s[#s + 1] = string.format("%02x", emu:read8(0xC3A0 + i)) end
      lg:write(string.format("%d %s %d %d %s"..string.char(10), (u - 160) // 70 + 1, k or "END", rd(0xD62D, 2), rd(0xD626, 3), table.concat(s)))
      lg:close()
    end
    if k == "-" then elseif k then press(k, f, 6) elseif u > 160 + 70 * #KEYS + 60 then
      local items, tms = tonumber(os.getenv("ITEMS") or "", 16), tonumber(os.getenv("TMS") or "", 16)
      if items then                                  -- 산 뒤 가방: 도구 주머니(번호:개수 …)와 기술머신 개수(TM01~TM50)
        local lg = io.open(OUT .. "bag.txt", "w")
        local t = {}
        for i = 0, emu:read8(items) - 1 do t[#t + 1] = string.format("%02x:%d", emu:read8(items + 1 + 2 * i), emu:read8(items + 2 + 2 * i)) end
        lg:write("items " .. table.concat(t, " ") .. string.char(10))
        t = {}
        for i = 0, 49 do if emu:read8(tms + i) > 0 then t[#t + 1] = string.format("TM%02d:%d", i + 1, emu:read8(tms + i)) end end
        lg:write("tms " .. table.concat(t, " ") .. string.char(10))
        lg:close()
      end
      os.exit(0)
    end
  end
  if u >= 150 and u % 35 == 0 then n = n + 1; emu:screenshot(string.format("%s%03d.png", OUT, n)) end
end)

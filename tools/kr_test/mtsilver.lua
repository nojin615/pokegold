-- 은빛산 가는 길 시험(한국어판 골드·실버 개조, mgba-headless) — mtsilver.py가 경우마다 돌린다.
-- 새 게임 → 방(24,7) → 메모리에 파티 한 마리·웅취·배지(JOHTO·KANTO 값)를 쓰고 웅취를 쓴다(시험 사본: 웅취 = 이동).
-- MODE=oak  : 오박사 연구소 (4,3)에 도착 → 위를 보고 A로 오박사와 끝까지 대화 → 은빛산 플래그 값을 적고,
--             GATE=1이면 웅취를 한 번 더 써(시험 사본이 플래그를 보고 게이트로 보냄) 게이트 단계로 간다
-- 게이트 단계(MODE=gate는 여기부터): 챔피언로드 게이트 (8,5) 도착 → 왼쪽으로 걸어 x<=2면 아래로 → 맵이 바뀔 때까지.
--             150프레임 동안 x가 안 줄면 막힌 것 — 왼쪽을 본 채 A(말 걸기)
-- OUT/result.txt: oak_flag(오박사 대화 뒤 플래그)·끝 맵·좌표·플래그, OUT/<단계>_NNN.png 30프레임마다
local OUT = os.getenv("OUT")
local MODE = os.getenv("MODE")
local GATE = os.getenv("GATE") == "1"
local JOHTO, KANTO = tonumber(os.getenv("JOHTO")), tonumber(os.getenv("KANTO"))
local BADGES = tonumber(os.getenv("BADGES"), 16)          -- wJohtoBadges (wKantoBadges is the next byte)
local FLAG_AT, FLAG_BIT = tonumber(os.getenv("FLAG_AT"), 16), tonumber(os.getenv("FLAG_BIT"), 16)
local K = C.GBA_KEY
local arrived, n = nil, 0
local held = {}
local M = 0xDB27
local phase, p0 = "use1", 0
local oak_flag = -1
local lastx, lastmove = -1, 0
local function rd(a) return emu.memory.wram:read8(a - 0xC000) end
local function press(k, f, len) emu:addKey(K[k]); held[K[k]] = f + (len or 6) end
local function cave() emu:write8(0xD140, 4); for i = 0, 3 do emu:write8(0xD202 + i, 25) end end
local function map() return emu:read8(0xDAFD), emu:read8(0xDAFE) end
local function flag() return (rd(FLAG_AT) & FLAG_BIT) ~= 0 and 1 or 0 end
local function shot(tag) n = n + 1; emu:screenshot(string.format("%s%s_%03d.png", OUT, tag, n)) end
local function finish(tag)
  local g, m = map()
  local lg = io.open(OUT .. "result.txt", "w")
  lg:write(string.format("%s oak_flag=%d group=%d map=%d x=%d y=%d flag=%d\n", tag, oak_flag, g, m, emu:read8(0xDB00), emu:read8(0xDAFF), flag()))
  lg:close()
  emu:screenshot(OUT .. "end.png")
  os.exit(0)
end
local function write()
  for i = 0, 47 do emu:write8(M + i, 0) end
  emu:write8(0xDB1F, 1); emu:write8(0xDB20, 0x9B); emu:write8(0xDB21, 0xFF)
  emu:write8(M, 0x9B); emu:write8(M + 2, 0x21); emu:write8(M + 23, 35)
  emu:write8(M + 8, 0x01); emu:write8(M + 9, 0xE8); emu:write8(M + 10, 0x48)
  emu:write8(M + 21, 0xFF); emu:write8(M + 22, 0xFF); emu:write8(M + 27, 70); emu:write8(M + 31, 50)
  emu:write8(M + 35, 150); emu:write8(M + 37, 150)
  for i = 0, 4 do emu:write8(M + 39 + 2 * i, 100) end
  for _, a in ipairs({ 0xDC47, 0xDC89 }) do emu:write8(a, 0x01); emu:write8(a + 1, 0x01); emu:write8(a + 2, 0x50) end
  emu:write8(0xD694, 1); emu:write8(0xD695, 0x19); emu:write8(0xD696, 0xFF)
  emu:write8(BADGES, JOHTO); emu:write8(BADGES + 1, KANTO)
  cave()
end
local seq = { {60, "B"}, {120, "B"}, {200, "WRITE"}, {260, "START"}, {300, "DOWN"}, {340, "A"}, {440, "RIGHT"}, {500, "RIGHT"},
              {580, "A"}, {660, "A"}, {760, "A"} }
local function go(p, f) phase, p0, lastmove = p, f, f end
callbacks:add("frame", function()
  local f = emu:currentFrame()
  for k, at in pairs(held) do if f >= at then emu:clearKey(k); held[k] = nil end end
  if not arrived then
    if f > 2000 and emu:read8(0xDAFD) == 24 and emu:read8(0xDAFE) == 7 then arrived = f; p0 = f; return end
    if f > 200 and f % 40 == 0 then press("A", f) end
    if f > 2000 and f % 300 == 150 then press("START", f) end
    if f > 20000 then finish("noroom") end
    return
  end
  local t = f - p0
  local g, m = map()
  if phase == "use1" then
    for _, s in ipairs(seq) do
      if s[1] == t then if s[2] == "WRITE" then write() else press(s[2], f) end end
    end
    if t >= 560 and t <= 900 then cave() end
    if t > 900 and g == 13 and m == 6 then go("oak", f) end
    if t > 900 and g == 23 and m == 13 then go("gate", f) end
    if t > 3000 then finish("nowarp") end
  elseif phase == "oak" then
    if t == 150 then shot("oak") end
    if t == 160 then press("UP", f, 4) end
    if t >= 220 and t <= 3000 and (t - 220) % 60 == 0 then press("A", f) end
    if t >= 220 and t <= 3000 and (t - 220) % 60 == 30 then press("B", f) end   -- 도감 평가 화면·예/아니오는 B로 닫는다
    if t >= 180 and t % 30 == 0 and t <= 3000 then shot("oak") end
    if t == 3100 then
      oak_flag = flag()
      if not GATE then finish("oak") end
      go("use2", f)
    end
  elseif phase == "use2" then                      -- START 메뉴·가방은 마지막 칸(가방 → 중요도구 → 웅취)을 기억한다
    if t <= 600 and t % 40 == 20 then press("B", f) end   -- 연타가 오박사에게 다시 말을 걸었으면 B로 끝까지 넘긴다
    for _, s in ipairs({ {700, "START"}, {780, "A"}, {880, "A"}, {960, "A"}, {1060, "A"} }) do
      if s[1] == t then press(s[2], f) end
    end
    if t >= 680 and t <= 1400 then cave() end
    if t % 30 == 0 then shot("use2") end
    if g == 23 and m == 13 then go("gate", f) end
    if t > 2200 then finish("nowarp2") end
  elseif phase == "gate" then
    local x, y = emu:read8(0xDB00), emu:read8(0xDAFF)
    if g ~= 23 or m ~= 13 then go("through", f); return end
    if t == 150 then shot("gate"); lastx, lastmove = x, f end
    if t > 150 then
      if x ~= lastx then lastx, lastmove = x, f end
      if x > 2 and f - lastmove < 150 then emu:addKey(K.LEFT); held[K.LEFT] = f + 2
      elseif x <= 2 then emu:addKey(K.DOWN); held[K.DOWN] = f + 2
      else                                          -- 막힘: 말 걸기
        if (f - lastmove) % 80 == 0 and f - lastmove <= 400 then press("A", f) end
        if f - lastmove > 700 then finish("blocked") end
      end
      if t % 30 == 0 then shot("gate") end
    end
    if t > 4000 then finish("gate_timeout") end
  elseif phase == "through" then
    if t % 30 == 0 then shot("route") end
    if t >= 300 then finish("through") end
  end
end)

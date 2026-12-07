-- 공박사 대화 시험(한국어판 골드·실버 개조, mgba-headless) — elm.py가 경우마다 시험 사본(웅취를 쓰면 공박사 스크립트가 돎)으로 돌린다.
-- 새 게임 → 방(24,7) → 메모리에 파티 한 마리·웅취·WRITES(주소:값 OR 목록) → START → 가방 → 중요도구 → 웅취 → 쓰다 → A 반복
-- 끝(2600프레임)에 OUT/result.txt: 중요도구 목록·FLAGS(주소:마스크)의 값
local OUT = os.getenv("OUT")
local K = C.GBA_KEY
local arrived, n = nil, 0
local held = {}
local M = 0xDB27
local function rd(a) return emu.memory.wram:read8(a - 0xC000) end
local function press(k, f, len) emu:addKey(K[k]); held[K[k]] = f + (len or 6) end
local function pairs_of(s) local t = {}; for a, b in (s or ""):gmatch("(%x+):(%x+)") do t[#t + 1] = { tonumber(a, 16), tonumber(b, 16) } end; return t end
local WRITES, FLAGS = pairs_of(os.getenv("WRITES")), pairs_of(os.getenv("FLAGS"))
local function write()
  for i = 0, 47 do emu:write8(M + i, 0) end
  emu:write8(0xDB1F, 1); emu:write8(0xDB20, 0x9B); emu:write8(0xDB21, 0xFF)
  emu:write8(M, 0x9B); emu:write8(M + 2, 0x21); emu:write8(M + 23, 35); emu:write8(M + 31, 5); emu:write8(M + 35, 20); emu:write8(M + 37, 20)
  for _, a in ipairs({ 0xDC47, 0xDC89 }) do emu:write8(a, 0x01); emu:write8(a + 1, 0x01); emu:write8(a + 2, 0x50) end
  emu:write8(0xD694, 1); emu:write8(0xD695, 0x19); emu:write8(0xD696, 0xFF)       -- 웅취
  for _, w in ipairs(WRITES) do emu:write8(w[1], emu:read8(w[1]) | w[2]) end
end
local seq = { {60, "B"}, {120, "B"}, {200, "WRITE"}, {260, "START"}, {300, "DOWN"}, {340, "A"}, {440, "RIGHT"}, {500, "RIGHT"}, {580, "A"}, {660, "A"} }
callbacks:add("frame", function()
  local f = emu:currentFrame()
  for k, at in pairs(held) do if f >= at then emu:clearKey(k); held[k] = nil end end
  if not arrived then
    if f > 2000 and emu:read8(0xDAFD) == 24 and emu:read8(0xDAFE) == 7 then arrived = f; return end
    if f > 200 and f % 40 == 0 then press("A", f) end
    if f > 2000 and f % 300 == 150 then press("START", f) end
    if f > 20000 then os.exit(0) end
    return
  end
  local t = f - arrived
  for _, s in ipairs(seq) do
    if s[1] == t then if s[2] == "WRITE" then write() else press(s[2], f) end end
  end
  if t > 760 and t % 120 == 0 and t < 2300 then press("A", f) end
  if t >= 700 and t % 30 == 0 then n = n + 1; emu:screenshot(string.format("%s%03d.png", OUT, n)) end
  if t >= 2600 then
    local lg = io.open(OUT .. "result.txt", "w")
    local keys = {}
    for i = 1, rd(0xD694) do keys[#keys + 1] = string.format("%02x", rd(0xD694 + i)) end
    lg:write("keyitems=" .. table.concat(keys, ","))
    for _, fl in ipairs(FLAGS) do lg:write(string.format(" %04x:%02x=%d", fl[1], fl[2], (rd(fl[1]) & fl[2]) ~= 0 and 1 or 0)) end
    lg:write("\n"); lg:close()
    os.exit(0)
  end
end)

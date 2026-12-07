-- 통신 진화 레벨업 시험(한국어판 골드·실버 개조, mgba-headless) — tradeevo.py가 경우마다 한 번씩 돌린다.
-- 새 게임 → 방(24,7) 도착 → 메모리에 파티 한 마리(SPECIES·LEVEL·ITEM)와 가방을 쓰고
--   MODE=candy: START → 가방 → 이상한사탕 → 쓰다 → 그 포켓몬
--   MODE=stone: 같은 순서로 가방 첫 칸(BAG 도구 번호 — 진화의 돌)을 씀
--   MODE=battle: 웅취(중요도구)로 배회 라이코 Lv5와 전투 → 파괴광선 한 방 → 전투 레벨업
-- 끝에 OUT/result.txt에 파티 종·지닌 도구·레벨을 적는다(진화하면 종이 바뀐 뒤 600프레임, 아니면 3600프레임(전투 7000)에서).
local OUT = os.getenv("OUT")
local MODE = os.getenv("MODE") or "candy"
local SPECIES = tonumber(os.getenv("SPECIES"))
local LEVEL = tonumber(os.getenv("LEVEL"))
local ITEM = tonumber(os.getenv("ITEM") or "0")
local BAG = tonumber(os.getenv("BAG") or "0x20")   -- 0x20 이상한사탕
local EXP = tonumber(os.getenv("EXP") or "0")
local K = C.GBA_KEY
local arrived, n, changed = nil, 0, nil
local held = {}
local M = 0xDB27                                   -- 한국어판 wPartyMon1
-- 읽기는 WRAM 뱅크 1을 직접(가방 등은 WRAM 뱅크를 바꿔 0xD000대 버스 읽기가 다른 뱅크를 본다)
local function rd(a) return emu.memory.wram:read8(a - 0xC000) end
local function press(k, f, len) emu:addKey(K[k]); held[K[k]] = f + (len or 6) end
local function cave() emu:write8(0xD140, 4); emu:write8(0xDAFE, 3); for i = 0, 3 do emu:write8(0xD202 + i, 25) end end
local function result(tag)
  local lg = io.open(OUT .. "result.txt", "w")
  lg:write(string.format("%s count=%d species=%d item=%d level=%d\n", tag, rd(0xDB1F), rd(M), rd(M + 1), rd(M + 31)))
  lg:close()
  emu:screenshot(OUT .. "end.png")
  os.exit(0)
end
local function write()
  for i = 0, 47 do emu:write8(M + i, 0) end
  emu:write8(0xDB1F, 1); emu:write8(0xDB20, SPECIES); emu:write8(0xDB21, 0xFF)
  emu:write8(M, SPECIES); emu:write8(M + 1, ITEM); emu:write8(M + 2, 0x3F); emu:write8(M + 23, 5)        -- 파괴광선
  emu:write8(M + 8, EXP >> 16); emu:write8(M + 9, (EXP >> 8) & 0xFF); emu:write8(M + 10, EXP & 0xFF)
  emu:write8(M + 21, 0xFF); emu:write8(M + 22, 0xFF); emu:write8(M + 27, 70); emu:write8(M + 31, LEVEL)
  emu:write8(M + 35, 150); emu:write8(M + 37, 150)
  for i = 0, 4 do emu:write8(M + 38 + 2 * i, 3); emu:write8(M + 39 + 2 * i, 100) end                     -- 능력치 868
  for _, a in ipairs({ 0xDC47, 0xDC89 }) do emu:write8(a, 0x01); emu:write8(a + 1, 0x01); emu:write8(a + 2, 0x50) end
  emu:write8(0xD66A, 1); emu:write8(0xD66B, BAG); emu:write8(0xD66C, 1); emu:write8(0xD66D, 0xFF)       -- 도구 주머니 한 칸·1개
  if MODE == "battle" then
    emu:write8(0xD694, 1); emu:write8(0xD695, 0x19); emu:write8(0xD696, 0xFF)                            -- 웅취
    emu:write8(0xDE17, 0xF3); emu:write8(0xDE18, 5)                                                      -- 배회 라이코 Lv5
    cave()
  end
end
local seq = { {60, "B"}, {120, "B"}, {200, "WRITE"}, {260, "START"}, {300, "DOWN"}, {340, "A"} }
if MODE == "battle" then
  for _, s in ipairs({ {440, "RIGHT"}, {500, "RIGHT"}, {580, "A"}, {660, "A"}, {760, "A"} }) do seq[#seq + 1] = s end
else
  for _, s in ipairs({ {440, "A"}, {540, "A"}, {680, "A"} }) do seq[#seq + 1] = s end
end
callbacks:add("frame", function()
  local f = emu:currentFrame()
  for k, at in pairs(held) do if f >= at then emu:clearKey(k); held[k] = nil end end
  if not arrived then
    if f > 2000 and emu:read8(0xDAFD) == 24 and emu:read8(0xDAFE) == 7 then arrived = f; return end
    if f > 200 and f % 40 == 0 then press("A", f) end
    if f > 2000 and f % 300 == 150 then press("START", f) end
    if f > 20000 then result("noroom") end
    return
  end
  local t = f - arrived
  for _, s in ipairs(seq) do
    if s[1] == t then if s[2] == "WRITE" then write() else press(s[2], f) end end
  end
  if MODE == "battle" and t >= 560 and t <= 900 then cave() end
  if t > 800 and t % 120 == 0 then press("A", f) end
  if t > 200 and not changed and rd(M) ~= SPECIES then changed = t end
  if t % 40 == 0 then n = n + 1; emu:screenshot(string.format("%s%03d.png", OUT, n)) end
  if changed and t >= changed + 600 then result("evolved") end
  if t >= (MODE == "battle" and 7000 or 3600) then result("timeout") end
end)

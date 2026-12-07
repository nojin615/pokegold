-- 공략 메뉴 화면 넘겨 찍기(한국어판 골드·실버 개조, mgba-headless) — guide_pages.py가 항목·상태마다 돌린다.
-- 새 게임 → 방(24,7) → WRITES(주소:값, 16진) 쓰기 → START → 공략 → MENU번째 항목(아래로 MENU칸) → A →
-- PAGES쪽을 오른쪽으로 넘기며 쪽마다 OUT/pNN.png + OUT/pNN.txt(화면 타일 18줄 × 20칸, 16진)
local OUT = os.getenv("OUT")
local MENU = tonumber(os.getenv("MENU") or "0")
local PAGES = tonumber(os.getenv("PAGES") or "1")
local K = C.GBA_KEY
local arrived, n = nil, 0
local held = {}
local writes = {}
for a, v in (os.getenv("WRITES") or ""):gmatch("(%x+):(%x+)") do writes[#writes + 1] = { tonumber(a, 16), tonumber(v, 16) } end
local function press(k, f, len) emu:addKey(K[k]); held[K[k]] = f + (len or 6) end
local seq = { {60, "B"}, {120, "B"}, {200, "WRITE"}, {260, "START"}, {320, "DOWN"}, {380, "A"} }
for i = 1, MENU do seq[#seq + 1] = { 440 + 40 * i, "DOWN" } end
seq[#seq + 1] = { 720, "A" }
local function dump()
  n = n + 1
  emu:screenshot(string.format("%sp%02d.png", OUT, n))
  local lg = io.open(string.format("%sp%02d.txt", OUT, n), "w")
  for row = 0, 17 do                                 -- 화면 타일맵 0x9800(BG) — 창은 BG에 그린다
    local t = {}
    for col = 0, 19 do t[#t + 1] = string.format("%02x", emu:read8(0x9800 + row * 32 + col)) end
    lg:write(table.concat(t, " ") .. "\n")
  end
  lg:close()
end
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
  for _, s in ipairs(seq) do
    if s[1] == t then
      if s[2] == "WRITE" then for _, w in ipairs(writes) do emu:write8(w[1], w[2]) end
      else press(s[2], f) end
    end
  end
  local u = t - 720
  if u >= 100 and (u - 100) % 120 == 0 then
    dump()
    if n >= PAGES then os.exit(0) end
    press("RIGHT", f)
  end
end)

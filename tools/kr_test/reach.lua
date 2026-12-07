-- 전설·환상 자리까지 걸어서 닿는지(한국어판 골드·실버 개조, mgba-headless) — reach.py가 자리마다 한 번씩 돌린다.
-- 시험 사본(웅취 = 길의 출발 칸으로 이동)에서: 새 게임 → 방(24,7) → 메모리에 파티 한 마리(Lv100, 파도타기)·중요도구(웅취·날개 둘)·
--   배지를 쓰고 웅취를 쓴다 → 출발 칸. 그 뒤로는 방향키만으로 걷는다(물가에서만 A — 게임의 파도타기 물음에 답함).
-- OUT/route.lua = 구간 목록(맵 격자·목표 칸·목표 칸에서 누를 키). 지금 선 칸에서 목표까지 너비 우선 탐색으로 다음 방향을 정한다:
--   '.' 바닥·'e'(플래그 있는 오브젝트 자리), 방향이 맞는 턱(v < >)은 한 칸 건너뜀, 같은 맵 사다리(jumps)는 나오는 칸으로, water 구간이면 '~'도, 그 밖은 목표 칸만
-- 맵이 다음 구간 맵으로 바뀌면 다음 구간. 마지막 목표 칸에 서면 spot.png → 위를 보고 A(말 걸기) → t_NNN.png
-- 결과 OUT/result.txt: reached|stuck|wrongmap … 맵·좌표·걸음 수, OUT/trace.txt: 지나간 칸 전부, OUT/w_NNN.png: 90프레임마다
local OUT = os.getenv("OUT")
local REPEL, BADGES = tonumber(os.getenv("REPEL"), 16), tonumber(os.getenv("BADGES"), 16)
local LEGS = dofile(OUT .. "route.lua")
local K = C.GBA_KEY
local arrived, there, done = nil, nil, nil
local held = {}
local M = 0xDB27
local li, steps, nshot, nt = 1, 0, 0, 0
local lastpos, lastmove, trace = "", 0, {}
local function press(k, f, len) emu:addKey(K[k]); held[K[k]] = f + (len or 6) end
local function cave() emu:write8(0xD140, 4); for i = 0, 3 do emu:write8(0xD202 + i, 25) end end
local function write()
  for i = 0, 47 do emu:write8(M + i, 0) end
  emu:write8(0xDB1F, 1); emu:write8(0xDB20, 0x9B); emu:write8(0xDB21, 0xFF)
  emu:write8(M, 0x9B); emu:write8(M + 2, 0x21); emu:write8(M + 23, 35)
  emu:write8(M + 3, 0x39); emu:write8(M + 24, 15)                                  -- 파도타기
  emu:write8(M + 8, 0x0F); emu:write8(M + 9, 0x42); emu:write8(M + 10, 0x40)
  emu:write8(M + 21, 0xFF); emu:write8(M + 22, 0xFF); emu:write8(M + 27, 70); emu:write8(M + 31, 100)
  emu:write8(M + 34, 1); emu:write8(M + 35, 44); emu:write8(M + 36, 1); emu:write8(M + 37, 44)
  for i = 0, 4 do emu:write8(M + 39 + 2 * i, 200) end
  for _, a in ipairs({ 0xDC47, 0xDC89 }) do emu:write8(a, 0x01); emu:write8(a + 1, 0x01); emu:write8(a + 2, 0x50) end
  emu:write8(0xD694, 3); emu:write8(0xD695, 0x19); emu:write8(0xD696, 0x47); emu:write8(0xD697, 0xB2); emu:write8(0xD698, 0xFF)
  emu:write8(BADGES, 0xFF); emu:write8(BADGES + 1, 0xFF)
  cave()
end
local seq = { {60, "B"}, {120, "B"}, {200, "WRITE"}, {260, "START"}, {300, "DOWN"}, {340, "A"}, {440, "RIGHT"}, {500, "RIGHT"},
              {580, "A"}, {660, "A"}, {760, "A"} }
local DIRS = { {"DOWN", 0, 1, "v"}, {"UP", 0, -1, "-"}, {"LEFT", -1, 0, "<"}, {"RIGHT", 1, 0, ">"} }
local function at(leg, x, y)
  if x < 0 or y < 0 or x >= leg.w or y >= leg.h then return "#" end
  return leg.rows[y + 1]:sub(x + 1, x + 1)
end
-- 첫 걸음의 키와 그 칸 글자(물인지)
local function plan(leg, sx, sy)
  local seen, q, head = { [sx .. "," .. sy] = true }, { {sx, sy, nil, nil} }, 1
  while head <= #q do
    local x, y, key, ch = table.unpack(q[head]); head = head + 1
    if x == leg.tx and y == leg.ty then return key, ch end
    for _, d in ipairs(DIRS) do
      local nx, ny = x + d[2], y + d[3]
      local c = at(leg, nx, ny)
      local first = c
      if c == d[4] then nx, ny = nx + d[2], ny + d[3]; c = at(leg, nx, ny) end
      local target = nx == leg.tx and ny == leg.ty
      if c == "." or c == "e" or target or (leg.water and c == "~") then
        if not target then
          local j = leg.jumps[nx .. "," .. ny]
          if j then nx, ny = j[1], j[2] end
        end
        local id = nx .. "," .. ny
        if not seen[id] then seen[id] = true; q[#q + 1] = { nx, ny, key or d[1], ch or first } end
      end
    end
  end
  return nil
end
local function finish(tag)
  local lg = io.open(OUT .. "result.txt", "w")
  lg:write(string.format("%s group=%d map=%d x=%d y=%d steps=%d leg=%d\n", tag, emu:read8(0xDAFD), emu:read8(0xDAFE), emu:read8(0xDB00), emu:read8(0xDAFF), steps, li))
  lg:close()
  lg = io.open(OUT .. "trace.txt", "w"); lg:write(table.concat(trace, "\n") .. "\n"); lg:close()
  emu:screenshot(OUT .. "end.png")
  if tag ~= "reached" then os.exit(0) end
end
callbacks:add("frame", function()
  local f = emu:currentFrame()
  for k, at2 in pairs(held) do if f >= at2 then emu:clearKey(k); held[k] = nil end end
  if not arrived then
    if f > 2000 and emu:read8(0xDAFD) == 24 and emu:read8(0xDAFE) == 7 then arrived = f; return end
    if f > 200 and f % 40 == 0 then press("A", f) end
    if f > 2000 and f % 300 == 150 then press("START", f) end
    if f > 20000 then emu:screenshot(OUT .. "noroom.png"); os.exit(0) end
    return
  end
  local t = f - arrived
  local g, m, x, y = emu:read8(0xDAFD), emu:read8(0xDAFE), emu:read8(0xDB00), emu:read8(0xDAFF)
  if not there then
    for _, s in ipairs(seq) do
      if s[1] == t then if s[2] == "WRITE" then write() else press(s[2], f) end end
    end
    if t >= 560 and t <= 900 then cave() end
    if t > 900 and g == LEGS[1].g and m == LEGS[1].m then there = f; lastmove = f + 150 end
    if t > 900 and t % 120 == 0 then press("A", f) end
    if t > 3000 then emu:screenshot(OUT .. "nowarp.png"); os.exit(0) end
    return
  end
  emu:write8(REPEL, 200)
  local u = f - there
  if done then
    local v = f - done
    if v == 20 then press(LEGS[#LEGS].key or "UP", f, 4) end
    if v >= 80 and v <= 900 and (v - 80) % 70 == 0 then press("A", f) end
    if v >= 40 and v % 30 == 0 then nt = nt + 1; emu:screenshot(string.format("%st_%03d.png", OUT, nt)) end
    if v >= 1300 then os.exit(0) end
    return
  end
  if u < 150 then return end
  if u % 90 == 0 then nshot = nshot + 1; emu:screenshot(string.format("%sw_%03d.png", OUT, nshot)) end
  local leg = LEGS[li]
  if g ~= leg.g or m ~= leg.m then
    local nx = LEGS[li + 1]
    if nx and g == nx.g and m == nx.m then li = li + 1; leg = nx; lastmove = f + 60
    else
      if f - lastmove > 900 then finish("wrongmap") end
      return
    end
  end
  local pos = g .. ":" .. m .. ":" .. x .. "," .. y
  if pos ~= lastpos then lastpos = pos; lastmove = math.max(lastmove, f); steps = steps + 1; trace[#trace + 1] = pos end
  if f < lastmove then return end                         -- 맵이 바뀐 직후
  if x >= leg.w or y >= leg.h then                        -- 맵 가장자리를 넘는 중(좌표가 먼저 바뀐다)
    if leg.key then emu:addKey(K[leg.key]); held[K[leg.key]] = f + 2 end
    return
  end
  if x == leg.tx and y == leg.ty then
    if li == #LEGS then
      emu:screenshot(OUT .. "spot.png"); finish("reached"); done = f
    elseif leg.key then emu:addKey(K[leg.key]); held[K[leg.key]] = f + 2 end
    if f - lastmove > 1200 then finish("stuck") end
    return
  end
  local key, ch = plan(leg, x, y)
  if not key then finish("nopath") return end
  emu:addKey(K[key]); held[K[key]] = f + 2
  local idle = f - lastmove
  if ch == "~" and at(leg, x, y) ~= "~" and idle > 40 and idle % 50 == 0 then press("A", f) end   -- 파도타기 물음
  if ch ~= "~" and idle > 300 and idle % 60 == 0 then press("B", f) end                            -- 대사 창이 떴으면 닫는다
  if idle > 1500 then finish("stuck") end
end)

-- 박치기·바위깨기 반복 집계(한국어판 골드·실버 개조, mgba-headless) — trees.py가 자리마다 한 번씩 돌린다.
-- 시험 사본 ROM(웅취 스크립트 머리 = warp 맵·칸)에서: 새 게임 → 방(24,7) → 메모리에 파티 한 마리(박치기·바위깨기)와 웅취를 쓰고
--   START → 가방 → 중요도구 → 웅취 → 쓰다 → 그 맵 그 칸으로 이동 → DIR 쪽(나무·바위)을 본다 → 그 상태를 저장(emu:saveStateBuffer)
-- 반복: 상태 불러오기 → 야생 종 칸(SPECIES)에 표시값 0xEE, 트레이너 ID(PID)에 IDS의 값, 난수 칸(hRandomAdd·Sub)에 새 값 →
--   A를 눌러 '박치기 할까요?' → 예 → TreeMonEncounter(RockMonEncounter)가 종 칸을 0(빈손) 또는 종 번호로 바꾸면 12프레임 뒤 읽어
--   OUT/samples.txt에 `<ID> <종> <레벨> <나무 좌표 점수>` 한 줄. IDS의 값마다 N번
-- 마지막에 한 번 더 박치기해 전투 화면을 OUT/battle.png로(SHOT=1), 자리 화면은 OUT/spot.png
local OUT = os.getenv("OUT")
local GROUP, MAP, DIR = tonumber(os.getenv("GROUP")), tonumber(os.getenv("MAP")), os.getenv("DIR")
local N, SHOT = tonumber(os.getenv("N")), os.getenv("SHOT") == "1"
local PID, SCORE = tonumber(os.getenv("PID"), 16), tonumber(os.getenv("SCORE"), 16)
local SPECIES, LEVEL, BATTLE = tonumber(os.getenv("SPECIES"), 16), tonumber(os.getenv("LEVEL"), 16), tonumber(os.getenv("BATTLE"), 16)
local IDS = {}
for v in os.getenv("IDS"):gmatch("%d+") do IDS[#IDS + 1] = tonumber(v) end
math.randomseed(tonumber(os.getenv("SEED") or "1"))
local K = C.GBA_KEY
local arrived, there = nil, nil
local held = {}
local tick = 0                                     -- 상태를 불러오면 emu:currentFrame()이 되돌아가므로 따로 센다
local M = 0xDB27                                   -- 한국어판 wPartyMon1
local function press(k, len) emu:addKey(K[k]); held[K[k]] = tick + (len or 6) end
local function cave() emu:write8(0xD140, 4); for i = 0, 3 do emu:write8(0xD202 + i, 25) end end   -- 웅취는 풀숲·동굴에서만 써진다
local function write()
  for i = 0, 47 do emu:write8(M + i, 0) end
  emu:write8(0xDB1F, 1); emu:write8(0xDB20, 0x9B); emu:write8(0xDB21, 0xFF)                        -- 브케인 Lv50
  emu:write8(M, 0x9B); emu:write8(M + 2, 0x1D); emu:write8(M + 3, 0xF9)                             -- 박치기, 바위깨기
  emu:write8(M + 23, 15); emu:write8(M + 24, 15)
  emu:write8(M + 8, 0x01); emu:write8(M + 9, 0xE8); emu:write8(M + 10, 0x48)
  emu:write8(M + 21, 0xFF); emu:write8(M + 22, 0xFF); emu:write8(M + 27, 70); emu:write8(M + 31, 50)
  emu:write8(M + 35, 150); emu:write8(M + 37, 150)
  for i = 0, 4 do emu:write8(M + 39 + 2 * i, 100) end
  for _, a in ipairs({ 0xDC47, 0xDC89 }) do emu:write8(a, 0x01); emu:write8(a + 1, 0x01); emu:write8(a + 2, 0x50) end
  emu:write8(0xD694, 1); emu:write8(0xD695, 0x19); emu:write8(0xD696, 0xFF)                         -- 중요도구: 웅취
  cave()
end
local seq = { {60, "B"}, {120, "B"}, {200, "WRITE"}, {260, "START"}, {300, "DOWN"}, {340, "A"}, {440, "RIGHT"}, {500, "RIGHT"},
              {580, "A"}, {660, "A"}, {760, "A"} }
local state, log
local iter, total = 0, 0                           -- iter: 끝난 반복 수
local t0, delay, seen, last = nil, 0, nil, false
local function begin()
  if state then emu:loadStateBuffer(state) end
  for k in pairs(held) do emu:clearKey(k); held[k] = nil end
  local id = last and IDS[1] or IDS[iter // N + 1]
  emu:write8(SPECIES, 0xEE)
  emu:write8(PID, id >> 8); emu:write8(PID + 1, id & 0xFF)
  emu:write8(0xFFE3, math.random(0, 255)); emu:write8(0xFFE4, math.random(0, 255))
  t0, delay, seen = tick, math.random(0, 255), nil      -- 누르는 때를 넓게 흩어 rDIV(난수 재료)가 고르게 — 몇 프레임 안에서만 바꾸면 다시 뽑기가 한쪽으로 쏠린다
end
callbacks:add("frame", function()
  tick = tick + 1
  for k, at in pairs(held) do if tick >= at then emu:clearKey(k); held[k] = nil end end
  if not arrived then
    if tick > 2000 and emu:read8(0xDAFD) == 24 and emu:read8(0xDAFE) == 7 then arrived = tick; return end
    if tick > 200 and tick % 40 == 0 then press("A") end
    if tick > 2000 and tick % 300 == 150 then press("START") end
    if tick > 20000 then emu:screenshot(OUT .. "noroom.png"); os.exit(0) end
    return
  end
  if not there then
    local t = tick - arrived
    for _, s in ipairs(seq) do
      if s[1] == t then if s[2] == "WRITE" then write() else press(s[2]) end end
    end
    if t >= 560 and t <= 900 then cave() end
    if t > 900 and emu:read8(0xDAFD) == GROUP and emu:read8(0xDAFE) == MAP then there = tick end
    if t > 900 and t % 120 == 0 then press("A") end
    if t > 3000 then emu:screenshot(OUT .. "nowarp.png"); os.exit(0) end
    return
  end
  local u = tick - there
  if u == 150 then press(DIR, 4) end
  if u == 200 then
    local lg = io.open(OUT .. "result.txt", "w")
    lg:write(string.format("group=%d map=%d x=%d y=%d\n", emu:read8(0xDAFD), emu:read8(0xDAFE), emu:read8(0xDB00), emu:read8(0xDAFF)))
    lg:close()
    emu:screenshot(OUT .. "spot.png")
    total = N * #IDS
    log = io.open(OUT .. "samples.txt", "w")
    state = emu:saveStateBuffer()
    begin()
    return
  end
  if u < 200 then return end
  local t = tick - t0
  if last then                                     -- 마지막 한 번: 전투 화면까지
    if t >= delay and (t - delay) % 16 == 0 and emu:read8(BATTLE) == 0 and t < 1200 then press("A") end
    if not seen and emu:read8(BATTLE) ~= 0 then seen = tick end
    if (seen and tick - seen == 420) or t > 2400 then
      emu:screenshot(OUT .. (seen and "battle.png" or "nobattle.png"))
      os.exit(0)
    end
    return
  end
  if not seen then
    if t >= delay and (t - delay) % 16 == 0 then press("A") end
    if emu:read8(SPECIES) ~= 0xEE then seen = tick end
    if t > 1500 then
      log:write(string.format("%d timeout 0 0\n", IDS[iter // N + 1])); log:flush()
      emu:screenshot(string.format("%stimeout_%d.png", OUT, iter))
      iter = iter + 1
      if iter >= total then log:close(); os.exit(0) end
      begin()
    end
    return
  end
  if tick - seen < 12 then return end
  log:write(string.format("%d %d %d %d\n", IDS[iter // N + 1], emu:read8(SPECIES), emu:read8(LEVEL), emu:read8(SCORE)))
  iter = iter + 1
  if iter < total then begin(); return end
  log:close()
  if not SHOT then os.exit(0) end
  last = true
  begin()
end)

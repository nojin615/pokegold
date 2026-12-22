-- hatch.py fills the placeholders: continue a save, put five eggs in the party (or take the Togepi egg from Elm's aide),
-- walk left and right, log the step each egg hatches at, save from the menu, reset, continue and dump the party again.
local K = C.GBA_KEY
local MODE, D = '--MODE--', '/work/--NAME--'
local EGGS = { --EGGS-- }
local CLEAR = { --CLEAR-- }        -- event flags cleared before entering the Violet City Pokémon Center
local COUNT, LIST, MON, OTS, NICKS, X, Y = 0xdb1f, 0xdb20, 0xdb27, 0xdc47, 0xdc89, 0xdb00, 0xdaff
local GROUP, NUM, STATUS, MAPSTATUS, SPAWN, MENU, EVENTS, STEPS = 0xdafd, 0xdafe, 0xd624, 0xd216, 0xcec1, 0xcf26, 0xd84a, 0xdac0
local out = assert(io.open(D .. '.txt', 'w')); out:setvbuf('no')
local function r(p) return emu:read8(p) end
local function w(p, v) emu:write8(p, v) end
emu:loadSaveFile(D .. '.sav', true); emu:reset()
local function wait(n) for _ = 1, n do coroutine.yield() end end
local function press(k, hold, after) emu:addKey(k); wait(hold or 6); emu:clearKey(k); wait(after or 14) end
local function shot(n) emu:screenshot(D .. '_' .. n .. '.png') end
local function resume()
  wait(300)
  for _ = 1, 150 do
    if r(MAPSTATUS) == 2 and r(COUNT) > 0 and r(COUNT) < 7 then break end
    press(K.A, 6, 34)
  end
  wait(300)
  for _ = 1, 6 do press(K.B, 6, 30) end
end
local function dump(tag)
  local n, t = r(COUNT), {}
  for i = 0, n - 1 do
    local m = MON + 48 * i
    t[#t + 1] = string.format('%d,%d,%d,%d,%d', r(LIST + i), r(m), r(m + 27), r(m + 31), r(m + 36) * 256 + r(m + 37))
  end
  out:write(tag .. ' ' .. table.concat(t, ' ') .. '\n')
end
local co = coroutine.wrap(function()
  resume()
  if MODE == 'five' then
    for k, e in ipairs(EGGS) do
      for i = 0, 47 do w(MON + 48 * k + i, r(MON + i)) end
      for i = 0, 10 do w(OTS + 11 * k + i, r(OTS + i)); w(NICKS + 11 * k + i, r(NICKS + i)) end
      w(LIST + k, 0xfd); w(MON + 48 * k, e[1]); w(MON + 48 * k + 1, 0); w(MON + 48 * k + 27, e[2]); w(MON + 48 * k + 31, 5)
    end
    w(COUNT, 6); w(LIST + 6, 0xff)
  else
    for _, n in ipairs(CLEAR) do local a = EVENTS + n // 8; w(a, r(a) & ~(1 << n % 8) & 255) end
    w(GROUP, 10); w(NUM, 10); w(X, 4); w(Y, 4); w(SPAWN, 0xff); w(0xffa1, 0xf1); w(MAPSTATUS, 1)
    wait(300)
    press(K.UP, 4, 30); shot('aide')
    local before = r(COUNT)
    for t = 1, 80 do
      press(K.A, 6, 40)
      if t == 12 then shot('talk') end
      if r(COUNT) > before then break end
    end
    out:write(string.format('gift %d %d\n', before, r(COUNT)))
    for _ = 1, 30 do press(K.B, 6, 40) end
    shot('got')
  end
  dump('start')
  local n = r(COUNT)
  local steps, got, left, last, stuck, shots = 0, {}, 0, r(STEPS), 0, 0
  for i = 1, n - 1 do if r(LIST + i) == 0xfd then left = left + 1 end end
  for t = 0, 900 do
    press(t % 2 == 0 and K.LEFT or K.RIGHT, 14, 8)
    local now = r(STEPS)   -- the game's own count (CountStep); one press can be more than one step
    if now ~= last then steps, last, stuck = steps + (now - last) % 256, now, 0
    else
      stuck = stuck + 1
      press(K.B, 6, 24)
      if stuck > 3 and stuck % 4 == 0 and shots < 20 then shot(string.format('hatch%02d', shots)); shots = shots + 1 end
    end
    for i = 1, n - 1 do
      if not got[i] and r(LIST + i) ~= 0xfd then got[i] = true; left = left - 1; out:write(string.format('egg %d %d\n', i, steps)) end
    end
    if left <= 0 and stuck == 0 and steps > 52 then break end
  end
  dump('hatched')
  w(MENU, 7); press(K.START, 6, 114); shot('menu')
  press(K.A, 6, 134); press(K.A, 6, 134); press(K.A, 6, 194); press(K.A, 6, 394); press(K.B, 6, 94); press(K.B, 6, 194)
  shot('saved')
  emu:reset(); resume(); shot('again'); dump('again')
  out:write('end\n'); out:close(); os.exit(0)
end)
callbacks:add('frame', function() co() end)

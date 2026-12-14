-- The Python driver installs a tiny ROM0 caller around the real encounter loop.
-- One request per frame; the ROM reports the selected slot/entry in $c081.
local out = assert(os.getenv("OUT"))
local count = assert(tonumber(os.getenv("N")))
local seed = assert(tonumber(os.getenv("SEED")))
local caught = assert(os.getenv("CAUGHT"))
local data = assert(os.getenv("DATA"))
local tod = assert(tonumber(os.getenv("TOD"), 16))
local time = assert(tonumber(os.getenv("TIME")))
math.randomseed(seed)
local function writehex(addr, s)
  for i = 1, #s, 2 do emu:write8(addr + (i - 1) // 2, tonumber(s:sub(i, i + 1), 16)) end
end
local file = assert(io.open(out .. "samples.txt", "w"))
local frame, completed, started = 0, 0, false
callbacks:add("frame", function()
  frame = frame + 1
  if frame < 10 then return end
  if not started then
    writehex(0xC100, data)
    writehex(0xDCE1, caught)
    emu:write8(0xC200, tonumber(os.getenv("PROB")))
    emu:write8(tod, time)
    started = true
  elseif emu:read8(0xC080) == 2 then
    file:write(string.format("%d\n", emu:read8(0xC081)))
    completed = completed + 1
    if completed == count then file:close(); os.exit(0) end
  elseif emu:read8(0xC080) == 1 then
    if frame > count * 10 + 600 then file:close(); os.exit(1) end
    return
  end
  emu:write8(0xFFE3, math.random(0, 255))
  emu:write8(0xFFE4, math.random(0, 255))
  local spin = math.random(1, 2048)
  emu:write8(0xC082, spin & 0xFF); emu:write8(0xC083, spin >> 8)
  emu:write8(0xC080, 1)
end)

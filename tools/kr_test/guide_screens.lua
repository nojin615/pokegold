-- 공략 화면 시험(한국어판 골드·실버 개조, 창 없는 mgba-headless) — guide_screens.py가 만든 명령 파일을 차례로 실행한다.
-- 새 게임 → 방(24,7) → SCRIPT의 줄:
--   W <주소> <값>…   메모리 쓰기(16진)        K <키>       누르고 화면이 다 그려질 때까지 기다림(걸린 프레임을 다음 D에 적음)
--   P <키>            공략 밖(필드·START 메뉴)에서 여덟 프레임 누르고 90프레임 기다림
--   D <이름>          화면을 글자로 적음       S <파일>     화면 그림    N <프레임> 기다림    M <이름> 글꼴 타일·팔레트·타일맵 적음
-- 화면 글자: WRAM 2번 뱅크 $D000의 글자 표(칸마다 코드 2바이트)로 한글 타일을 코드로 되돌린다. 칸 = 색 번호 + 코드(한글 4자리·한 바이트 2자리),
-- 한글의 위쪽 타일이 짝이 아니면 '!'를 붙인다. 화면은 VRAM(보이는 것)에서 읽는다.
local K = C.GBA_KEY
local steps, at = {}, 1
for line in io.lines(os.getenv("SCRIPT")) do steps[#steps + 1] = line end
local log = io.open(os.getenv("OUT"), "w")
-- 뱅크는 게임이 쓰던 것으로 되돌린다(콜백은 한 번에 끝나 게임은 바뀐 것을 못 본다)
local function banked(reg, bank, addr)
  local old = emu:read8(reg)
  emu:write8(reg, bank)
  local v = emu:read8(addr)
  emu:write8(reg, old)
  return v
end
local function vram(bank, addr) return banked(0xFF4F, bank, addr) end
local function glyph(addr) return banked(0xFF70, 2, addr) end
local arrived, wait, held, drawing, frames, still, last = nil, 0, nil, false, 0, 0, 0
local function cell(row, col)
  local o = 0x9800 + row * 32 + col
  return vram(0, o), vram(1, o)
end
local function dump(name)
  log:write("D " .. name .. " " .. last .. "\n")
  for r = 1, 17, 2 do
    local t = {}
    for c = 0, 19 do
      local tile, attr = cell(r, c)
      local up, upattr = cell(r - 1, c)
      local text
      if attr & 8 ~= 0 then
        local slot = (tile - 1) & 0xfe
        text = string.format("%x%02x%02x", attr & 7, glyph(0xD000 + slot) & 0x7f, glyph(0xD001 + slot))
        if up ~= tile - 1 or upattr ~= attr then text = text .. "!" end
      else
        text = string.format("%x%02x", attr & 7, tile)
        if up ~= 0x7f or upattr & 0xff ~= attr and tile ~= 0x60 then text = text .. "!" end
      end
      t[#t + 1] = text
    end
    log:write(table.concat(t, " ") .. "\n")
  end
end
local function memory(name)
  local t = {}
  for i = 0, 63 do emu:write8(0xFF68, i); t[#t + 1] = string.format("%02x", emu:read8(0xFF69)) end
  log:write("M " .. name .. " " .. table.concat(t) .. " ")
  local sum = 0
  for i = 0x8800, 0x8FFF do sum = (sum * 31 + vram(0, i)) % 4294967291 end
  log:write(sum .. " ")
  t = {}
  for r = 0, 17 do for c = 0, 19 do 
    local a, b = cell(r, c)                          -- 한글은 타일 번호가 아니라 글자로(캐시 자리는 그때그때 다르다)
    if b & 8 ~= 0 then a = (a & 1) << 16 | (glyph(0xD000 + (a & 0xfe)) & 0x7f) << 8 | glyph(0xD001 + (a & 0xfe)) end
    t[#t + 1] = string.format("%05x%02x", a, b)
  end end
  log:write(table.concat(t) .. string.format(" %02x%02x\n", emu:read8(0xDAFF), emu:read8(0xDB00)))   -- wYCoord, wXCoord
end
callbacks:add("frame", function()
  local f = emu:currentFrame()
  if not arrived then
    if held and f >= held[2] then emu:clearKey(held[1]); held = nil end
    if f > 2000 and emu:read8(0xDAFD) == 24 and emu:read8(0xDAFE) == 7 then arrived = f; wait = 120; return end
    local key
    if f > 200 and f % 40 == 0 then key = "A" end
    if f > 2000 and f % 300 == 150 then key = "START" end
    if key and not held then emu:addKey(K[key]); held = { K[key], f + 6 } end
    if f > 20000 then log:write("X no room\n"); log:close(); os.exit(1) end
    return
  end
  if held then
    frames = frames + 1
    if frames == held[2] then emu:clearKey(held[1]) end
    local mode = emu:read8(0xFFD6)
    if mode ~= 1 then drawing = true end
    -- 다 그린 뒤에는 키를 기다리는 고리만 돈다(DelayFrame의 halt $0334가 아님)
    still = mode == 1 and emu:readRegister("pc") ~= 0x0334 and still + 1 or 0
    if held[2] == 8 then
      if frames >= 90 then held = nil end
    elseif still >= 4 and frames >= (drawing and 6 or 10) then
      last = drawing and frames - 4 or 0
      held = nil
    elseif frames > 400 then
      log:write("X stuck at step " .. at - 1 .. " " .. steps[at - 1] .. "\n"); log:close(); os.exit(1)
    end
    return
  end
  if wait > 0 then wait = wait - 1; return end
  while at <= #steps do
    local s = steps[at]
    at = at + 1
    local op, rest = s:sub(1, 1), s:sub(3)
    if op == "W" then
      local a
      for v in rest:gmatch("%x+") do
        if a then emu:write8(a, tonumber(v, 16)); a = a + 1 else a = tonumber(v, 16) end
      end
    elseif op == "K" or op == "P" then
      emu:addKey(K[rest]); held = { K[rest], op == "P" and 8 or 3 }; drawing, frames, still = false, 0, 0
      return
    elseif op == "D" then dump(rest)
    elseif op == "M" then memory(rest)
    elseif op == "S" then emu:screenshot(rest)
    elseif op == "N" then wait = tonumber(rest); return end
  end
  log:write("E\n"); log:close(); os.exit(0)
end)

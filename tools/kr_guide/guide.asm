; Guide menu for the Korean Gold/Silver mod (START menu '공략') — tools/kr_guide.py assembles this with
; rgbasm together with the generated kr_syms.inc (Korean ROM addresses) and guide_data.inc (texts, tables).
;
; - bank 4 (free tail): a 10-entry copy of the START menu item table (+ '공략' as item 9), the item's
;   function (FadeToMenu -> farcall GuideMain -> CloseSubmenu, like the trainer card) and two list hooks:
;   '공략' right after '가방', and '닫다' only while the menu has fewer than 8 items (8 fill the screen).
; - GUIDE_BANK: GuideMain — a full-screen list of six pages drawn like the options screen (Textbox + PlaceString), A opens a page,
;   B goes back. 시간·요일 keeps the same frame.
; - The five text pages share one screen (same shape as the 3rd-generation guide and Yellow GB): no frame, title on tile row 1,
;   seven body lines on rows 3, 5 … 15, key help on row 17, 'position/positions' at the right end of the title.
;   Korean glyphs are 8x16: PlaceString at tile row r draws rows r-1 and r; line break inside a string = $59 (kr_guide.py NEXT).
; - A page is one line list (kr_guide.py pack_guide_lists, in the WILD banks):
;     list: db flags, positions, lines / dw title / dw line, line, …
;     line: db kind, then the kind's data, then its text (see LineKinds)
;   up / down move one line, left / right one screen without skipping a line, A and B close.
; - FLAG_REPEAT (이 맵 출현): when the screen starts inside a method, its heading and 받는 곳 line are drawn again on top.
; - Colours: CGB background palettes 1 (red) and 2 (green) differ from palette 0 only in the text colour; every line writes its
;   palette into the attribute map (PlaceString only sets bit 3 = VRAM bank of the Hangul tiles). ShowScreen loads SCGB_DIPLOMA
;   again for the menu, and closing the guide reloads the map's palettes.
; - Hangul tiles are cached (128 glyphs, VRAM bank 1). BeginScreen first frees the glyphs that are not on the screen, so scrolling
;   does not replace a glyph that is still shown; kr_guide.py check_glyphs keeps every screen within them.
; - Scratch RAM while a page is open: wStringBuffer1 + wStringBuffer2 (42 bytes in a row in the Korean ROM, checked by
;   kr_guide.py). The routines called here (text, joypad, background map, sound) do not use the string buffers.

INCLUDE "kr_syms.inc"

DEF SCREEN_W EQU 20
MACRO hlcoord
	ld hl, wTilemap + SCREEN_W * (\2) + (\1)
ENDM

MACRO dbw
	db \1
	dw \2
ENDM

DEF PAD_A     EQU $01
DEF PAD_B     EQU $02
DEF PAD_RIGHT EQU $10
DEF PAD_LEFT  EQU $20
DEF PAD_UP    EQU $40
DEF PAD_DOWN  EQU $80
DEF CURSOR_TILE EQU $ED     ; '▶' (single-byte charmap)
DEF BLANK_TILE  EQU $7F
DEF MENU_ROW    EQU 5
DEF CURSOR_COL  EQU 2
DEF MARK_TILE   EQU $60     ; '■' before a caught species (red, like the 3rd-generation guides)
DEF NUM_SPECIES EQU 251
DEF DIGIT_0     EQU $F6     ; '0' (single-byte charmap, '0'..'9' in a row)
DEF COLON_TILE  EQU $9C     ; ':'
DEF TIME_ROW    EQU 5       ; 시간·요일: '지금 <요일> <시:분>' on row 5
DEF TIME_MENU_ROW EQU 9     ; four choices on rows 9, 11, 13, 15
DEF TIME_CHOICES  EQU 4

DEF SLASH_TILE EQU $F3      ; '/'
DEF POINT_TILE EQU $E8      ; '.'
DEF TITLE_ROW  EQU 1
DEF BODY_ROW   EQU 3
DEF BODY_LINES EQU 7
DEF HELP_ROW   EQU 17
DEF PAL_TEXT   EQU 0
DEF PAL_RED    EQU 1
DEF PAL_GREEN  EQU 2
DEF RED_COLOR   EQU 28 | 0 << 5 | 0 << 10
DEF GREEN_COLOR EQU 0 | 16 << 5 | 0 << 10
DEF FLAG_REPEAT EQU 0       ; bit numbers of the list's flags
DEF FLAG_CAUGHT EQU 1       ; '잡음 n/N' after the title
DEF CAUGHT_COL  EQU 9
DEF GONE_COL    EQU 17
DEF ROAM_COL    EQU 9
DEF KIND_HEAD   EQU 1
DEF KIND_NOTE   EQU 2
DEF SFX_MOVE    EQU 8       ; SFX_READ_TEXT_2

DEF gBank     EQU wStringBuffer1
DEF gList     EQU gBank + 1      ; 2 bytes
DEF gTop      EQU gBank + 3
DEF gMax      EQU gBank + 4      ; last top position
DEF gLines    EQU gBank + 5
DEF gFlags    EQU gBank + 6
DEF gRow      EQU gBank + 7      ; tile row being drawn
DEF gLine     EQU gBank + 8
DEF gRepeat   EQU gBank + 9      ; lines drawn again on top of this screen

DEF gSpecies  EQU gBank + 12
DEF gCaught   EQU gBank + 13
DEF gUncaught EQU gBank + 14
DEF dCount    EQU gBank + 15     ; 도감 안내: species not caught yet
DEF dTop      EQU gBank + 16     ; index of the first row
DEF dRow      EQU gBank + 17     ; cursor row on the screen
DEF dSkip     EQU gBank + 18

SECTION "KRGuideBank4", ROMX[BANK4_FREE], BANK[4]

GuideMenuItems::
	ORIGINAL_START_MENU_ITEMS          ; the 9 original entries (func, string, description)
	dw GuideItem, GuideItemString, GuideItemDesc

GuideItem:
	call FadeToMenu
	ld a, BANK(GuideMain)
	ld hl, GuideMain
	rst FarCall
	call CloseSubmenu
	ld a, 0                            ; back to the START menu (as the trainer card does)
	ret

GuidePackHook::                        ; replaces 'ld a, PACK / call AppendMenuList'
	ld a, 2
	call AppendMenuList
	ld a, 9
	jp AppendMenuList

GuideExitHook::                        ; replaces 'ld a, EXIT / call AppendMenuList'
	ld a, c
	cp 8
	ret nc
	ld a, 6
	jp AppendMenuList

GuideItemString:
	GUIDE_ITEM_STRING
GuideItemDesc:
	GUIDE_ITEM_DESC

SECTION "KRGuide", ROMX[$4000], BANK[GUIDE_BANK]

GuideMain::
	ldh a, [hInMenu]
	push af
	ld a, 1
	ldh [hInMenu], a
	call ClearBGPalettes
	ld c, 0
.redraw
	push bc
	call BeginScreen
	call DrawMenu
	pop bc
	push bc
	call PutCursor
	call ShowScreen
	pop bc
.loop
	push bc
	call JoyTextDelay
	pop bc
	ldh a, [hJoyPressed]
	bit 1, a
	jr nz, .exit
	bit 0, a
	jr nz, .open
	bit 6, a
	jr nz, .up
	bit 7, a
	jr z, .loop
	inc c
	ld a, c
	cp NUM_PAGES
	jr c, .move
	ld c, 0
	jr .move
.up
	ld a, c
	and a
	jr nz, .dec
	ld c, NUM_PAGES
.dec
	dec c
.move
	push bc
	call ClearCursors
	pop bc
	push bc
	call PutCursor
	pop bc
	jr .loop
.open
	push bc
	ld a, c
	call OpenPage
	pop bc
	jr .redraw
.exit
	pop af
	ldh [hInMenu], a
	ret

ShowScreen:
	ld a, 1
	ldh [hBGMapMode], a
	call WaitBGMap
	ld b, SCGB_DIPLOMA
	call GetSGBLayout
	jp SetDefaultBGPAndOBP

Frame:
	hlcoord 0, 0
	ld b, 16
	ld c, 18
	jp Textbox

FrameTitle:                            ; de = title
	push de
	call Frame
	pop de
	hlcoord 2, 2
	jp PlaceString

DrawMenu:
	ld de, TxtGuideTitle
	call FrameTitle
	hlcoord CURSOR_COL + 2, MENU_ROW
	ld de, TxtMenuItems
	jp PlaceString

CursorAddr:                            ; c = row index -> hl
	ld a, c
	hlcoord CURSOR_COL, MENU_ROW
	ld de, SCREEN_W * 2
.next
	and a
	ret z
	add hl, de
	dec a
	jr .next

PutCursor:
	call CursorAddr
	ld [hl], CURSOR_TILE
	ret

ClearCursors:
	ld c, NUM_PAGES
.loop
	dec c
	push bc
	call CursorAddr
	ld [hl], BLANK_TILE
	pop bc
	ld a, c
	and a
	jr nz, .loop
	ret

OpenPage:                              ; a = page
	ld e, a
	ld d, 0
	ld hl, .pages
	add hl, de
	add hl, de
	ld a, [hli]
	ld h, [hl]
	ld l, a
	jp hl
.pages
	dw PageWild, PageLegends, PageGoal, PageDex, PageTown, PageTime

; 시간·요일 (user 12-01): the in-game weekday and time, and four choices — 아침(7시) / 낮(12시) / 밤(22시) keep the weekday and
; set that hour (minutes 0), 다음 요일로 moves to the next weekday and keeps the time. Through the game's clock setting:
; wStringBuffer2 = weekday, hour, minute, second -> InitTime (the device clock stays). The field colours follow at the next map draw.
PageTime:
	ld c, 0
.redraw
	push bc
	call UpdateTime
	ld de, TxtTimeTitle
	call FrameTitle
	hlcoord 3, TIME_ROW
	ld de, TxtTimeNow
	call PlaceString
	call GetWeekday
	add a
	ld e, a
	ld d, 0
	ld hl, TimeDays
	add hl, de
	ld a, [hli]
	ld d, [hl]
	ld e, a
	hlcoord 7, TIME_ROW
	call PlaceString
	hlcoord 13, TIME_ROW
	ldh a, [hHours]
	call PutNum2
	ld [hl], COLON_TILE
	inc hl
	ldh a, [hMinutes]
	call PutNum2
	hlcoord CURSOR_COL + 2, TIME_MENU_ROW
	ld de, TxtTimeItems
	call PlaceString
	pop bc
	push bc
	call TimeCursorAddr
	ld [hl], CURSOR_TILE
	call WaitBGMap
	pop bc
.key
	push bc
	call JoyTextDelay
	pop bc
	ldh a, [hJoyPressed]
	bit 1, a
	ret nz
	bit 0, a
	jr nz, .act
	bit 6, a
	jr nz, .up
	bit 7, a
	jr z, .key
	inc c
	ld a, c
	cp TIME_CHOICES
	jr c, .redraw
	ld c, 0
	jr .redraw
.up
	ld a, c
	and a
	jr nz, .dec
	ld c, TIME_CHOICES
.dec
	dec c
	jr .redraw
.act
	push bc
	call UpdateTime
	call GetWeekday
	pop bc
	push bc
	ld [wStringBuffer2], a
	ld a, c
	cp TIME_CHOICES - 1
	jr z, .day
	ld e, a
	ld d, 0
	ld hl, TimeHours
	add hl, de
	ld a, [hl]
	ld [wStringBuffer2 + 1], a
	xor a
	ld [wStringBuffer2 + 2], a
	ld [wStringBuffer2 + 3], a
	jr .set
.day
	ld a, [wStringBuffer2]
	inc a
	cp 7
	jr c, .day_ok
	xor a
.day_ok
	ld [wStringBuffer2], a
	ldh a, [hHours]
	ld [wStringBuffer2 + 1], a
	ldh a, [hMinutes]
	ld [wStringBuffer2 + 2], a
	ldh a, [hSeconds]
	ld [wStringBuffer2 + 3], a
.set
	call InitTime
	pop bc
	jp .redraw

TimeCursorAddr:                        ; c = choice -> hl (column 2 of row 9 + 2 c)
	hlcoord CURSOR_COL, TIME_MENU_ROW
	ld de, SCREEN_W * 2
	ld a, c
.next
	and a
	ret z
	add hl, de
	dec a
	jr .next

PutNum2:                               ; a = 0..99 -> two digit tiles at hl, hl += 2
	ld b, -1
.tens
	inc b
	sub 10
	jr nc, .tens
	add 10 + DIGIT_0
	push af
	ld a, b
	add DIGIT_0
	ld [hli], a
	pop af
	ld [hli], a
	ret

TimeHours:
	db 7, 12, 22
TimeDays:
	dw TxtDay0, TxtDay1, TxtDay2, TxtDay3, TxtDay4, TxtDay5, TxtDay6

; ---- line list pages ----

; 이 맵 출현 / 마을 소개: every map has a record in the index (maps of one landmark share the 마을 소개 list)
PageWild:
	ld hl, WildIndex
	jr PageOfMap
PageTown:
	ld hl, TownIndex
PageOfMap:
	ld a, [wMapGroup]
	ld b, a
	ld a, [wMapNumber]
	ld c, a
	call FindIn
	ret c
	jr OpenListAt

; 전설·환상
PageLegends:
	ld hl, LegendList
	jr OpenListAt

; 다음 목표: the first goal whose RAM bit (event flag or badge) is not set yet
PageGoal:
	ld hl, GoalTable
.loop
	ld a, [hli]
	ld e, a
	ld a, [hli]
	ld d, a
	or e
	jr z, OpenListAt                   ; end: dw 0, then the 'all done' list
	ld a, [de]
	and [hl]
	inc hl
	jr z, OpenListAt
	inc hl
	inc hl
	inc hl
	jr .loop

OpenListAt:                            ; hl -> db bank / dw list
	ld a, [hli]
	ld [gBank], a
	ld a, [hli]
	ld [gList], a
	ld a, [hl]
	ld [gList + 1], a
	call ListAddr
	call FarByte
	ld [gFlags], a
	call FarByte
	dec a
	ld [gMax], a
	call FarByte
	ld [gLines], a
	xor a
	ld [gTop], a
	call TextColors
.draw
	call DrawList
.key
	call ReadKeys
	ret nz                             ; A or B
	bit 7, a
	jr nz, .down
	bit 6, a
	jr nz, .up
	bit 4, a
	jr nz, .right
	bit 5, a
	jr z, .key
	ld b, BODY_LINES                   ; one screen back; two lines less when headings may be repeated
	ld a, [gFlags]
	bit FLAG_REPEAT, a
	jr z, .back
	ld b, BODY_LINES - 2
	jr .back
.up
	ld b, 1
.back
	ld a, [gTop]
	and a
	jr z, .key
	sub b
	jr nc, .move
	xor a
	jr .move
.right
	ld a, [gRepeat]
	ld b, a
	ld a, BODY_LINES
	sub b
	ld b, a
	jr .forward
.down
	ld b, 1
.forward
	ld a, [gMax]
	ld c, a
	ld a, [gTop]
	cp c
	jr z, .key
	add b
	jr c, .last
	cp c
	jr c, .move
.last
	ld a, c
.move
	ld [gTop], a
	call MoveSound
	jr .draw

ReadKeys:                              ; -> nz: A or B pressed (a = those bits); z: a = the direction, repeated while held
	call JoyTextDelay
	ldh a, [hJoyPressed]
	and PAD_A | PAD_B
	ret nz
	ldh a, [hJoyLast]
	and PAD_DOWN | PAD_UP | PAD_LEFT | PAD_RIGHT
	ld b, a
	xor a                              ; z
	ld a, b
	ret

MoveSound:
	ld de, SFX_MOVE
	jp PlaySFX

ListAddr:
	ld a, [gList]
	ld l, a
	ld a, [gList + 1]
	ld h, a
	ret

FarByte:                               ; a = the byte at [gBank]:hl, hl += 1
	ld a, [gBank]
	call GetFarByte
	inc hl
	ret

FarWord:                               ; de = the word at [gBank]:hl, hl += 2
	call FarByte
	ld e, a
	call FarByte
	ld d, a
	ret

BeginScreen:                           ; blank screen in WRAM (the shown one stays until ShowList)
	xor a
	ldh [hBGMapMode], a
	call FreeOldGlyphs
	ld hl, wTilemap
	ld a, BLANK_TILE
	call .fill
	ld hl, wAttrmap
	xor a
.fill
	ld b, 18
.row
	ld c, SCREEN_W
.cell
	ld [hli], a
	dec c
	jr nz, .cell
	dec b
	jr nz, .row
	ret

ShowList:                              ; tiles and palettes at once; mode 1 keeps the map updated for the 도감 안내 cursor
	ld a, 1
	ldh [hBGMapMode], a
	jp CopyTilemapAtOnce

TextColors:                            ; palettes 1 and 2 = palette 0 with another text colour
	ld de, wBGPals1 + 8
	call .copy
	ld a, LOW(RED_COLOR)
	ld [de], a
	inc de
	ld a, HIGH(RED_COLOR)
	ld [de], a
	inc de
	call .copy
	ld a, LOW(GREEN_COLOR)
	ld [de], a
	inc de
	ld a, HIGH(GREEN_COLOR)
	ld [de], a
	jp SetDefaultBGPAndOBP
.copy
	ld hl, wBGPals1
	ld b, 6
.byte
	ld a, [hli]
	ld [de], a
	inc de
	dec b
	jr nz, .byte
	ret

RowHL:                                 ; a = tile row -> hl = its first column (keeps bc)
	ld hl, wTilemap
	ld de, SCREEN_W
.next
	and a
	ret z
	add hl, de
	dec a
	jr .next

GRowHL:
	ld a, [gRow]
	jr RowHL

RowPalette:                            ; b = palette for the text line on tile row [gRow]
	ld a, [gRow]
	dec a
	call RowHL
	ld de, wAttrmap - wTilemap
	add hl, de
	ld c, SCREEN_W * 2
	ld a, b
.cell
	ld [hli], a
	dec c
	jr nz, .cell
	ret

DrawTitle:                             ; de = title in bank a, green
	push af
	push de
	ld a, TITLE_ROW
	ld [gRow], a
	ld b, PAL_GREEN
	call RowPalette
	pop de
	pop af
	hlcoord 0, TITLE_ROW
	jp FarPlaceString

DrawPosition:                          ; b / c at the right end of the title
	hlcoord 19, TITLE_ROW
	ld a, c
	call PutNumLeft
	ld [hl], SLASH_TILE
	dec hl
	ld a, b
; fallthrough
PutNumLeft:                            ; a = number whose last digit goes to hl; hl = the cell before the first digit (keeps bc)
	push bc
.digit
	ld b, 0
.tens
	cp 10
	jr c, .put
	sub 10
	inc b
	jr .tens
.put
	add DIGIT_0
	ld [hld], a
	ld a, b
	and a
	jr nz, .digit
	pop bc
	ret

DrawList:
	call BeginScreen
	call ListAddr
	inc hl
	inc hl
	inc hl
	call FarWord
	ld a, [gBank]
	call DrawTitle
	ld a, [gFlags]
	bit FLAG_CAUGHT, a
	call nz, DrawLegendCount
	ld a, [gMax]
	and a
	jr z, .one_screen
	inc a
	ld c, a
	ld a, [gTop]
	inc a
	ld b, a
	call DrawPosition
	ld de, TxtHelpScroll
	jr .help
.one_screen
	ld de, TxtHelpClose
.help
	hlcoord 0, HELP_ROW
	call PlaceString
	ld a, BODY_ROW
	ld [gRow], a
	call RepeatHeading
	ld a, [gTop]
.line
	ld [gLine], a
	call DrawLine
	ld a, [gRow]
	cp HELP_ROW
	jr nc, .done
	ld a, [gLines]
	ld b, a
	ld a, [gLine]
	inc a
	cp b
	jr c, .line
.done
	jp ShowList

RepeatHeading:                         ; draws the heading (and 받는 곳) of the method that the first line belongs to
	xor a
	ld [gRepeat], a
	ld a, [gFlags]
	bit FLAG_REPEAT, a
	ret z
	ld a, [gTop]
	ld c, a
.back
	push bc
	ld a, c
	call LineAddr
	call FarByte
	pop bc
	cp KIND_HEAD
	jr z, .found
	dec c                              ; (line 0 of such a list is a heading or the only text)
	ld a, c
	inc a
	jr nz, .back
	ret
.found
	ld a, [gTop]
	cp c
	ret z
	ld a, c
	push bc
	call .draw
	pop bc
	inc c
	ld a, [gTop]
	cp c
	ret z
	push bc
	ld a, c
	call LineAddr
	call FarByte
	pop bc
	cp KIND_NOTE
	ret nz
	ld a, c
.draw
	ld [gLine], a
	ld hl, gRepeat
	inc [hl]
	jr DrawLine

LineAddr:                              ; a = line -> hl = its record
	ld c, a
	ld b, 0
	call ListAddr
	ld de, 5
	add hl, de
	add hl, bc
	add hl, bc
	call FarWord
	ld h, d
	ld l, e
	ret

DrawLine:                              ; line [gLine] on tile row [gRow]; moves [gRow] to the next line
	ld a, [gLine]
	call LineAddr
	call FarByte
	push hl
	ld e, a
	ld d, 0
	ld hl, LineKinds
	add hl, de
	add hl, de
	add hl, de
	ld a, [hli]
	ld b, a                            ; palette
	ld a, [hli]
	ld h, [hl]
	ld l, a
	push hl
	call RowPalette
	pop de
	pop hl
	ld bc, .next
	push bc
	push de
	ret                                ; jp de, hl = the line's data
.next
	ld hl, gRow
	inc [hl]
	inc [hl]
	ret

LineKinds:                             ; db palette / dw routine
	dbw PAL_TEXT, LineText             ; 0 text
	dbw PAL_RED, LineText              ; 1 heading
	dbw PAL_GREEN, LineText            ; 2 place, 받는 곳
	dbw PAL_TEXT, LineMon              ; 3 이 맵 출현 species: db species / dw candidates — caught mark, percentage
	dbw PAL_TEXT, LinePlace            ; 4 도감 안내 place: db species / dw candidates — percentage
	dbw PAL_TEXT, LineLegend           ; 5 전설·환상 name: dw flag address / db mask, species
	dbw PAL_GREEN, LineRoam            ; 6 where the roaming beast is: dw roam struct / db species (text: '배회')
	dbw PAL_TEXT, LineProgress         ; 7 배지·도감 count

LineText:
	ld d, h
	ld e, l
	call GRowHL_keep_de
	ld a, [gBank]
	jp FarPlaceString

GRowHL_keep_de:
	push de
	call GRowHL
	pop de
	ret

LineTextAt1:                           ; hl = text
	ld d, h
	ld e, l
	call GRowHL_keep_de
	inc hl
	ld a, [gBank]
	jp FarPlaceString

LineMon:
	call FarByte
	ld [gSpecies], a
	call FarWord
	push de
	call LineTextAt1
	ld a, [gSpecies]
	call MarkIfCaught
	pop hl
	jr LineRate

LinePlace:
	call FarByte
	ld [gSpecies], a
	call FarWord
	push de
	call LineText
	pop hl
; fallthrough
; The game weighs a species not caught yet 2 and a caught one 1 (user decision 2026-12-16): 100 * weight / total, in halves.
LineRate:                              ; hl = candidates (db count, species …) of [gSpecies]
	xor a
	ld [gCaught], a
	ld [gUncaught], a
	call FarByte
	ld b, a
.count
	call FarByte
	push hl
	push bc
	dec a
	call CheckCaught
	pop bc
	ld hl, gCaught
	jr nz, .add
	inc hl                             ; gUncaught
.add
	inc [hl]
	pop hl
	dec b
	jr nz, .count
	ld a, [gUncaught]
	add a
	ld c, a
	ld a, [gCaught]
	add c
	cpl
	ld c, a
	ld b, $ff
	inc bc                             ; bc = -(2 * uncaught + caught)
	push bc
	ld a, [gSpecies]
	dec a
	call CheckCaught
	pop bc
	ld hl, 200
	jr nz, .weight
	add hl, hl
.weight
	xor a
.divide
	add hl, bc
	jr nc, .divided
	inc a
	jr .divide
.divided
	push af                            ; a = halves of a percent
	call GRowHL
	ld de, SCREEN_W - 1
	add hl, de
	push hl
	ld de, TxtPercent
	call PlaceString
	pop hl
	dec hl
	pop af
	srl a
	jr nc, .whole
	ld [hl], DIGIT_0 + 5
	dec hl
	ld [hl], POINT_TILE
	dec hl
.whole
	jp PutNumLeft

MarkIfCaught:                          ; a = species -> nz and a red mark in column 0 when caught
	dec a
	call CheckCaught
	ret z
	call GRowHL
	ld [hl], MARK_TILE
	ld de, wAttrmap - wTilemap
	add hl, de
	ld [hl], PAL_RED
	or 1
	ret

LineLegend:
	call FarWord
	push de
	call FarByte
	ld b, a
	push bc
	call FarByte
	ld [gSpecies], a
	call LineTextAt1
	ld a, [gSpecies]
	call MarkIfCaught
	pop bc
	pop hl
	ret nz
	ld a, [hl]
	and b
	ret z
	call GRowHL
	ld de, GONE_COL
	add hl, de
	ld de, TxtGone
	jp PlaceString

; released and not caught: the struct has the species while it is out, 0 once it was defeated
LineRoam:
	call FarWord
	push de
	call FarByte
	ld [gSpecies], a
	push hl
	dec a
	call CheckCaught
	pop hl
	pop de
	jp nz, LineText                    ; caught: just '배회'
	ld a, [RELEASED_ADDR]
	and RELEASED_MASK
	jr nz, .released
	ld de, TxtNotYet
.text
	call GRowHL_keep_de
	inc hl
	jp PlaceString
.released
	ld h, d
	ld l, e
	ld a, [hli]
	and a
	ld de, TxtGoneRoam
	jr z, .text
	inc hl
	ld a, [hli]
	ld b, a
	ld c, [hl]
	ld hl, RoamPlaces                  ; db group, number, 0 / dw place name (FindIn's record shape)
	call FindIn
	ld de, TxtRoaming
	jr c, .text
	inc hl
	ld a, [hli]
	ld h, [hl]
	ld l, a
	push hl
	ld de, TxtRoamNow
	call .text
	call GRowHL
	ld de, ROAM_COL
	add hl, de
	pop de
	jp PlaceString

LineProgress:
	ld d, h
	ld e, l
	call GRowHL_keep_de
	ld a, [gBank]
	call FarPlaceString                ; ' 배지   /16 · 도감'
	ld hl, wJohtoBadges
	ld c, 0
	call CountBits
	ld hl, wKantoBadges
	call CountBits
	push bc
	call GRowHL
	ld de, 5
	add hl, de
	pop bc
	ld a, c
	call PutNumLeft
	ld hl, wPokedexCaught
	ld c, 0
	ld b, 32
.bytes
	push bc
	push hl
	call CountBits
	pop hl
	inc hl
	ld a, c
	pop bc
	ld c, a
	dec b
	jr nz, .bytes
	call GRowHL
	ld de, 17
	add hl, de
	ld a, c
	jp PutNumLeft

CountBits:                             ; c += the set bits of [hl]
	ld a, [hl]
.bit
	and a
	ret z
	add a
	jr nc, .bit
	inc c
	jr .bit

DrawLegendCount:                       ; n/N after '전설·환상 잡음'
	ld hl, LegendSpecies
	ld b, 0
.loop
	ld a, [hli]
	and a
	jr z, .count_done
	push hl
	push bc
	dec a
	call CheckCaught
	pop bc
	pop hl
	jr z, .loop
	inc b
	jr .loop
.count_done
	hlcoord CAUGHT_COL + 1, TITLE_ROW
	ld a, b
	cp 10
	jr nc, .two
	dec hl
.two
	push hl
	call PutNumLeft
	pop hl
	inc hl
	ld [hl], SLASH_TILE
	inc hl
	inc hl
	ld a, NUM_LEGENDS                  ; two digits
	jp PutNumLeft

FindIn:                                ; hl = index, b = map group, c = map number -> hl = its bank byte (nc) or carry
.loop
	ld a, [hli]
	cp $ff
	jr z, .none
	cp b
	jr nz, .skip1
	ld a, [hli]
	cp c
	ret z                              ; (carry clear: cp gave equal)
	inc hl
	inc hl
	inc hl
	jr .loop
.skip1
	inc hl
	inc hl
	inc hl
	inc hl
	jr .loop
.none
	scf
	ret

; 도감 안내: the species not caught yet; A opens the species' own list and B comes back to the same row
PageDex:
	xor a
	ld [dTop], a
	ld [dRow], a
	ld [dCount], a
.count
	push af
	call CheckCaught
	jr nz, .counted
	ld hl, dCount
	inc [hl]
.counted
	pop af
	inc a
	cp NUM_SPECIES
	jr c, .count
	ld a, [dCount]
	and a
	ld hl, DexAllList
	jp z, OpenListAt
.open
	call TextColors
.draw
	call DrawDex
.key
	call ReadKeys
	jr z, .direction
	bit 1, a
	ret nz
	ld a, [dTop]
	ld b, a
	ld a, [dRow]
	add b
	call DexSpecies
	ld e, a                            ; hl = DexIndex + 3 * (species - 1)
	ld d, 0
	ld hl, DexIndex
	add hl, de
	add hl, de
	add hl, de
	call OpenListAt
	jr .draw
.direction
	ld hl, dTop
	ld c, [hl]
	ld b, a
	ld a, [dRow]
	add c
	ld c, a                            ; c = cursor index
	bit 7, b
	jr nz, .down
	bit 6, b
	jr nz, .up
	bit 4, b
	jr nz, .right
	bit 5, b
	jr z, .key
	ld b, BODY_LINES
	jr .back
.up
	ld b, 1
.back
	ld a, c
	and a
	jr z, .key
	sub b
	jr nc, .select
	xor a
	jr .select
.right
	ld b, BODY_LINES
	jr .forward
.down
	ld b, 1
.forward
	ld a, [dCount]
	dec a
	cp c
	jr z, .key
	ld d, a
	ld a, c
	add b
	jr c, .last
	cp d
	jr c, .select
.last
	ld a, d
.select                                ; a = new cursor index; the row stays while the list can move
	ld c, a
	ld a, [dRow]
	ld b, a
	ld a, c
	sub b
	jr nc, .top_ok
	xor a
.top_ok
	ld b, a                            ; wanted top
	ld a, [dCount]
	sub BODY_LINES
	jr nc, .max_ok
	xor a
.max_ok
	cp b
	jr nc, .top_set
	ld b, a
.top_set
	push bc
	call .cursor_off
	pop bc
	ld hl, dTop
	ld a, [hl]
	ld [hl], b
	ld d, a
	ld a, c
	sub b
	ld [dRow], a
	ld a, d
	cp b
	push af
	call MoveSound
	pop af
	jp nz, .draw
	call DexCursor
	jp .key
.cursor_off
	call DexCursorHL
	ld [hl], BLANK_TILE
	ret

DexCursorHL:
	ld a, [dRow]
	add a
	add BODY_ROW
	jp RowHL

DexCursor:                             ; cursor and position only
	call DexCursorHL
	ld [hl], CURSOR_TILE
	hlcoord 13, TITLE_ROW
	ld a, BLANK_TILE
	ld c, 7
.blank
	ld [hli], a
	dec c
	jr nz, .blank
	ld a, [dCount]
	ld c, a
	ld a, [dTop]
	ld b, a
	ld a, [dRow]
	add b
	inc a
	ld b, a
	jp DrawPosition

DrawDex:
	call BeginScreen
	ld a, BANK(PageDex)
	ld de, TxtDexTitle
	call DrawTitle
	hlcoord 0, HELP_ROW
	ld de, TxtHelpDex
	call PlaceString
	call DexCursor
	ld a, BODY_ROW
	ld [gRow], a
	ld a, [dTop]
	call DexSpecies
.row
	ld [gSpecies], a                   ; species - 1
	ld e, a
	ld d, 0
	ld hl, DexRows
	add hl, de
	add hl, de
	ld a, BANK(DexRows)
	ld [gBank], a
	call FarWord
	call GRowHL_keep_de
	inc hl
	ld a, [gBank]
	call FarPlaceString
	ld hl, gRow
	inc [hl]
	inc [hl]
	ld a, [hl]
	cp HELP_ROW
	jp nc, ShowList
	ld a, [gSpecies]
.next
	inc a
	cp NUM_SPECIES
	jp nc, ShowList
	push af
	call CheckCaught
	jr nz, .caught
	pop af
	jr .row
.caught
	pop af
	jr .next

DexSpecies:                            ; a = index among the species not caught yet -> a = species - 1
	inc a
	ld [dSkip], a
	ld a, -1
.next
	inc a
	push af
	call CheckCaught
	jr nz, .caught
	ld hl, dSkip
	dec [hl]
	jr z, .found
.caught
	pop af
	jr .next
.found
	pop af
	ret

CheckCaught:                           ; a = species - 1 -> nz when caught
	ld b, a
	and 7
	ld c, a
	ld a, b
	srl a
	srl a
	srl a
	ld e, a
	ld d, 0
	ld hl, wPokedexCaught
	add hl, de
	ld a, [hl]
	inc c
.shift
	dec c
	jr z, .bit
	rrca
	jr .shift
.bit
	and 1
	ret

INCLUDE "guide_data.inc"

; bank 0 (free bytes): place a string of another ROM bank — the guide bank cannot switch itself out
SECTION "KRGuideHome", ROM0[HOME_FREE]
FarPlaceString:                        ; a = bank, de = string, hl = tilemap
	ld b, a
	ldh a, [hROMBank]
	push af
	ld a, b
	rst $10                            ; Bankswitch
	call PlaceString
	pop af
	rst $10
	ret

INCLUDE "wild_data.inc"

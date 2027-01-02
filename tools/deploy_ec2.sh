#!/usr/bin/env bash
# Put the web player on the ssafy_schedule EC2 (shared with agent_town) at https://pokemon.3-35-233-70.sslip.io
#   files: web pages of the Poke Box app (+ its GB·GBA core web/ejs/) + the eight Korean mod ROMs (roms/<game>.gba|gbc:
#   Gold/Silver rebuilt here with tools/kr_patch.py, the GBA ones copied from the REA_repo builds in
#   ../pokefirered/.build/common15) + the first screen's title stills and title music (web/title/, cut from
#   the ROMs by tools/make_titles.py, not in git) + device frame photos if present (web/frames/*.webp,
#   owner's photos, not in git) -> /srv/pokegold/web, tools/web_server.py -> /srv/pokegold/
#   save + backups stay in /srv/pokegold/data (never touched here); files no longer used stay on the server
#   only files whose sha256 differs from the server copy are sent, one at a time: scp to <file>.new -> mv right away
#   (at most one .new on the server at a time; a failure deletes it — trap), leftover *.new from older runs are removed first
#   before the first file is sent: free space on the server >= biggest file to send (its .new) + growth of every file to send
#   + 100MB, or nothing is sent and the run stops (12-23: a 208MB ROM filled a disk with 131MB left)
#   web/index.html (the version numbers on the first screen) goes last, after every ROM is in place
#   -> restart pokegold-web -> compare sha256 with local
# --setup (first time only): create /srv/pokegold, the pokegold-web systemd unit (127.0.0.1:8789)
#   and append the pokemon. site to /etc/caddy/Caddyfile with the same basicauth line as agent_town
#   (Caddyfile is backed up, validated, and restored if validation fails)
# Checks before anything is sent (user 2026-12-07, after a deploy picked up work in progress):
#   - no uncommitted or untracked file under web/ or tools/ — everything kr_patch.py reads lives in tools/ (kr_guide.py,
#     kr_guide_data.py, kr_guide/, kr_charset.py ...), so the whole folder is checked, not a list of names
#   - the Gold/Silver ROMs built here must have the sha256 written in tools/expect_sha.txt ("<sha256> <file name>" per line,
#     committed together with the change, from the build that passed the tests). A missing or empty file, a missing line or
#     a different hash stops the deploy: without the expected value there is no way to tell the tested build from another
#     one (the English builds pokegold.gbc / pokesilver.gbc and their .sym are build inputs outside git)
#   DEPLOY_CHECK_ONLY=1 runs these checks and the build, then stops before the server is touched
# Run from anywhere: bash tools/deploy_ec2.sh [--setup]
# Key = env SSAFY_SCHEDULE_KEY, host = POKEGOLD_SSH (default ubuntu@3.35.233.70)
set -euo pipefail
cd "$(dirname "$0")/.."
H="${POKEGOLD_SSH:-ubuntu@3.35.233.70}"
: "${SSAFY_SCHEDULE_KEY:?env SSAFY_SCHEDULE_KEY (EC2 SSH key path) is not set}"
O=(-i "$SSAFY_SCHEDULE_KEY" -o BatchMode=yes)
SITE=pokemon.3-35-233-70.sslip.io
PORT=8789

# screen layout check first (tools/ui_check.py: bug key·notes·dialog·buttons not overlapping or off screen,
# GB·GBA·DS in the app × upright·sideways, browser = 'use the app' card) — a FAIL stops the deploy; UI_CHECK=0 skips it (ROM-only deploys)
if [ "${UI_CHECK:-1}" != 0 ] && [ "${1:-}" != --setup ]; then
  python -X utf8 tools/ui_check.py --out .build/ui_check > /dev/null 2>&1 || { echo "ui_check FAIL — .build/ui_check/ui_check.txt"; grep FAIL .build/ui_check/ui_check.txt; exit 1; }
  echo "ui_check ok"
fi

B=../pokefirered/.build/candy0101/build
# "local file|path under /srv/pokegold/web"
PAIRS=("web/index.html|index.html" "web/play.html|play.html" "web/favicon.svg|favicon.svg"
       "../REA_repo/.build/yellow_gb/out/pokemon_yellow_gb_kr_0.1.11.gbc|roms/yellow.gbc"
       ".build/kr/pokegold_kr.gbc|roms/gold.gbc" ".build/kr/pokesilver_kr.gbc|roms/silver.gbc"
       "$B/ruby/ruby_kr_mod_2.2.4.gba|roms/ruby.gba" "$B/sapphire/sapphire_kr_mod_2.2.5.gba|roms/sapphire.gba"
       "$B/fr/firered_kr_mod_2.2.1.gba|roms/firered.gba" "$B/lg/leafgreen_kr_mod_2.2.1.gba|roms/leafgreen.gba"
       "$B/em/emerald_kr_mod_2.3.2.gba|roms/emerald.gba"
       "../REA_repo/.build/gen4/pt_0101/platinum_kr_mod_0.1.33.nds|roms/platinum.nds" "web/title/platinum.png|title/platinum.png"
       "../REA_repo/.build/gen4/hg/r0102c/heartgold_kr_mod_0.1.38.nds|roms/heartgold.nds" "web/title/heartgold.png|title/heartgold.png"
       "../REA_repo/.build/gen4/hg/r0102c/soulsilver_kr_mod_0.1.38.nds|roms/soulsilver.nds" "web/title/soulsilver.png|title/soulsilver.png"
       "../REA_repo/.build/gen4/dp/r0101/diamond_kr_mod_0.1.32.nds|roms/diamond.nds" "web/title/diamond.png|title/diamond.png"
       "../REA_repo/.build/gen4/dp/r0101/pearl_kr_mod_0.1.32.nds|roms/pearl.nds" "web/title/pearl.png|title/pearl.png"
       "../REA_repo/.build/gen5/r0101/black_kr_mod_0.1.17.nds|roms/black.nds" "web/title/black.png|title/black.png"
       "../REA_repo/.build/gen5/r0101/white_kr_mod_0.1.17.nds|roms/white.nds" "web/title/white.png|title/white.png"
       "../REA_repo/.build/gen5/r0101b/black2_kr_mod_0.1.22.nds|roms/black2.nds" "web/title/black2.png|title/black2.png"
       "../REA_repo/.build/gen5/r0101b/white2_kr_mod_0.1.22.nds|roms/white2.nds" "web/title/white2.png|title/white2.png")
# GB·GBA core for the app's WebView (EmulatorJS + mGBA, web/ejs/): every file at the same path
while IFS= read -r f; do PAIRS+=("$f|${f#web/}"); done < <(find web/ejs -type f | sort)
for g in yellow gold silver ruby sapphire firered leafgreen emerald; do  # DS(diamond·pearl·platinum): picture only (no title music yet)
  PAIRS+=("web/title/$g.png|title/$g.png" "web/title/$g.m4a|title/$g.m4a")
done
for f in web/frames/*.webp; do [ -f "$f" ] && PAIRS+=("$f|frames/$(basename "$f")"); done
if [ -n "$(git status --porcelain -- web tools)" ]; then
  echo "uncommitted changes, not deploying:"; git status --short -- web tools; exit 1
fi
python -X utf8 tools/kr_patch.py --base .build/kr/baserom_kr.gbc --out .build/kr/pokegold_kr.gbc
python -X utf8 tools/kr_patch.py --base .build/kr/baserom_kr_silver.gbc --out .build/kr/pokesilver_kr.gbc
# the ROMs just built must be the tested ones (tools/expect_sha.txt)
[ -s tools/expect_sha.txt ] || { echo "tools/expect_sha.txt is missing or empty, not deploying"; exit 1; }
for f in pokegold_kr.gbc pokesilver_kr.gbc; do
  want=$(awk -v f="$f" '$2 == f { print $1 }' tools/expect_sha.txt)
  got=$(sha256sum ".build/kr/$f" | cut -d' ' -f1)
  [ -n "$want" ] && [ "$want" = "$got" ] || { echo "built ROM differs from the tested one, not deploying: $f built $got, expected ${want:-<no line>}"; exit 1; }
done
echo "built ROMs match tools/expect_sha.txt"
if [ "${DEPLOY_CHECK_ONLY:-0}" != 0 ]; then echo "DEPLOY_CHECK_ONLY: checks passed, nothing sent"; exit 0; fi

if [ "${1:-}" = "--setup" ]; then
  ssh "${O[@]}" "$H" bash -s -- "$SITE" "$PORT" <<'REMOTE'
set -euo pipefail
SITE=$1; PORT=$2
if ss -ltn | grep -q ":$PORT "; then
  systemctl is-active --quiet pokegold-web || { echo "port $PORT already in use"; exit 1; }
fi
sudo mkdir -p /srv/pokegold/web /srv/pokegold/data
sudo chown -R ubuntu:ubuntu /srv/pokegold
sudo tee /etc/systemd/system/pokegold-web.service >/dev/null <<UNIT
[Unit]
Description=Pokemon Gold mod web player and save store
After=network.target

[Service]
User=ubuntu
ExecStart=/usr/bin/python3 /srv/pokegold/web_server.py --web-dir /srv/pokegold/web --data-dir /srv/pokegold/data --port $PORT
Restart=on-failure

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable pokegold-web
if ! grep -q "^$SITE " /etc/caddy/Caddyfile; then
  BAK=/etc/caddy/Caddyfile.bak-$(date +%Y%m%d%H%M%S)
  sudo cp /etc/caddy/Caddyfile "$BAK"
  AUTH=$(awk '/^[ \t]*basicauth \{/{f=1;next} f&&NF==2{print $1" "$2;exit}' /etc/caddy/Caddyfile)
  case "$AUTH" in *' $2'*) ;; *) echo "basicauth user/hash line not found"; exit 1;; esac
  printf '\n%s {\n\tbasicauth {\n\t\t%s\n\t}\n\treverse_proxy 127.0.0.1:%s\n}\n' "$SITE" "$AUTH" "$PORT" \
    | sudo tee -a /etc/caddy/Caddyfile >/dev/null
  if sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1; then
    sudo systemctl reload caddy
    echo "caddy: added $SITE (backup $BAK)"
  else
    sudo cp "$BAK" /etc/caddy/Caddyfile
    echo "caddy validate failed, restored $BAK"; exit 1
  fi
fi
REMOTE
fi

for pr in "${PAIRS[@]}"; do [ -f "${pr%%|*}" ] || { echo "missing: ${pr%%|*} (title files: python -X utf8 tools/make_titles.py)"; exit 1; }; done
ssh "${O[@]}" "$H" "mkdir -p /srv/pokegold/web/roms /srv/pokegold/web/frames /srv/pokegold/web/title $(find web/ejs -type d | sed 's|^web/|/srv/pokegold/web/|' | xargs) \
  && find /srv/pokegold -name '*.new' -type f -delete"
# server sha256 list (names relative to web/, plus web_server.py) — also used for the check at the end
SUMS='cd /srv/pokegold/web && { sha256sum *.* roms/* title/* 2>/dev/null; find ejs -type f -exec sha256sum {} +; { ls frames/* >/dev/null 2>&1 && sha256sum frames/*; }; cd .. && sha256sum web_server.py; } || true'
REMOTE_SUMS=$(ssh "${O[@]}" "$H" "$SUMS")
CUR=""   # the .new on the server right now (removed if the run stops before its mv)
cleanup() { if [ -n "$CUR" ]; then ssh "${O[@]}" "$H" "rm -f '$CUR'" || true; echo "stopped: removed $CUR on the server"; fi; }
trap cleanup EXIT
up() {  # local file, absolute path on the server
  CUR="$2.new"
  scp "${O[@]}" -q "$1" "$H:$CUR"
  ssh "${O[@]}" "$H" "mv '$CUR' '$2'"
  CUR=""
}
# files that differ from the server copy, index.html last
SEND=(); LAST=()
for pr in "${PAIRS[@]}" "tools/web_server.py|web_server.py"; do
  f=${pr%%|*}; name=${pr#*|}
  [ "$(sha256sum "$f" | cut -d' ' -f1)" = "$(echo "$REMOTE_SUMS" | grep " $name\$" | cut -d' ' -f1)" ] && continue
  if [ "$name" = index.html ]; then LAST+=("$pr"); else SEND+=("$pr"); fi
done
SEND+=(${LAST[@]+"${LAST[@]}"})
# free space check (bytes): each file is sent as .new next to the old copy, then replaces it
if [ ${#SEND[@]} -gt 0 ]; then
  SPACE=$(ssh "${O[@]}" "$H" "df -B1 --output=avail /srv/pokegold/web | tail -n 1; cd /srv/pokegold/web && find . -type f -printf '%s %P\n'; stat -c '%s %n' ../web_server.py 2>/dev/null || true")
  FREE=$(echo "$SPACE" | head -n 1 | tr -d ' \r'); MARGIN=$((100 * 1024 * 1024)); BIG=0; GROW=0; BIGNAME=
  [[ "$FREE" =~ ^[0-9]+$ ]] || { echo "could not read the free space on the server, nothing sent: '$FREE'"; exit 1; }
  for pr in "${SEND[@]}"; do
    name=${pr#*|}; new=$(stat -c %s "${pr%%|*}")
    old=$(echo "$SPACE" | tail -n +2 | awk -v n="$name" '{ sub("^../", "", $2) } $2 == n { print $1; exit }')
    if [ "$new" -gt "$BIG" ]; then BIG=$new; BIGNAME=$name; fi
    if [ "$new" -gt "${old:-0}" ]; then GROW=$((GROW + new - ${old:-0})); fi
  done
  NEED=$((BIG + GROW + MARGIN)); mb() { echo "$(( ($1 + 1048575) / 1048576 ))MB"; }
  echo "server free $(mb "$FREE"), needed $(mb "$NEED") = biggest $(mb "$BIG") ($BIGNAME) + growth $(mb "$GROW") + margin $(mb "$MARGIN"), files to send ${#SEND[@]}"
  [ "$FREE" -ge "$NEED" ] || { echo "not enough space on the server, nothing sent"; exit 1; }
fi
sent=0; SENT_NAMES=()
for pr in ${SEND[@]+"${SEND[@]}"}; do
  f=${pr%%|*}; name=${pr#*|}
  if [ "$name" = web_server.py ]; then up "$f" /srv/pokegold/web_server.py; else up "$f" "/srv/pokegold/web/$name"; fi
  echo "sent: $name"; sent=$((sent + 1)); SENT_NAMES+=("$name")
done
echo "changed files sent: $sent"
R=$(ssh "${O[@]}" "$H" "sudo systemctl restart pokegold-web && sleep 2 && systemctl is-active pokegold-web && $SUMS")
echo "$R" | head -n 1   # service state; sums are printed only for the files sent this run (the full list is ~90 lines)
for n in ${SENT_NAMES[@]+"${SENT_NAMES[@]}"}; do echo "$R" | grep " $n\$"; done
ok=1
for pr in "${PAIRS[@]}" "tools/web_server.py|web_server.py"; do
  f=${pr%%|*}; name=${pr#*|}
  [ "$(sha256sum "$f" | cut -d' ' -f1)" = "$(echo "$R" | grep " $name\$" | cut -d' ' -f1)" ] || { echo "sha256 differs: $f"; ok=0; }
done
[ $ok = 1 ] && echo "deployed: $(git log -1 --format='%h %s') -> https://$SITE" || exit 1

#!/usr/bin/env bash
# Deploy or restore the isolated GB Yellow trial; does not touch either save slot or the old GBA ROM.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${SSAFY_SCHEDULE_KEY:?set SSAFY_SCHEDULE_KEY to the SSH private key path}"
H="${POKEGOLD_SSH:-ubuntu@3.35.233.70}"
O=(-i "$SSAFY_SCHEDULE_KEY" -o BatchMode=yes -o StrictHostKeyChecking=yes)
BACKUP=/srv/pokegold/yellow-gb-test-backup-20261210
ROM=../REA_repo/.build/gb_yellow_review/src/pokeyellow.gbc
EXPECTED=5260e66985ca8b598a84481e2c87d502a6701dae681ee6dc2def1ed583396d3c
case "${1:-}" in
  deploy)
    test "$(sha256sum "$ROM" | cut -d' ' -f1)" = "$EXPECTED"
    ssh "${O[@]}" "$H" 'cd /srv/pokegold && printf "%s\n" "57347ee789ac543260438b64df375d3cc4953d463c04ec1c0980c6a2843fbb37  web/index.html" "14f0fb727dfcecc7d301e847b476d8cb595e43256b8b2600504dcf4dd8707e4d  web/play.html" "8c335622704b1824ba13b67848c9da0c0c6c287bfccd07e3ba67704c1e859b80  web_server.py" | sha256sum -c - && test ! -e web/roms/yellow-gb-test.gbc && test ! -e data/save-gb-yellow.sav && mkdir yellow-gb-test-backup-20261210 && cp -p web/index.html yellow-gb-test-backup-20261210/index.html && cp -p web/play.html yellow-gb-test-backup-20261210/play.html && cp -p web_server.py yellow-gb-test-backup-20261210/web_server.py'
    scp "${O[@]}" web/index.html "$H:$BACKUP/new-index.html"
    scp "${O[@]}" web/play.html "$H:$BACKUP/new-play.html"
    scp "${O[@]}" tools/web_server.py "$H:$BACKUP/new-web_server.py"
    scp "${O[@]}" "$ROM" "$H:$BACKUP/new-yellow.gbc"
    INDEX_SHA=$(sha256sum web/index.html | cut -d' ' -f1)
    PLAY_SHA=$(sha256sum web/play.html | cut -d' ' -f1)
    SERVER_SHA=$(sha256sum tools/web_server.py | cut -d' ' -f1)
    ssh "${O[@]}" "$H" "cd $BACKUP && printf '%s  %s\n' $INDEX_SHA new-index.html $PLAY_SHA new-play.html $SERVER_SHA new-web_server.py | sha256sum -c - && printf '%s  %s\n' $EXPECTED new-yellow.gbc | sha256sum -c - && cp -p new-yellow.gbc /srv/pokegold/web/roms/yellow-gb-test.gbc && cp -p new-web_server.py /srv/pokegold/web_server.py && cp -p new-play.html /srv/pokegold/web/play.html && cp -p new-index.html /srv/pokegold/web/index.html && sudo systemctl restart pokegold-web && systemctl is-active pokegold-web && sha256sum /srv/pokegold/web/roms/yellow-gb-test.gbc /srv/pokegold/web/roms/yellow.gba"
    ;;
  rollback)
    ssh "${O[@]}" "$H" "test -f $BACKUP/index.html && test -f $BACKUP/play.html && test -f $BACKUP/web_server.py && cmp -s $BACKUP/new-web_server.py /srv/pokegold/web_server.py && cmp -s $BACKUP/new-play.html /srv/pokegold/web/play.html && cmp -s $BACKUP/new-index.html /srv/pokegold/web/index.html && cp -p $BACKUP/web_server.py /srv/pokegold/web_server.py && cp -p $BACKUP/play.html /srv/pokegold/web/play.html && cp -p $BACKUP/index.html /srv/pokegold/web/index.html && sudo systemctl restart pokegold-web && systemctl is-active pokegold-web && sha256sum /srv/pokegold/web/index.html /srv/pokegold/web/play.html /srv/pokegold/web_server.py /srv/pokegold/web/roms/yellow.gba"
    ;;
  *) echo 'usage: bash tools/deploy_yellow_gb_trial.sh deploy|rollback' >&2; exit 2 ;;
esac

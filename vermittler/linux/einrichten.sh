#!/bin/sh
# Klassenbuch-Vermittler unter Linux als Dienst einrichten (startet beim Hochfahren, ohne Anmeldung).
# Aufruf im Ordner vermittler:   sudo sh linux/einrichten.sh
# Entfernen:                     sudo sh linux/einrichten.sh --entfernen
set -e
ZIEL=/opt/klassenbuch-vermittler
HIER="$(cd "$(dirname "$0")/.." && pwd)"

if [ "$(id -u)" != "0" ]; then echo "Bitte mit sudo aufrufen."; exit 1; fi

if [ "$1" = "--entfernen" ]; then
  systemctl disable --now klassenbuch-vermittler.service 2>/dev/null || true
  rm -f /etc/systemd/system/klassenbuch-vermittler.service /etc/sudoers.d/klassenbuch-vermittler
  systemctl daemon-reload
  echo "Dienst entfernt. Die Daten in $ZIEL bleiben erhalten."
  exit 0
fi

command -v python3 >/dev/null || { echo "python3 fehlt (sudo apt install python3)"; exit 1; }
[ -f "$HIER/vermittler.ini" ] || { echo "vermittler.ini fehlt: vermittler-vorlage.ini kopieren und ausfüllen."; exit 1; }

# Festplattenverschlüsselung (LUKS) ist Pflicht: auf dem PC liegt eine Kopie mit Gesundheitsdaten
ZIELDIR=$(dirname "$ZIEL")
QUELLE=$(findmnt -no SOURCE -T "$ZIELDIR" | sed 's/\[.*//')
if ! lsblk -s -no TYPE "$QUELLE" 2>/dev/null | grep -q crypt; then
  echo "Die Platte für $ZIEL ist nicht verschlüsselt (LUKS). Bitte zuerst verschlüsseln, dann erneut starten."; exit 1
fi

id klassenbuch >/dev/null 2>&1 || useradd --system --home "$ZIEL" --shell /usr/sbin/nologin klassenbuch
mkdir -p "$ZIEL"
if [ "$HIER" != "$ZIEL" ]; then
  cp -r "$HIER"/. "$ZIEL"/
fi
chown -R klassenbuch:klassenbuch "$ZIEL"
chmod -R go-rwx "$ZIEL"
[ -f "$ZIEL/geraete-ca.key" ] && echo "ACHTUNG: geraete-ca.key liegt noch auf diesem PC. Nach dem Ausstellen der Gerätezertifikate in den Tresor."

# Neustart/Ausschalten für geplante Wartung erlauben (nur genau diese zwei Befehle)
cat > /etc/sudoers.d/klassenbuch-vermittler <<EOF
klassenbuch ALL=(root) NOPASSWD: /usr/bin/systemctl reboot, /usr/bin/systemctl poweroff
EOF
chmod 440 /etc/sudoers.d/klassenbuch-vermittler

sudo -u klassenbuch VERMITTLER_INI="$ZIEL/vermittler.ini" python3 "$ZIEL/klassenbuch_vermittler.py" --pruefen

cp "$ZIEL/linux/klassenbuch-vermittler.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable systemd-networkd-wait-online.service NetworkManager-wait-online.service 2>/dev/null || true
systemctl enable --now klassenbuch-vermittler.service
sleep 3
systemctl --no-pager status klassenbuch-vermittler.service | head -n 12
echo
echo "Fertig. Der Vermittler startet ab jetzt bei jedem Hochfahren von selbst."
echo "Protokoll: journalctl -u klassenbuch-vermittler -f   oder   $ZIEL/protokoll/"

#!/bin/bash
# Arrête NWDAF, serveur local, srsUE et gNB srsRAN (le cœur Open5GS reste actif).
# Usage : sudo ~/5g/scripts/srs_arreter.sh
attendre_fin() {            # $1 = option de pgrep (-f ou -x), $2 = motif ; 10 s au plus, puis arrêt forcé
  for i in $(seq 1 20); do pgrep $1 "$2" >/dev/null || return 0; sleep 0.5; done
  pkill -9 $1 "$2"; sleep 1
}
for p in generateur_trafic.py collecteur.py releve_nwdaf.py injecteur.py; do pkill -f $p; done
pkill -f open5gs-nwdafd; attendre_fin -f open5gs-nwdafd
pkill -f "http.server 8080"; attendre_fin -f "http.server 8080"
pkill -INT -x srsue; attendre_fin -x srsue        # Ctrl+C : le téléphone se détache proprement
pkill -INT -x gnb;   attendre_fin -x gnb
tc qdisc del dev ogstun root 2>/dev/null
if pgrep -x gnb >/dev/null || pgrep -x srsue >/dev/null || pgrep -f open5gs-nwdafd >/dev/null; then
  echo "ATTENTION : programmes encore actifs :"; pgrep -ax gnb; pgrep -ax srsue; pgrep -af open5gs-nwdafd
else
  echo "srsRAN arrêté (cœur Open5GS toujours actif)."
fi

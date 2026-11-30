#!/bin/bash
# Arrête la NWDAF, le serveur local, l'UE et le gNB (le cœur Open5GS reste actif).
# Attend que chaque programme soit vraiment arrêté (sinon le suivant ne peut pas
# reprendre ses ports : "Socket bind failed: Address already in use").
# Usage : sudo ~/5g/scripts/emu_arreter.sh
attendre_fin() {            # $1 = motif ; 10 s au plus, puis arrêt forcé
  for i in $(seq 1 20); do pgrep -f "$1" >/dev/null || return 0; sleep 0.5; done
  pkill -9 -f "$1"; sleep 1
}
for p in generateur_trafic.py collecteur.py releve_nwdaf.py injecteur.py; do pkill -f $p; done
pkill -f open5gs-nwdafd; attendre_fin open5gs-nwdafd
pkill -f "http.server 8080"; attendre_fin "http.server 8080"
/home/${SUDO_USER:-asidiki}/5g/UERANSIM/build/nr-cli imsi-001010123456780 \
  -e "deregister switch-off" >/dev/null 2>&1   # libère la session et l'adresse
sleep 2
pkill -f build/nr-ue;  attendre_fin build/nr-ue
pkill -f build/nr-gnb; attendre_fin build/nr-gnb
tc qdisc del dev ogstun root 2>/dev/null   # retire une panne netem oubliée
if pgrep -f "build/nr-|open5gs-nwdafd" >/dev/null; then
  echo "ATTENTION : programmes encore actifs :"; pgrep -af "build/nr-|open5gs-nwdafd"
else
  echo "Émulation arrêtée (cœur Open5GS toujours actif)."
fi

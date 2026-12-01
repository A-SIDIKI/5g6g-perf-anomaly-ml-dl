#!/bin/bash
# Démarre le réseau 5G avec radio simulée : gNB srsRAN Project + srsUE (ZMQ),
# le réseau de données local et la NWDAF. Le cœur Open5GS doit être actif.
# Usage : sudo ~/5g/scripts/srs_demarrer.sh [--neuf]
#   --neuf : efface l'historique et le modèle de la NWDAF (avant un scénario)
set -u
U=${SUDO_USER:-asidiki}
H=/home/$U/5g
NS=ue1
LOG=$H/logs
mkdir -p "$LOG" && chown "$U:$U" "$LOG"
echec() { echo "ERREUR : $1"; for f in gnb_console ue_console nwdaf; do [ -f "$LOG/$f.log" ] && { echo "--- $f.log"; tail -4 "$LOG/$f.log"; }; done; exit 1; }

# 0. Rien ne doit déjà tourner (ni UERANSIM, ni srsRAN, ni NWDAF)
# (gnb et srsue sont lancés par « ./gnb » et « ./srsue » : on les cherche par leur nom exact, -x)
{ pgrep -x gnb || pgrep -x srsue || pgrep -f "build/nr-|open5gs-nwdafd|http.server 8080"; } >/dev/null && \
  echec "des programmes tournent encore : lancer d'abord emu_arreter.sh ou srs_arreter.sh"
if [ "${1:-}" = "--neuf" ]; then
  rm -f "$H/nwdaf/history.db" "$H/nwdaf/models/isolation_forest.json"
  echo "NWDAF : historique et modèle effacés"
fi

# 1. Routage et NAT
sysctl -qw net.ipv4.ip_forward=1
iptables -t nat -C POSTROUTING -s 10.45.0.0/16 ! -o ogstun -j MASQUERADE >/dev/null 2>&1 || \
  iptables -t nat -A POSTROUTING -s 10.45.0.0/16 ! -o ogstun -j MASQUERADE

# 2. Le cœur Open5GS doit être actif
for nf in nrf amf smf upf ausf udm udr pcf; do
  systemctl is-active --quiet open5gs-${nf}d || echec "open5gs-${nf}d inactif"
done
echo "Cœur Open5GS : actif"

# 3. Espace réseau du téléphone
ip netns list | grep -qw $NS || ip netns add $NS

# 4. gNB : attendre sa connexion à l'AMF (30 s au plus).
#    stdbuf -oL : écrire le journal ligne par ligne (sinon il reste en mémoire).
#    En mode « blocking », le gNB n'affiche « gNB started » qu'une fois srsUE branché sur le tuyau ZMQ.
cd "$H/srsRAN_Project/build/apps/gnb"
nohup stdbuf -oL ./gnb -c "$H/configs/gnb_zmq.yaml" > "$LOG/gnb_console.log" 2>&1 < /dev/null &
for i in $(seq 1 30); do grep -q "Connection to AMF" "$LOG/gnb_console.log" && break; sleep 1; done
grep -q "Connection to AMF" "$LOG/gnb_console.log" || echec "le gNB ne s'est pas relié à l'AMF"
grep -qiE "error|failed" "$LOG/gnb_console.log" && echec "le gNB signale une erreur"
echo "gNB srsRAN : relié à l'AMF"

# 5. srsUE : attendre la session de données (60 s au plus)
rm -f "$LOG/ue_metrics.csv"
cd "$H/srsRAN_4G/build/srsue/src"
nohup stdbuf -oL ./srsue "$H/configs/ue_zmq.conf" > "$LOG/ue_console.log" 2>&1 < /dev/null &
for i in $(seq 1 60); do grep -q "PDU Session Establishment successful" "$LOG/ue_console.log" && break; sleep 1; done
grep -q "PDU Session Establishment successful" "$LOG/ue_console.log" || echec "srsUE sans session après 60 s"
grep -q "gNB started" "$LOG/gnb_console.log" && echo "gNB srsRAN : démarré (radio active)"
echo "srsUE : $(grep -o 'IP: [0-9.]*' "$LOG/ue_console.log" | tail -n 1)"

# 6. Réseau de données local
if [ ! -d "$H/dn" ]; then
  mkdir -p "$H/dn"
  for s in 100K 1M 5M; do head -c $s /dev/urandom > "$H/dn/f_$s"; done
  chown -R "$U:$U" "$H/dn"
fi
cd "$H/dn"
sudo -u "$U" nohup python3 -m http.server 8080 --bind 10.45.0.1 > "$LOG/dn.log" 2>&1 < /dev/null &

# 7. NWDAF
cd "$H/open5gs-nwdaf"
sudo -u "$U" nohup ./build/open5gs-nwdafd --config "$H/configs/nwdaf.yaml" > "$LOG/nwdaf.log" 2>&1 < /dev/null &
sleep 3

# 8. Vérifications
curl -s -m 3 http://127.0.0.1:7779/nwdaf-analytics/v1/health | grep -q '"UP"' \
  && echo "NWDAF : UP" || echec "NWDAF ne répond pas"
ip netns exec $NS ping -c 3 -W 1 10.45.0.1 | grep -E "packet loss|rtt"
ip netns exec $NS curl -s -m 10 -o /dev/null \
  -w "Page locale (100 Ko) : code %{http_code}, %{time_total} s\n" http://10.45.0.1:8080/f_100K

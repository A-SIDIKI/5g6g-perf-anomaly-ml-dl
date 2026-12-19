#!/bin/bash
# Démarre le réseau 5G émulé (UERANSIM + Open5GS), le réseau de données local et la NWDAF.
# Usage : sudo ~/5g/scripts/emu_demarrer.sh [--neuf]
#   --neuf : efface l'historique et le modèle de la NWDAF (avant un scénario)
set -u
U=${SUDO_USER:-asidiki}
H=/home/$U/5g
NS=ueransim-001010123456780-internet-psi1
LOG=$H/logs
mkdir -p "$LOG" && chown "$U:$U" "$LOG"
echec() { echo "ERREUR : $1"; for f in gnb ue nwdaf; do [ -f "$LOG/$f.log" ] && { echo "--- $f.log"; tail -4 "$LOG/$f.log"; }; done; exit 1; }

# 0. Rien ne doit déjà tourner
pgrep -f "build/nr-|open5gs-nwdafd|http.server 8080" >/dev/null && \
  echec "des programmes tournent encore : lancer d'abord sudo ~/5g/scripts/emu_arreter.sh"
if [ "${1:-}" = "--neuf" ]; then
  rm -f "$H/nwdaf/history.db" "$H/nwdaf/models/isolation_forest.json"
  echo "NWDAF : historique et modèle effacés"
fi

# 1. Adresse d'ogstun (côté cœur), routage et NAT (non persistants après redémarrage)
ip -4 addr show ogstun 2>/dev/null | grep -q "10.45.0.1/" || {
  ip addr add 10.45.0.1/16 dev ogstun && ip link set ogstun up && echo "ogstun : adresse 10.45.0.1 remise"
}
sysctl -qw net.ipv4.ip_forward=1
iptables -t nat -C POSTROUTING -s 10.45.0.0/16 ! -o ogstun -j MASQUERADE >/dev/null 2>&1 || \
  iptables -t nat -A POSTROUTING -s 10.45.0.0/16 ! -o ogstun -j MASQUERADE

# 2. Le cœur Open5GS doit être actif
for nf in nrf amf smf upf ausf udm udr pcf; do
  systemctl is-active --quiet open5gs-${nf}d || echec "open5gs-${nf}d inactif"
done
echo "Cœur Open5GS : actif"

# 3. gNB : attendre le NG Setup (15 s au plus) et vérifier ses ports
cd "$H/UERANSIM"
sudo -u "$U" setsid nohup build/nr-gnb -c "$H/configs/ueransim-gnb.yaml" > "$LOG/gnb.log" 2>&1 < /dev/null &
for i in $(seq 1 30); do grep -q "NG Setup procedure is successful" "$LOG/gnb.log" && break; sleep 0.5; done
grep -q "NG Setup procedure is successful" "$LOG/gnb.log" || echec "pas de NG Setup du gNB"
grep -q "bind failed" "$LOG/gnb.log" && echec "le gNB n'a pas pu ouvrir ses ports (ancien gNB actif ?)"
echo "gNB : NG Setup réussi"

# 4. UE : attendre son adresse (60 s au plus)
setsid nohup build/nr-ue -c "$H/configs/ueransim-ue.yaml" > "$LOG/ue.log" 2>&1 < /dev/null &
for i in $(seq 1 60); do
  ip netns exec "$NS" ip -4 addr show uesimtun0 2>/dev/null | grep -q inet && break
  sleep 1
done
ip netns exec "$NS" ip -4 addr show uesimtun0 2>/dev/null | grep -q inet || echec "UE sans adresse après 60 s"
echo "UE : $(ip netns exec "$NS" ip -4 -o addr show uesimtun0 | awk '{print $4}')"

# 5. Réseau de données local : serveur web sur 10.45.0.1 (côté cœur d'ogstun)
if [ ! -d "$H/dn" ]; then
  mkdir -p "$H/dn"
  for s in 100K 1M 5M; do head -c $s /dev/urandom > "$H/dn/f_$s"; done
  chown -R "$U:$U" "$H/dn"
fi
cd "$H/dn"
sudo -u "$U" nohup python3 -m http.server 8080 --bind 10.45.0.1 > "$LOG/dn.log" 2>&1 < /dev/null &

# 6. NWDAF
cd "$H/open5gs-nwdaf"
sudo -u "$U" nohup ./build/open5gs-nwdafd --config "$H/configs/nwdaf.yaml" > "$LOG/nwdaf.log" 2>&1 < /dev/null &
sleep 3

# 7. Vérifications : les trois lignes à voir avant tout scénario
curl -s -m 3 http://127.0.0.1:7779/nwdaf-analytics/v1/health | grep -q '"UP"' \
  && echo "NWDAF : UP" || echec "NWDAF ne répond pas"
ip netns exec "$NS" ping -c 3 -W 1 10.45.0.1 | grep -E "packet loss"
ip netns exec "$NS" curl -s -m 10 -o /dev/null \
  -w "Page locale (100 Ko) : code %{http_code}, %{time_total} s\n" http://10.45.0.1:8080/f_100K

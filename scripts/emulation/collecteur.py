#!/usr/bin/env python3
"""Collecteur : une ligne par seconde dans un fichier CSV.

Mesures : latence UE -> UPF (ping), test de service (page de 100 Ko en 10 s au plus,
toutes les 5 s), débit d'ogstun, état des fonctions du cœur.
Usage : sudo python3 ~/5g/scripts/collecteur.py ~/5g/mesures/normal_1.csv [durée_s]
"""
import csv, os, re, shutil, subprocess, sys, threading, time
from datetime import datetime

NS = os.environ.get("NS", "ueransim-001010123456780-internet-psi1")   # srsRAN : NS=ue1
UPF = "10.45.0.1"
URL = "http://10.45.0.1:8080/f_100K"
NFS = ["amf", "smf", "upf", "nrf", "ausf", "udm", "udr", "pcf"]
STATS = "/sys/class/net/ogstun/statistics/"
COLONNES = ["t", "heure", "rtt_ms", "perdu", "dl_kbps", "ul_kbps",
            "web_code", "web_s", "web_ok", "nf_actives", "amf", "smf", "upf"]


def dans_ue(cmd):
    return ["ip", "netns", "exec", NS] + cmd


def analyser_ping(sortie):
    m = re.search(r"time=([\d.]+) ms", sortie)
    return float(m.group(1)) if m else None


def analyser_curl(sortie):
    try:
        code, duree = sortie.split()
        return int(code), float(duree)
    except ValueError:
        return 0, None


def lire_octets():
    with open(STATS + "tx_bytes") as f:   # tx d'ogstun : vers l'UE (descendant)
        tx = int(f.read())
    with open(STATS + "rx_bytes") as f:   # rx d'ogstun : depuis l'UE (montant)
        rx = int(f.read())
    return tx, rx


def etat_nf():
    r = subprocess.run(["systemctl", "is-active"] + [f"open5gs-{n}d" for n in NFS],
                       capture_output=True, text=True)
    etats = dict(zip(NFS, [l == "active" for l in r.stdout.split()]))
    return etats


class TestService(threading.Thread):
    """Toutes les 5 s, télécharge la page de 100 Ko ; garde le dernier résultat."""
    def __init__(self):
        super().__init__(daemon=True)
        self.resultat = None            # (code, durée) en attente d'écriture
        self.verrou = threading.Lock()

    def run(self):
        while True:
            debut = time.time()
            r = subprocess.run(dans_ue(["curl", "-s", "-m", "10", "-o", "/dev/null",
                                        "-w", "%{http_code} %{time_total}", URL]),
                               capture_output=True, text=True)
            with self.verrou:
                self.resultat = analyser_curl(r.stdout)
            time.sleep(max(0.0, 5 - (time.time() - debut)))

    def prendre(self):
        with self.verrou:
            r, self.resultat = self.resultat, None
        return r


def main():
    fichier = sys.argv[1]
    duree = float(sys.argv[2]) if len(sys.argv) > 2 else float("inf")
    os.makedirs(os.path.dirname(os.path.abspath(fichier)), exist_ok=True)
    service = TestService()
    service.start()
    tx0, rx0 = lire_octets()
    t_prec = time.time()
    debut = t_prec
    k = 0
    with open(fichier, "w", newline="") as f:
        u = os.environ.get("SUDO_USER")             # fichier et dossier rendus à l'utilisateur
        if u:
            shutil.chown(fichier, user=u, group=u)
            shutil.chown(os.path.dirname(os.path.abspath(fichier)), user=u, group=u)
        ecr = csv.writer(f)
        ecr.writerow(COLONNES)
        while time.time() - debut < duree:
            k += 1
            r = subprocess.run(dans_ue(["ping", "-c", "1", "-W", "1", UPF]),
                               capture_output=True, text=True)
            rtt = analyser_ping(r.stdout)
            t = time.time()
            tx, rx = lire_octets()
            dt = t - t_prec
            dl = (tx - tx0) * 8 / 1000 / dt
            ul = (rx - rx0) * 8 / 1000 / dt
            tx0, rx0, t_prec = tx, rx, t
            nf = etat_nf()
            web = service.prendre()
            code, wdur = web if web else ("", None)
            ok = "" if not web else int(code == 200 and wdur is not None and wdur < 10)
            ecr.writerow([f"{t:.3f}", datetime.fromtimestamp(t).strftime("%H:%M:%S"),
                          "" if rtt is None else rtt, int(rtt is None),
                          f"{dl:.1f}", f"{ul:.1f}", code,
                          "" if wdur is None else f"{wdur:.3f}", ok,
                          sum(nf.values()), int(nf["amf"]), int(nf["smf"]), int(nf["upf"])])
            f.flush()
            if k % 10 == 0:
                print(f"{k} s  rtt={rtt}  dl={dl:.0f} kbit/s  NF actives={sum(nf.values())}")
            time.sleep(max(0.0, debut + k - time.time()))   # cadence de 1 s


if __name__ == "__main__":
    main()

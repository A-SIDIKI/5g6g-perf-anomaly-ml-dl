#!/usr/bin/env python3
"""Rejoue une trace de débit réelle (RACA, Download) dans le réseau 5G émulé.

Principe : l'UE télécharge en continu, sans limite ; chaque seconde, une règle
tbf sur ogstun (sens descendant, vers l'UE) impose le débit de la trace.
Le débit mesuré suit donc la trace, avec sa mémoire, ce que n'a pas le
générateur aléatoire.
Usage : sudo python3 ~/5g/scripts/rejouer_trace.py trace.csv journal.csv [durée_s]
  trace.csv   : colonnes seconde,kbps (débits déjà mis à l'échelle)
  journal.csv : débit imposé à chaque seconde (vérité de référence)
"""
import csv, os, subprocess, sys, threading, time
from datetime import datetime

NS = os.environ.get("NS", "ueransim-001010123456780-internet-psi1")
U = os.environ.get("SUDO_USER", "asidiki")
DN = f"/home/{U}/5g/dn"
FICHIER = "f_100M"
URL = "http://10.45.0.1:8080/" + FICHIER
arret = threading.Event()


def tc(action, *params):
    # ordre imposé par tc : action, interface, puis paramètres de la file
    return subprocess.run(["tc", "qdisc", action, "dev", "ogstun", "root", *params],
                          capture_output=True, text=True)


def imposer(kbps):
    # file d'attente de 50 ms au plus ; rafale d'un dixième de seconde (au moins 16 Ko)
    rafale = max(16000, kbps * 1000 // 8 // 10)
    r = tc("replace", "tbf", "rate", f"{kbps}kbit", "burst", str(rafale), "latency", "50ms")
    if r.returncode:
        raise RuntimeError(r.stderr.strip())


en_cours = []   # téléchargement en cours, arrêté avant de retirer la règle tbf


def telecharger():
    """Téléchargements enchaînés sans limite : c'est la règle tbf qui fixe le débit."""
    while not arret.is_set():
        p = subprocess.Popen(["ip", "netns", "exec", NS, "curl", "-s", "-m", "60",
                              "-o", "/dev/null", URL])
        en_cours[:] = [p]
        p.wait()


def main():
    trace = [int(r["kbps"]) for r in csv.DictReader(open(sys.argv[1]))]
    duree = int(sys.argv[3]) if len(sys.argv) > 3 else len(trace)
    if not os.path.exists(f"{DN}/{FICHIER}"):
        subprocess.run(["sudo", "-u", U, "head", "-c", "100M", "/dev/urandom"],
                       stdout=open(f"{DN}/{FICHIER}", "wb"), check=True)
    print(f"Trace : {len(trace)} s, rejouée pendant {duree} s")
    threading.Thread(target=telecharger, daemon=True).start()
    debut = time.time()
    with open(sys.argv[2], "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "heure", "seconde", "kbps_impose"])
        try:
            for s in range(duree):
                kbps = trace[s % len(trace)]
                imposer(kbps)
                t = time.time()
                w.writerow([round(t, 3), datetime.now().strftime("%H:%M:%S"), s, kbps])
                f.flush()
                if s % 300 == 0:
                    print(f"{datetime.now():%H:%M:%S}  seconde {s}, {kbps / 1000:.1f} Mbit/s imposés")
                time.sleep(max(0, debut + s + 1 - time.time()))
        except KeyboardInterrupt:
            print("interrompu")
        finally:
            arret.set()
            for p in en_cours:   # sinon rafale sans limite une fois la règle retirée
                p.terminate()
                p.wait()
            tc("del")
            print("règle tbf retirée")


if __name__ == "__main__":
    main()

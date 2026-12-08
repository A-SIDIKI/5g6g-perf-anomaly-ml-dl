#!/usr/bin/env python3
"""Détecteur en direct, pour la démonstration en terminal : lit le fichier du collecteur au fur et à mesure,
apprend le normal pendant les premières secondes, puis affiche l'état et les alertes.
La logique de détection est dans detection.py (la même que celle du tableau de bord).

Usage : python3 ~/5g/scripts/detecteur_direct.py ~/5g/mesures/demo.csv [apprentissage_s]
Test   : REJOUER=1 python3 detecteur_direct.py scenario_2.csv 300   (relit un fichier existant, vite)
"""
import csv, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from detection import Detecteur

REJOUER = os.environ.get("REJOUER") == "1"
ROUGE, VERT, GRAS, FIN = "\033[31m", "\033[32m", "\033[1m", "\033[0m"


def lignes(fichier):
    """Renvoie les lignes du CSV une à une, en attendant les nouvelles (comme tail -f)."""
    while not os.path.exists(fichier):
        time.sleep(0.5)
    with open(fichier, newline="") as f:
        entete = f.readline().strip().split(",")
        tampon = ""
        while True:
            morceau = f.readline()
            if not morceau:
                if REJOUER:
                    return
                time.sleep(0.2)
                continue
            tampon += morceau
            if not tampon.endswith("\n"):
                continue                      # ligne pas encore complète
            yield dict(zip(entete, next(csv.reader([tampon.strip()]))))
            tampon = ""


def main():
    fichier = sys.argv[1]
    det = Detecteur(int(sys.argv[2]) if len(sys.argv) > 2 else 120)
    for l in lignes(fichier):
        r = det.traiter(l)
        if r["etat"] == "apprentissage":
            if r["evenement"] == "fin_apprentissage":
                s = det.seuils
                print(f"{GRAS}Normal appris sur {det.n_app} s : latence habituelle {s['rtt_habituel']:.1f} ms → "
                      f"seuil {s['rtt']:.1f} ms ; pertes ≤ {s['perte']:.0%} ; page web ≤ {s['web']:.2f} s{FIN}")
            elif det.k % 10 == 0:
                print(f"{r['heure']}  apprentissage {det.k}/{det.n_app} s  latence {r['rtt_med']:6.1f} ms")
            continue
        causes = " ; ".join(r["causes"])
        if r["evenement"] == "alerte":
            print(f"{ROUGE}{GRAS}{r['heure']}  ALERTE : {causes}{FIN}")
        elif r["etat"] == "alerte":
            print(f"{ROUGE}{r['heure']}  toujours en alerte : {causes}{FIN}")
        elif r["evenement"] == "retour":
            print(f"{VERT}{GRAS}{r['heure']}  retour à la normale{FIN}")
        elif det.k % 5 == 0 or r["etat"] == "à surveiller":
            print(f"{r['heure']}  {r['etat']}  latence {r['rtt_med']:5.1f} ms  pertes {r['perte']:.0%}  page {r['web_s']:.2f} s")


if __name__ == "__main__":
    main()

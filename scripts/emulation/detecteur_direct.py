#!/usr/bin/env python3
"""Détecteur en direct, pour la démonstration : lit le fichier du collecteur au fur et à mesure,
apprend le normal pendant les premières secondes, puis affiche une ligne par seconde et les alertes.

Même logique que le notebook 20 :
  - résumé des 10 dernières secondes : latence médiane, part de pings perdus, durée du dernier test web ;
  - seuil = valeur habituelle + marge (médiane + 3 MAD, et au moins +10 ms pour la latence) ;
  - latence et page lente : alerte seulement si le dépassement dure 3 s (un pic isolé ne suffit pas) ;
  - règle : une fonction du cœur arrêtée = alerte immédiate.

Usage : python3 ~/5g/scripts/detecteur_direct.py ~/5g/mesures/demo.csv [apprentissage_s]
Test   : REJOUER=1 python3 detecteur_direct.py scenario_2.csv 300   (relit un fichier existant, vite)
"""
import csv, os, statistics, sys, time

REJOUER = os.environ.get("REJOUER") == "1"
ROUGE, VERT, GRAS, FIN = "\033[31m", "\033[32m", "\033[1m", "\033[0m"
MARGE_RTT = 10      # ms ajoutées au minimum à la latence habituelle
DUREE = 3           # s de dépassement continu avant d'alerter (latence, page lente)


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


def mad(v):
    m = statistics.median(v)
    return m, statistics.median(abs(x - m) for x in v) * 1.4826


def main():
    fichier = sys.argv[1]
    n_app = int(sys.argv[2]) if len(sys.argv) > 2 else 120
    rtt, perdu, web_s, echec = [], [], 0.0, False
    app = {"rtt": [], "perte": [], "web": []}
    seuils = None
    en_alerte = False
    dep_rtt = 0; web_lents = 0
    for k, l in enumerate(lignes(fichier), 1):
        rtt.append(float(l["rtt_ms"]) if l["rtt_ms"] else None)
        perdu.append(int(l["perdu"]))
        rtt, perdu = rtt[-10:], perdu[-10:]
        if l["web_ok"] != "":
            web_s, echec = float(l["web_s"] or 10), l["web_ok"] == "0"
            if seuils: web_lents = web_lents + 1 if web_s > seuils["web"] else 0   # tests web lents consécutifs
        passes = [x for x in rtt if x is not None]
        rtt_med = statistics.median(passes) if passes else 1000.0
        perte = sum(perdu) / len(perdu)
        nf_ko = [n for n in ("amf", "smf", "upf") if l[n] == "0"]

        if k <= n_app:                       # apprentissage du normal
            if k > 10:
                app["rtt"].append(rtt_med); app["perte"].append(perte); app["web"].append(web_s)
            if k == n_app:
                m, d = mad(app["rtt"]); mw, dw = mad(app["web"])
                seuils = {"rtt": max(m + 3 * d, m + MARGE_RTT), "perte": max(app["perte"]), "web": max(mw + 3 * dw, mw + 0.5)}
                print(f"{GRAS}Normal appris sur {n_app} s : latence habituelle {m:.1f} ms → seuil {seuils['rtt']:.1f} ms ; "
                      f"pertes ≤ {seuils['perte']:.0%} ; page web ≤ {seuils['web']:.2f} s{FIN}")
            elif k % 10 == 0:
                print(f"{l['heure']}  apprentissage {k}/{n_app} s  latence {rtt_med:6.1f} ms")
            continue

        # durée du dépassement, en secondes consécutives
        dep_rtt = dep_rtt + 1 if rtt_med > seuils["rtt"] else 0
        causes = []
        if nf_ko:
            causes.append("fonction arrêtée : " + ", ".join(n.upper() for n in nf_ko))
        if dep_rtt >= DUREE:
            causes.append(f"latence {rtt_med:.0f} ms (seuil {seuils['rtt']:.0f})")
        if perte > seuils["perte"]:
            causes.append(f"pertes {perte:.0%}")
        if echec:
            causes.append("page web en échec (plus de 10 s)")
        elif web_lents >= 2:                     # deux tests web lents de suite
            causes.append(f"page web lente ({web_s:.2f} s)")

        if causes and not en_alerte:
            print(f"{ROUGE}{GRAS}{l['heure']}  ALERTE : {' ; '.join(causes)}{FIN}")
        elif causes:
            print(f"{ROUGE}{l['heure']}  toujours en alerte : {' ; '.join(causes)}{FIN}")
        elif en_alerte:
            print(f"{VERT}{GRAS}{l['heure']}  retour à la normale{FIN}")
        elif k % 5 == 0 or dep_rtt or web_lents:
            print(f"{l['heure']}  {'à surveiller' if dep_rtt or web_lents else 'normal'}  latence {rtt_med:5.1f} ms  pertes {perte:.0%}  page {web_s:.2f} s")
        en_alerte = bool(causes)


if __name__ == "__main__":
    main()

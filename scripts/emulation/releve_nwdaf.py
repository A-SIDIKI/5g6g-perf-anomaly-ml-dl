#!/usr/bin/env python3
"""Relève l'avis de la NWDAF (ABNORMAL_BEHAVIOUR) toutes les 10 s dans un CSV.
Usage : python3 ~/5g/scripts/releve_nwdaf.py ~/5g/mesures/nwdaf_normal_1.csv [durée_s]
"""
import csv, json, sys, time, urllib.request
from datetime import datetime

URL = "http://127.0.0.1:7779/nwdaf-analytics/v1/analytics?analyticsId=ABNORMAL_BEHAVIOUR"
COLONNES = ["t", "heure", "points", "raison", "anomalie", "pct_anormal", "confiance", "type",
            "dernier_anormal", "causes", "rtt_nwdaf", "perte_nwdaf"]   # 3 dernières : NWDAF étape 2


def lire_avis(texte):
    a = json.loads(texte).get("analData", {})
    n = a.get("dataPoints", "")
    indices = a.get("anomalyIndices")
    # le point le plus récent porte l'indice n-1 : est-il jugé anormal ?
    dernier = "" if indices is None else int(isinstance(n, int) and (n - 1) in indices)
    causes = a.get("causes")
    return [n, a.get("reason", ""), int(bool(a.get("anomalyDetected"))),
            a.get("anomalyPct", ""), a.get("confidence", ""), a.get("anomalyType", ""), dernier,
            "" if causes is None else " | ".join(causes),
            a.get("latestRttMs", ""), a.get("latestLossPct", "")]


def main():
    fichier = sys.argv[1]
    duree = float(sys.argv[2]) if len(sys.argv) > 2 else float("inf")
    debut = time.time()
    k = 0
    with open(fichier, "w", newline="") as f:
        ecr = csv.writer(f)
        ecr.writerow(COLONNES)
        while time.time() - debut < duree:
            t = time.time()
            try:
                with urllib.request.urlopen(URL, timeout=5) as r:
                    ligne = lire_avis(r.read().decode())
            except Exception as e:
                ligne = ["", f"ERREUR {type(e).__name__}"] + [""] * (len(COLONNES) - 4)
            ecr.writerow([f"{t:.3f}", datetime.fromtimestamp(t).strftime("%H:%M:%S")] + ligne)
            f.flush()
            k += 1
            if k % 6 == 0:
                print(datetime.now().strftime("%H:%M:%S"), ligne[:3])
            time.sleep(max(0.0, debut + 10 * k - time.time()))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Injecteur de pannes : applique un programme de pannes et écrit leur journal
(début, fin, type), qui sert de vérité terrain pour les étiquettes.

Usage : sudo python3 ~/5g/scripts/injecteur.py journal.csv PROGRAMME [attente_s]
  PROGRAMME : reprise | complet
  attente_s : durée de fonctionnement normal avant la 1re panne ; à la fin de
              l'attente, l'injecteur demande à la NWDAF de s'entraîner (POST /train).
Variables : SIMULER=1 affiche les commandes sans les exécuter (test) ;
            NORMAL=60 raccourcit le normal entre deux pannes (défaut 420 s).
"""
import csv, os, shutil, subprocess, sys, time, urllib.request
from datetime import datetime

SIMULER = os.environ.get("SIMULER") == "1"
NORMAL = float(os.environ.get("NORMAL", 420))   # normal entre deux pannes (7 min)
TRAIN = "http://127.0.0.1:7779/nwdaf-analytics/v1/train"

# (type, paramètre, durée en s)
PROGRAMMES = {
    "reprise": [("arret_amf", "", 60), ("arret_upf", "", 60)],
    "complet": [("latence", "200ms", 180), ("perte", "20%", 180),
                ("latence", "30ms", 180), ("perte", "5%", 180),
                ("arret_amf", "", 180), ("arret_upf", "", 180)],
}


def commandes(type_, param):
    """Commandes de début et de fin d'une panne."""
    if type_ == "latence":
        return (["tc", "qdisc", "add", "dev", "ogstun", "root", "netem", "delay", param],
                ["tc", "qdisc", "del", "dev", "ogstun", "root"])
    if type_ == "perte":
        return (["tc", "qdisc", "add", "dev", "ogstun", "root", "netem", "loss", param],
                ["tc", "qdisc", "del", "dev", "ogstun", "root"])
    nf = {"arret_amf": "open5gs-amfd", "arret_upf": "open5gs-upfd"}[type_]
    return (["systemctl", "stop", nf], ["systemctl", "start", nf])


def executer(cmd):
    if SIMULER:
        print("   [simulé]", " ".join(cmd))
    else:
        subprocess.run(cmd, check=False)


def heure(t):
    return datetime.fromtimestamp(t).strftime("%H:%M:%S")


def attendre_jusqua(t_cible):
    time.sleep(max(0.0, t_cible - time.time()))


def rendre_a_l_utilisateur(chemin):
    u = os.environ.get("SUDO_USER")
    if u and not SIMULER:
        shutil.chown(chemin, user=u, group=u)


def remettre_en_etat():
    """Quoi qu'il arrive (Ctrl+C, erreur) : plus de netem, fonctions relancées."""
    executer(["tc", "qdisc", "del", "dev", "ogstun", "root"])
    executer(["systemctl", "start", "open5gs-amfd", "open5gs-upfd"])


def main():
    fichier, nom = sys.argv[1], sys.argv[2]
    attente = float(sys.argv[3]) if len(sys.argv) > 3 else NORMAL
    programme = PROGRAMMES[nom]
    os.makedirs(os.path.dirname(os.path.abspath(fichier)), exist_ok=True)
    duree = attente + sum(d + NORMAL for _, _, d in programme)
    print(f"Programme « {nom} » : {len(programme)} pannes, durée totale {duree / 60:.0f} min")
    t0 = time.time()
    with open(fichier, "w", newline="") as f:
        rendre_a_l_utilisateur(fichier)
        ecr = csv.writer(f)
        ecr.writerow(["type", "parametre", "debut", "fin", "heure_debut", "heure_fin"])
        try:
            print(f"{heure(time.time())}  normal pendant {attente:.0f} s")
            attendre_jusqua(t0 + attente)
            try:                                    # entraînement de la NWDAF sur le normal
                req = urllib.request.Request(TRAIN, method="POST")
                with urllib.request.urlopen(req, timeout=30) as r:
                    print(f"{heure(time.time())}  NWDAF /train : {r.read().decode()[:150]}")
            except Exception as e:
                print(f"{heure(time.time())}  NWDAF /train impossible : {e}")
            t = t0 + attente
            for type_, param, d in programme:
                debut_cmd, fin_cmd = commandes(type_, param)
                attendre_jusqua(t)
                debut = time.time()
                executer(debut_cmd)
                print(f"{heure(debut)}  DÉBUT {type_} {param}")
                attendre_jusqua(debut + d)
                executer(fin_cmd)
                fin = time.time()
                print(f"{heure(fin)}  FIN   {type_} {param}")
                ecr.writerow([type_, param, f"{debut:.3f}", f"{fin:.3f}", heure(debut), heure(fin)])
                f.flush()
                t = fin + NORMAL
            attendre_jusqua(t)
            print(f"{heure(time.time())}  programme terminé")
        finally:
            remettre_en_etat()


if __name__ == "__main__":
    main()

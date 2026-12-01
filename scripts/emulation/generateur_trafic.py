#!/usr/bin/env python3
"""Trafic de fond : un usager qui télécharge des fichiers de tailles variables,
avec des pauses aléatoires, à travers le réseau 5G émulé.
Usage : sudo python3 ~/5g/scripts/generateur_trafic.py [graine]
"""
import os, random, subprocess, sys, time

NS = os.environ.get("NS", "ueransim-001010123456780-internet-psi1")   # srsRAN : NS=ue1
BASE = "http://10.45.0.1:8080/"
FICHIERS = ["f_100K", "f_1M", "f_5M"]
POIDS = [0.50, 0.35, 0.15]


def main():
    graine = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    alea = random.Random(graine)
    n = 0
    while True:
        nom = alea.choices(FICHIERS, POIDS)[0]
        subprocess.run(["ip", "netns", "exec", NS, "curl", "-s", "-m", "30",
                        "--limit-rate", os.environ.get("LIMITE", "1M"), "-o", "/dev/null", BASE + nom])
        n += 1
        if n % 20 == 0:
            print(f"{n} téléchargements")
        time.sleep(alea.expovariate(1 / 2.0))   # pause moyenne 2 s


if __name__ == "__main__":
    main()

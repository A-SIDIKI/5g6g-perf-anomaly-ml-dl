"""Fenêtre de 10 s contre 30 s sur exactement les mêmes secondes à prévoir (notebook 24).

Avec W = 30, les 29 premières secondes de chaque trace ne peuvent pas être prévues (pas assez d'historique).
Pour une comparaison juste, le modèle W = 10 est ici évalué seulement sur les secondes que W = 30 peut prévoir.
Modèles : persistance, XGBoost (régularisé), GRU ; 7 plis × 3 horizons.
"""
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cv_raca
from cv_raca import RACINE, VARIABLES, donnees

SORTIE = RACINE / "results" / "tables" / "raca_cv_memes_echantillons.csv"


def masque_commun(df, W, W_max, h):
    """True pour les fenêtres de taille W dont la seconde à prévoir est aussi prévue avec W_max."""
    m = []
    for _, g in df.groupby("trace"):
        n = max(len(g) - h - (W - 1), 0)
        m += [i >= W_max - W for i in range(n)]
    return np.array(m, dtype=bool)


def calcul(tache):
    import torch
    from sklearn.metrics import r2_score
    from xgboost import XGBRegressor
    from sequences import fenetres, entrainer_reseau, predire, ReseauGRU
    torch.set_num_threads(1)
    k, h, modele = tache
    dl, traces, plis = donnees()
    test, val = plis[k], plis[(k + 1) % 7]
    entr = [t for t in traces if t not in test + val]
    e, v, t = (dl[dl["trace"].isin(x)] for x in (entr, val, test))
    moy, ect = e[VARIABLES].mean(), e[VARIABLES].std()
    lignes = []
    for W in (10, 30):
        Xe, ye, _, _ = fenetres(e, VARIABLES, moy, ect, W=W, h=h)
        Xv, yv, _, _ = fenetres(v, VARIABLES, moy, ect, W=W, h=h)
        Xt, yt, et, pt = fenetres(t, VARIABLES, moy, ect, W=W, h=h)
        commun = masque_commun(t, W, 30, h) & et
        if modele == "XGBoost":
            m = XGBRegressor(n_estimators=1000, learning_rate=0.05, n_jobs=1, random_state=0, early_stopping_rounds=30,
                             max_depth=4, subsample=0.8, colsample_bytree=0.8, min_child_weight=5, reg_lambda=5)
            plat = lambda X: X.reshape(len(X), -1)
            m.fit(plat(Xe), ye, eval_set=[(plat(Xv), yv)], verbose=False)
            p = m.predict(plat(Xt))
            if W == 10:
                lignes.append({"pli": k, "horizon": h, "modele": "persistance", "W": 10,
                               "R2_toutes": r2_score(yt[et], pt[et]), "R2_communes": r2_score(yt[commun], pt[commun]),
                               "n_communes": int(commun.sum())})
        else:
            torch.manual_seed(0)
            r, _ = entrainer_reseau(ReseauGRU(Xe.shape[2]), Xe, ye, Xv, yv, bavard=False)
            p = predire(r, Xt)
        lignes.append({"pli": k, "horizon": h, "modele": modele, "W": W,
                       "R2_toutes": r2_score(yt[et], p[et]), "R2_communes": r2_score(yt[commun], p[commun]),
                       "n_communes": int(commun.sum())})
    return lignes


if __name__ == "__main__":
    taches = [(k, h, m) for m in ("XGBoost", "GRU") for h in (1, 5, 10) for k in range(7)]
    resultats, debut = [], time.time()
    with Pool(4) as pool:
        for i, l in enumerate(pool.imap_unordered(calcul, taches), 1):
            resultats += l
            print(f"[{i}/{len(taches)}] {time.time() - debut:.0f} s", flush=True)
    pd.DataFrame(resultats).to_csv(SORTIE, index=False)
    print("terminé", flush=True)

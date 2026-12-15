"""Validation croisée complète sur les traces Raca (notebook 24).

7 plis de 3 traces (même découpage que le notebook 13) ; pour chaque pli, chaque horizon (1, 5, 10 s),
chaque fenêtre et chaque modèle, on note le R² en entraînement, en validation et en test.

Trois phases, dans l'ordre de priorité :
  1. fenêtre de 10 s, tous les modèles, réglages du benchmark ;
  2. fenêtre de 10 s, mêmes modèles régularisés (dropout 0,2, weight decay 10⁻⁴ ; XGBoost moins profond) ;
  3. fenêtre de 30 s pour XGBoost, GRU, CNN-GRU et Transformer.

Chaque calcul est indépendant : 4 processus en parallèle (1 thread chacun). Les résultats sont ajoutés
au fichier CSV au fur et à mesure ; si le script est relancé, les calculs déjà faits sont sautés.

Lancement (depuis la racine du dépôt) : .venv/Scripts/python scripts/cv_raca.py [phase max]
"""
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))
SORTIE = RACINE / "results" / "tables" / "raca_cv_complete.csv"
VARIABLES = ["debit", "RSRP", "RSRQ", "SNR", "CQI"]
RESEAUX = ["LSTM", "GRU", "Transformer", "CNN-LSTM", "LSTM-CNN", "CNN-GRU", "CNN-Transformer"]

_donnees = None


def donnees():
    """Série Raca (téléchargement) et les 7 plis de 3 traces ; chargées une fois par processus."""
    global _donnees
    if _donnees is None:
        from donnees import charger_raca, nettoyer_raca, reechantillonner_raca
        serie = reechantillonner_raca(nettoyer_raca(charger_raca()))
        dl = serie[serie["application"] == "Download"].copy()
        dl["debit"] = dl["DL_bitrate"] / 1000
        traces = sorted(dl["trace"].unique())
        np.random.default_rng(0).shuffle(traces)
        plis = [traces[i:i + 3] for i in range(0, 21, 3)]
        _donnees = dl, traces, plis
    return _donnees


def construire(nom, n_var, W, regul):
    from sequences import (ReseauLSTM, ReseauGRU, ReseauTransformer, ReseauCNNLSTM, ReseauLSTMCNN,
                           ReseauCNNGRU, ReseauCNNTransformer)
    a = 0.2 if regul else 0.0
    return {"LSTM": lambda: ReseauLSTM(n_var, abandon=a),
            "GRU": lambda: ReseauGRU(n_var, abandon=a),
            "CNN-LSTM": lambda: ReseauCNNLSTM(n_var, abandon=a),
            "LSTM-CNN": lambda: ReseauLSTMCNN(n_var, abandon=a),
            "CNN-GRU": lambda: ReseauCNNGRU(n_var, abandon=a),
            "Transformer": lambda: ReseauTransformer(n_var, W=W, abandon=0.2 if regul else 0.1),
            "CNN-Transformer": lambda: ReseauCNNTransformer(n_var, W=W, abandon=0.2 if regul else 0.1)}[nom]()


def calcul(tache):
    """Un modèle, un pli, un horizon, une fenêtre. Renvoie une ou deux lignes de résultats."""
    import torch
    from sklearn.metrics import r2_score
    from xgboost import XGBRegressor
    from sequences import fenetres, entrainer_reseau, predire
    torch.set_num_threads(1)
    phase, W, regul, k, h, modele = tache
    dl, traces, plis = donnees()
    test, val = plis[k], plis[(k + 1) % 7]
    entr = [t for t in traces if t not in test + val]
    e = dl[dl["trace"].isin(entr)]
    moy, ect = e[VARIABLES].mean(), e[VARIABLES].std()
    Xe, ye, ee, _ = fenetres(e, VARIABLES, moy, ect, W=W, h=h)
    Xv, yv, ev, _ = fenetres(dl[dl["trace"].isin(val)], VARIABLES, moy, ect, W=W, h=h)
    Xt, yt, et, pt = fenetres(dl[dl["trace"].isin(test)], VARIABLES, moy, ect, W=W, h=h)
    debut = time.time()
    if modele == "XGBoost":
        reglages = dict(max_depth=4, subsample=0.8, colsample_bytree=0.8, min_child_weight=5, reg_lambda=5) if regul \
            else dict(max_depth=6)
        m = XGBRegressor(n_estimators=1000, learning_rate=0.05, n_jobs=1, random_state=0,
                         early_stopping_rounds=30, **reglages)
        plat = lambda X: X.reshape(len(X), -1)
        m.fit(plat(Xe), ye, eval_set=[(plat(Xv), yv)], verbose=False)
        pe, pv, ptest = m.predict(plat(Xe)), m.predict(plat(Xv)), m.predict(plat(Xt))
        n_param = None
    else:
        torch.manual_seed(0)
        reseau = construire(modele, Xe.shape[2], W, regul)
        n_param = sum(p.numel() for p in reseau.parameters())
        reseau, _ = entrainer_reseau(reseau, Xe, ye, Xv, yv, weight_decay=1e-4 if regul else 0.0, bavard=False)
        pe, pv, ptest = predire(reseau, Xe), predire(reseau, Xv), predire(reseau, Xt)
    base = {"phase": phase, "W": W, "regularise": regul, "pli": k, "horizon": h}
    lignes = [{**base, "modele": modele, "parametres": n_param,
               "R2_entr": r2_score(ye[ee], pe[ee]), "R2_val": r2_score(yv[ev], pv[ev]),
               "R2_test": r2_score(yt[et], ptest[et]),
               "MAE_test": float(np.abs(yt[et] - ptest[et]).mean()), "duree_s": round(time.time() - debut, 1)}]
    if modele == "XGBoost" and not regul:          # référence « rien ne change », une fois par pli et horizon
        lignes.append({**base, "modele": "persistance", "parametres": 0, "R2_entr": np.nan, "R2_val": np.nan,
                       "R2_test": r2_score(yt[et], pt[et]), "MAE_test": float(np.abs(yt[et] - pt[et]).mean()),
                       "duree_s": 0})
    return tache, lignes


def taches(phase_max):
    liste = []
    for phase, W, regul, modeles in [(1, 10, False, ["XGBoost"] + RESEAUX),
                                     (2, 10, True, ["XGBoost"] + RESEAUX),
                                     (3, 30, False, ["XGBoost", "GRU", "CNN-GRU", "Transformer"])]:
        if phase <= phase_max:
            liste += [(phase, W, regul, k, h, m) for m in modeles for h in (1, 5, 10) for k in range(7)]
    return liste


def cle(phase, W, regul, k, h, m):
    return (int(phase), int(W), bool(regul), int(k), int(h), str(m))


if __name__ == "__main__":
    phase_max = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    faites = set()
    if SORTIE.exists():
        d = pd.read_csv(SORTIE)
        d = d[d["modele"] != "persistance"]
        faites = {cle(*r) for r in d[["phase", "W", "regularise", "pli", "horizon", "modele"]].itertuples(index=False)}
    reste = [t for t in taches(phase_max) if cle(*t) not in faites]
    print(f"{len(reste)} calculs à faire ({len(faites)} déjà faits)", flush=True)
    debut = time.time()
    with Pool(4) as pool:
        for i, (t, lignes) in enumerate(pool.imap_unordered(calcul, reste), 1):
            pd.DataFrame(lignes).to_csv(SORTIE, mode="a", header=not SORTIE.exists(), index=False)
            r = lignes[0]
            print(f"[{i}/{len(reste)}] {time.time() - debut:6.0f} s  phase {t[0]}  {t[5]:15s} pli {t[3]} h={t[4]:2d}"
                  f"  R² entr {r['R2_entr']:.3f} val {r['R2_val']:.3f} test {r['R2_test']:.3f}  ({r['duree_s']} s)", flush=True)
    print("terminé", flush=True)

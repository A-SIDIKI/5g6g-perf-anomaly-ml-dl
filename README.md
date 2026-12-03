# Analyse des performances et détection d'anomalies dans les réseaux 5G/6G par Machine Learning et Deep Learning

*Performance analysis and anomaly detection in 5G/6G networks with Machine Learning and Deep Learning*

Projet SMART-ICT S5 — INPT de Rabat / SMART ICT INE3 — Année 2026-2027
Auteur : ABOUBAKAR SIDIKI

---

## En bref

Le projet étudie comment l'IA peut aider une **NWDAF** (Network Data Analytics Function, la fonction d'analyse du cœur 5G, 3GPP TS 23.288) à **prédire la qualité de service** et à **détecter des pannes**. Ici, une « anomalie » désigne une **panne ou un dysfonctionnement du réseau**, pas une attaque informatique. Le projet a deux volets :

1. **Données réelles** — 1,45 million de tests de qualité de service de l'ARCEP (4 opérateurs, 2022 à 2025) et des traces 5G à la seconde (Raca et al.) : prédiction, détection, puis transfert, apprentissage fédéré, explicabilité et renforcement.
2. **Réseau 5G émulé** — un cœur Open5GS, une station de base et un terminal UERANSIM, et la NWDAF libre open5gs-nwdaf, dans une machine virtuelle ; des pannes provoquées à des heures connues donnent des données étiquetées pour comparer des détecteurs.

![Les 60 minutes de test du scénario émulé : latence, débit et alertes de chaque détecteur](results/figures/emu_chronologie.png)

*Réseau émulé, six pannes de 3 minutes (bandes grises). En bas, les alertes (rouge) de chaque détecteur : notre détecteur voit les six pannes sans fausse alarme ; la NWDAF livrée est en alerte presque en permanence.*

## Principaux résultats

| Expérience | Résultat |
|---|---|
| **Échec d'une page web (ARCEP, test sur 2025)** | Une règle d'expert sur le signal (RSRP) obtient F1 0,68. XGBoost et MLP atteignent F1 0,73-0,74 (AP 0,79), surtout grâce au résultat du test précédent au même endroit : **les variables comptent environ dix fois plus que le choix du modèle**. |
| **Dérive dans le temps (ARCEP)** | À signal égal, le débit a été multiplié par 3 à 4 entre 2022 et 2025. Les modèles vieillissent : entraîner sur l'année la plus récente vaut mieux qu'entraîner sur toutes les années. |
| **Prévision du débit à la seconde (Raca)** | À 1 s, LSTM, GRU et CNN-LSTM sont les meilleurs (R² ≈ 0,81, contre 0,74 pour « le débit reste le même ») ; à 5 et 10 s, XGBoost les rejoint. Presque toute l'information vient de l'historique du débit. |
| **Détection de dysfonctionnements (ARCEP)** | L'Isolation Forest signale ce qui est rare, pas ce qui est en panne. La comparaison « échecs observés / échecs attendus » par opérateur, jour et lieu trouve des pannes propres à un opérateur. |
| **Transfert entre années** | Utile pour le débit quand on a peu de mesures récentes ; inutile pour l'échec web. |
| **Apprentissage fédéré (4 opérateurs)** | FedAvg fait presque aussi bien qu'un modèle centralisé, sans partager les données ; il aide surtout l'opérateur qui a peu de données. |
| **Explicabilité** | Le RSRP domine ; SHAP montre que le risque d'échec bascule vers −115 / −110 dBm. |
| **Renforcement (exploratoire)** | Un Q-learning apprend à partager les ressources entre deux tranches presque aussi bien que l'optimum, sans violer les besoins de la tranche prioritaire (simulateur simplifié). |
| **Réseau émulé : détection de pannes** | Notre détecteur (règle sur l'état des fonctions du cœur + écart à la normale de la latence, des pertes et des pages web) voit les 6 pannes en moins de 6 s, sans fausse alarme. La NWDAF, qui ne regarde que le débit, sonne presque tout le temps : **son seuil est inversé dans son code** (`src/ml/isolation_forest.cpp`, ligne 173 : 90 % de points jugés anormaux au lieu de 10 %). Même corrigée, elle doit choisir entre rater les pannes et une vingtaine de fausses alarmes par heure. |
| **UERANSIM ou srsRAN ?** | srsRAN simule la radio (MCS, débit radio, SNR), mais sur une machine à 2 cœurs physiques il occupe le processeur à 70-75 % en permanence et rend la latence irrégulière ; son RSRP n'a pas d'unité physique. UERANSIM est retenu pour l'étude du cœur. |

Les tableaux complets sont dans [`results/tables/`](results/tables/) et les figures dans [`results/figures/`](results/figures/).

## Données

| Jeu | Contenu | Usage | Source |
|---|---|---|---|
| ARCEP « Mon réseau mobile » 2022-2025 | 1 454 163 tests WEB, STREAM et DOWNLOAD harmonisés, 4 opérateurs, avec conditions radio et résultat (critères officiels : page chargée en moins de 10 s…) | prédiction, détection, transfert, fédéré, explicabilité | [data.arcep.fr](https://data.arcep.fr/mobile/mesures_qualite_arcep/index.html) |
| 5G dataset — Raca et al. (MMSys 2020) | traces d'un opérateur 5G irlandais, une mesure par seconde (débit, RSRP, RSRQ, SNR, CQI…) | prévision temporelle du débit | [University College Cork](https://cora.ucc.ie/handle/10468/9826) |
| Mesures du réseau émulé | une ligne par seconde (latence, pertes, pages web, débit, état des fonctions) + journal des pannes injectées | comparaison des détecteurs | produites par `scripts/emulation/` |

Les données ne sont **pas** versionnées (taille, licences) : voir [`docs/donnees.md`](docs/donnees.md).

## Organisation du dépôt

```
notebooks/            les expériences, numérotées dans l'ordre du projet (voir ci-dessous)
src/                  code réutilisable : chargement et nettoyage (donnees.py), cibles ARCEP (cibles.py),
                      variables de contexte (variables.py), séquences et réseaux récurrents (sequences.py),
                      métriques (evaluation.py)
scripts/emulation/    réseau émulé : démarrage/arrêt, générateur de trafic, collecteur, injecteur de pannes,
                      relevé de la NWDAF, détecteur en direct
results/figures/      figures
results/tables/       tableaux de résultats (CSV)
docs/                 documentation des données
data/, models/        données et modèles (non versionnés)
```

| Notebooks | Contenu |
|---|---|
| 01 – 06 | premier regard, nettoyage de Raca, exploration de l'ARCEP, référence de persistance, analyse ARCEP 2025, harmonisation des années |
| 07 – 10 | modèles classiques, variables de contexte, régression du débit, MLP (ARCEP) |
| 11 – 14 | approche temporelle, modèles hybrides, validation croisée, importance des variables (Raca) |
| 15 | détection de dysfonctionnements (ARCEP) |
| 16 – 19 | transfert entre années, apprentissage fédéré, explicabilité, renforcement |
| 20 | détection de pannes sur le réseau émulé |

## Reproduire

**Analyses (Windows ou Linux)**

```bash
git clone https://github.com/A-SIDIKI/5g6g-perf-anomaly-ml-dl.git
cd 5g6g-perf-anomaly-ml-dl
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS : source .venv/bin/activate
pip install -r requirements.txt
```

**Réseau émulé (Ubuntu 22.04, Open5GS 2.8 installé, UERANSIM et open5gs-nwdaf compilés)** — copier `scripts/emulation/` dans `~/5g/scripts/`, puis :

```bash
sudo ~/5g/scripts/emu_demarrer.sh                                   # cœur, station de base, terminal, serveur local, NWDAF
sudo python3 ~/5g/scripts/generateur_trafic.py 5                    # un usager
sudo python3 ~/5g/scripts/collecteur.py ~/5g/mesures/demo.csv       # une mesure par seconde
python3 ~/5g/scripts/detecteur_direct.py ~/5g/mesures/demo.csv 120  # alertes en direct
sudo tc qdisc add dev ogstun root netem delay 200ms                 # une panne (retirer : tc qdisc del dev ogstun root)
sudo ~/5g/scripts/emu_arreter.sh
```

Le scénario complet (35 min de normal puis 6 pannes) se lance avec `injecteur.py … complet 2100` ; srsRAN se démarre avec `srs_demarrer.sh`.

## Limites

- L'ARCEP mesure la qualité de l'extérieur du réseau ; les causes des échecs ne sont pas renseignées.
- Le réseau émulé n'a pas de radio (UERANSIM) : le modèle ARCEP, qui a besoin du RSRP, ne peut pas être branché directement sur la NWDAF ; le lien entre les deux volets est méthodologique.
- La NWDAF ne peut pas s'enregistrer auprès du NRF d'Open5GS (HTTP/1.1 contre HTTP/2) ; elle est interrogée directement.
- Un seul scénario de pannes, sur une seule machine.

## Licence

Code sous licence MIT. Les jeux de données restent soumis aux licences de leurs auteurs.

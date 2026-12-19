# NWDAF améliorée (open5gs-nwdaf, commit 5619630)

Modifications apportées à la NWDAF open source, sous forme de correctifs à appliquer dans `~/5g/open5gs-nwdaf` :

| Correctif | Contenu |
|---|---|
| `etape1_seuil.patch` | Isolation Forest : seuil pris au rang `contamination × n` au lieu de `(1 − contamination) × n` (90 % des points étaient jugés anormaux). |
| `etape2_sonde_regles.patch` | Sonde du plan usager (5 pings vers l'UE par cycle : latence, pertes) ; variables mesurées à chaque relevé (latence, pertes, débits, sessions) au lieu de valeurs recopiées ; décision sur les derniers relevés : règle « fonction critique arrêtée », règle « pertes », Isolation Forest persistant sur 3 relevés. |

Application (le correctif 1 est déjà appliqué dans la VM) :

```bash
cd ~/5g/open5gs-nwdaf
git apply --check etape2_sonde_regles.patch && git apply etape2_sonde_regles.patch
cmake --build build --parallel 4
```

Nouveaux réglages (`nwdaf.yaml`) : `probe_target` (« auto » = adresse de l'UE lue dans le journal de la SMF), `probe_count`, `anomaly_persistence`.

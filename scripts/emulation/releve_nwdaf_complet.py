#!/usr/bin/env python3
"""Relève TOUT ce que la NWDAF d'Open5GS fournit, toutes les 10 s, dans un CSV.

Cinq analytiques (NF_LOAD, NETWORK_PERFORMANCE, SERVICE_EXPERIENCE,
QOS_SUSTAINABILITY, ABNORMAL_BEHAVIOUR) aplaties en une ligne : c'est le jeu
de données « ce que voit la NWDAF », sans sonde, pour entraîner le modèle ML
qui sera déposé dans la NWDAF (format ONNX).
Usage : python3 ~/5g/scripts/releve_nwdaf_complet.py ~/5g/mesures/nwdaf_complet_7.csv [durée_s]
"""
import csv, json, sys, time, urllib.request
from datetime import datetime

BASE = "http://127.0.0.1:7779/nwdaf-analytics/v1/analytics?analyticsId="
NFS = ["AMF", "AUSF", "BSF", "NRF", "NSSF", "PCF", "SMF", "UDM", "UDR", "UPF"]


def lire(analytique):
    with urllib.request.urlopen(BASE + analytique, timeout=5) as r:
        return json.loads(r.read().decode()).get("analData", {})


def aplatir():
    v = {}
    a = lire("NF_LOAD")
    v["nf_sante"] = a.get("nfHealthSummary", "")
    v["nf_surcharges"] = len(a.get("overloadedNfs", []))
    par_nf = {e.get("nfType"): e for e in a.get("nfLoadLevelList", [])}
    for nf in NFS:
        e = par_nf.get(nf, {})
        info = e.get("nfLoadLevelInfo", {})
        v[f"{nf}_actif"] = int(e.get("nfStatus") == "active")
        v[f"{nf}_cpu"] = info.get("nfCpuUsage", "")
        v[f"{nf}_charge"] = info.get("nfLoadLevel", "")
        v[f"{nf}_memoire"] = info.get("nfMemoryUsage", "")

    a = lire("NETWORK_PERFORMANCE")
    c = a.get("components", {})
    v |= {"np_score": a.get("overallScore", ""), "np_dl": c.get("dlScore", ""),
          "np_sante_nf": c.get("nfHealthScore", ""), "np_pdu": c.get("pduScore", "")}

    a = lire("SERVICE_EXPERIENCE")
    imp = a.get("impairments", {})
    v |= {"se_sessions": a.get("activePduSessions", ""), "se_ratio_sessions": a.get("activeSessionRatio", ""),
          "dl_kbps": a.get("dlKbps", ""), "ul_kbps": a.get("ulKbps", ""),
          "se_kbps_session": a.get("perSessionKbps", ""), "se_mos": a.get("mosScore", ""),
          "se_r": a.get("rFactor", ""), "se_imp_debit": imp.get("throughput", ""),
          "se_imp_delai": imp.get("delay", ""), "se_imp_perte": imp.get("loss", "")}

    a = lire("QOS_SUSTAINABILITY")
    v |= {"qos_prev_dl": a.get("predictedDlKbps", ""), "qos_prev_ul": a.get("predictedUlKbps", ""),
          "qos_tendance_dl": a.get("dlTrend", ""), "qos_risque": a.get("violationRisk", ""),
          "qos_durable": a.get("sustainability", "")}

    a = lire("ABNORMAL_BEHAVIOUR")
    n, indices = a.get("dataPoints", ""), a.get("anomalyIndices")
    v |= {"ab_points": n, "ab_raison": a.get("reason", ""), "ab_anomalie": int(bool(a.get("anomalyDetected"))),
          "ab_pct": a.get("anomalyPct", ""), "ab_type": a.get("anomalyType", ""),
          "ab_dernier": "" if indices is None else int(isinstance(n, int) and (n - 1) in indices)}
    return v


def main():
    fichier = sys.argv[1]
    duree = float(sys.argv[2]) if len(sys.argv) > 2 else float("inf")
    debut, k, ecr = time.time(), 0, None
    with open(fichier, "w", newline="") as f:
        while time.time() - debut < duree:
            t = time.time()
            try:
                ligne = {"t": f"{t:.3f}", "heure": datetime.fromtimestamp(t).strftime("%H:%M:%S"),
                         "erreur": ""} | aplatir()
            except Exception as e:
                ligne = {"t": f"{t:.3f}", "heure": datetime.fromtimestamp(t).strftime("%H:%M:%S"),
                         "erreur": type(e).__name__}
            if ecr is None:   # en-tête fixé par la première ligne complète
                if ligne["erreur"]:
                    print("NWDAF injoignable :", ligne["erreur"])
                else:
                    ecr = csv.DictWriter(f, fieldnames=list(ligne), restval="")
                    ecr.writeheader()
            if ecr is not None:
                ecr.writerow(ligne)
                f.flush()
            k += 1
            if k % 6 == 0:
                print(ligne["heure"], "dl", ligne.get("dl_kbps"), "AMF", ligne.get("AMF_actif"),
                      "UPF", ligne.get("UPF_actif"), "anomalie", ligne.get("ab_anomalie"), ligne["erreur"])
            time.sleep(max(0.0, debut + 10 * k - time.time()))


if __name__ == "__main__":
    main()

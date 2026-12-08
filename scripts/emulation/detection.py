"""Logique de détection commune au détecteur en terminal (detecteur_direct.py)
et au tableau de bord (tableau_de_bord.py).

Une ligne du collecteur par seconde. Le détecteur :
  - résume les 10 dernières secondes : latence médiane, part de pings perdus, dernier test web ;
  - apprend le normal pendant les premières secondes (par défaut 120) ;
  - seuil = valeur habituelle + marge (médiane + 3 MAD, et au moins +10 ms pour la latence) ;
  - latence : alerte si le dépassement dure 3 s ; page web lente : deux tests lents de suite ;
  - règle : une fonction du cœur arrêtée = alerte immédiate.
"""
import statistics

MARGE_RTT = 10      # ms ajoutées au minimum à la latence habituelle
DUREE = 3           # s de dépassement continu avant d'alerter sur la latence


def mad(v):
    m = statistics.median(v)
    return m, statistics.median(abs(x - m) for x in v) * 1.4826


class Detecteur:
    def __init__(self, n_app=120):
        self.n_app = n_app
        self.k = 0
        self.rtt, self.perdu = [], []
        self.web_s, self.echec = 0.0, False
        self.app = {"rtt": [], "perte": [], "web": []}
        self.seuils = None
        self.dep_rtt = 0
        self.web_lents = 0
        self.en_alerte = False

    def traiter(self, l):
        """Traite une ligne du collecteur (dict de chaînes) et renvoie l'état de cette seconde.

        etat : « apprentissage », « normal », « à surveiller » ou « alerte » ;
        evenement : « fin_apprentissage », « alerte », « retour » ou None.
        """
        self.k += 1
        self.rtt.append(float(l["rtt_ms"]) if l["rtt_ms"] else None)
        self.perdu.append(int(l["perdu"]))
        self.rtt, self.perdu = self.rtt[-10:], self.perdu[-10:]
        nouveau_test = l["web_ok"] != ""
        if nouveau_test:
            self.web_s, self.echec = float(l["web_s"] or 10), l["web_ok"] == "0"
        passes = [x for x in self.rtt if x is not None]
        rtt_med = statistics.median(passes) if passes else 1000.0
        perte = sum(self.perdu) / len(self.perdu)
        nf_ko = [n.upper() for n in ("amf", "smf", "upf") if l.get(n) == "0"]
        res = {"heure": l["heure"], "t": float(l["t"]), "rtt_med": rtt_med, "perte": perte,
               "web_s": self.web_s, "dl_kbps": float(l["dl_kbps"]), "nf_ko": nf_ko,
               "nf_actives": int(l.get("nf_actives") or 0), "causes": [], "evenement": None,
               "seuil_rtt": self.seuils["rtt"] if self.seuils else None}

        if self.k <= self.n_app:                       # apprentissage du normal
            if self.k > 10:
                self.app["rtt"].append(rtt_med)
                self.app["perte"].append(perte)
                self.app["web"].append(self.web_s)
            if self.k == self.n_app:
                m, d = mad(self.app["rtt"])
                mw, dw = mad(self.app["web"])
                self.seuils = {"rtt": max(m + 3 * d, m + MARGE_RTT), "perte": max(self.app["perte"]),
                               "web": max(mw + 3 * dw, mw + 0.5), "rtt_habituel": m}
                res["evenement"] = "fin_apprentissage"
                res["seuil_rtt"] = self.seuils["rtt"]
            res["etat"] = "apprentissage"
            return res

        s = self.seuils
        self.dep_rtt = self.dep_rtt + 1 if rtt_med > s["rtt"] else 0
        if nouveau_test:
            self.web_lents = self.web_lents + 1 if self.web_s > s["web"] else 0
        causes = []
        if nf_ko:
            causes.append("fonction arrêtée : " + ", ".join(nf_ko))
        if self.dep_rtt >= DUREE:
            causes.append(f"latence {rtt_med:.0f} ms (seuil {s['rtt']:.0f})")
        if perte > s["perte"]:
            causes.append(f"pertes {perte:.0%}")
        if self.echec:
            causes.append("page web en échec (plus de 10 s)")
        elif self.web_lents >= 2:
            causes.append(f"page web lente ({self.web_s:.2f} s)")

        res["causes"] = causes
        if causes:
            res["etat"] = "alerte"
            if not self.en_alerte:
                res["evenement"] = "alerte"
        else:
            res["etat"] = "à surveiller" if (self.dep_rtt or self.web_lents) else "normal"
            if self.en_alerte:
                res["evenement"] = "retour"
        self.en_alerte = bool(causes)
        return res

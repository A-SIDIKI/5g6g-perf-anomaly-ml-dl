#!/usr/bin/env python3
"""Tableau de bord du réseau 5G émulé : une page web avec des boutons (démarrer, pannes, NWDAF),
les courbes en direct, un voyant d'état avec un son, et le journal des événements.

Le serveur n'utilise que la bibliothèque standard de Python. Il lance les mêmes scripts que la
démonstration en terminal et applique la même détection (detection.py).

Usage dans la VM (il lance tc et systemctl, d'où sudo ; il n'écoute que la VM elle-même) :
    sudo python3 ~/5g/scripts/tableau_de_bord.py
    puis ouvrir http://127.0.0.1:8090 dans Firefox.

Aperçu sans réseau (n'importe quel PC) : rejoue un enregistrement, les boutons ne lancent rien.
    python tableau_de_bord.py --simulation scenario_2.csv --pannes pannes_scenario_2.csv --vitesse 10
"""
import argparse, collections, csv, json, os, signal, subprocess, sys, threading, time, urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
from detection import Detecteur

UTILISATEUR = os.environ.get("SUDO_USER", "asidiki")
H = f"/home/{UTILISATEUR}/5g"
URL_NWDAF = "http://127.0.0.1:7779/nwdaf-analytics/v1/analytics?analyticsId=ABNORMAL_BEHAVIOUR"
FENETRE = 300                     # secondes affichées sur les courbes
PANNES = {                        # bouton -> (nom affiché, commande)
    "latence200": ("latence +200 ms", ["tc", "qdisc", "replace", "dev", "ogstun", "root", "netem", "delay", "200ms"]),
    "latence30": ("latence +30 ms", ["tc", "qdisc", "replace", "dev", "ogstun", "root", "netem", "delay", "30ms"]),
    "pertes20": ("pertes 20 %", ["tc", "qdisc", "replace", "dev", "ogstun", "root", "netem", "loss", "20%"]),
    "amf": ("AMF arrêtée", ["systemctl", "stop", "open5gs-amfd"]),
    "upf": ("UPF arrêtée", ["systemctl", "stop", "open5gs-upfd"]),
}


def heure(t=None):
    return datetime.fromtimestamp(t or time.time()).strftime("%H:%M:%S")


class Tableau:
    def __init__(self, simulation=None, pannes_sim=None, vitesse=1.0, n_app=120):
        self.verrou = threading.Lock()
        self.simulation, self.vitesse, self.n_app = simulation, vitesse, n_app
        self.points = collections.deque(maxlen=FENETRE)
        self.journal = collections.deque(maxlen=60)
        self.pannes = []                                  # {"nom", "debut", "fin"} en temps du collecteur
        self.dernier = {}                                 # dernière seconde traitée
        self.detecteur = Detecteur(n_app)
        self.nwdaf = None
        self.occupe = None                                # action en cours
        self.procs = []                                   # générateur et collecteur
        self.fichier = None                               # fichier du collecteur suivi
        self.amf_coupee = False
        self.pannes_sim = self._lire_pannes(pannes_sim) if pannes_sim else []
        self.noter("Tableau de bord prêt" + (" (mode simulation)" if simulation else ""))
        threading.Thread(target=self._lecteur, daemon=True).start()
        if not simulation:
            threading.Thread(target=self._nwdaf_periodique, daemon=True).start()

    # ---------------------------------------------------------------- journal et état
    def noter(self, texte, genre="info", h=None):
        """h : heure à afficher (celle du collecteur) ; par défaut, l'heure de la dernière mesure, sinon l'heure actuelle."""
        with self.verrou:
            h = h or self.dernier.get("heure") or heure()
            self.journal.appendleft({"heure": h, "texte": texte, "genre": genre})

    def etat(self):
        with self.verrou:
            d = self.dernier
            t_fin = d.get("t", time.time())
            return {
                "mode": "simulation" if self.simulation else "réel",
                "etat": d.get("etat", "arrêté" if not self.fichier else "en attente"),
                "causes": d.get("causes", []),
                "heure": d.get("heure", ""),
                "apprentissage": [min(self.detecteur.k, self.n_app), self.n_app],
                "seuils": self.detecteur.seuils,
                "nf": {"ko": d.get("nf_ko", []), "actives": d.get("nf_actives", 0)},
                "points": [p for p in self.points if p["t"] > t_fin - FENETRE],
                "pannes": [p for p in self.pannes if (p["fin"] or t_fin) > t_fin - FENETRE],
                "t_fin": t_fin,
                "nwdaf": self.nwdaf,
                "journal": list(self.journal),
                "occupe": self.occupe,
                "surveillance": self.fichier is not None,
            }

    # ---------------------------------------------------------------- lecture du collecteur
    def _lignes(self, fichier, rejouer):
        while not os.path.exists(fichier):
            if self.fichier != fichier:
                return
            time.sleep(0.5)
        with open(fichier, newline="") as f:
            entete = f.readline().strip().split(",")
            tampon = ""
            while self.fichier == fichier:
                morceau = f.readline()
                if not morceau:
                    if rejouer:
                        self.noter("fin de l'enregistrement rejoué")
                        return
                    time.sleep(0.2)
                    continue
                tampon += morceau
                if tampon.endswith("\n"):
                    yield dict(zip(entete, next(csv.reader([tampon.strip()]))))
                    tampon = ""
                    if rejouer:
                        time.sleep(1 / self.vitesse)

    def _lecteur(self):
        if self.simulation:
            self.fichier = self.simulation
        while True:
            fichier = self.fichier
            if not fichier:
                time.sleep(0.5)
                continue
            for l in self._lignes(fichier, rejouer=bool(self.simulation)):
                self._traiter(l)
            if self.simulation:
                return

    def _traiter(self, l):
        r = self.detecteur.traiter(l)
        if self.simulation:                                   # pannes de l'enregistrement rejoué
            for p in self.pannes_sim:
                if p["debut"] <= r["t"] and not p.get("vu"):
                    p["vu"] = True
                    self.pannes.append({"nom": p["nom"], "debut": p["debut"], "fin": None})
                    self.noter(f"panne injectée : {p['nom']}", "panne", r["heure"])
                if p.get("vu") and not p.get("finie") and p["fin"] <= r["t"]:
                    p["finie"] = True
                    for q in self.pannes:
                        if q["nom"] == p["nom"] and q["fin"] is None:
                            q["fin"] = p["fin"]
                    self.noter(f"fin de la panne : {p['nom']}", "panne", r["heure"])
        with self.verrou:
            self.dernier = r
            self.points.append({"t": r["t"], "rtt": round(r["rtt_med"], 2), "dl": round(r["dl_kbps"] / 1000, 2),
                                "etat": r["etat"]})
        ev = r["evenement"]
        if ev == "fin_apprentissage":
            s = self.detecteur.seuils
            self.noter(f"normal appris : latence habituelle {s['rtt_habituel']:.1f} ms, seuil {s['rtt']:.1f} ms", "info", r["heure"])
        elif ev == "alerte":
            self.noter("ALERTE : " + " ; ".join(r["causes"]), "alerte", r["heure"])
        elif ev == "retour":
            self.noter("retour à la normale", "retour", r["heure"])

    @staticmethod
    def _lire_pannes(chemin):
        with open(chemin, newline="") as f:
            return [{"nom": (r["type"] + " " + r["parametre"]).strip(), "debut": float(r["debut"]), "fin": float(r["fin"])}
                    for r in csv.DictReader(f)]

    # ---------------------------------------------------------------- actions
    def executer(self, cmd, montrer=False):
        if self.simulation:
            self.noter("[simulation] " + " ".join(cmd))
            return 0
        r = subprocess.run(cmd, capture_output=True, text=True)
        if montrer:
            for ligne in (r.stdout + r.stderr).splitlines():
                if ligne.strip():
                    self.noter(ligne.strip())
        return r.returncode

    def action(self, nom):
        with self.verrou:
            if self.occupe:
                return False
            self.occupe = nom
        threading.Thread(target=self._action, args=(nom,), daemon=True).start()
        return True

    def _action(self, nom):
        try:
            if nom == "demarrer":
                self.noter("démarrage du réseau…")
                ok = self.executer(["bash", f"{ICI}/emu_demarrer.sh"], montrer=True) == 0
                self.noter("réseau démarré" if ok else "le démarrage a échoué (voir les lignes ci-dessus)", "info" if ok else "alerte")
            elif nom == "surveillance":
                self._lancer_surveillance()
            elif nom in PANNES and self.simulation:
                self.noter(f"[simulation] bouton « {PANNES[nom][0]} » : rien n'est lancé")
            elif nom in PANNES:
                libelle, cmd = PANNES[nom]
                if self.executer(cmd) == 0:
                    t = self.dernier.get("t", time.time())
                    with self.verrou:
                        self.pannes.append({"nom": libelle, "debut": t, "fin": None})
                    self.amf_coupee = self.amf_coupee or nom == "amf"
                    self.noter(f"panne injectée : {libelle}", "panne")
            elif nom == "fin":
                self._fin_pannes()
            elif nom == "nwdaf":
                self._interroger_nwdaf()
            elif nom == "arreter":
                self._arreter_surveillance()
                self._fin_pannes(reinitialiser=False)
                self.executer(["bash", f"{ICI}/emu_arreter.sh"], montrer=True)
        finally:
            with self.verrou:
                self.occupe = None

    def _lancer_surveillance(self):
        if self.simulation:
            self.noter("[simulation] la surveillance rejoue déjà l'enregistrement")
            return
        self._arreter_surveillance()
        os.makedirs(f"{H}/mesures", exist_ok=True)
        fichier = f"{H}/mesures/tableau_{datetime.now():%Y%m%d_%H%M%S}.csv"
        nul = subprocess.DEVNULL
        self.procs = [
            subprocess.Popen([sys.executable, f"{ICI}/generateur_trafic.py", "5"], stdout=nul, stderr=nul, stdin=nul),
            subprocess.Popen([sys.executable, f"{ICI}/collecteur.py", fichier], stdout=nul, stderr=nul, stdin=nul),
        ]
        with self.verrou:
            self.detecteur = Detecteur(self.n_app)
            self.points.clear()
            self.dernier = {}
            self.fichier = fichier
        self.noter(f"surveillance lancée : usager, collecteur, détecteur (apprentissage {self.n_app} s)")

    def _arreter_surveillance(self):
        for p in self.procs:
            p.terminate()
        for p in self.procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
        if self.procs:
            self.noter("surveillance arrêtée")
        self.procs = []
        with self.verrou:
            self.fichier = None if not self.simulation else self.fichier

    def _fin_pannes(self, reinitialiser=True):
        self.executer(["tc", "qdisc", "del", "dev", "ogstun", "root"])
        self.executer(["systemctl", "start", "open5gs-amfd", "open5gs-upfd"])
        t = self.dernier.get("t", time.time())
        with self.verrou:
            ouvertes = [p for p in self.pannes if p["fin"] is None]
            for p in ouvertes:
                p["fin"] = t
        if ouvertes:
            self.noter("fin de la panne : " + ", ".join(p["nom"] for p in ouvertes), "panne")
        if self.amf_coupee and reinitialiser and not self.simulation:
            # après un arrêt de l'AMF, la station de base reste déconnectée : on remet le réseau à neuf
            self.noter("l'AMF a été arrêtée : réinitialisation du réseau (station de base, téléphone) et nouvel apprentissage")
            self._arreter_surveillance()
            self.executer(["bash", f"{ICI}/emu_arreter.sh"])
            self.executer(["bash", f"{ICI}/emu_demarrer.sh"], montrer=True)
            self._lancer_surveillance()
        self.amf_coupee = False

    def _interroger_nwdaf(self):
        if self.simulation:
            self.noter("[simulation] la NWDAF n'est pas interrogée")
            return
        try:
            with urllib.request.urlopen(URL_NWDAF, timeout=5) as r:
                a = json.loads(r.read().decode()).get("analData", {})
            avis = {"anomalie": bool(a.get("anomalyDetected")), "pct": round(a.get("anomalyPct") or 0),
                    "points": a.get("dataPoints"), "raison": a.get("reason", ""), "heure": heure()}
        except Exception as e:
            avis = {"erreur": type(e).__name__, "heure": heure()}
        with self.verrou:
            self.nwdaf = avis

    def _nwdaf_periodique(self):
        while True:
            time.sleep(15)
            if self.fichier and not self.occupe:
                self._interroger_nwdaf()


def serveur(tableau, port):
    page = open(os.path.join(ICI, "tableau_de_bord.html"), encoding="utf-8").read().encode()

    class Gestion(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _envoyer(self, code, corps, type_="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", type_ + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corps)

        def do_GET(self):
            if self.path == "/":
                self._envoyer(200, page, "text/html")
            elif self.path == "/etat":
                self._envoyer(200, json.dumps(tableau.etat()).encode())
            else:
                self._envoyer(404, b"{}")

        def do_POST(self):
            nom = self.path.rsplit("/", 1)[-1]
            ok = tableau.action(nom)
            self._envoyer(200 if ok else 409, json.dumps({"accepte": ok}).encode())

    def quitter(*_):
        # Ctrl+C (ou pkill) : arrêter tout de suite, sans attendre les tâches de fond
        for p in tableau.procs:
            p.terminate()
        print("\nTableau de bord arrêté.", flush=True)
        os._exit(0)

    signal.signal(signal.SIGINT, quitter)
    signal.signal(signal.SIGTERM, quitter)
    print(f"Tableau de bord : http://127.0.0.1:{port}  (Ctrl+C pour arrêter)")
    serveur_http = ThreadingHTTPServer(("127.0.0.1", port), Gestion)
    serveur_http.daemon_threads = True
    serveur_http.serve_forever()


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--simulation", help="rejouer ce fichier du collecteur au lieu du réseau réel")
    a.add_argument("--pannes", help="journal de l'injecteur correspondant (mode simulation)")
    a.add_argument("--vitesse", type=float, default=1.0, help="lignes rejouées par seconde (simulation)")
    a.add_argument("--apprentissage", type=int, default=120)
    a.add_argument("--port", type=int, default=8090)
    o = a.parse_args()
    serveur(Tableau(o.simulation, o.pannes, o.vitesse, o.apprentissage), o.port)

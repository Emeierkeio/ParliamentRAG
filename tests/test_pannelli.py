"""I pannelli /statistiche e /sistema: provenienze e sezioni (api/visite.py), giro per fonte (api/giro.py) e fotografia
della VPS (pipeline/sistema.py), senza rete né Postgres."""

import re
import sqlite3
import tempfile
import tomllib
import unittest
from pathlib import Path

from api import giro as G
from api import visite as V
from pipeline import sistema as S

RADICE = Path(__file__).resolve().parent.parent


class TestVisite(unittest.TestCase):
    def test_provenienze_riunite(self):
        casi = {"google.com": "Google", "google.it": "Google", "com.google.android.googlequicksearchbox": "Google", "com.google.android.gm": "Gmail",
                "gemini.google.com": "Gemini", "com.linkedin.android": "LinkedIn", "lm.facebook.com": "Facebook", "t.co": "X",
                "ndcm4.r.sp1-brevo.net": "Newsletter", "it.search.yahoo.com": "Yahoo", "teams.public.onecdn.static.microsoft": "Microsoft Teams",
                "innovazionesociale.org": "innovazionesociale.org", None: V.DIRETTI}
        self.assertEqual({d: V.fonte(d) for d in casi}, casi)

    def test_sezioni(self):
        casi = {"/": "Home", "/#/": "Home", "/#dati": "Home", "/#/chiedi": "Chat", "/#/c/…": "Conversazioni condivise",
                "/#/strumenti/deputato/308809": "Gruppi e parlamentari", "/#/strumenti/voto/camera_leg19_sed753_v001": "Voti",
                "/#/strumenti/voti": "Voti", "/#/strumenti/seduta/leg19_sed753": "Sedute", "/#/strumenti/atto/camera-2822": "Proposte di legge",
                "/#/strumenti/atti": "Ricerca", "/#/prova": "Altre pagine"}
        self.assertEqual({p: V.sezione(p) for p in casi}, casi)

    def test_filtri_solo_come_parametri(self):
        sql = V.base({"fonte": "x' OR 1=1 --", "colonna_inventata": "y"})
        self.assertNotIn("1=1", sql)
        self.assertNotIn("colonna_inventata", sql)
        self.assertIn("%(f_fonte)s", sql)
        # fuori dai parametri ogni % è raddoppiato, se no psycopg lo prende per un segnaposto
        self.assertFalse(re.search(r"(?<!%)%(?![%(])", sql))

    def test_schede_senza_database(self):
        p = "/#/strumenti/deputato/308809"
        self.assertEqual(V.nomi_schede([p], None), {p: {"tipo": "Parlamentare", "nome": "308809"}})


class TestGiro(unittest.TestCase):
    def test_ogni_fonte_ha_un_nome(self):
        fonti = tomllib.loads((RADICE / "pipeline.toml").read_text(encoding="utf-8"))["fonti"]
        self.assertEqual([f for f in fonti if f not in G.NOMI], [])

    def test_cause_una_volta_sola(self):
        passi = [{"nome": "scarica_camera_ocd", "esito": "errore", "errore": 'File "x"\nurllib.error.HTTPError: HTTP Error 503: Service Unavailable\n'},
                 {"nome": "trasforma_camera_ocd", "esito": "saltato", "errore": "dipende da passi non riusciti: scarica_camera_ocd"},
                 {"nome": "scarica_camera_atti", "esito": "saltato", "errore": "camera_sparql ha bloccato un passo prima: scarica_camera_ocd: HTTP Error 503"},
                 {"nome": "trasforma_camera_atti", "esito": "saltato", "errore": "dipende da passi non riusciti: scarica_camera_atti"},
                 {"nome": "scarica_camera_voti", "esito": "ok", "errore": None}]
        c, = G.cause(passi, {"scarica_camera_ocd": 10})
        self.assertEqual((c["motivo"], c["ultimo_ok"]), ("il sito è fuori servizio (503)", 10))
        self.assertEqual(c["ferme"], ["Deputati, gruppi e organi (Camera)", "Proposte di legge (Camera)"])

    def test_dipendenze_in_cerchio_non_bloccano(self):
        passi = [{"nome": a, "esito": "saltato", "errore": f"dipende da passi non riusciti: {b}"} for a, b in (("x", "y"), ("y", "x"))]
        self.assertEqual(G.cause(passi, {}), [])

    def test_spiega(self):
        self.assertIn("0 righe, prima erano 1", G.spiega("RuntimeError: senato_atti_ue: 0 righe contro 1 della versione precedente (calo oltre il 5%)")[0])
        self.assertEqual(G.spiega("ValueError: campo mancante")[0], "campo mancante")
        self.assertEqual(G.spiega(None)[0], "errore senza messaggio")

    def test_griglia(self):
        g = G.griglia({"passi": {"scarica_camera_voti": "ooee", "trasforma_camera_voti": "o-ss", "carica_postgres": "oooo"},
                       "ultimo_ok": {"scarica_camera_voti": 20, "trasforma_camera_voti": 10, "carica_postgres": 40}})
        voti = g[0]
        self.assertEqual((voti["fonte"], voti["esiti"], voti["notti_ferma"], voti["ultimo_ok"]), ("camera_voti", "ooee", 2, 10))
        self.assertEqual((g[1]["ramo"], g[1]["notti_ferma"]), ("comune", 0))

    def test_quarantena_riunita(self):
        q = G.quarantena([{"percorso": f"camera_aic/a{n}.jsonl", "fase": "controllo", "motivo": f"{n} atti su {n} senza testo", "quando": n} for n in range(1, 52)])
        self.assertEqual([(x["file"], x["motivo"], x["quando"], len(x["esempi"])) for x in q], [(51, "atti senza testo", 51, 3)])

    def test_fotografia_vecchia_o_vuota(self):
        self.assertEqual(G.racconta({})["fonti"], [])
        self.assertEqual(G.racconta({"giri": {"passi": [], "ultimo": None}})["cause"], [])


class TestFotografia(unittest.TestCase):
    def test_storia_dei_passi(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "stato.sqlite"
            with sqlite3.connect(f) as c:
                c.execute("CREATE TABLE giri (id TEXT, inizio REAL, fine REAL, esito TEXT, tipo TEXT)")
                c.execute("CREATE TABLE passi (giro TEXT, nome TEXT, inizio REAL, fine REAL, esito TEXT, tentativo INTEGER, riepilogo TEXT, errore TEXT)")
                c.executemany("INSERT INTO giri VALUES (?,?,?,?,?)", [("a", 1, 2, "ok", "giro"), ("b", 3, 4, "parziale", "giro"), ("c", 5, 6, "ok", "passo")])
                c.executemany("INSERT INTO passi VALUES (?,?,?,?,?,1,NULL,NULL)", [("a", "x", 1, 2, "ok"), ("b", "x", 3, 4, "errore"), ("b", "y", 3, 4, "ok"), ("c", "x", 5, 6, "ok")])
            c.close()
            s = S.storia_passi(f)
        self.assertEqual((s["notti"], s["passi"], s["ultimo_ok"]), ([1, 3], {"x": "oe", "y": "-o"}, {"x": 5, "y": 3}))

    def test_backup(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "b.log"
            f.write_text("rumore\n2026-12-20 01:04:42 piattaforma ok 8.1G\n2026-12-20 01:06:22 fine rc=0\n2026-12-21 01:00:00 piattaforma FALLITO\n2026-12-21 01:01:00 fine rc=1\n")
            b = S.backup(f)
        self.assertEqual([(n["giorno"], n["esito"], n["peso"]) for n in b["notti"]], [("2026-12-20", "ok", "8.1G"), ("2026-12-21", "errore", None)])
        self.assertTrue(b["fallito"])

    def test_storia_un_punto_all_ora(self):
        m = {"disco": {"usato": 5}}
        s = S.storia([], m, 1000)
        self.assertEqual(S.storia(s, m, 1000 + 600), s)
        self.assertEqual(len(S.storia(s, m, 1000 + 3600)), 2)
        self.assertEqual(len(S.storia([[i, 1, 1, 1, 1] for i in range(S.PUNTI)], m, 10**7)), S.PUNTI)


if __name__ == "__main__":
    unittest.main()

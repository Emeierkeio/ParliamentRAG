"""Atti dell'Unione europea al Senato e risoluzioni delle commissioni: dagli open data agli atti (righe vere del 9/12/2026)."""

import unittest

from pipeline.carica.postgres import script_atti_ue
from pipeline.controlli.uscite import _regole_atti_ue
from pipeline.trasforma.atti_ue import sigla, sigle, trasforma_senato

D = "http://dati.senato.it/documento/"
GREZZI = {
    "atti_ue": [{"doc": D + "53378", "numero": "983 definitivo", "stato": "da assegnare"},   # record a metà nella fonte: si salta
                {"doc": D + "55374", "numero": "COM(2026) 630 definitivo", "data": "2026-12-01", "stato": "assegnato",
                 "titolo": "Comunicazione della Commissione al Parlamento europeo, al Consiglio, al Comitato economico e sociale "
                           "europeo e al Comitato delle regioni - Ridurre il divario nel 2026",
                 "breve": "Ridurre il divario nel 2026", "presentatore": "Commissione Europea"}],
    "sussidiarieta": [{"doc": D + "55364", "numero": "45", "romano": "XVIII-bis", "data": "2026-12-04", "stato": "da assegnare",
                       "titolo": "Risoluzione approvata dalla 4a Commissione permanente sulla Proposta di regolamento del "
                                 "Parlamento europeo e del Consiglio che istituisce un quadro di misure per rafforzare l'ecosistema "
                                 "europeo del cloud e dell'IA (COM(2026) 502 definitivo)",
                       "breve": "Risoluzione della 4a Commissione permanente su COM(2026) 502 definitivo",
                       "url": "http://www.senato.it/service/PDF/PDFServer/BGT/1530550.pdf"}],
    "risoluzioni_ue": [], "risoluzioni_ue_sostitutive": [{"doc": D + "54794", "numero": "2", "romano": "XVIII-ter", "stato": "da assegnare",
                                                         "titolo": "Documenti adottati dalle Commissioni in sede di esame di atti normativi"}],
}


class TestAttiUe(unittest.TestCase):
    def setUp(self):
        self.r = trasforma_senato(GREZZI, 19, {"chiave": "leg19-atti-ue", "impronta": "x"})
        self.nodi = {n["uri"]: n for n in self.r["nodi"]}

    def test_sigla(self):
        self.assertEqual(sigla("COM(2026) 630 definitivo"), "COM(2026) 630")
        self.assertEqual(sigla("com (2025)12 final"), "COM(2025) 12")
        self.assertEqual(sigla("JOIN(2026) 9"), "JOIN(2026) 9")
        self.assertEqual(sigle("su COM(2026) 502 definitivo e SWD(2026) 7"), ["COM(2026) 502", "SWD(2026) 7"])

    def test_atto_ue(self):
        a = self.nodi["it:senato:19:ue:55374"]
        self.assertEqual((a["kind"], a["number"], a["date"], a["initiative"], a["status"]),
                         ("eu_act", "COM(2026) 630", "2026-12-01", "Commissione Europea", "assegnato"))
        self.assertEqual(a["card_url"], "https://www.senato.it/leg/19/BGT/Schede/docnonleg/55374.htm")

    def test_risoluzione_dice_su_quale_atto(self):
        r = self.nodi["it:senato:19:doc:55364"]
        self.assertEqual((r["kind"], r["number"]), ("eu_resolution", "45"))
        self.assertEqual(r["description"], "Doc. XVIII-bis n. 45. Su: COM(2026) 502")
        self.assertIn("COM(2026) 502", r["text"])
        self.assertEqual(r["text_urls"], ["http://www.senato.it/service/PDF/PDFServer/BGT/1530550.pdf"])

    def test_record_a_meta_e_potere_sostitutivo(self):
        self.assertNotIn("it:senato:19:ue:53378", self.nodi)
        self.assertIn("potere sostitutivo", self.nodi["it:senato:19:doc:54794"]["kind_raw"])

    def test_controlli_e_caricamento(self):
        self.assertTrue(any("solo 1 atti" in e for e in _regole_atti_ue(self.r["nodi"])))   # campione piccolo: segnalato
        righe = [{"tipo": "ambito", **self.r["ambito"]}] + [{"tipo": "nodo", **n} for n in self.r["nodi"]]
        sql = script_atti_ue(righe)
        self.assertIn("kind IN ('eu_act', 'eu_resolution')", sql)
        self.assertIn("COM(2026) 630", sql)


class TestCamera(unittest.TestCase):
    def test_voce_dell_elenco_e_assegnazioni(self):
        import json
        from pipeline.fonti.camera_atti_ue import voci
        from pipeline.trasforma.atti_ue import trasforma_camera
        pagina = """<li>
            <a href="/attivita-parlamentare/atti-documenti-ue-esame/scheda?atto=COM_2026_995" class="link-bullet"><i></i>COM(2026)995</a>
            <h2 class="titolo">Proposta di DIRETTIVA del Parlamento europeo e del Consiglio</h2>
            <p><span class="sottotitolo">Fase iter:</span> In corso di esame</p>
            <p class="sottotitolo">Assegnazioni in Commissioni: </p>
            <ul class="list-unstyled list-indent">
              <li>per parere di sussidiariet&#224; alla XIV COMMISSIONE (POLITICHE DELL'UNIONE EUROPEA)</li>
              <li>per competenza alle Commissioni riunite II COMMISSIONE (GIUSTIZIA)</li>
              <li>per parere alla XIV COMMISSIONE (POLITICHE DELL'UNIONE EUROPEA)</li>
            </ul>
            <p><span class="sottotitolo">Esame iniziato il:</span> 04/11/2026</p></li>"""
        (v,) = voci(pagina)
        self.assertEqual((v["id"], v["anno"], v["fase"], v["iniziato"], len(v["assegnazioni"])), ("COM_2026_995", 2026, "In corso di esame", "04/11/2026", 3))
        r = trasforma_camera(json.dumps(v).encode(), {"chiave": "leg19-ue-COM_2026_995"})
        a = r["nodi"][0]
        self.assertEqual((a["uri"], a["number"], a["chamber"], a["date"]), ("it:camera:19:ue:COM_2026_995", "COM(2026) 995", "camera", "2026-11-04"))
        self.assertEqual([(x["seat"], x["to"]) for x in r["archi"]],
                         [("subsidiarity", "XIV Commissione (Politiche dell'Unione europea)"), ("referente", "II Commissione (Giustizia)"),
                          ("opinion", "XIV Commissione (Politiche dell'Unione europea)")])


if __name__ == "__main__":
    unittest.main()

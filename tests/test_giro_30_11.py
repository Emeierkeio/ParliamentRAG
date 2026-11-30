"""Correzioni del controllo del 30/11/2026: fascicolo senza tema, scheda ufficiale dei parlamentari, elenco delle leggi."""

import unittest

from api.fascicolo.servizio import senza_tema
from api.strumenti.comune import pagina_ufficiale
from api.strumenti.conti import DIM_LEGGI


class TestSenzaTema(unittest.TestCase):
    def test_saluti_e_conferme_non_sono_temi(self):
        for q in ("Ciao", "Confermo il perimetro proposto", "ok procedi", "Sì", "grazie mille", "Okay", ""):
            self.assertTrue(senza_tema(q), q)

    def test_i_temi_restano_temi(self):
        for q in ("Cosa hanno detto i gruppi sul salario minimo?", "diritto ad abitare", "No al nucleare",
                  "Sì al ponte sullo Stretto", "Hiroshima", "Sicurezza sul lavoro"):
            self.assertFalse(senza_tema(q), q)


class TestPaginaUfficiale(unittest.TestCase):
    def test_senatore_va_alla_scheda_non_alla_foto(self):
        u = pagina_ufficiale("it:person:senato:29490")
        self.assertEqual(u, "https://www.senato.it/composizione/senatori/elenco-alfabetico/scheda-attivita?did=29490")

    def test_deputato(self):
        self.assertEqual(pagina_ufficiale("it:person:camera:308805"), "https://www.camera.it/deputati/elenco/19-308805")

    def test_uri_sconosciuto(self):
        self.assertIsNone(pagina_ufficiale("it:person:governo:1"))
        self.assertIsNone(pagina_ufficiale(""))


class TestElencoLeggi(unittest.TestCase):
    def test_legge_tra_le_dimensioni_delle_leggi(self):
        self.assertIn("legge", DIM_LEGGI)


if __name__ == "__main__":
    unittest.main()

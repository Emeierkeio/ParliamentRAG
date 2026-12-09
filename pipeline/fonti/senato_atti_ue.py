"""Atti dell'Unione europea trasmessi al Senato e risoluzioni delle commissioni su di essi, da dati.senato.it
(osr:Documento), con la stessa query degli atti del Governo.

- «Atto dell'Unione europea»: proposte e comunicazioni della Commissione europea (COM, JOIN…), circa 1.100 nella XIX;
  numero, titolo, data, stato e chi lo presenta. Gli open data non danno il testo né la commissione assegnataria.
- Doc. XVIII-bis: risoluzioni della 4ª Commissione (Politiche dell'Unione europea) sulla sussidiarietà e proporzionalità.
- Doc. XVIII: risoluzioni delle commissioni sugli atti dell'Unione europea, anche con il potere sostitutivo (art. 144,
  comma 5, del Regolamento), che nella XIX può non avere documenti.

Gli open data non stanno dietro il WAF di senato.it: quattro query, ogni notte.
"""

from __future__ import annotations

from .senato_atti_governo import scarica_tipi

NOME = "senato_atti_ue"
TIPI = {
    "atti_ue": "Atto dell'Unione europea",
    "sussidiarieta": "Documenti adottati dalla Commissione Politiche dell'Unione europea sui progetti di atti normativi "
                     "dell'Unione europea ai fini della verifica del rispetto dei principi di sussidiarietà e proporzionalità",
    "risoluzioni_ue": "Documenti adottati dalle Commissioni in sede di esame di atti normativi e di altri atti di interesse "
                      "dell'Unione europea",
    "risoluzioni_ue_sostitutive": "Documenti adottati dalle Commissioni in sede di esame di atti normativi e di altri atti di "
                                  "interesse dell'Unione europea, in seguito all'esercizio del potere sostitutivo di cui "
                                  "all'articolo 144, comma 5, del Regolamento del Senato",
}


def scarica(ctx) -> dict:
    esito = scarica_tipi(ctx, NOME, TIPI, vuoti=frozenset({"risoluzioni_ue_sostitutive"}))
    ctx.log(f"{NOME}: {esito['atti_ue']} atti dell'Unione europea, "
            f"{esito['sussidiarieta'] + esito['risoluzioni_ue'] + esito['risoluzioni_ue_sostitutive']} risoluzioni")
    return esito

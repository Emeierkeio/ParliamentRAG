"""Le visite raccontate al pannello /statistiche: letture su sito.visita (chi la scrive è api/statistiche.py).

Il visitatore vale un giorno (impronta con la data), quindi l'unità è il visitatore-giorno: ogni numero di «visitatori» è
count(DISTINCT (giorno, visitatore)). Provenienza e filtri valgono per tutto il visitatore-giorno, non per la singola
pagina: chi arriva da Google e apre tre pagine conta una volta, da Google. Domande e fascicoli sono righe dello stesso
visitatore, così di ogni fonte, luogo o pagina si sa quanti poi chiedono.
"""

from __future__ import annotations

import datetime as dt
import re

import psycopg

from . import sito_emendamenti
from .pubblico import uri_v3

# provenienze riunite: nome, canale, espressione sul dominio (senza «www.»). L'ordine conta: vince la prima
FONTI = [
    ("Gmail", "Newsletter ed email", r"^(mail\.google\.com|com\.google\.android\.gm)$"),
    ("Newsletter", "Newsletter ed email", r"(brevo|sendibm)"),
    ("Outlook", "Newsletter ed email", r"(outlook\.|^mail\.|webmail)"),
    ("ChatGPT", "Assistenti AI", r"(chatgpt\.com|openai\.com)$"),
    ("Perplexity", "Assistenti AI", r"perplexity\.ai$"),
    ("Claude", "Assistenti AI", r"claude\.ai$"),
    ("Gemini", "Assistenti AI", r"^gemini\.google\.com$"),
    ("Copilot", "Assistenti AI", r"copilot\.microsoft\.com$"),
    ("Google", "Motori di ricerca", r"^((news\.)?google\.[a-z.]+|com\.google\.android\.googlequicksearchbox)$"),
    ("Bing", "Motori di ricerca", r"(^|\.)bing\.com$"),
    ("DuckDuckGo", "Motori di ricerca", r"duckduckgo\.com$"),
    ("Brave", "Motori di ricerca", r"search\.brave\.com$"),
    ("Ecosia", "Motori di ricerca", r"ecosia\.org$"),
    ("Yahoo", "Motori di ricerca", r"yahoo\.com$"),
    ("Qwant", "Motori di ricerca", r"qwant\.com$"),
    ("Startpage", "Motori di ricerca", r"startpage\.com$"),
    ("LinkedIn", "Social", r"(linkedin|^lnkd\.in$)"),
    ("Facebook", "Social", r"(^|\.)facebook\.com$"),
    ("Instagram", "Social", r"instagram\.com$"),
    ("X", "Social", r"^(t\.co|x\.com|twitter\.com|com\.twitter\.android)$"),
    ("Reddit", "Social", r"reddit\.com$"),
    ("Threads", "Social", r"threads\.(net|com)$"),
    ("Bluesky", "Social", r"bsky\.app$"),
    ("Microsoft Teams", "Messaggi", r"teams\."),
    ("Telegram", "Messaggi", r"(telegram|^t\.me$)"),
    ("WhatsApp", "Messaggi", r"whatsapp"),
]
DIRETTI = "Accesso diretto"
CANALI = {nome: canale for nome, canale, _ in FONTI} | {DIRETTI: "Accesso diretto"}

# le sezioni del sito: nome, espressione sul percorso. Le schede singole stanno con lo strumento che le apre
SEZIONI = [
    ("Home", r"^/(#[a-z-]*|#/)?$"),
    ("Chat", r"^/#/chiedi"),
    ("Conversazioni condivise", r"^/#/c/"),
    ("Gruppi e parlamentari", r"^/#/strumenti/(gruppi|deputato|senatore)"),
    ("Voti", r"^/#/strumenti/vot[oi]"),
    ("Sedute", r"^/#/strumenti/sedut[ae]"),
    ("Emendamenti", r"^/#/strumenti/emendamenti"),
    ("Proposte di legge", r"^/#/strumenti/(proposte|atto)"),
    ("Ricerca", r"^/#/strumenti/(atti|fonte)"),
    ("Autorevolezza", r"^/#/strumenti/autorevolezza"),
    ("Agenda", r"^/#/strumenti/agenda"),
    ("Novità per email", r"^/#/iscriviti"),
    ("Note legali", r"^/#/legale"),
]
STRUMENTO = r"^/#/strumenti/"
# una scheda sola: una persona, un voto, una seduta, un atto, gli emendamenti di una legge
SCHEDA = r"^/#/strumenti/(deputato|senatore|voto|voti|seduta|atto|emendamenti)/[^/]+$"
TIPI = {"deputato": "Parlamentare", "senatore": "Parlamentare", "voto": "Voto", "voti": "Voti di una seduta", "seduta": "Seduta",
        "atto": "Atto", "emendamenti": "Emendamenti"}


def _caso(colonna: str, regole: list[tuple[str, str]], altrimenti: str) -> str:
    """CASE di Postgres dalle stesse espressioni che usa Python: una sola lista per il pannello e per i test."""
    lett = lambda s: "'" + s.replace("'", "''").replace("%", "%%") + "'"   # noqa: E731
    return "CASE " + " ".join(f"WHEN {colonna} ~ {lett(rx)} THEN {lett(nome)}" for nome, rx in regole) + f" ELSE {altrimenti} END"


def fonte(dominio: str | None) -> str:
    return next((n for n, _, rx in FONTI if re.search(rx, dominio)), dominio) if dominio else DIRETTI


def sezione(percorso: str) -> str:
    return next((n for n, rx in SEZIONI if re.search(rx, percorso)), "Altre pagine")


SQL_FONTE = _caso("provenienza", [(n, rx) for n, _, rx in FONTI], "provenienza")
SQL_SEZIONE = _caso("percorso", SEZIONI, "'Altre pagine'")
# i filtri del pannello: cosa si può scegliere con un clic
DIMENSIONI = ("fonte", "sezione", "paese", "regione", "dispositivo", "browser", "lingua")


def base(filtri: dict[str, str]) -> str:
    """Le righe del periodo con fonte e sezione, ristrette ai visitatori-giorno che soddisfano ogni filtro."""
    dove = "".join(f"""
        AND EXISTS (SELECT 1 FROM tutte f WHERE f.giorno = t.giorno AND f.visitatore = t.visitatore AND f.evento = 'pagina'
                    AND coalesce(f.{d}, 'non indicato') = %(f_{d})s)""" for d in DIMENSIONI if d in filtri)
    return f"""WITH righe AS MATERIALIZED (
          SELECT giorno, visitatore, ts, evento, percorso, dispositivo, browser, lingua, paese, regione, {SQL_SEZIONE} AS sezione,
                 {SQL_FONTE} AS da
          FROM sito.visita WHERE giorno BETWEEN %(dal)s AND %(al)s),
        arrivi AS (SELECT DISTINCT ON (giorno, visitatore) giorno, visitatore, da FROM righe
                   WHERE da IS NOT NULL ORDER BY giorno, visitatore, ts),
        tutte AS MATERIALIZED (SELECT r.*, coalesce(a.da, '{DIRETTI}') AS fonte FROM righe r LEFT JOIN arrivi a USING (giorno, visitatore)),
        v AS MATERIALIZED (SELECT t.* FROM tutte t WHERE true{dove}),
        chi AS MATERIALIZED (SELECT giorno, visitatore, count(*) FILTER (WHERE evento = 'pagina') AS pagine,
                 count(*) FILTER (WHERE evento = 'domanda') AS domande, count(*) FILTER (WHERE evento = 'fascicolo') AS fascicoli,
                 bool_or(evento = 'pagina' AND percorso ~ '{STRUMENTO}') AS strumento
               FROM v GROUP BY 1, 2)
        """


CONTI = """count(DISTINCT (giorno, visitatore)) FILTER (WHERE evento = 'pagina') AS visitatori,
           count(*) FILTER (WHERE evento = 'pagina') AS pagine, count(*) FILTER (WHERE evento = 'domanda') AS domande,
           count(*) FILTER (WHERE evento = 'fascicolo') AS fascicoli"""


def nomi_schede(percorsi: list[str], lettura: psycopg.Connection | None) -> dict[str, dict]:
    """Per ogni scheda il tipo e il nome leggibile (la persona, il titolo del voto, la data della seduta). Senza il database
    dei dati, o se l'id non c'è, resta l'identificativo."""
    out, voti, sedute, persone, atti = {}, {}, {}, {}, {}
    for p in percorsi:
        tipo, ident = p.split("/")[3:5]
        out[p] = {"tipo": TIPI[tipo], "nome": ident}
        if tipo in ("deputato", "senatore"):
            persone[p] = f"it:person:{'camera' if tipo == 'deputato' else 'senato'}:{ident}"
        elif tipo == "voto":
            voti[p] = uri_v3(ident)
        elif tipo in ("voti", "seduta"):
            sedute[p] = uri_v3(ident)
        elif m := re.fullmatch(r"(camera|senato)-(\d+(?:-\w+)*)", ident):
            atti[p] = f"it:{m[1]}:19:{'ac' if m[1] == 'camera' else 'ddl'}:{m[2]}"
    if lettura is None:
        return out
    data = lambda d: f"{d.day}/{d.month}/{d.year}"   # noqa: E731
    ramo = {"camera": "Camera", "senato": "Senato"}

    def cerca(quali: dict, sql: str, nome) -> None:
        if quali:
            trovati = {r["uri"]: r for r in lettura.execute(sql, (list(filter(None, quali.values())),))}
            for p, u in quali.items():
                if u in trovati:
                    out[p]["nome"] = nome(trovati[u])[:160]

    try:
        cerca(persone, "SELECT uri, given_name, family_name FROM person WHERE uri = ANY(%s)", lambda r: f"{r['given_name']} {r['family_name']}")
        cerca(sedute, "SELECT uri, chamber, number, date FROM sitting WHERE uri = ANY(%s)",
              lambda r: f"{ramo[r['chamber']]}, seduta {r['number']} del {data(r['date'])}")
        cerca(voti, "SELECT uri, chamber, date, title, description FROM vote WHERE uri = ANY(%s)",
              lambda r: f"{(r['description'] or r['title'] or 'Votazione').strip()} ({ramo[r['chamber']]}, {data(r['date'])})")
        cerca(atti, "SELECT uri, number, title FROM act WHERE uri = ANY(%s)", lambda r: f"{r['number']}, {r['title'] or ''}")
        leggi = {p: p.split("/")[4] for p in percorsi if p.split("/")[3] == "emendamenti"}
        if leggi:
            tutte = sito_emendamenti._in_memoria("nomi", lambda: {s: sito_emendamenti.titolo_breve(xs[0]["title"])
                                                                  for s, xs in sito_emendamenti._leggi(lettura).items()})
            for p, slug in leggi.items():
                slug = sito_emendamenti.ELETTORALE[1] if slug == sito_emendamenti.ELETTORALE[0] else slug
                out[p]["nome"] = tutte.get(slug, slug)[:160]
    except psycopg.Error:
        pass
    return out


def raccogli(c: psycopg.Connection, dal: dt.date, al: dt.date, filtri: dict[str, str] | None = None,
             lettura: psycopg.Connection | None = None) -> dict:
    filtri = {k: v for k, v in (filtri or {}).items() if k in DIMENSIONI and v}
    giorni = (al - dal).days + 1
    prima_dal, prima_al = dal - dt.timedelta(days=giorni), dal - dt.timedelta(days=1)
    b = base(filtri)
    par = {"dal": dal, "al": al, **{f"f_{k}": v for k, v in filtri.items()}}
    righe = lambda sql, p=par: [dict(r) for r in c.execute(b + sql, p)]      # noqa: E731
    primo = c.execute("SELECT min(giorno) AS g FROM sito.visita").fetchone()["g"]
    # il periodo prima si confronta solo se le statistiche c'erano già per intero
    prima_p = {**par, "dal": prima_dal, "al": prima_al} if primo and primo <= prima_dal else None

    PER_GIORNO = f"SELECT giorno, {CONTI} FROM v GROUP BY 1 ORDER BY 1"
    TOTALI = f"SELECT {CONTI} FROM v"
    PASSI = """SELECT count(*) AS visitatori, count(*) FILTER (WHERE pagine > 1) AS piu_pagine, count(*) FILTER (WHERE strumento) AS strumento,
                      count(*) FILTER (WHERE domande > 0) AS chiede, count(*) FILTER (WHERE domande > 1) AS richiede,
                      count(*) FILTER (WHERE fascicoli > 0) AS fascicolo FROM chi WHERE pagine > 0"""

    def classifica(colonna: str, n: int = 40, filtro: str = "true") -> list[dict]:
        """Per ogni voce: visitatori, pagine e quanti di quei visitatori hanno scritto alla chat (domande o fascicoli)."""
        return righe(f"""SELECT coalesce(v.{colonna}, 'non indicato') AS voce, count(DISTINCT (giorno, visitatore)) AS visitatori, count(*) AS pagine,
                                count(DISTINCT (giorno, visitatore)) FILTER (WHERE chi.domande + chi.fascicoli > 0) AS chiedono
                         FROM v JOIN chi USING (giorno, visitatore) WHERE evento = 'pagina' AND {filtro}
                         GROUP BY 1 ORDER BY 2 DESC, 3 DESC, 1 LIMIT {n}""")

    fonti = classifica("fonte")
    for r in fonti:
        r["canale"] = CANALI.get(r["voce"], "Altri siti")
    schede = classifica("percorso", 40, f"percorso ~ '{SCHEDA}'")
    nomi = nomi_schede([r["voce"] for r in schede], lettura)
    for r in schede:
        r.update(nomi[r["voce"]])
    estremo = lambda verso: righe(f"""SELECT sezione AS voce, count(*) AS visitatori FROM (SELECT DISTINCT ON (giorno, visitatore) sezione     -- noqa
                                  FROM v WHERE evento = 'pagina' ORDER BY giorno, visitatore, ts {verso}) x GROUP BY 1 ORDER BY 2 DESC""")
    return {
        "dal": dal, "al": al, "giorni": giorni, "primo_giorno": primo, "filtri": filtri,
        "adesso": c.execute("SELECT to_char(now() AT TIME ZONE 'Europe/Rome', 'YYYY-MM-DD\"T\"HH24') AS a").fetchone()["a"],
        "totali": righe(TOTALI)[0], "per_giorno": righe(PER_GIORNO), "passi": righe(PASSI)[0],
        "prima": {"dal": prima_dal, "al": prima_al, "totali": righe(TOTALI, prima_p)[0], "per_giorno": righe(PER_GIORNO, prima_p),
                  "passi": righe(PASSI, prima_p)[0]} if prima_p else None,
        # un giorno solo si legge ora per ora; più giorni, come settimana tipo (giorno della settimana per ora)
        "per_ora": righe(f"SELECT to_char(ts AT TIME ZONE 'Europe/Rome', 'HH24') AS ora, {CONTI} FROM v GROUP BY 1 ORDER BY 1") if giorni == 1 else [],
        "settimana": righe("""SELECT extract(isodow FROM ts AT TIME ZONE 'Europe/Rome')::int AS giorno_sett, extract(hour FROM ts AT TIME ZONE 'Europe/Rome')::int AS ora,
                                     count(DISTINCT (giorno, visitatore)) AS visitatori FROM v WHERE evento = 'pagina' GROUP BY 1, 2"""),
        "fonti": fonti, "sezioni": classifica("sezione"), "schede": schede, "entrate": estremo("ASC"), "uscite": estremo("DESC"),
        # l'ultima sezione aperta prima di ogni domanda: le pagine numerano i tratti, la domanda prende la sezione del suo
        "prima_di_chiedere": righe("""SELECT coalesce(prima, 'Nessuna pagina prima') AS voce, count(*) AS domande, count(DISTINCT (giorno, visitatore)) AS visitatori
              FROM (SELECT giorno, visitatore, evento, max(sezione) FILTER (WHERE evento = 'pagina') OVER (PARTITION BY giorno, visitatore, tratto) AS prima
                    FROM (SELECT *, count(*) FILTER (WHERE evento = 'pagina') OVER (PARTITION BY giorno, visitatore ORDER BY ts) AS tratto FROM v) t) x
              WHERE evento = 'domanda' GROUP BY 1 ORDER BY 2 DESC"""),
        "dispositivi": classifica("dispositivo"), "browser": classifica("browser"), "lingue": classifica("lingua"),
        "paesi": classifica("paese"), "regioni": classifica("regione", 25, "paese = 'IT'"),
    }

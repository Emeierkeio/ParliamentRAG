"""Statistiche di visita fatte da noi, senza cookie e senza salvare l'IP (schema/sito.sql, tabella sito.visita).

La pagina manda a POST /api/visita il percorso, la provenienza, la larghezza della finestra e la lingua; il servizio
aggiunge le domande alla chat e i fascicoli (registra). Il visitatore è un'impronta di IP, browser e giorno con la
chiave LIMITE_SALE: conta i visitatori unici del giorno e non si ricollega ai giorni dopo. Il pannello /statistiche e i
suoi dati (/api/statistiche) stanno dietro un login (STATISTICHE_UTENTE, STATISTICHE_PASSWORD); senza, non esistono.

Paese e regione vengono dall'IP con il file DB-IP «IP to City Lite» (CC BY 4.0, dati/geo, aggiornato ogni mese da
deploy/vps/geoip.sh): la ricerca è in locale e l'IP non si salva. Gli attivi ora vengono da /api/presenza, che ogni
pagina aperta e in primo piano chiama una volta al minuto: le impronte restano in memoria, non nel database.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import logging
import random
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from pipeline.ambiente import env

from . import accesso, agente, visite
from .db import connessione, connessione_sito
from .rete import ip

# i vettori della ricerca per significato, come in pipeline/vettori.py (che il container web non ha): da tenere allineati
MODELLO_VETTORI = "text-embedding-3-large"
DOLLARI_PER_MILIONE = 0.065

router = APIRouter()
log = logging.getLogger("parliamentrag.statistiche")
PAGINA = Path(__file__).parent / "statistiche.html"
MAPPA = Path(__file__).parent / "regioni-italia.json"      # confini delle regioni ISTAT semplificati, per la mappa del pannello
NOSTRI = ("parliamentrag.it", "www.parliamentrag.it", "mcp.parliamentrag.it")
ROBOT = re.compile(r"bot|crawl|spider|slurp|headless|preview|monitor|curl|wget|python|httpx|go-http|scrapy", re.I)
GIORNI_TENUTI = 400
GEO = Path(env("GEOIP_FILE", "dati/geo/dbip-city-lite.mmdb"))
PRESENZA_S = 120                                    # attivo: un segnale negli ultimi 2 minuti (la pagina ne manda uno al minuto)
_presenze: dict[str, float] = {}
_geo: dict = {"lettore": None, "mtime": 0.0, "visto": 0.0}
_geo_lock = threading.Lock()


class Visita(BaseModel):
    p: str = Field(max_length=300)                   # percorso con il cancelletto: /#/strumenti/sedute
    r: str | None = Field(default=None, max_length=500)
    w: int | None = Field(default=None, ge=0, le=20000)
    l: str | None = Field(default=None, max_length=20)


def percorso(p: str) -> str:
    """Il percorso senza parametri e senza gli id delle conversazioni condivise (sono la chiave per leggerle)."""
    p = p.split("?")[0].split("&")[0][:200] or "/"
    return re.sub(r"(#/c/)[^/]+", r"\1…", p)


def provenienza(r: str | None) -> str | None:
    host = (urlsplit(r).hostname or "").lower() if r else ""
    return None if not host or host in NOSTRI or host in ("localhost", "127.0.0.1") else host.removeprefix("www.")


def dispositivo(w: int | None) -> str | None:
    return None if not w else "telefono" if w < 768 else "tablet" if w < 1100 else "computer"


def browser(ua: str) -> str:
    for nome, rx in (("Edge", r"Edg/"), ("Opera", r"OPR/"), ("Samsung", r"SamsungBrowser"), ("Firefox", r"Firefox/"),
                     ("Chrome", r"Chrome/|CriOS/"), ("Safari", r"Safari/")):
        if re.search(rx, ua):
            return nome
    return "altro"


def luogo(indirizzo: str) -> tuple[str | None, str | None]:
    """Paese (codice ISO) e regione dall'IP, con il file DB-IP in locale; (None, None) se il file manca o l'IP non c'è.
    Il file si riapre quando cambia (aggiornamento mensile), controllato al massimo una volta all'ora."""
    with _geo_lock:
        adesso = time.monotonic()
        if adesso - _geo["visto"] > 3600 or (_geo["lettore"] is None and adesso - _geo["visto"] > 60):
            _geo["visto"] = adesso
            try:
                m = GEO.stat().st_mtime
                if m != _geo["mtime"]:
                    import maxminddb                # solo qui: senza il file il servizio non lo carica
                    _geo["lettore"], _geo["mtime"] = maxminddb.open_database(str(GEO)), m
            except (OSError, ValueError) as e:
                log.warning("file dei paesi non letto: %s", type(e).__name__)
        lettore = _geo["lettore"]
    if lettore is None:
        return None, None
    try:
        d = lettore.get(indirizzo) or {}
    except ValueError:                              # indirizzo non valido
        return None, None
    sotto = d.get("subdivisions") or [{}]
    return (d.get("country") or {}).get("iso_code"), (sotto[0].get("names") or {}).get("en")


def _visitatore(indirizzo: str, ua: str, giorno: dt.date) -> str:
    return hmac.new(agente._sale(), f"{giorno.isoformat()}|{indirizzo}|{ua}".encode(), hashlib.sha256).hexdigest()[:20]


def _scrivi(req: Request, evento: str, p: str | None = None, r: str | None = None, w: int | None = None,
            lingua: str | None = None) -> None:
    ua = req.headers.get("user-agent", "")
    if ROBOT.search(ua):
        return
    oggi = dt.date.today()
    with connessione_sito() as c:
        if c is None:
            return
        indirizzo = ip(req)
        paese, regione = luogo(indirizzo)
        c.execute("""INSERT INTO sito.visita (giorno, evento, percorso, provenienza, dispositivo, browser, lingua, visitatore, paese, regione)
                     VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                  (oggi, evento, p, provenienza(r), dispositivo(w), browser(ua), (lingua or "")[:2].lower() or None,
                   _visitatore(indirizzo, ua, oggi), paese, regione))
        if random.random() < 0.002:                  # ogni tanto, via le righe più vecchie di 400 giorni
            c.execute("DELETE FROM sito.visita WHERE giorno < %s", (oggi - dt.timedelta(days=GIORNI_TENUTI),))


def registra(req: Request, evento: str) -> None:
    """Una domanda alla chat o un fascicolo, contati dal servizio: non deve mai fermare la risposta."""
    try:
        _scrivi(req, evento)
    except psycopg.Error as e:
        log.warning("statistica non scritta: %s", type(e).__name__)


@router.post("/api/visita", status_code=204)
def visita(req: Request, v: Visita) -> Response:
    try:
        _scrivi(req, "pagina", percorso(v.p), v.r, v.w, v.l)
    except psycopg.Error as e:
        log.warning("visita non scritta: %s", type(e).__name__)
    return Response(status_code=204)


@router.post("/api/presenza", status_code=204)
def presenza(req: Request) -> Response:
    """Una pagina aperta e in primo piano: l'impronta del giorno e l'ora, solo in memoria, per gli attivi ora."""
    ua = req.headers.get("user-agent", "")
    if not ROBOT.search(ua):
        adesso = time.monotonic()
        _presenze[_visitatore(ip(req), ua, dt.date.today())] = adesso
        for k in [k for k, t in _presenze.items() if adesso - t > PRESENZA_S]:
            _presenze.pop(k, None)
    return Response(status_code=204)


def attivi_ora() -> int:
    adesso = time.monotonic()
    return sum(1 for t in list(_presenze.values()) if adesso - t <= PRESENZA_S)


def _login(req: Request, pagina: bool = False) -> None:
    accesso.richiedi(req, pagina)


@router.get("/statistiche", response_class=HTMLResponse, include_in_schema=False)
def pannello(req: Request) -> HTMLResponse:
    _login(req, pagina=True)
    pagina = PAGINA.read_text(encoding="utf-8").replace("/*MAPPA*/null", MAPPA.read_text(encoding="utf-8"))
    return HTMLResponse(pagina, headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


def periodo(giorni: int = 30, dal: dt.date | None = None, al: dt.date | None = None) -> tuple[dt.date, dt.date]:
    """Il periodo chiesto dal pannello: dal/al se ci sono, se no gli ultimi `giorni`; mai oltre oggi né prima dei giorni tenuti."""
    oggi = dt.date.today()
    al = min(al or oggi, oggi)
    dal = dal or al - dt.timedelta(days=max(1, giorni) - 1)
    return max(min(dal, al), oggi - dt.timedelta(days=GIORNI_TENUTI - 1)), al


ROMA = "(creata AT TIME ZONE 'Europe/Rome')::date"     # il giorno italiano di una riga del registro


def _costi(c: psycopg.Connection, dal: dt.date, al: dt.date | None = None) -> dict:
    """Spesa OpenAI e numeri della chat: sito.spesa (ogni chiamata: chat, fascicoli, traduzioni), le viste registro.uso_chat
    e registro.spesa_vettori (schema/sito.sql). I vettori sono una stima dai token, con il prezzo della Batch API."""
    esiste = lambda v: c.execute("SELECT to_regclass(%s) IS NOT NULL AS c", (v,)).fetchone()["c"]   # noqa: E731
    al = al or dt.date.today()
    spesa = c.execute("""
        SELECT coalesce(sum(dollari) FILTER (WHERE giorno BETWEEN %s AND %s), 0)::float AS periodo,
               coalesce(sum(dollari) FILTER (WHERE giorno = current_date), 0)::float AS oggi,
               coalesce(sum(dollari), 0)::float AS sempre, min(giorno) AS dal,
               coalesce(sum(dollari) FILTER (WHERE giorno >= date_trunc('month', current_date)), 0)::float AS mese,
               coalesce(sum(dollari) FILTER (WHERE giorno BETWEEN current_date - 7 AND current_date - 1), 0)::float AS settimana
        FROM sito.spesa""", (dal, al)).fetchone()
    per_giorno = {r["giorno"].isoformat(): {"api": float(r["d"])} for r in c.execute(
        "SELECT giorno, sum(dollari) AS d FROM sito.spesa WHERE giorno BETWEEN %s AND %s GROUP BY 1", (dal, al))}
    chat, modelli, vettori = {}, [], {}
    if esiste("registro.uso_chat"):
        # solo le chat del sito (con conversazione) e i fascicoli; le prove dell'API restano fuori
        sito = "(conversazione IS NOT NULL OR modello = 'fascicolo')"
        chat = dict(c.execute(f"""
            SELECT count(*) AS domande, count(DISTINCT conversazione) AS conversazioni,
                   round(count(conversazione)::numeric / nullif(count(DISTINCT conversazione), 0), 1)::float AS turni_medi,
                   (percentile_cont(.5) WITHIN GROUP (ORDER BY ms) / 1000)::float AS secondi_mediana,
                   (percentile_cont(.9) WITHIN GROUP (ORDER BY ms) / 1000)::float AS secondi_p90,
                   count(*) FILTER (WHERE errore) AS errori, count(*) FILTER (WHERE lingua = 'en') AS inglese,
                   coalesce(sum(dollari), 0)::float AS dollari
            FROM registro.uso_chat WHERE {ROMA} BETWEEN %s AND %s AND {sito}""", (dal, al)).fetchone())
        modelli = [dict(r) for r in c.execute(f"""
            SELECT CASE WHEN modello = 'fascicolo' THEN 'Fascicoli' ELSE 'Chat (' || modello || ')' END AS voce,
                   count(*) AS domande, round(sum(dollari)::numeric, 2)::float AS dollari,
                   round((avg(dollari) * 100)::numeric, 1)::float AS centesimi
            FROM registro.uso_chat WHERE {ROMA} BETWEEN %s AND %s AND {sito} GROUP BY 1 ORDER BY 3 DESC""", (dal, al))]
        for r in c.execute(f"""SELECT {ROMA} AS giorno, CASE WHEN modello = 'fascicolo' THEN 'fascicoli' ELSE 'chat' END AS uso, sum(dollari)::float AS d
                               FROM registro.uso_chat WHERE {ROMA} BETWEEN %s AND %s AND {sito} GROUP BY 1, 2""", (dal, al)):
            per_giorno.setdefault(r["giorno"].isoformat(), {})[r["uso"]] = r["d"] or 0.0
    if esiste("registro.spesa_vettori"):
        prezzo = DOLLARI_PER_MILIONE / 1e6
        for r in c.execute("SELECT giorno, token FROM registro.spesa_vettori WHERE giorno BETWEEN %s AND %s", (dal, al)):
            per_giorno.setdefault(r["giorno"].isoformat(), {})["vettori"] = float(r["token"]) * prezzo
        v = c.execute("""SELECT coalesce(sum(token) FILTER (WHERE giorno BETWEEN %(dal)s AND %(al)s), 0) AS periodo,
                                coalesce(sum(token), 0) AS sempre, coalesce(sum(aperti), 0) AS aperti,
                                coalesce(sum(batch) FILTER (WHERE giorno BETWEEN %(dal)s AND %(al)s), 0) AS batch
                         FROM registro.spesa_vettori""", {"dal": dal, "al": al}).fetchone()
        vettori = {"modello": MODELLO_VETTORI, "token": int(v["periodo"]), "batch": int(v["batch"]), "aperti": int(v["aperti"]),
                   "dollari": float(v["periodo"]) * prezzo, "dollari_sempre": float(v["sempre"]) * prezzo}
    return {**dict(spesa), "tetto": float(env("AGENTE_DOLLARI_GIORNO", "25")), "chat": chat, "modelli": modelli,
            "vettori": vettori, "per_giorno": [{"giorno": k, **v} for k, v in sorted(per_giorno.items())]}


def _uso_chat(c: psycopg.Connection, dal: dt.date, al: dt.date) -> dict:
    """Come si usa la chat del sito: conversazioni, strumenti chiamati e parole cercate, dalle viste di schema/sito.sql.
    Senza domande né risposte, e senza legame con le visite: i filtri del pannello qui non valgono."""
    esiste = lambda v: c.execute("SELECT to_regclass(%s) IS NOT NULL AS c", (v,)).fetchone()["c"]   # noqa: E731
    uso, strumenti, ricerche = {}, [], []
    if esiste("registro.uso_chat"):
        uso = dict(c.execute(f"""
            WITH giri AS (SELECT conversazione, count(*) AS n FROM registro.uso_chat
                          WHERE conversazione IS NOT NULL AND {ROMA} BETWEEN %(dal)s AND %(al)s GROUP BY 1)
            SELECT count(*) AS conversazioni, coalesce(sum(n), 0)::int AS domande, count(*) FILTER (WHERE n = 1) AS una,
                   count(*) FILTER (WHERE n BETWEEN 2 AND 3) AS due_tre, count(*) FILTER (WHERE n > 3) AS oltre,
                   (SELECT count(*) FROM registro.uso_chat WHERE conversazione IS NOT NULL AND lingua = 'en' AND {ROMA} BETWEEN %(dal)s AND %(al)s) AS inglese
            FROM giri""", {"dal": dal, "al": al}).fetchone())
    if esiste("registro.uso_strumenti"):
        strumenti = [dict(r) for r in c.execute(f"""
            SELECT strumento AS voce, count(*) AS chiamate FROM registro.uso_strumenti
            WHERE {ROMA} BETWEEN %s AND %s GROUP BY 1 ORDER BY 2 DESC LIMIT 40""", (dal, al))]
        ricerche = [dict(r) for r in c.execute(f"""
            SELECT lower(ricerca) AS voce, count(*) AS chiamate FROM registro.uso_strumenti
            WHERE {ROMA} BETWEEN %s AND %s AND ricerca IS NOT NULL AND ricerca <> '' GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 40""", (dal, al))]
    return {"uso": uso, "strumenti": strumenti, "ricerche": ricerche}


@router.get("/api/statistiche", include_in_schema=False)
def dati(req: Request, giorni: int = 30, dal: dt.date | None = None, al: dt.date | None = None) -> dict:
    """I filtri sono parametri con il nome della dimensione (visite.DIMENSIONI): ?fonte=Google&dispositivo=telefono."""
    _login(req)
    dal, al = periodo(giorni, dal, al)
    filtri = {k: v[:200] for k, v in req.query_params.items() if k in visite.DIMENSIONI}
    with connessione_sito() as c:
        if c is None:
            raise HTTPException(503, "statistiche non configurate")
        try:
            lettura = connessione()                  # i nomi di persone, voti e atti stanno nel database dei dati
        except (psycopg.Error, KeyError):
            lettura = None
        try:
            return {**visite.raccogli(c, dal, al, filtri, lettura), "attivi": attivi_ora(), "chat": _uso_chat(c, dal, al)}
        finally:
            if lettura is not None:
                lettura.close()

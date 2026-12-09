"""Risposte scritte del Governo alle interrogazioni, come righe di `act_answer` legate all'interrogazione.

Camera: la pagina dell'atto su documenti.camera.it (tipoDoc=sicross) ha, dopo il testo dell'interrogazione, il blocco
`testoRisposta` con la data, la seduta nel cui allegato B è pubblicata, il testo e chi risponde. È HTML: si può citare.
Senato: i fascicoli delle risposte scritte sono PDF; ogni risposta è separata da una riga di trattini bassi e porta il
numero dell'interrogazione, «RISPOSTA. -», il testo, chi risponde e la data. Il testo estratto dal PDF ha parole
spezzate («qua nto»): si cerca e si legge, non si cita tra virgolette (`quotable` falso), come gli stenografici.
Trasformazioni pure.
"""

from __future__ import annotations

import html
import io
import re

from .atti_governo import giorno


def _pulito(t: str) -> str:
    t = re.sub(r"<br\s*/?>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ").replace(" ", " ").replace(" ", " ")
    righe = [re.sub(r"[ \t]+", " ", r).strip() for r in t.split("\n")]
    return "\n".join(r for r in righe if r)


def uri_aic(ramo: str, leg: int, numero: str) -> str:
    """«4-08128», «4/08128» -> it:camera:19:aic:4-08128."""
    return f"it:{ramo}:{leg}:aic:{numero.replace('/', '-').strip()}"


def risposte_camera(pagina: str, numero: str, leg: int, url: str | None = None) -> list[dict]:
    out = []
    for blocco in re.findall(r'<div class="testoRisposta">(.*?)</div>\s*(?=<h6|<div class="testoRisposta"|$)', pagina, re.S):
        testa = re.search(r'<div class="centrabold">(.*?)</div>', blocco, re.S)
        testa = _pulito(testa.group(1)) if testa else ""
        data = giorno(re.search(r"pubblicata\s+\w+\s+(\d{1,2}°?\s+\w+\s+\d{4})", testa).group(1)) \
            if re.search(r"pubblicata\s+\w+\s+\d", testa) else None
        seduta = re.search(r"seduta n\.\s*(\d+)", testa)
        corpo = blocco[testa and blocco.find("</div>", blocco.find("centrabold")) or 0:]
        chi = re.search(r'<span class="autoreRisposta"[^>]*>(.*?)</span>\s*:?\s*(?:<a[^>]*name="idAnagrafe\.(\d+)"[^>]*>(.*?)</a>)?', corpo, re.S)
        if chi:
            corpo = corpo[:chi.start()]
        testo = _pulito(corpo)
        testo = re.sub(r"^R\s*isposta\s*\.\s*[—–-]\s*", "", testo, flags=re.I)
        if not testo:
            continue
        ruolo = re.sub(r"^(Il|La)\s+", "", _pulito(chi.group(1))) if chi else None
        nome = _pulito(chi.group(3)) if chi and chi.group(3) else None
        out.append({"uri": f"{uri_aic('camera', leg, numero)}:risposta:{len(out) + 1}", "act": uri_aic("camera", leg, numero), "chamber": "camera", "legislature": leg, "number": numero.replace("/", "-"),
                    "date": data, "sitting_number": int(seduta.group(1)) if seduta else None,
                    "responder": ", ".join(filter(None, [nome, ruolo])) or None,
                    "responder_person": f"http://dati.camera.it/ocd/persona.rdf/p{chi.group(2)}" if chi and chi.group(2) else None,
                    "text": testo, "url": url, "quotable": True, "source": "camera_risposte"})
    return out


def trasforma_camera(grezzo: bytes, info: dict) -> dict:
    """Chiave «leg19-risp-4-08128»: la pagina di un'interrogazione."""
    m = re.match(r"leg(\d+)-risp-(\d-\d+)$", info["chiave"])
    leg, numero = int(m.group(1)), m.group(2)
    righe = risposte_camera(grezzo.decode("utf-8", errors="replace"), numero, leg, info.get("url"))
    return {"nodi": [{"label": "Answer", **r} for r in righe], "archi": [], "testi": [],
            "ambito": {"kind": "risposte", "chamber": "camera", "legislature": leg, "source_key": info["chiave"],
                       "source_hash": info.get("impronta")}}


TESTATA = re.compile(r"Senato della Repubblica\s*[–-]\s*\d+\s*[–-]\s*\w+ Legislatura\s*\n[^\n]*FASCICOLO\s*\d+\s*\n\s*\d+\s*\n")
NUMERO = re.compile(r"\(\s*([34])\s*-\s*(\d{5})\s*\)")
DATA = re.compile(r"\((\d{1,2}°?\s+\w+\s+\d{4})\)")


def _riunisci(t: str) -> str:
    """Le parole spezzate a fine riga nel PDF: «sot- tosegretario» -> «sottosegretario» (non «baby-sitting»)."""
    return re.sub(r"(\w)- ([a-zàèéìòù])", r"\1\2", " ".join(t.split()))


def risposte_senato_testo(testo: str, leg: int, fascicolo: str, url: str | None = None) -> list[dict]:
    testo = TESTATA.sub("\n", testo)
    parti = re.split(r"\n\s*_{5,}\s*\n", testo)
    indice = " ".join(parti[0].split())
    chi = {f"{m.group(1)}-{m.group(2)}": " ".join(m.group(3).split())
           for m in re.finditer(r"\(\s*([34])\s*-\s*(\d{5})\s*\)\s*\(risp\.\s*([^)]*)\)", indice)}
    out = []
    for p in parti[1:]:
        r = re.search(r"\n\s*RISPOSTA\s*\.\s*[-–—]\s*", p)          # il testo può cominciare sulla stessa riga
        numeri = NUMERO.findall(p[:r.start()]) if r else []
        if not r or not numeri:
            continue
        numero = "-".join(numeri[-1])
        corpo = p[r.end():].strip()
        date = DATA.findall(corpo[-80:])
        corpo = DATA.sub("", corpo[-80:]).join([corpo[:-80], ""]) if date else corpo
        righe = [x.strip() for x in corpo.strip().split("\n") if x.strip()]
        firma = None
        for i in range(len(righe) - 1, max(len(righe) - 5, -1), -1):   # «Il Ministro della difesa» / «CROSETTO»
            if re.match(r"^(Il|La)\s+(Ministr|Vice|Sottosegretari|Presidente)", righe[i]):
                firma, righe = " ".join(righe[i:]), righe[:i]
                break
        chi_risponde = chi.get(numero) or firma
        out.append({"uri": f"{uri_aic('senato', leg, numero)}:risposta:{fascicolo}", "act": uri_aic("senato", leg, numero), "chamber": "senato", "legislature": leg, "number": numero,
                    "date": giorno(date[-1]) if date else None, "sitting_number": None,
                    "responder": _riunisci(chi_risponde) if chi_risponde else None, "responder_person": None,
                    "text": _riunisci(" ".join(righe)), "url": url, "quotable": False, "source": "senato_risposte",
                    "fascicolo": fascicolo})
    return out


def trasforma_senato(grezzo: bytes, info: dict) -> dict:
    """Chiave «leg19-fascicolo-161»: un fascicolo PDF."""
    import pypdf
    m = re.match(r"leg(\d+)-fascicolo-(\d+)$", info["chiave"])
    leg, n = int(m.group(1)), m.group(2)
    testo = "\n".join(p.extract_text() or "" for p in pypdf.PdfReader(io.BytesIO(grezzo)).pages)
    righe = risposte_senato_testo(testo, leg, n, info.get("url"))
    return {"nodi": [{"label": "Answer", **r} for r in righe], "archi": [], "testi": [],
            "ambito": {"kind": "risposte", "chamber": "senato", "legislature": leg, "source_key": info["chiave"],
                       "source_hash": info.get("impronta")}}

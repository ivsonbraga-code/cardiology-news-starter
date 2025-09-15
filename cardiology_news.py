#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Cardiology News (72h) - Runner mínimo
- Busca Serper (Google Search API) pelas principais revistas
- Filtra apenas RCT / Revisão Sistemática / Metanálise / State-of-the-Art publicados nas últimas 72h
- Deduplica por DOI ou título normalizado
- Gera boletim em PT-BR
Uso:
  set SERPER_API_KEY=...  (Windows)  |  export SERPER_API_KEY=... (macOS/Linux)
  python cardiology_news.py  [--send-email]
Para e-mail (opcional): defina SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS e RECIPIENT (ou use --recipient).
"""
import os, re, sys, json, time
import datetime as dt
from typing import List, Dict, Any, Optional
import urllib.request, urllib.error

SPEC_FILE = os.environ.get("AGENT_SPEC_FILE", "agent_spec.json")
SERPER_API_KEY = os.environ.get("SERPER_API_KEY")

RECIPIENT = os.environ.get("RECIPIENT", "ivson_braga@cardiol.br")
SMTP_HOST = os.environ.get("SMTP_HOST")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER")
SMTP_PASS = os.environ.get("SMTP_PASS")

ELIGIBLE_PATTERNS = [
    r"randomi[sz]ed controlled trial",
    r"systematic review",
    r"meta[- ]analysis",
    r"state[- ]of[- ]the[- ]art",
    r"consensus",
    r"scientific statement",
]

def load_spec(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def journals_csv(journals: List[str]) -> str:
    return " OR ".join(journals)

def build_query(spec: Dict[str, Any]) -> str:
    jcsv = journals_csv(spec["inputs"]["journals_allowlist"])
    return (
        f'(cardiology OR cardiovascular) ("randomized controlled trial" OR "systematic review" OR '
        f'"meta-analysis" OR "state-of-the-art" OR consensus) site:({jcsv}) published:past3days'
    )

def serper_search(q: str, num: int = 30) -> List[Dict[str, Any]]:
    if not SERPER_API_KEY:
        raise RuntimeError("Defina SERPER_API_KEY no ambiente.")
    url = "https://google.serper.dev/search"
    payload = json.dumps({"q": q, "num": num}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-API-KEY", SERPER_API_KEY)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Erro HTTP Serper: {e.read().decode('utf-8', 'ignore')}") from e
    except Exception as e:
        raise RuntimeError(f"Falha na chamada Serper: {e}") from e

    results = []
    for section in ("news", "knowledgeGraph", "organic", "topStories"):
        chunk = data.get(section)
        if isinstance(chunk, list):
            results.extend(chunk)
        elif isinstance(chunk, dict):
            results.append(chunk)
    return results

def parse_relative_date(s: str) -> Optional[dt.datetime]:
    # Serper normalmente retorna '2 days ago', '5 hours ago', ou datas absolutas ISO.
    s = (s or "").lower().strip()
    now = dt.datetime.utcnow()
    if "hour" in s:
        m = re.search(r"(\d+)\s*hour", s)
        if m:
            return now - dt.timedelta(hours=int(m.group(1)))
        return now - dt.timedelta(hours=1)
    if "day" in s:
        m = re.search(r"(\d+)\s*day", s)
        if m:
            return now - dt.timedelta(days=int(m.group(1)))
        return now - dt.timedelta(days=1)
    # datas tipo 2025-09-14 ou 2025-09-14T12:30:00Z
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
        try:
            return dt.datetime.strptime(s, fmt)
        except Exception:
            pass
    return None

def within_72h(date_str: Optional[str], window_h=72) -> bool:
    if not date_str:
        return False
    d = parse_relative_date(date_str)
    if not d:
        return False
    return (dt.datetime.utcnow() - d) <= dt.timedelta(hours=window_h)

def looks_eligible(text: str) -> bool:
    t = (text or "").lower()
    return any(re.search(p, t) for p in ELIGIBLE_PATTERNS)

def find_doi(text: str) -> Optional[str]:
    m = re.search(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", text or "", re.I)
    return m.group(1) if m else None

def norm_title(s: str) -> str:
    return re.sub(r"[^0-9a-zA-Z]+", " ", (s or "").lower()).strip()

def filter_results(raw: List[Dict[str, Any]], window_h: int) -> List[Dict[str, Any]]:
    pool = []
    for r in raw:
        title = r.get("title") or r.get("name") or ""
        link  = r.get("link") or r.get("url") or ""
        date  = r.get("date") or r.get("datePublished") or r.get("ago")
        snippet = r.get("snippet") or r.get("description") or ""

        if not title or not link:
            continue
        if not within_72h(date, window_h):
            continue
        blob = f"{title}\n{snippet}"
        if not looks_eligible(blob):
            continue
        doi = find_doi(f"{snippet}\n{link}") or "não reportado"

        item = {
            "title": title,
            "url": link,
            "dateOnline": parse_relative_date(date).strftime("%Y-%m-%d") if parse_relative_date(date) else "não reportado",
            "studyType": next((lab for lab in ["Randomized Controlled Trial","Systematic Review","Meta-Analysis","State-of-the-Art","Consensus","Scientific Statement"] if lab.lower() in blob.lower()), "elegível"),
            "journal": "não reportado",
            "population": "não reportado",
            "interventionComparator": "não reportado",
            "primaryEndpoints": "não reportado",
            "mainResults": "não reportado",
            "practiceRelevance": "(2–3 frases objetivas, sem inferir além do artigo)",
            "evidenceLevel": "quando aplicável",
            "doi": doi,
            "pmid": "não reportado"
        }
        pool.append(item)

    # Deduplicação por DOI ou por título
    seen = set()
    unique = []
    for it in pool:
        key = ("doi:" + it["doi"].lower()) if it["doi"] != "não reportado" else ("t:" + norm_title(it["title"]))
        if key in seen:
            continue
        seen.add(key)
        unique.append(it)

    # Ordenar por data desc
    def sort_key(x):
        try:
            return dt.datetime.strptime(x["dateOnline"], "%Y-%m-%d")
        except Exception:
            return dt.datetime.min
    unique.sort(key=sort_key, reverse=True)
    return unique

def render_report(spec: Dict[str, Any], items: List[Dict[str, Any]]) -> str:
    header = spec["output"]["header"]
    footer = spec["output"]["footer"]
    if not items:
        return spec["output"]["empty_message"]
    lines = [header, ""]
    for it in items:
        lines += [
            f"Título: {it['title']}",
            f"Periódico | Data on-line: {it['journal']} | {it['dateOnline']}",
            f"Tipo de estudo: {it['studyType']}",
            f"População/Contexto: {it['population']}",
            f"Intervenção/Comparador (se aplicável): {it['interventionComparator']}",
            f"Desfecho(s) primário(s): {it['primaryEndpoints']}",
            f"Resultados principais: {it['mainResults']}",
            f"Relevância para a prática: {it['practiceRelevance']}",
            f"Nível/força de evidência (quando aplicável): {it['evidenceLevel']}",
            f"Identificadores: DOI: {it['doi']} | PMID: {it['pmid']} | Link: {it['url']}",
            ""
        ]
    lines.append(footer)
    return "\n".join(lines)

def send_email(subject: str, body: str):
    if not (SMTP_HOST and SMTP_USER and SMTP_PASS and RECIPIENT):
        print("Envio por e-mail não configurado.")
        return
    import smtplib
    from email.mime.text import MIMEText
    msg = MIMEText(body, _charset="utf-8")
    msg["Subject"] = subject
    msg["From"] = SMTP_USER
    msg["To"] = RECIPIENT
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as s:
        s.starttls()
        s.login(SMTP_USER, SMTP_PASS)
        s.send_message(msg)
    print(f"E-mail enviado para {RECIPIENT}.")

def main():
    spec = load_spec(SPEC_FILE)
    q = build_query(spec)
    print("[*] Consultando Serper...")
    raw = serper_search(q, num=30)
    print(f"[*] Resultados brutos: {len(raw)}")
    items = filter_results(raw, spec["inputs"]["time_window_hours"])
    print(f"[*] Elegíveis após filtros: {len(items)}")
    report = render_report(spec, items)
    print("\n" + report + "\n")
    if "--send-email" in sys.argv:
        send_email("Cardiology News — Novidades em Cardiologia (últimos 3 dias)", report)

if __name__ == "__main__":
    main()

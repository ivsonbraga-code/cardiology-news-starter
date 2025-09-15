#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Cardiology News (72h) - Runner mínimo (Serper /news, por domínio)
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

def parse_relative_date(s: str) -> Optional[dt.datetime]:
    s = (s or "").lower().strip()
    now = dt.datetime.utcnow()
    if "hour" in s:
        m = re.search(r"(\\d+)\\s*hour", s)
        if m: return now - dt.timedelta(hours=int(m.group(1)))
        return now - dt.timedelta(hours=1)
    if "day" in s:
        m = re.search(r"(\\d+)\\s*day", s)
        if m: return now - dt.timedelta(days=int(m.group(1)))
        return now - dt.timedelta(days=1)
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S"):
        try:
            return dt.datetime.strptime(s, fmt)
        except Exception:
            pass
    return None

def within_72h(date_str: Optional[str], window_h=72) -> bool:
    if not date_str: return False
    d = parse_relative_date(date_str)
    if not d: return False
    return (dt.datetime.utcnow() - d) <= dt.timedelta(hours=window_h)

def looks_eligible(text: str) -> bool:
    t = (text or "").lower()
    return any(re.search(p, t) for p in ELIGIBLE_PATTERNS)

def find_doi(text: str) -> Optional[str]:
    m = re.search(r"(10\\.\\d{4,9}/[-._;()/:A-Za-z0-9]+)", text or "", re.I)
    return m.group(1) if m else None

def norm_title(s: str) -> str:
    return re.sub(r"[^0-9a-zA-Z]+", " ", (s or "").lower()).strip()

# ---- SERPER NEWS (por domínio) ----
SERPER_ENDPOINT = "https://google.serper.dev/news"

def build_query_for_domain(domain: str) -> str:
    return (
        f'(cardiology OR cardiovascular) '
        f'("randomized controlled trial" OR "systematic review" OR "meta-analysis" OR "state-of-the-art" OR consensus) '
        f'site:{domain}'
    )

def serper_search_one(q: str, num: int = 10) -> list[dict]:
    if not SERPER_API_KEY:
        raise RuntimeError("Defina SERPER_API_KEY no ambiente.")
    payload = json.dumps({"q": q, "num": num}).encode("utf-8")
    req = urllib.request.Request(SERPER_ENDPOINT, data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-API-KEY", SERPER_API_KEY)
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    results = data.get("news", [])
    norm = []
    for r in results:
        norm.append({
            "title": r.get("title"),
            "link": r.get("link") or r.get("url"),
            "date": r.get("date") or r.get("ago") or r.get("datePublished"),
            "snippet": r.get("snippet") or r.get("description"),
        })
    return norm

def serper_search_all_domains(spec: dict, per_domain: int = 10) -> list[dict]:
    all_results = []
    for domain in spec["inputs"]["journals_allowlist"]:
        q = build_query_for_domain(domain)
        try:
            chunk = serper_search_one(q, num=per_domain)
            all_results.extend(chunk)
        except Exception as e:
            print(f"[aviso] falha ao consultar {domain}: {e}")
        time.sleep(0.4)
    return all_results
# ---- FIM SERPER ----

def filter_results(raw, window_h: int):
    pool = []
    for r in (raw or []):
        title = r.get("title") or ""
        link  = r.get("link") or r.get("url") or ""
        date  = r.get("date") or r.get("datePublished") or r.get("ago")
        snippet = r.get("snippet") or r.get("description") or ""

        if not title or not link: continue
        if not within_72h(date, window_h): continue
        blob = f"{title}\\n{snippet}"
        if not looks_eligible(blob): continue
        doi = find_doi(f"{snippet}\\n{link}") or "não reportado"

        item = {
            "title": title,
            "url": link,
            "dateOnline": (parse_relative_date(date).strftime("%Y-%m-%d") if parse_relative_date(date) else "não reportado"),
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

    seen = set(); unique = []
    for it in pool:
        key = ("doi:" + it["doi"].lower()) if it["doi"] != "não reportado" else ("t:" + norm_title(it["title"]))
        if key in seen: continue
        seen.add(key); unique.append(it)

    def sort_key(x):
        try: return dt.datetime.strptime(x["dateOnline"], "%Y-%m-%d")
        except Exception: return dt.datetime.min
    unique.sort(key=sort_key, reverse=True)
    return unique

def render_report(spec: Dict[str, Any], items):
    header = spec["output"]["header"]
    footer = spec["output"]["footer"]
    if not items: return spec["output"]["empty_message"]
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

def main():
    spec = load_spec(SPEC_FILE)
    print("[*] Consultando Serper /news por domínio...")
    raw = serper_search_all_domains(spec, per_domain=10)
    print(f"[*] Resultados brutos: {len(raw)}")
    items = filter_results(raw, spec["inputs"]["time_window_hours"])
    print(f"[*] Elegíveis após filtros: {len(items)}")
    report = render_report(spec, items)
    print("\n" + report + "\n")

if __name__ == "__main__":
    main()

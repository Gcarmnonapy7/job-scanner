#!/usr/bin/env python3
"""
jobscan — coletor de vagas via APIs públicas de ATS.

Não faz scraping de HTML. Detecta qual ATS está por trás de um site de carreiras
e consome o JSON público que ele já expõe. Muito mais estável que seletor de CSS.

Uso:
    python3 ats.py detect <url-ou-slug>      # descobre o ATS
    python3 ats.py fetch <ats> <slug>        # baixa as vagas
    python3 ats.py probe <slug>              # tenta todos os ATS com esse slug
"""
import json, sys, re, urllib.request, urllib.error

UA = {"User-Agent": "jobscan/0.1 (+pessoal; contato voce@exemplo.com)"}
TIMEOUT = 20

def _sr_texto(jobad):
    """Concatena as secoes do jobAd do SmartRecruiters (Bug 22).

    O jobAd vem como {"sections": {"companyDescription": {"title":..., "text": HTML},
    "jobDescription": ..., "qualifications": ..., "additionalInformation": ...}}.
    Serializar o dicionario inteiro com json.dumps funciona, mas enche o corpo de
    chaves e aspas escapadas; concatenar titulo + texto de cada secao entrega o
    anuncio como ele e lido.
    """
    if not isinstance(jobad, dict):
        return ""
    partes = []
    for sec in (jobad.get("sections") or {}).values():
        if isinstance(sec, dict):
            partes.append(str(sec.get("title") or ""))
            partes.append(str(sec.get("text") or ""))
    return " ".join(p for p in partes if p).strip()


# Cada entrada: template de URL + função que normaliza a resposta.
PROVIDERS = {
    "greenhouse": {
        "url": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
        "root": lambda d: d.get("jobs", []),
        "map": lambda j: {
            "title": j.get("title"),
            "location": (j.get("location") or {}).get("name"),
            "url": j.get("absolute_url"),
            "posted": j.get("updated_at"),
            "body": j.get("content", ""),
        },
    },
    "lever": {
        "url": "https://api.lever.co/v0/postings/{slug}?mode=json",
        "root": lambda d: d if isinstance(d, list) else [],
        "map": lambda j: {
            "title": j.get("text"),
            "location": (j.get("categories") or {}).get("location"),
            "url": j.get("hostedUrl"),
            "posted": j.get("createdAt"),
            # Bug 11: o Lever guarda requisitos, anos de experiencia, diploma e
            # restricao de local em lists[].content (HTML). lists[].text e so o
            # TITULO da secao ("Qualifications"). Pegar so o texto jogava fora
            # exatamente o bloco que decide elegibilidade — mesmo erro de classe
            # do Bug 7, que truncava o rodape.
            "body": (j.get("descriptionPlain") or "") + " " + " ".join(
                ((l.get("text") or "") + " " + (l.get("content") or ""))
                for l in (j.get("lists") or [])),
        },
    },
    "ashby": {
        "url": "https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true",
        "root": lambda d: d.get("jobs", []),
        "map": lambda j: {
            "title": j.get("title"),
            "location": j.get("location"),
            "url": j.get("jobUrl"),
            "posted": j.get("publishedAt"),
            "body": j.get("descriptionPlain") or j.get("descriptionHtml") or "",
            "remote": j.get("isRemote"),
            "comp": j.get("compensation"),
        },
    },
    "recruitee": {
        "url": "https://{slug}.recruitee.com/api/offers/",
        "root": lambda d: d.get("offers", []),
        "map": lambda j: {
            "title": j.get("title"),
            "location": j.get("location") or j.get("city"),
            "url": j.get("careers_url") or j.get("careers_apply_url"),
            "posted": j.get("published_at"),
            "body": (j.get("description") or "") + " " + (j.get("requirements") or ""),
        },
    },
    # Bug 22 — o SmartRecruiters devolvia TODA vaga com o corpo vazio.
    # `/companies/{slug}/postings` e um INDICE: traz titulo, local e ref, e NAO traz
    # `jobAd`. O mapeador fazia `json.dumps(j.get("jobAd", {}))`, que em 100% dos
    # casos virava a string "{}". As 227 vagas de ATS SmartRecruiters do acervo
    # entraram no funil sem uma linha de texto — sem requisitos, sem anos, sem
    # restricao de local. E o Bug 11 (Lever) de novo, um provedor adiante: a
    # evidencia existia, num endpoint que ninguem chamava.
    # O sintoma que denunciou: a Cint "Sr. Software Engineer II (DSM Integrations)"
    # com location "Remote, br" e a Jitterbit "Mid-Level Full Stack Software Engineer"
    # no Rio chegaram a triagem com corpo "{}" e tiveram de virar "confirmar na
    # pagina original" — as duas sao vaga MID em geografia brasileira, o alvo exato.
    # -> `detalhe` faz uma chamada por vaga em `/postings/{id}`, que traz `jobAd`.
    #    `location.fullLocation` tambem so aparece la em forma util, entao o local
    #    passa a sair dele quando existe.
    "smartrecruiters": {
        "url": "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100",
        "root": lambda d: d.get("content", []),
        "detalhe": lambda slug, j: (
            f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{j.get('id')}"
            if j.get("id") else None),
        "map": lambda j: {
            "title": j.get("name"),
            "location": (j.get("location") or {}).get("fullLocation")
                        or ", ".join(filter(None, [
                            (j.get("location") or {}).get("city"),
                            (j.get("location") or {}).get("country")])),
            "url": j.get("postingUrl") or (j.get("ref") or "").replace(
                "api.smartrecruiters.com/v1/companies", "jobs.smartrecruiters.com"),
            "posted": j.get("releasedDate"),
            "body": _sr_texto(j.get("jobAd") or {}),
        },
    },
    "workable": {
        "url": "https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true",
        "root": lambda d: d.get("jobs", []),
        "map": lambda j: {
            "title": j.get("title"),
            "location": ", ".join(filter(None, [j.get("city"), j.get("country")])),
            "url": j.get("url") or j.get("shortlink"),
            "posted": j.get("published_on"),
            "body": (j.get("description") or "") + " " + (j.get("requirements") or ""),
        },
    },
    "personio": {
        "url": "https://{slug}.jobs.personio.de/search.json",
        "root": lambda d: d if isinstance(d, list) else d.get("data", []),
        "map": lambda j: {
            "title": j.get("name") or j.get("subcompany"),
            "location": j.get("office"),
            "url": j.get("url"),
            "posted": j.get("createdAt"),
            "body": json.dumps(j.get("jobDescriptions", ""), ensure_ascii=False),
        },
    },
}

# Pistas de URL para adivinhar o ATS sem precisar sondar.
URL_HINTS = [
    (r"boards\.greenhouse\.io/([\w-]+)", "greenhouse"),
    (r"job-boards\.greenhouse\.io/([\w-]+)", "greenhouse"),
    (r"jobs\.lever\.co/([\w-]+)", "lever"),
    (r"jobs\.ashbyhq\.com/([\w-]+)", "ashby"),
    (r"([\w-]+)\.recruitee\.com", "recruitee"),
    (r"jobs\.smartrecruiters\.com/([\w-]+)", "smartrecruiters"),
    (r"apply\.workable\.com/([\w-]+)", "workable"),
    (r"([\w-]+)\.jobs\.personio\.de", "personio"),
]


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def detect_from_url(url):
    for pat, ats in URL_HINTS:
        m = re.search(pat, url)
        if m:
            return ats, m.group(1)
    return None, None


def fetch(ats, slug, detalhes=True):
    """`detalhes=False` pula a segunda chamada por vaga (Bug 22) quando so se quer
    saber SE o board responde — a sondagem do discover_companies.py nao precisa do texto."""
    p = PROVIDERS[ats]
    data = get(p["url"].format(slug=slug))
    out = []
    for j in p["root"](data):
        if detalhes and p.get("detalhe"):
            u = p["detalhe"](slug, j)
            if u:
                try:
                    j = get(u)
                except Exception:
                    pass          # sem o detalhe, cai no indice (corpo vazio)
        try:
            rec = p["map"](j)
        except Exception:
            continue
        if rec.get("title"):
            rec["ats"], rec["company_slug"] = ats, slug
            out.append(rec)
    return out


def probe(slug, only=None):
    """Tenta cada ATS com o mesmo slug. Retorna os que responderam com vagas."""
    hits = {}
    for ats in (only or PROVIDERS):
        try:
            jobs = fetch(ats, slug, detalhes=False)
            if jobs:
                hits[ats] = jobs
        except Exception:
            pass
    return hits


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    if cmd == "detect":
        print(detect_from_url(sys.argv[2]))
    elif cmd == "fetch":
        jobs = fetch(sys.argv[2], sys.argv[3])
        print(f"{len(jobs)} vagas")
        for j in jobs[:10]:
            print(f"  - {j['title']}  [{j.get('location')}]")
    elif cmd == "probe":
        hits = probe(sys.argv[2])
        for ats, jobs in hits.items():
            print(f"{ats}: {len(jobs)} vagas")
    else:
        print(__doc__)

#!/usr/bin/env python3
"""
Agregadores com API pública — a segunda fonte, ao lado dos ATS.

POR QUE NÃO LINKEDIN
O LinkedIn não tem API pública de vagas (a Talent Solutions é só para parceiros
contratados) e raspar o site viola os termos de uso. Além disso ele é ESPELHO, não
fonte: a maior parte das vagas de lá é sindicada do ATS da própria empresa, que o
`ats.py` já lê na origem, mais cedo e com o texto completo.

O que o LinkedIn de fato adicionaria é descoberta de empresa — e é exatamente isso
que estas quatro fontes entregam de forma legítima. Todas expõem API pública,
documentada e destinada a uso programático.

O GANHO ESTRUTURAL
Himalayas e Remotive devolvem a restrição de localização em CAMPO PRÓPRIO
(`locationRestrictions`, `candidate_required_location`), em vez de enterrada na
prosa do anúncio. É a informação que mais custa extrair e a que mais decide
elegibilidade — aqui ela vem de graça e sem ambiguidade.

DUPLO USO
1. Vagas novas, que entram no mesmo pipeline de pontuação e triagem.
2. NOMES DE EMPRESA novos, que vão para `discover_companies.py` — e aí passamos a ler o
   board oficial dela, com o texto integral. O agregador vira porta de entrada.
"""
import json, re, sys, urllib.request
from collections import Counter

UA = {"User-Agent": "jobscan/0.1 (uso pessoal; voce@exemplo.com)"}

# Termos que indicam que a vaga aceita alguém no Brasil
ACEITA_BR = ["worldwide", "anywhere", "global", "latam", "latin america",
             "south america", "brazil", "americas", "emea/latam"]


def _get(url, timeout=30):
    return json.loads(urllib.request.urlopen(
        urllib.request.Request(url, headers=UA), timeout=timeout).read().decode("utf-8", "replace"))


def _rec(titulo, empresa, local, url, corpo, fonte, restricao=None, extra=None):
    r = {"title": titulo, "company_slug": (empresa or "").strip(), "location": local,
         "url": url, "body": corpo or "", "fonte": fonte}
    if restricao:
        r["restricao_estruturada"] = restricao
        baixo = " ".join(restricao).lower() if isinstance(restricao, list) else str(restricao).lower()
        r["aceita_brasil"] = "yes" if any(k in baixo for k in ACEITA_BR) else "no"
    if extra:
        r.update(extra)
    return r


def himalayas(limite=100):
    """Melhor fonte: traz locationRestrictions, seniority e faixa salarial."""
    d = _get(f"https://himalayas.app/jobs/api?limit={limite}")
    out = []
    for j in d.get("jobs", []):
        sal = None
        if j.get("minSalary") and j.get("currency"):
            sal = f"{j['currency']} {j['minSalary']}-{j.get('maxSalary','?')}/{j.get('salaryPeriod','')}"
        out.append(_rec(j.get("title"), j.get("companyName"),
                        ", ".join(j.get("locationRestrictions") or []) or "Remote",
                        f"https://himalayas.app/companies/{j.get('companySlug')}",
                        j.get("description") or j.get("excerpt"), "himalayas",
                        restricao=j.get("locationRestrictions"),
                        extra={"senioridade_declarada": j.get("seniority"), "salario": sal}))
    return out


def remotive(limite=100):
    d = _get(f"https://remotive.com/api/remote-jobs?limit={limite}")
    return [_rec(j.get("title"), j.get("company_name"),
                 j.get("candidate_required_location") or "Remote", j.get("url"),
                 j.get("description"), "remotive",
                 restricao=j.get("candidate_required_location"),
                 extra={"salario": j.get("salary") or None})
            for j in d.get("jobs", [])]


def arbeitnow():
    """Foco Alemanha/UE — boa fonte para descoberta de empresa europeia."""
    d = _get("https://www.arbeitnow.com/api/job-board-api")
    return [_rec(j.get("title"), j.get("company_name"), j.get("location"), j.get("url"),
                 j.get("description"), "arbeitnow",
                 extra={"remoto": bool(j.get("remote")), "tags": j.get("tags")})
            for j in d.get("data", [])]


def remoteok():
    d = _get("https://remoteok.com/api")
    out = []
    for j in d:
        if not isinstance(j, dict) or not j.get("position"):
            continue
        out.append(_rec(j.get("position"), j.get("company"), j.get("location") or "Remote",
                        j.get("url"), j.get("description"), "remoteok",
                        restricao=j.get("location"),
                        extra={"tags": j.get("tags")}))
    return out


FONTES = {"himalayas": himalayas, "remotive": remotive,
          "arbeitnow": arbeitnow, "remoteok": remoteok}

RELEVANTE = re.compile(
    r"\b(engineer|developer|backend|back-end|frontend|front-end|fullstack|full.stack|"
    r"software|golang|\bgo\b|node|typescript|javascript|react|java|platform|sre|devops)\b", re.I)


def coletar(fontes=None):
    todas, falhas = [], []
    for nome in (fontes or FONTES):
        try:
            vagas = FONTES[nome]()
            todas += vagas
            print(f"  {nome:<12} {len(vagas):>4} vagas", file=sys.stderr)
        except Exception as e:
            falhas.append((nome, type(e).__name__))
            print(f"  {nome:<12} FALHOU {type(e).__name__}", file=sys.stderr)
    return todas, falhas


def filtrar_relevantes(vagas):
    return [v for v in vagas if RELEVANTE.search(v.get("title") or "")]


def empresas_novas(vagas, arquivo="empresas.json"):
    """Nomes que ainda não estão na base — alimentam discover_companies.py."""
    try:
        db = json.load(open(arquivo, encoding="utf-8"))
        conhecidas = {e["nome"].lower() for e in db["empresas"]} | {d.lower() for d in db["descartadas"]}
    except Exception:
        conhecidas = set()
    novas = Counter(v["company_slug"] for v in vagas
                    if v.get("company_slug") and v["company_slug"].lower() not in conhecidas)
    return novas


if __name__ == "__main__":
    todas, _ = coletar()
    rel = filtrar_relevantes(todas)
    print(f"\n{len(todas)} coletadas, {len(rel)} de engenharia", file=sys.stderr)
    br = [v for v in rel if v.get("aceita_brasil") == "yes"]
    print(f"{len(br)} com restrição de localização que ACEITA o Brasil", file=sys.stderr)
    json.dump(rel, open("agregadores_resultado.json", "w"), ensure_ascii=False, indent=1)
    novas = empresas_novas(rel)
    json.dump(dict(novas), open("agregadores_empresas_novas.json", "w"), ensure_ascii=False, indent=1)
    print(f"{len(novas)} empresas novas para discover_companies.py", file=sys.stderr)

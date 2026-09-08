#!/usr/bin/env python3
"""Busca UMA vaga do funil do candidato — ao vivo, no board da empresa.

    python3 vaga.py THANX-04

Por que ao vivo e nao um clone: um retrato congelado envelhece em silencio. A vaga
pode ter sido preenchida, o anuncio reescrito, a faixa salarial mudada. Aqui o
codigo so guarda o ENDERECO (o que nao muda) e o julgamento ja feito; o texto do
anuncio vem do ATS na hora.

E a falha e informacao: se o ATS responde 404, a vaga saiu do ar — e isso e o que
voce precisava saber antes de escrever qualquer coisa.

Sem rede, cai no retrato de 26/08/2026 guardado em vagas.json e avisa a idade.
"""
import json, os, sys, urllib.request, re

AQUI = os.path.dirname(os.path.abspath(__file__))
DB = json.load(open(os.path.join(AQUI, "vagas.json"), encoding="utf-8"))


def http(url):
    r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(r, timeout=25) as resp:
        return json.load(resp)


def limpar(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    t = re.sub(r"&(nbsp|amp|quot|#39|rsquo|lsquo|ldquo|rdquo|mdash|ndash);", " ", t)
    t = re.sub(r"&[a-z#0-9]+;", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def ao_vivo(v):
    """(texto, estado). estado: 'viva', 'fora do ar' ou 'sem rede'."""
    ats, slug, jid = v.get("ats"), v.get("slug"), v.get("job_id")
    try:
        if ats == "greenhouse":
            d = http(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{jid}")
            return limpar(d.get("content")), "viva"
        if ats == "lever":
            d = http(f"https://api.lever.co/v0/postings/{slug}/{jid}")
            corpo = (d.get("descriptionPlain") or "") + "\n" + "\n".join(
                limpar((l.get("text") or "") + " " + (l.get("content") or ""))
                for l in (d.get("lists") or []))
            return limpar(corpo), "viva"
        if ats == "ashby":
            d = http(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
            for j in d.get("jobs", []):
                if j.get("id") == jid or jid in (j.get("jobUrl") or ""):
                    return limpar(j.get("descriptionHtml") or j.get("descriptionPlain")), "viva"
            return "", "fora do ar"
        if ats == "recruitee":
            # A Tether serve o board num dominio proprio (careers.tether.io/o/<slug>),
            # entao nao ha id numerico na URL — o desempate e o slug do anuncio.
            d = http(f"https://{slug}.recruitee.com/api/offers/")
            for j in d.get("offers", []):
                if str(j.get("id")) == str(jid) or (jid and jid == j.get("slug")):
                    return limpar(j.get("description")), "viva"
            return "", "fora do ar"
    except urllib.error.HTTPError as e:
        return "", "fora do ar" if e.code in (404, 410) else "sem rede"
    except Exception:
        return "", "sem rede"
    return "", "sem rede"


def render(cod):
    v = DB.get(cod.upper())
    if not v:
        aprox = [k for k in DB if cod.upper().split("-")[0] in k][:8]
        return (f"Não tenho o código {cod}. Peça a ele o bloco do botão *Preparar pedido* do board.\n"
                + (f"Códigos parecidos: {', '.join(aprox)}" if aprox else ""))
    corpo, estado = ao_vivo(v)
    L = [f"# {cod.upper()} — {v['title']}", "",
         f"**Empresa:** {v['empresa']}", f"**Local:** {v['location']}",
         f"**Link:** {v['url']}", f"**Veredito:** {v['veredito']} · encaixe {v['encaixe']}",
         f"**Rota:** {v['rota']}", f"**Moeda:** {v['moeda']}",
         f"**Senioridade real:** {v['senioridade']}" + (f" · o anúncio pede {v['anos']}+ anos (ele tem 2,5)" if v.get("anos") else ""),
         "", f"**Como eu li:** {v.get('one_line','')}"]
    for rot, k in [("Localização, textual", "loc_quote"), ("Visto, textual", "visa_quote"),
                   ("Impedimento", "blocker_quote"), ("⚠ Pré-requisito que não se estuda", "prereq")]:
        if v.get(k):
            L += ["", f"**{rot}:** {v[k]}"]
    if v.get("stack_falta"):
        L += ["", f"**⚠ Stack exigido que ele NÃO tem:** {', '.join(v['stack_falta'])} — não invente experiência nisso"]
    if v.get("stack_tem"):
        L += ["", f"**Stack pedido que ele TEM:** {', '.join(v['stack_tem'])}"]
    if v.get("bonus"):
        L += ["", "**A favor dele:** " + " · ".join(v["bonus"])]
    if v.get("herdado"):
        L += ["", "**Atenção:** este anúncio não diz nada sobre contratar do Brasil; quem disse foi outro anúncio da mesma empresa."]

    if estado == "viva":
        L += ["", "---", "", f"## Anúncio (buscado agora no {v['ats']}, a vaga está no ar)", "", corpo[:9000]]
    elif estado == "fora do ar":
        L += ["", "---", "", "## ⚠ A VAGA SAIU DO AR",
              f"O {v['ats']} respondeu que este anúncio não existe mais. Antes de escrever qualquer coisa,",
              "avise o candidato: provavelmente foi preenchida ou fechada.", "",
              "Retrato de 26/08/2026, só para referência:", "", (v.get("corpo_arquivado") or "")[:3000]]
    else:
        L += ["", "---", "", "## Anúncio — RETRATO DE 26/08/2026 (não consegui buscar ao vivo)",
              "Sem rede para confirmar se ainda está aberta. Avise que o texto pode estar desatualizado.",
              "", (v.get("corpo_arquivado") or "")[:6000]]
    return "\n".join(L)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        print(f"\n{len(DB)} vagas no índice. Ex.: python3 vaga.py THANX-04")
        sys.exit(0)
    print(render(sys.argv[1]))

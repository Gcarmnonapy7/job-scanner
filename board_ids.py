#!/usr/bin/env python3
"""Item 1 do plano — identificador estavel por vaga.

Hoje a chave de uma vaga e sha1(url)[:16]: serve para a maquina e e inutil para
o candidato. Este modulo da a cada vaga um codigo curto do tipo SEZZLE-04, que ele
consegue ler, falar e colar numa conversa comigo.

ESTABILIDADE E O PONTO INTEIRO. O codigo e a chave do ESTADO (o que ele marcou),
do dossie e do pedido de carta. Se o codigo mudar entre uma geracao e outra, o
progresso dele se desprega da vaga. Por isso o mapa URL -> codigo e PERSISTIDO em
ids.json e so cresce: URL ja vista mantem o codigo para sempre, mesmo que a vaga
suma do board e volte semanas depois.
"""
import json, os, re, unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
ARQ = os.path.join(AQUI, "ids.json")

# Empresas cujo nome comercial nao gera um prefixo bom automaticamente.
APELIDO = {
    "customerio": "CUSTIO", "kiwi-com": "KIWI", "remotecom": "REMOTE",
    "grafanalabs": "GRAFANA", "wildlife studios": "WILDLIFE",
    "quintoandar": "QUINTO", "zup innovation": "ZUP", "trm labs": "TRM",
    "sticker mule": "STICKER", "omada health": "OMADA", "elevenlabs": "ELEVEN",
}


def prefixo(nome):
    n = unicodedata.normalize("NFKD", nome or "").encode("ascii", "ignore").decode()
    n = n.lower().strip()
    if n in APELIDO:
        return APELIDO[n]
    n = re.sub(r"[^a-z0-9 ]", "", n)
    partes = [p for p in n.split() if p not in ("the", "inc", "ltd", "bv", "gmbh")]
    if not partes:
        return "VAGA"
    p = partes[0] if len(partes[0]) >= 4 else "".join(partes[:2])
    return p[:7].upper() or "VAGA"


def carregar():
    if os.path.exists(ARQ):
        return json.load(open(ARQ, encoding="utf-8"))
    return {"por_url": {}, "contador": {}}


def salvar(db):
    json.dump(db, open(ARQ, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def atribuir(jobs):
    """Devolve {url: codigo}, criando codigo novo so para URL nunca vista."""
    db = carregar()
    por_url, cont = db["por_url"], db["contador"]
    usados = set(por_url.values())
    # ordem estavel: empresa, depois URL — para que uma execucao repetida sem
    # mudanca nenhuma produza exatamente os mesmos codigos.
    for j in sorted(jobs, key=lambda x: ((x.get("empresa") or x.get("company_slug") or ""),
                                         x.get("url") or "")):
        url = j.get("url")
        if not url or url in por_url:
            continue
        pre = prefixo(j.get("empresa") or j.get("company_slug"))
        n = cont.get(pre, 0) + 1
        cod = f"{pre}-{n:02d}"
        while cod in usados:                 # colisao entre empresas de prefixo igual
            n += 1
            cod = f"{pre}-{n:02d}"
        cont[pre] = n
        por_url[url] = cod
        usados.add(cod)
    salvar(db)
    return por_url


if __name__ == "__main__":
    jobs = json.load(open(os.path.join(AQUI, "painel_input.json"), encoding="utf-8"))
    m = atribuir(jobs)
    print(f"{len(m)} códigos no registro")
    from collections import Counter
    c = Counter(v.rsplit("-", 1)[0] for v in m.values())
    for k, n in c.most_common(12):
        print(f"  {k:<10} {n:>4}")

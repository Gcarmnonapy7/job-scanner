#!/usr/bin/env python3
"""
Descoberta de empresas — o que impede a lista de virar estática.

Dado um NOME de empresa, deriva slugs plausíveis e sonda os ATS conhecidos.
Quem responder com vagas entra em empresas.json automaticamente.

Fontes de nomes novos, em ordem de qualidade:
  1. Registro público de sponsors reconhecidos do IND (Holanda, ~12 mil, mensal).
     Só quem está lá pode patrocinar HSM — é filtro duro E fonte de descoberta.
     https://ind.nl/en/public-register-recognised-sponsors/public-register-regular-labour-and-highly-skilled-migrants
  2. Agregadores com API pública (Arbeitnow etc.) — dão nome de empresa contratando com visto.
  3. Empresas que o candidato indicar.

Uso:
    python3 discover_companies.py nomes "SumUp" "Adyen" "Mollie"
    python3 discover_companies.py arquivo candidatos.txt
"""
import json, re, sys, os, time
import ats as A

ARQ = os.path.join(os.path.dirname(__file__), "empresas.json")

SUFIXOS = ["b.v.", "bv", "n.v.", "nv", "gmbh", "ltd", "limited", "inc", "inc.",
           "s.a.", "sa", "ag", "oy", "ab", "aps", "as", "sp. z o.o.", "srl",
           "holding", "group", "technologies", "technology", "international"]


def slugs(nome):
    """Gera candidatos de slug a partir do nome comercial."""
    n = nome.lower().strip()
    for s in SUFIXOS:
        n = re.sub(rf"\b{re.escape(s)}\b", " ", n)
    n = re.sub(r"[^\w\s-]", " ", n).strip()
    partes = n.split()
    if not partes:
        return []
    out = ["".join(partes), "-".join(partes)]
    if len(partes) > 1:
        out.append(partes[0])            # primeira palavra isolada
    return list(dict.fromkeys(out))[:3]  # no máximo 3 tentativas por empresa


# --- Bug 16: slug plausivel != empresa certa -------------------------------
# `slugs()` chuta candidatos a partir do nome, e a sondagem aceita QUALQUER board
# que responda. Nao havia nenhuma evidencia de que o board pertence a empresa
# pedida. Resultado real do ciclo 3: "Ramp Network" (cripto, PL/UK) trouxe o board
# da Ramp (fintech de Nova York); "Aleph Alpha" (LLM alema) trouxe o da Aleph
# (representante de venda de midia); "Blue Billywig" trouxe "blue"; "Lovable"
# (Estocolmo) trouxe um varejista italiano com 61 vagas de loja; "Ready Player Me"
# trouxe uma fabrica com FabLab em San Carlos. Dez empresas erradas entraram no
# registro PERMANENTE — e empresa errada no registro nunca mais e sondada de novo,
# porque `ja_visto()` passa a bloquear o nome certo.
#
# O que da para checar automaticamente: nome de DUAS OU MAIS palavras tem de
# aparecer como FRASE no texto do proprio board. "ramp network" nao aparece no
# board da Ramp; "modal labs" aparece no da Modal. Nome de uma palavra so
# (Axiom, Insider, Warp, Cube) e ambiguo por natureza e NAO tem checagem possivel
# — para esses, guardamos a evidencia (host + amostra de vagas) no registro e
# imprimimos em bloco separado para conferencia humana.
def evidencia(vagas):
    """Host do board e amostra de vagas — o que permite conferir de olho."""
    hosts = {}
    for v in vagas[:20]:
        m = re.match(r"https?://([^/]+)", v.get("url") or "")
        if m:
            hosts[m.group(1)] = hosts.get(m.group(1), 0) + 1
    host = max(hosts, key=hosts.get) if hosts else ""
    amostra = [f"{v.get('title')} @ {v.get('location')}" for v in vagas[:3]]
    return {"host": host, "amostra": amostra}


def nome_confere(nome, vagas):
    """True se o nome completo aparece no texto do board. None se indecidivel."""
    n = re.sub(r"[^\w\s.]", " ", nome.lower())
    n = re.sub(r"\s+", " ", n).strip()
    if len(n.split()) < 2 and "." not in n:
        return None                      # nome de uma palavra: nao da para decidir
    texto = " ".join(
        f"{v.get('title','')} {v.get('body','')}" for v in vagas[:20]).lower()
    texto = re.sub(r"[^\w\s.]", " ", texto)
    texto = re.sub(r"\s+", " ", texto)
    return n in texto or n.replace(" ", "") in texto.replace(" ", "")


def uma_palavra_confere(nome, vagas):
    """Bug 26 — evidencia para nome de UMA palavra: host proprio ou mencao em 90%+."""
    n = re.sub(r"[^a-z0-9]", "", nome.lower())
    if not n:
        return False
    host = re.sub(r"[^a-z0-9]", "", evidencia(vagas)["host"].lower())
    if n in host:
        return True                      # board em dominio proprio
    amostra = vagas[:30]
    if len(amostra) < 10:
        return False                     # amostra pequena demais para decidir
    hits = sum(1 for v in amostra
               if n in re.sub(r"[^a-z0-9]", "",
                              f"{v.get('title','')} {v.get('body','')}".lower()))
    return hits / len(amostra) >= 0.9



def carregar():
    if os.path.exists(ARQ):
        db = json.load(open(ARQ, encoding="utf-8"))
    else:
        db = {"empresas": [], "descartadas": [], "_meta": {}}
    db.setdefault("a_confirmar", [])
    return db


def salvar(db):
    json.dump(db, open(ARQ, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


def ja_visto(db, nome):
    n = nome.lower()
    return (any(e["nome"].lower() == n for e in db["empresas"])
            or any(e["nome"].lower() == n for e in db.get("a_confirmar", []))
            or n in {d.lower() for d in db["descartadas"]})


def descobrir(nomes, pausa=0.4):
    """Sonda cada nome. Retorna (novas, falhas)."""
    db = carregar()
    novas, falhas, a_confirmar = [], [], []
    for nome in nomes:
        if ja_visto(db, nome):
            continue
        achou = False
        for slug in slugs(nome):
            for provedor in A.PROVIDERS:
                try:
                    vagas = A.fetch(provedor, slug)
                except Exception:
                    continue
                finally:
                    time.sleep(pausa)
                if len(vagas) >= 3:          # <3 costuma ser conta de demonstração
                    conf = nome_confere(nome, vagas)
                    reg = {"nome": nome, "ats": provedor, "slug": slug,
                           "vagas_na_descoberta": len(vagas),
                           "evidencia": evidencia(vagas),
                           "nome_confere": conf}
                    # Bug 26 — a valvula de escape do Bug 16 era ela mesma o buraco.
                    # O Bug 16 mandava para `a_confirmar` quem nao conferia, MAS abria
                    # excecao para nome de uma palavra com slug identico, sob o argumento
                    # de que "nao ha o que conferir". O ciclo 6 entrou com duas empresas
                    # erradas por essa porta: "Warren" (fintech brasileira) trouxe um board
                    # em Ghent, na Belgica, com 15 vagas hibridas; "Buk" (SaaS de RH
                    # chileno) trouxe uma empresa alema em Lauben, com anuncio em alemao.
                    # Registro errado bloqueia para sempre o nome certo, porque `ja_visto()`
                    # passa a barra-lo — o erro e permanente e silencioso.
                    #
                    # Existem DUAS evidencias automaticas para nome de uma palavra:
                    #   1. HOST proprio (www.yotpo.com, www.salsify.com) prova a empresa.
                    #      Dominio do ATS (jobs.ashbyhq.com) nao prova nada.
                    #   2. FREQUENCIA da mencao. Presenca do nome uma vez nao serve —
                    #      "warren" aparece no texto da empresa belga tambem. Mas o nome do
                    #      EMPREGADOR aparece em quase todo anuncio dele: QuintoAndar 100%,
                    #      VTEX 100%, Mixpanel 100%, Nubank 90%, EBANX 93%. Warren fica em
                    #      73% e Buk em 0%. O corte em 90% separa os dois grupos, e exige
                    #      amostra de 10+ anuncios para nao decidir no ruido.
                    #
                    # Custo de errar para cada lado: entrada errada no registro e permanente
                    # e silenciosa; entrada em `a_confirmar` e uma linha para conferir de
                    # olho. A assimetria decide o corte.
                    if conf is True or (conf is None and uma_palavra_confere(nome, vagas)):
                        db["empresas"].append(reg)
                        novas.append(reg)
                    else:
                        db["a_confirmar"].append(reg)
                        a_confirmar.append(reg)
                    achou = True
                    break
            if achou:
                break
        if not achou:
            db["descartadas"].append(nome)
            falhas.append(nome)
    db["_meta"]["total"] = len(db["empresas"])
    salvar(db)
    return novas, falhas, a_confirmar


if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else "help"
    if modo == "nomes":
        nomes = sys.argv[2:]
    elif modo == "arquivo":
        nomes = [l.strip() for l in open(sys.argv[2], encoding="utf-8") if l.strip()]
    else:
        print(__doc__); sys.exit(0)
    novas, falhas, duvidosas = descobrir(nomes)
    for n in novas:
        print(f"+ {n['nome']:<26} {n['ats']:<14} {n['slug']:<20} {n['vagas_na_descoberta']:>4} vagas")
    if duvidosas:
        print("\n?? CONFIRMAR — o board respondeu mas nao prova ser a empresa certa:")
        for n in duvidosas:
            print(f"?  {n['nome']:<26} {n['ats']}/{n['slug']:<18} {n['evidencia']['host']}")
            for a in n["evidencia"]["amostra"]:
                print(f"     · {a}")
    print(f"\n{len(novas)} novas, {len(duvidosas)} a confirmar, "
          f"{len(falhas)} sem ATS conhecido")

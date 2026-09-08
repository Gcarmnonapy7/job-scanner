#!/usr/bin/env python3
"""Regressao do Bug 21 — o passo que o ciclo 6 nao chegou a rodar.

Tres perguntas, nesta ordem de gravidade:
  1. Alguma das PRIORIDADE 1 confirmadas CAIU do funil? (falso negativo = perda real)
  2. O gabarito manual continua entrando? (10 casos julgados a mao)
  3. Quanto o funil INCHOU? (falso positivo custa leitura, nao vaga)
"""
import json, sys
import match as M

painel = json.load(open("painel_input.json"))
p1 = [j for j in painel if (j.get("triagem") or {}).get("_veredito") == "PRIORIDADE 1"]
p2 = [j for j in painel if (j.get("triagem") or {}).get("_veredito") == "PRIORIDADE 2"]

def passa(j):
    s = M.score(j)
    if not s:
        return None, None
    return (s["score"] >= 45 or M.geografia_dominante(s)), s

print("=" * 74)
print("1. PRIORIDADE 1 e 2 confirmadas — nenhuma pode cair")
print("=" * 74)
caiu = []
for nome, grupo in (("P1", p1), ("P2", p2)):
    perdidas = []
    for j in grupo:
        ok, s = passa(j)
        if ok is None:
            perdidas.append((j, "score() devolveu None"))
        elif not ok:
            perdidas.append((j, f"score {s['score']}, geografia_dominante False"))
    print(f"  {nome}: {len(grupo)-len(perdidas)}/{len(grupo)} sobrevivem")
    for j, porque in perdidas:
        emp = j.get("empresa") or j.get("company_slug")
        print(f"    CAIU  {emp} | {j['title']} | loc={j.get('location')!r} | {porque}")
    caiu += perdidas

print()
print("=" * 74)
print("2. Gabarito manual — 10 casos julgados a mao")
print("=" * 74)
# O gabarito e padrao-ouro da TRIAGEM (estagio 2), nao do filtro (estagio 1). Metade
# dos casos foi julgada como DESCARTE — "falso positivo puro de vocabulario", nas
# palavras da propria nota. Entao a assercao correta para o match.py e assimetrica:
#   product_dev  -> TEM de entrar no funil (falso negativo custa uma vaga)
#   nao product_dev -> se o filtro rejeita, e um GANHO, nao uma falha
gab = json.load(open("gabarito.json"))["casos"]
jobs_gab = json.load(open("gabarito_jobs.json"))
falhas_gab, ganhos, ausentes = [], [], []
for c in gab:
    j = next((x for x in jobs_gab
              if x.get("title") == c["vaga"] and (x.get("company_slug") or "") == c["empresa"]), None)
    if not j:
        ausentes.append(c)
        continue
    ok, s_ = passa(j)
    deve_entrar = c.get("is_product_engineering") is True
    antes, agora = c.get("score_regex"), (s_["score"] if s_ else None)
    d = f"{antes} -> {agora}" if agora is not None else f"{antes} -> rejeitada"
    if deve_entrar and not ok:
        falhas_gab.append(c)
        print(f"    FALHA {c['empresa']:<13} {c['vaga'][:44]:<44} {d}  <- product_dev fora do funil")
    elif deve_entrar:
        print(f"    ok    {c['empresa']:<13} {c['vaga'][:44]:<44} {d}")
    elif not ok:
        ganhos.append(c)
        print(f"    GANHO {c['empresa']:<13} {c['vaga'][:44]:<44} {d}  <- descarte julgado, agora filtrado")
    else:
        print(f"    passa {c['empresa']:<13} {c['vaga'][:44]:<44} {d}  (descarte julgado; a triagem resolve)")
for c in ausentes:
    print(f"    ?     {c['empresa']:<13} {c['vaga'][:44]:<44} nao esta em gabarito_jobs.json")
print(f"  {len(gab)-len(ausentes)}/{len(gab)} localizados · "
      f"{len(falhas_gab)} falha(s) · {len(ganhos)} ganho(s) · {len(ausentes)} ausente(s) na fixture")

print()
print("=" * 74)
print("3. Tamanho do funil — quanto o Bug 21 deixa entrar a mais")
print("=" * 74)
import os
acervo = "c6_acervo_resto.json"
if os.path.exists(acervo):
    jobs = json.load(open(acervo))
    ant = nov = 0
    so_geo = []
    for j in jobs:
        s = M.score(j)
        if not s:
            continue
        a = s["score"] >= 45
        g = M.geografia_dominante(s)
        ant += a
        nov += (a or g)
        if g and not a:
            so_geo.append(s)
    print(f"  amostra: {len(jobs)} vagas do acervo nao lidas")
    print(f"  corte >=45 sozinho ......... {ant}")
    print(f"  corte + geografia_dominante  {nov}  (+{nov-ant})")
    print(f"  entram SO pela geografia ... {len(so_geo)}")
    from collections import Counter
    c = Counter((s.get("location") or "").strip() for s in so_geo)
    print("  locations mais comuns entre os que entram so pela geografia:")
    for loc, n in c.most_common(12):
        print(f"     {n:>4}  {loc!r}")

print()
ruim = caiu or falhas_gab
print("VEREDITO:", "REPROVOU" if ruim else
      "APROVADO — nenhuma P1/P2 caiu, nenhum product_dev do gabarito ficou fora")
sys.exit(1 if ruim else 0)

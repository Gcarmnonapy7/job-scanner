#!/usr/bin/env python3
"""Reavaliacao do acervo depois das correcoes 1 a 7 da auditoria manual.

NAO relê os anuncios com um modelo: reaproveita a leitura ja feita (as citacoes,
a moeda, os anos, a senioridade) e acrescenta os eixos que faltavam, todos
extraiveis do corpo de forma deterministica:

    _especialidade especialidade declarada no titulo      (correcao 2)
    _stack_falta   linguagem/plataforma primaria ausente (correcao 2)
    _stack_sec     infra exigida que ele nao operou      (correcao 2)
    _stack_tem     stack exigido que ele tem          (correcao 5)
    _dominio_match adtech/monetizacao no anuncio      (correcao 5)
    _llm_pedido    a vaga pede uso de LLM             (correcao 5)
    prerequisito_dominio  exigencia nao-tecnica       (correcao 3)
    _herdado_da_empresa   elegibilidade veio de outro anuncio (correcao 7)

Depois recalcula elegibilidade (agora com duas rotas), encaixe (agora com peso
eliminatorio) e veredito.

A REGRESSAO AQUI TEM DE REPROVAR DE PROPOSITO. Parte das 55 PRIORIDADE 1 atuais
precisa cair. A pergunta certa nao e "nenhuma caiu?" e sim "as que cairam sao as
mobile, as de Kotlin e a de contabilidade?".
"""
import json, os, sys
from collections import Counter
import triagem as T

AQUI = os.path.dirname(os.path.abspath(__file__))


def anotar(jobs):
    """Preenche os eixos novos e reaplica os fatos de empresa com citacao boa."""
    fatos = T.fatos_empresa(jobs)
    n_pre = n_falta = n_bonus = n_her = 0
    for j in jobs:
        t = j.get("triagem")
        if not t:
            continue
        corpo = j.get("body") or ""
        falta, sec, tem = T.analisar_stack(corpo)
        b = T.analisar_bonus(corpo)
        t["_stack_falta"], t["_stack_sec"], t["_stack_tem"] = falta, sec, tem
        t["_dominio_match"], t["_llm_pedido"] = b["dominio"], b["llm"]
        t["_especialidade"] = T.especialidade_fora(j.get("title"))
        rot, cit = T.prerequisito_dominio(corpo)
        t["prerequisito_dominio"], t["prerequisito_quote"] = rot, cit
        # correcao 6+7: refaz a heranca com a citacao recortada em limite de frase
        antes = t.get("hires_from_brazil")
        t2 = T.aplicar_fatos(t, j.get("company_slug"), fatos)
        t["_herdado_da_empresa"] = bool(t2.get("_herdado_da_empresa")) or (
            antes != "yes" and t2.get("hires_from_brazil") == "yes")
        n_pre += bool(rot); n_falta += bool(falta); n_bonus += bool(tem or b["dominio"] or b["llm"])
        n_her += bool(t.get("_herdado_da_empresa"))
    return {"prereq": n_pre, "stack_falta": n_falta, "com_bonus": n_bonus, "herdado": n_her}


def recalcular(jobs):
    for j in jobs:
        t = j.get("triagem")
        if not t:
            continue
        t["_veredito"], t["_porque"] = T.veredito(t)


if __name__ == "__main__":
    jobs = json.load(open(os.path.join(AQUI, "painel_input.json"), encoding="utf-8"))
    antes = {j["url"]: dict(j["triagem"]) for j in jobs if j.get("triagem")}

    est = anotar(jobs)
    recalcular(jobs)

    print("ANOTACAO")
    for k, v in est.items():
        print(f"  {v:>5}  {k}")

    dep = {j["url"]: j["triagem"] for j in jobs if j.get("triagem")}
    mud = [(antes[u]["_veredito"], dep[u]["_veredito"], u) for u in dep
           if antes[u].get("_veredito") != dep[u].get("_veredito")]
    print(f"\nVEREDITOS QUE MUDARAM: {len(mud)} de {len(dep)}")
    for (a, b), n in Counter((a, b) for a, b, _ in mud).most_common():
        print(f"  {n:>4}  {a} -> {b}")

    c = Counter(t["_veredito"] for t in dep.values())
    print("\nDISTRIBUICAO NOVA")
    for k in ["PRIORIDADE 1", "PRIORIDADE 2", "AVALIAR", "BAIXA", "ARQUIVADA", "DESCARTAR"]:
        print(f"  {c.get(k,0):>5}  {k}")
    rot = Counter(t.get("_elegibilidade") for t in dep.values())
    print("\nROTAS")
    for k, v in rot.most_common():
        print(f"  {v:>5}  {k}")

    # grava
    json.dump(jobs, open(os.path.join(AQUI, "painel_input.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    cache = json.load(open(T.CACHE, encoding="utf-8"))
    for j in jobs:
        if j.get("triagem"):
            cache[T.chave(j)] = j["triagem"]
    json.dump(cache, open(T.CACHE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("\npainel_input.json e triagem_cache.json atualizados")

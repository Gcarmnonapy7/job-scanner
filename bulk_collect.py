#!/usr/bin/env python3
"""Baixa as vagas de todas as empresas do registro.

    python3 bulk_collect.py                 # todas
    python3 bulk_collect.py --desde 460     # so as adicionadas a partir do indice 460
    python3 bulk_collect.py --saida hoje.json

Buscar e barato: centenas de boards saem em cerca de um minuto com 6 threads. O
custo do projeto nao esta aqui — esta em quantos anuncios um modelo depois le.
Por isso vale baixar tudo e filtrar depois, nunca o contrario.
"""
import argparse, json, os, sys
from concurrent.futures import ThreadPoolExecutor
import ats as A

AQUI = os.path.dirname(os.path.abspath(__file__))
REGISTRO = os.path.join(AQUI, "empresas.json")


def puxar(e):
    try:
        vagas = A.fetch(e["ats"], e["slug"])
    except Exception as ex:
        print(f"  ! {e['nome']}: {type(ex).__name__}", file=sys.stderr)
        return []
    for v in vagas:
        v["empresa"] = e["nome"]
    print(f"  {e['nome']:<28} {len(vagas):>4}", file=sys.stderr)
    return vagas


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", type=int, default=0, help="indice inicial em empresas.json")
    ap.add_argument("--saida", default="coleta.json")
    ap.add_argument("--threads", type=int, default=6)
    a = ap.parse_args()

    if not os.path.exists(REGISTRO):
        raise SystemExit("empresas.json nao existe — rode discover_companies.py primeiro.")
    alvo = json.load(open(REGISTRO, encoding="utf-8"))["empresas"][a.desde:]
    print(f"{len(alvo)} empresas", file=sys.stderr)

    todas = []
    with ThreadPoolExecutor(max_workers=a.threads) as ex:
        for r in ex.map(puxar, alvo):
            todas.extend(r)

    # dedup por URL: a mesma vaga aparece em mais de um board com frequencia
    visto, unicas = set(), []
    for j in todas:
        u = j.get("url")
        if u and u not in visto:
            visto.add(u); unicas.append(j)

    json.dump(unicas, open(os.path.join(AQUI, a.saida), "w", encoding="utf-8"),
              ensure_ascii=False, default=str)
    print(f"\n{len(unicas)} vagas unicas ({len(todas)-len(unicas)} repetidas) -> {a.saida}",
          file=sys.stderr)

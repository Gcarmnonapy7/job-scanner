#!/usr/bin/env python3
"""Carrega o perfil — o único lugar com dados de uma pessoa.

Todo o resto do projeto é genérico. Se você está lendo isto para adaptar ao seu
caso, `profile.json` é o único arquivo que precisa mexer.

    cp profile.example.json profile.json   # e preencha
"""
import json, os, re, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
ARQ = os.path.join(AQUI, "profile.json")
EXEMPLO = os.path.join(AQUI, "profile.example.json")


def _carregar():
    if os.path.exists(ARQ):
        return json.load(open(ARQ, encoding="utf-8"))
    print("aviso: profile.json não existe; usando profile.example.json.\n"
          "       copie e preencha antes de confiar em qualquer resultado.",
          file=sys.stderr)
    return json.load(open(EXEMPLO, encoding="utf-8"))


P = _carregar()


def _regexes(d):
    """{nome: padrao} ignorando as chaves de documentação que começam com _."""
    return {k: v for k, v in (d or {}).items() if not k.startswith("_")}


IDENTIDADE = P.get("identidade", {})
CARREIRA = P.get("carreira", {})
PRIORIDADE = P.get("prioridade", {})

ANOS = float(CARREIRA.get("anos_de_experiencia") or 2)
MOEDAS_OK = set(PRIORIDADE.get("moedas_aceitas") or ["USD", "EUR", "GBP"])
MOEDA_LOCAL = PRIORIDADE.get("moeda_local_arquiva") or "a moeda local"

STACK_TEM = _regexes((P.get("stack") or {}).get("tem"))
STACK_ELIMINATORIO = _regexes((P.get("stack") or {}).get("nao_tem_eliminatorio"))
STACK_SECUNDARIO = _regexes((P.get("stack") or {}).get("nao_tem_secundario"))
ESPECIALIDADES_FORA = _regexes(P.get("especialidades_fora"))

_dom = P.get("dominio") or {}
DOMINIO_RE = re.compile(_dom.get("regex") or r"(?!x)x", re.I)
DOMINIO_ROTULO = _dom.get("rotulo") or "seu domínio"

_llm = P.get("llm") or {}
USA_LLM = bool(_llm.get("usa"))
LLM_COMMITS = int(_llm.get("commits_assinados") or 0)

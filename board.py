#!/usr/bin/env python3
"""Board vivo — itens 1 a 4 do plano.

Gera `board.html`: uma pagina que se republica sozinha para guardar o que o
o candidato marcar. O ponto central do desenho e a SEPARACAO entre dois blocos:

    VAGAS   — meu. Regerado toda semana a partir de painel_input.json.
    ESTADO  — dele. Selecao, situacao, datas, notas e respostas, chaveado pelo
              identificador estavel (board_ids.py).

Sem essa separacao, a primeira republicacao minha apagaria o trabalho dele em
silencio — que e exatamente como este projeto ja errou seis vezes. Por isso a
regeracao SEMPRE funde o estado existente antes de escrever.

Uso:
    python3 board.py                      # gera, fundindo estado.json se existir
    python3 board.py --estado exportado.json
    python3 board.py --extrair board_publicado.html > estado.json

TRUQUE DE AUTORREPRODUCAO. A pagina precisa conseguir se reescrever inteira para
publicar uma versao nova, e a regra do runtime e nao serializar o DOM vivo. Entao
ela carrega uma copia de si mesma — o template com os marcadores intactos — em
base64 dentro de `<script id="shell">`. Para publicar, decodifica, troca os
marcadores pelos dados atuais e publica. Ponto fixo: o documento gerado por essa
troca e identico ao original, menos o ESTADO.
"""
import argparse, base64, datetime as dt, glob, gzip, json, os, re, sys
import board_ids

AQUI = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(AQUI, "board_tpl.html")
SAIDA = os.path.join(AQUI, "board.html")
ESTADO = os.path.join(AQUI, "estado.json")


def gz64(texto):
    return base64.b64encode(gzip.compress(texto.encode("utf-8"), 9)).decode()


def b64(texto):
    return base64.b64encode(texto.encode("utf-8")).decode()


def data(v):
    """`posted` vem como ISO na maioria dos ATS e como epoch-ms em alguns."""
    if isinstance(v, (int, float)):
        try:
            return dt.datetime.utcfromtimestamp(v / 1000).strftime("%Y-%m-%d")
        except Exception:
            return ""
    return (v or "")[:10]


def compacta(j, codigo):
    """So o que o board usa. O corpo do anuncio fica de fora — sao 130 MB."""
    t = j.get("triagem") or {}
    return {
        "id": codigo,
        "t": j.get("title"), "e": j.get("empresa") or j.get("company_slug"),
        "l": j.get("location"), "u": j.get("url"), "d": data(j.get("posted")),
        "s": j.get("score"), "v": t.get("_veredito"),
        "el": t.get("_elegibilidade"), "en": t.get("_encaixe"),
        "ol": t.get("one_line"), "cur": t.get("currency"),
        "sen": t.get("real_seniority"), "rt": t.get("role_type"),
        "yr": t.get("years_required"), "lq": t.get("location_quote"),
        "vq": t.get("visa_quote"), "bq": t.get("blocker_quote"),
        "mo": j.get("motivos") or [], "al": j.get("alertas") or [],
        "na": t.get("_nota_arquivo"),
        # correcoes 2, 3, 5 e 7 da auditoria: o board mostra o que custa tempo dele
        "sf": t.get("_stack_falta") or [], "ss": t.get("_stack_sec") or [],
        "esp": t.get("_especialidade"), "pq": t.get("prerequisito_quote") or t.get("prerequisito_dominio"),
        "bo": t.get("_bonus") or [], "her": bool(t.get("_herdado_da_empresa")),
    }


def dossies(codigos):
    """Item 5 — os dossies viajam DENTRO da pagina.

    Cada pasta de `dossies/` guarda o `.url` da vaga, e o `ids.json` traduz URL em
    codigo. Assim o dossie fica preso ao mesmo identificador de tudo o mais, e nao
    ao nome da pasta, que muda quando a vaga muda de titulo.
    """
    mapa = {}
    for d in sorted(glob.glob(os.path.join(AQUI, "dossies", "*", ""))):
        marca = os.path.join(d, ".url")
        url = open(marca, encoding="utf-8").read().strip() if os.path.exists(marca) else ""
        cod = codigos.get(url)
        if not cod:
            continue
        ent = {}
        for chave, arq in (("respostas", "respostas.md"), ("carta", "carta.md"), ("vaga", "vaga.md")):
            f = os.path.join(d, arq)
            if os.path.exists(f):
                ent[chave] = open(f, encoding="utf-8").read()
        pdfs = sorted(glob.glob(os.path.join(d, "*.pdf")))
        if pdfs:
            ent["cv_nome"] = os.path.basename(pdfs[0])
            ent["cv"] = base64.b64encode(open(pdfs[0], "rb").read()).decode()
        if ent:
            mapa[cod] = ent
    return mapa


def banco_experiencia():
    """So as secoes que a composicao de rascunho usa — e em ingles onde importa."""
    ex = json.load(open(os.path.join(AQUI, "experiencia.json"), encoding="utf-8"))
    g = (ex.get("git") or {}).get("resumo") or {}
    return {
        "perfil": ex.get("perfil"),
        "tp": (ex.get("talking_points") or {}).get("pontos") or [],
        "conquistas": ex.get("conquistas") or [],
        "stack_real": ex.get("stack_real"),
        "dominios": ex.get("dominios"),
        "git_resumo": {"commits": g.get("commits"), "prs": g.get("prs_merged"),
                       "repos": g.get("repos_com_contribuicao")},
    }



def checar_ids(doc):
    """Bug 28: id duplicado faz getElementById devolver o elemento errado, e o
    sintoma (TypeError: Failed to fetch, ao descomprimir texto que nao e gzip)
    nao aponta para nada. Barato de checar, caro de descobrir."""
    from collections import Counter
    dup = {k: v for k, v in Counter(re.findall(r'\bid="([^"]+)"', doc)).items() if v > 1}
    if dup:
        raise SystemExit(f"id duplicado no template: {dup}")

# --- item 2: a fusao -------------------------------------------------------
MARCA = re.compile(r'<script id="estado" type="text/plain">([^<]*)</script>')


def extrair_estado(caminho_html):
    """Le o ESTADO de dentro de um board ja publicado. E o passo 1 da rotina
    semanal: eu leio o artefato, tiro dele so o que e do candidato, e devolvo."""
    m = MARCA.search(open(caminho_html, encoding="utf-8").read())
    if not m or not m.group(1).strip():
        return {}
    return json.loads(base64.b64decode(m.group(1).strip()).decode("utf-8"))


def tem_conteudo(v):
    """Registro sem informacao nenhuma nao merece viajar dentro do documento."""
    return bool(v.get("sel") or v.get("situacao", "pendente") != "pendente" or v.get("nota")
                or v.get("ver") or (v.get("resp") or {}) or (v.get("hist") or []))


def fundir(novo_por_id, estado):
    """Estado orfao NAO e descartado: uma vaga pode sair do painel numa semana
    (o anuncio caiu do board da empresa) e o candidato ter uma candidatura viva
    nela. Perder isso seria perder a candidatura."""
    estado = {k: v for k, v in estado.items() if tem_conteudo(v)}
    vivos = {k: v for k, v in estado.items() if k in novo_por_id}
    orfaos = {k: v for k, v in estado.items() if k not in novo_por_id}
    fundido = dict(vivos)
    for k, v in orfaos.items():
        v = dict(v); v["_orfao"] = True
        fundido[k] = v
    return fundido, len(orfaos)


def gerar(estado_extra=None):
    jobs = json.load(open(os.path.join(AQUI, "painel_input.json"), encoding="utf-8"))
    codigos = board_ids.atribuir(jobs)

    recs = []
    for j in jobs:
        c = codigos.get(j.get("url"))
        if c:
            recs.append(compacta(j, c))

    estado = {}
    if os.path.exists(ESTADO):
        estado.update(json.load(open(ESTADO, encoding="utf-8")).get("estado", {}))
    if estado_extra:
        d = json.load(open(estado_extra, encoding="utf-8"))
        estado.update(d.get("estado", d))
    por_id = {r["id"] for r in recs}
    estado, n_orfaos = fundir(por_id, estado)

    meta = {"gerado": dt.date.today().isoformat(), "vagas": len(recs),
            "empresas": len({r["e"] for r in recs})}

    tpl = open(TPL, encoding="utf-8").read()
    # A ordem importa: cada marcador aparece DUAS vezes no template — uma como
    # marcador de verdade, nos <script> de dados, e outra dentro do codigo JS que
    # faz a mesma troca em tempo de execucao. Os blocos de dados vem antes, entao
    # trocar so a PRIMEIRA ocorrencia acerta os dois lados.
    doc = tpl
    doc = doc.replace("__SHELL__", b64(tpl), 1)
    doc = doc.replace("__VAGAS__", gz64(json.dumps(recs, ensure_ascii=False, separators=(",", ":"))), 1)
    doc = doc.replace("__EXP__", gz64(json.dumps(banco_experiencia(), ensure_ascii=False, separators=(",", ":"))), 1)
    doc = doc.replace("__DOSSIES__", gz64(json.dumps(dossies(codigos), ensure_ascii=False, separators=(",", ":"))), 1)
    doc = doc.replace("__META__", b64(json.dumps(meta, ensure_ascii=False)), 1)
    doc = doc.replace("__ESTADO__", b64(json.dumps(estado, ensure_ascii=False)) if estado else "", 1)

    checar_ids(doc)
    open(SAIDA, "w", encoding="utf-8").write(doc)
    json.dump({"_meta": meta, "estado": estado}, open(ESTADO, "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return recs, estado, n_orfaos, len(doc), len(dossies(codigos))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--estado", help="estado.json exportado do board para fundir")
    ap.add_argument("--extrair", help="le o ESTADO de dentro de um board.html publicado")
    a = ap.parse_args()
    if a.extrair:
        json.dump({"estado": extrair_estado(a.extrair)}, sys.stdout, ensure_ascii=False, indent=1)
        sys.exit(0)
    recs, estado, orfaos, tam, n_dos = gerar(a.estado)
    from collections import Counter
    c = Counter(r["v"] for r in recs)
    print(f"board.html  {tam/1024:>6.0f} KB  ·  {len(recs)} vagas  ·  "
          f"{len({r['e'] for r in recs})} empresas  ·  {n_dos} dossiês embutidos")
    for k in ["PRIORIDADE 1", "PRIORIDADE 2", "AVALIAR", "BAIXA", "ARQUIVADA", "DESCARTAR"]:
        print(f"   {c.get(k,0):>4}  {k}")
    marcadas = sum(1 for v in estado.values() if v.get("sel"))
    andamento = sum(1 for v in estado.values() if v.get("situacao", "pendente") != "pendente")
    print(f"\nestado preservado: {len(estado)} vagas  ·  {marcadas} selecionadas  ·  "
          f"{andamento} em andamento  ·  {orfaos} órfãs mantidas")

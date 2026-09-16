#!/usr/bin/env python3
"""
Dossiê de candidatura — tudo pronto menos o botão de enviar.

Para cada vaga PRIORIDADE 1 ou 2, monta uma pasta com:
  - respostas.md     campos de formulário já preenchidos pelo banco, com o que é
                     incerto marcado em ⚠ para o candidato preencher
  - carta.md         cover letter fundamentada nos talking_points daquela vaga
  - cv.html/pdf      currículo com as bullets reordenadas para a vaga
  - vaga.md          o anúncio limpo, para consulta sem reabrir o site

POR QUE NÃO HÁ ENVIO AUTOMÁTICO
Formulário de candidatura contém declarações com peso legal — autorização de
trabalho, necessidade de patrocínio, status migratório. Resposta automática errada
nesses campos não é bug, é declaração falsa em nome dele, e pode contaminar um
processo de visto depois. Some-se que ATS detecta submissão automatizada e que
passar por CAPTCHA é violação de termos. O gargalo dele é precisão, não volume:
o funil tem ~5 vagas PRIORIDADE 1, não 500.

A RESPOSTA MUDA CONFORME A ROTA
"Você precisa de patrocínio?" é NÃO para contrato remoto do Brasil e SIM para
realocação europeia. Por isso `respostas_padrao.json` é chaveado por rota e o
dossiê escolhe a rota a partir do veredito da triagem.
"""
import hashlib, json, os, re, sys, unicodedata

AQUI = os.path.dirname(os.path.abspath(__file__))
BANCO = os.path.join(AQUI, "respostas_padrao.json")


def slug(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def rota_da_vaga(t):
    """Remoto ou visto — decide qual conjunto de respostas usar."""
    if t.get("hires_from_brazil") == "yes":
        return "remoto"
    if t.get("visa_sponsorship") == "yes":
        return "visto"
    return "remoto" if t.get("_elegibilidade") == "VIAVEL" else "visto"


PAIS_POR_LOCAL = {
    "netherlands":"Holanda","amsterdam":"Holanda","utrecht":"Holanda",
    "germany":"Alemanha","berlin":"Alemanha","munich":"Alemanha","cologne":"Alemanha","hamburg":"Alemanha",
    "spain":"Espanha","barcelona":"Espanha","madrid":"Espanha","valencia":"Espanha",
    "ireland":"Irlanda","dublin":"Irlanda",
    "poland":"Polônia","warsaw":"Polônia","warszawa":"Polônia","krakow":"Polônia","wroclaw":"Polônia",
    "portugal":"Portugal","lisbon":"Portugal","lisboa":"Portugal","porto":"Portugal",
    "bulgaria":"Bulgária","sofia":"Bulgária",
}


def faixa_salarial(job, rota, banco):
    """Escolhe a faixa pelo PAÍS da vaga; se for remoto, usa a faixa em USD."""
    p = banco["profissional"]["pretensao_salarial"]
    loc = (job.get("location") or "").lower()
    pais = next((v for k, v in PAIS_POR_LOCAL.items() if k in loc), None)
    if rota == "remoto" and not pais:
        pais = "remoto_USD"
    d = p["por_rota"].get(pais)
    if not d:
        return ("- ⚠ **Pretensão salarial:** _PREENCHER — país não mapeado_\n"
                f"  > {p['_regra_de_ouro']}")
    linhas = [f"- **Pretensão salarial:** {d['pedir']}  _(sugestão minha — confirme)_",
              f"  > Piso legal desta rota: {d['limiar_legal']}"]
    if d.get("nota"):
        linhas.append(f"  > {d['nota']}")
    linhas.append(f"  > {p['como_responder']}")
    return "\n".join(linhas)


def _linha(rotulo, campo, rota=None):
    """Formata um campo do banco, marcando o que exige a mão do candidato."""
    if not isinstance(campo, dict):
        return f"- **{rotulo}:** {campo}"
    if rota and rota in campo:
        campo = campo[rota]
    v, conf = campo.get("valor"), campo.get("confianca", "?")
    nota = campo.get("nota")
    if campo.get("preencher_voce") or v is None:
        s = f"- ⚠ **{rotulo}:** _PREENCHER — {v or 'sem valor no banco'}_"
    else:
        s = f"- **{rotulo}:** {v}"
        if conf != "alta":
            s += f"  _(confiança {conf} — confira)_"
    if nota:
        s += f"\n  > {nota}"
    return s


def respostas_md(job, t, rota, banco):
    i, e, p, n = banco["identificacao"], banco["elegibilidade"], banco["profissional"], banco["narrativa"]
    L = [f"# Respostas de formulário — {job.get('title')} @ {job.get('company_slug')}",
         "", f"**Rota desta vaga:** `{rota}` — " +
         ("contrato remoto do Brasil, sem necessidade de visto" if rota == "remoto"
          else "realocação para a Europa com patrocínio"),
         f"**Veredito da triagem:** {t.get('_veredito')} ({t.get('_elegibilidade')} · {t.get('_encaixe')})",
         f"**Link:** {job.get('url')}", "",
         "> ⚠ marca campo que EU NÃO preenchi. São os que têm peso legal, dependem de decisão sua,",
         "> ou não têm base no banco. Não invente — confirme antes de enviar.", "",
         "## Identificação", ""]
    for r, k in [("Nome completo","nome_completo"),("E-mail","email"),("Telefone","telefone"),
                 ("Localização","localizacao_atual"),("Nacionalidade","nacionalidade"),
                 ("LinkedIn","linkedin"),("GitHub","github")]:
        L.append(_linha(r, i[k]))

    L += ["", "## Elegibilidade — atenção redobrada aqui", ""]
    for r, k in [("Autorizado a trabalhar no país da vaga","autorizado_a_trabalhar_no_pais_da_vaga"),
                 ("Precisa de patrocínio de visto","precisa_de_patrocinio_de_visto"),
                 ("Disposto a realocar","disposto_a_realocar")]:
        L.append(_linha(r, e[k], rota))
    L.append(_linha("Restrição de viagem", e["restricao_de_viagem"]))
    if t.get("visa_quote"):
        L += ["", f'**A vaga declara, textualmente:** _"{t["visa_quote"]}"_']
    if t.get("blocker_quote"):
        L += ["", f'**⚠ Restrição no anúncio:** _"{t["blocker_quote"]}"_']

    L += ["", "## Profissional", ""]
    for r, k in [("Anos de experiência","anos_de_experiencia"),("Cargo atual","cargo_atual"),
                 ("Aviso prévio","aviso_previo"),("Disponibilidade","disponibilidade_para_inicio"),
                 ("Idiomas","idiomas")]:
        L.append(_linha(r, p[k]))
    L.append(faixa_salarial(job, rota, banco))

    L += ["", "## Narrativa", "", _linha("Resumo curto", n["resumo_curto"]),
          _linha("Maior conquista", n["maior_conquista"]),
          _linha("Por que está saindo", n["por_que_esta_saindo"]),
          "", "## Demografia / EEO", "",
          f"- ⚠ **Não preenchido por decisão de projeto.** {banco['demografia_e_eeo']['_politica']}", ""]
    return "\n".join(L)


def vaga_md(job, t):
    corpo = re.sub(r"<[^>]+>", " ", job.get("body") or "")
    corpo = re.sub(r"&[a-z#0-9]+;", " ", corpo)
    corpo = re.sub(r"\s+", " ", corpo).strip()
    anos = t.get("years_required")
    linha_sen = f"- **Senioridade real:** {t.get('real_seniority')}"
    if anos:
        linha_sen += f" · o anuncio pede {anos}+ anos (ele tem 2,5)"
    return (f"# {job.get('title')} — {job.get('company_slug')}\n\n"
            f"- **Local:** {job.get('location')}\n"
            f"- **Link:** {job.get('url')}\n"
            f"- **Lido como:** {t.get('one_line','')}\n"
            f"{linha_sen}\n\n---\n\n{corpo}\n")


def _mesma_vaga(pasta, job):
    """A pasta ja existente e desta mesma vaga (reexecucao) ou de outra homonima?"""
    marca = os.path.join(pasta, ".url")
    if not os.path.exists(marca):
        return True                      # pasta de execucao antiga, sem marca: reaproveita
    return open(marca, encoding="utf-8").read().strip() == (job.get("url") or "").strip()


def montar(job, t, carta, destino):
    banco = json.load(open(BANCO, encoding="utf-8"))
    rota = rota_da_vaga(t)
    # Bug 15: empresa + titulo nao e chave unica. A Kiwi.com publica a MESMA vaga
    # "Senior Software Engineer - Flight Experience" em Praga e em Brno, e a Remote.com
    # repete "Senior DevOps Consultant (Remote Build)" em EMEA e no Canada. As duas
    # pastas colidiam e a segunda sobrescrevia a primeira EM SILENCIO — ele perdia um
    # dossie PRIORIDADE 1 sem nenhum aviso. O desempate tem de ser a URL, que e a
    # mesma chave que a triagem ja usa.
    base = f"{slug(job.get('company_slug'))}--{slug(job.get('title'))}"
    pasta = os.path.join(destino, base)
    if os.path.exists(pasta) and not _mesma_vaga(pasta, job):
        marca = hashlib.sha1((job.get("url") or "").encode()).hexdigest()[:6]
        pasta = os.path.join(destino, f"{base}--{marca}")
    os.makedirs(pasta, exist_ok=True)
    open(os.path.join(pasta, ".url"), "w", encoding="utf-8").write(job.get("url") or "")
    open(os.path.join(pasta, "respostas.md"), "w", encoding="utf-8").write(respostas_md(job, t, rota, banco))
    open(os.path.join(pasta, "vaga.md"), "w", encoding="utf-8").write(vaga_md(job, t))
    if carta:
        open(os.path.join(pasta, "carta.md"), "w", encoding="utf-8").write(carta)
    return pasta


if __name__ == "__main__":
    entrada = sys.argv[1] if len(sys.argv) > 1 else "painel_input.json"
    destino = sys.argv[2] if len(sys.argv) > 2 else "dossies"
    jobs = json.load(open(entrada))
    alvo = [j for j in jobs if (j.get("triagem") or {}).get("_veredito", "").startswith("PRIORIDADE")]
    os.makedirs(destino, exist_ok=True)
    for j in alvo:
        p = montar(j, j["triagem"], None, destino)
        print(f"  {os.path.basename(p)}")
    print(f"\n{len(alvo)} dossiês em {destino}/ (cartas geradas à parte pelo agente)")

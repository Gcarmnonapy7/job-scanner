#!/usr/bin/env python3
"""
Estágio 2 — triagem por leitura, não por palavra-chave.

Um modelo lê cada anúncio novo e devolve JSON estruturado. Resolve na origem os
dois erros que o regex cometeu: "home office equipment sponsorship" contado como
visto, e "requires the right to work in Bulgaria" não detectado como eliminatório.

DESENHO
- Só processa vaga NOVA (cache por URL). Depois da primeira semana são ~50-150,
  não 6.000 — por isso o custo é baixo mesmo lendo tudo.
- Toda resposta exige CITAÇÃO LITERAL do anúncio. Campo sem citação vira "unclear".
  É a defesa contra alucinação, e torna a conferência barata.
- Determinismo onde importa: o veredito fica em cache por URL, então o diff
  semanal ("o que é novo") nunca oscila.

BACKENDS
    --backend ollama   (padrão)  modelo local, ex.: qwen3:8b, gemma3:12b
    --backend openai             API compatível com OpenAI (OPENAI_BASE_URL/API_KEY)

Numa RTX 5070 (12GB), modelos de 8-9B em Q4_K_M rodam a ~55 tok/s e cabem
folgados. Acima de 12B transborda para a RAM e cai para ~7 tok/s — não vale.
"""
import json, os, re, sys, hashlib, urllib.request, argparse
import config as C

CACHE = os.path.join(os.path.dirname(__file__), "triagem_cache.json")

SCHEMA = {
    "is_product_engineering": "bool — o cargo é desenvolvimento de produto (backend/frontend/fullstack)? Falso para suporte, pré-venda, dados, SRE puro",
    "role_type": "product_dev | infra_platform | sre | data | security | support | other",
    "visa_sponsorship": "yes | no | unclear — SÓ 'yes' se o texto oferecer patrocínio de visto/imigração. Patrocínio de equipamento, coworking ou academia NÃO conta",
    "visa_quote": "citação literal do anúncio que embasa o campo acima, ou string vazia",
    "hires_from_brazil": "yes | no | unclear — a empresa contrata alguém morando no Brasil?",
    "location_quote": "citação literal sobre localização/elegibilidade, ou string vazia",
    "explicit_blocker": "bool — o texto diz que NÃO patrocina, ou exige autorização de trabalho que um brasileiro sem visto não tem?",
    "blocker_quote": "citação literal do impedimento, ou string vazia",
    "real_seniority": "junior | mid | senior | staff — julgue pelas RESPONSABILIDADES, não pelo título",
    "years_required": "número inteiro ou null",
    "currency": "EUR | USD | GBP | a moeda local | other | unclear",
    "prerequisito_dominio": "string ou null — exigência NÃO-TÉCNICA que um dev não supre estudando: profissão anterior ('prior experience as an accountant'), registro profissional, setor obrigatório, cidadania, idioma nativo. NÃO é linguagem nem framework",
  "prerequisito_quote": "citação literal do pré-requisito acima, ou string vazia",
  "one_line": "uma linha em português dizendo o que a vaga realmente é",
}

PROMPT = """You are screening job postings for a Brazilian Data Engineer.

HIS PROFILE
- 2.5 years experience as Data Engineering Analyst at Avanade, age 27, based in Brazil (São Paulo)
- Microsoft Fabric, Azure (Data Factory, Synapse, Databricks), Python, SQL, Power BI, ETL/ELT, Lakehouse
- Goal: Data Engineer, Analytics Engineer, Data Platform Engineer roles in Brazil, US, Canada, Europe (Remote or Relocation)

Read the posting and return ONLY a JSON object with exactly these keys:
{schema}

RULES
- Every judgement must be grounded in a LITERAL quote from the posting.
  If you cannot quote it, the field is "unclear" and the quote is "".
- "sponsorship" about equipment, home office, coworking, gym or meals is NOT visa sponsorship.
- Negated statements are blockers: "not able to support visa applications",
  "requires the right to work in X", "unable to sponsor".
- Judge seniority by the responsibilities described, not by the job title.
- Do not invent. Do not explain. Return JSON only.

POSTING
Title: {title}
Location: {location}
Company: {company}

{body}
"""


def limpar(html_txt, limite=6000):
    """Recorta CABEÇA + CAUDA, nunca só a cabeça.

    As responsabilidades e requisitos ficam no topo do anúncio; visto, realocação,
    moeda e restrição legal ficam no RODAPÉ, junto dos benefícios. Truncar a partir
    do início descarta exatamente a informação que decide elegibilidade — foi o que
    fez a vaga de SRE do N26 perder o "visa support" que o regex tinha encontrado.
    """
    t = re.sub(r"<[^>]+>", " ", html_txt or "")
    t = re.sub(r"&[a-z]+;|&#\d+;", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= limite:
        return t
    cabeca = int(limite * 0.62)
    cauda = limite - cabeca
    return t[:cabeca] + "\n[…corte…]\n" + t[-cauda:]


def chave(job):
    return hashlib.sha1((job.get("url") or job.get("title", "")).encode()).hexdigest()[:16]


# ---------------- backends ----------------
def _post(url, payload, headers=None):
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode())


def ollama(prompt, modelo="qwen3:8b", host="http://localhost:11434"):
    r = _post(f"{host}/api/generate", {
        "model": modelo, "prompt": prompt, "stream": False,
        "format": "json",              # saída JSON forçada
        "options": {"temperature": 0, "num_ctx": 8192},
    })
    return r.get("response", "")


def openai_compat(prompt, modelo="gpt-4o-mini"):
    base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
    key = os.environ["OPENAI_API_KEY"]
    r = _post(f"{base}/chat/completions",
              {"model": modelo, "temperature": 0,
               "response_format": {"type": "json_object"},
               "messages": [{"role": "user", "content": prompt}]},
              {"Authorization": f"Bearer {key}"})
    return r["choices"][0]["message"]["content"]


# ---- backend "agent": o próprio agente da rodada semanal faz a leitura ----
# A rodada semanal roda num container em nuvem: não há Ollama nem GPU lá.
# Mas a rodada É um modelo. Então em vez de chamar um modelo externo, ela lê
# ela mesma. Zero dependência, e o modelo é melhor que um 8B local.
#   1) --prepare  escreve triagem_pendente.json com os textos limpos
#   2) o agente lê esse arquivo e escreve triagem_respostas.json
#   3) --merge    valida, calcula veredito e grava no cache
PENDENTE = os.path.join(os.path.dirname(__file__), "triagem_pendente.json")
RESPOSTAS = os.path.join(os.path.dirname(__file__), "triagem_respostas.json")


def preparar(jobs, limite=None):
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    novos = [j for j in jobs if chave(j) not in cache]
    if limite:
        novos = novos[:limite]
    lote = [{"id": chave(j), "title": j.get("title"), "location": j.get("location"),
             "company": j.get("company_slug"), "url": j.get("url"),
             "text": limpar(j.get("body"), 6000)} for j in novos]
    json.dump({"instrucoes": PROMPT.split("POSTING")[0].format(
                   schema=json.dumps(SCHEMA, ensure_ascii=False, indent=2)),
               "formato_saida": "objeto JSON: {\"<id>\": {…campos do schema…}, …}",
               "vagas": lote},
              open(PENDENTE, "w"), ensure_ascii=False, indent=1)
    return len(lote)


def merge():
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    respostas = json.load(open(RESPOSTAS))
    n = 0
    for k, d in respostas.items():
        d = validar(d)
        if not d:
            continue
        d["_veredito"], d["_porque"] = veredito(d)
        d["_fonte"] = "agent"
        cache[k] = d
        n += 1
    json.dump(cache, open(CACHE, "w"), ensure_ascii=False, indent=1)
    return n


BACKENDS = {"ollama": ollama, "openai": openai_compat}


# ---------------- validação ----------------
def validar(d):
    """Sem citação, não há veredito. Rebaixa campos não fundamentados."""
    if not isinstance(d, dict):
        return None
    if d.get("visa_sponsorship") == "yes" and not (d.get("visa_quote") or "").strip():
        d["visa_sponsorship"] = "unclear"
        d["_rebaixado"] = d.get("_rebaixado", []) + ["visa_sponsorship sem citação"]
    if d.get("explicit_blocker") and not (d.get("blocker_quote") or "").strip():
        d["explicit_blocker"] = False
        d["_rebaixado"] = d.get("_rebaixado", []) + ["explicit_blocker sem citação"]
    if d.get("hires_from_brazil") == "yes" and not (d.get("location_quote") or "").strip():
        d["hires_from_brazil"] = "unclear"
        d["_rebaixado"] = d.get("_rebaixado", []) + ["hires_from_brazil sem citação"]
    return d


# ---- fatos de EMPRESA vs restrição de VAGA ----
# Assimetria de evidência: patrocínio de visto vem escrito no bloco de benefícios,
# mas "contratamos de qualquer lugar" quase nunca é dito no anúncio — a vaga só diz
# "Remote". Isso rebaixava sistematicamente as vagas remotas, que são a PRIORIDADE 1
# declarada do candidato. Correção: declaração forte de contratação global vale para
# todas as vagas da empresa.
#
# CONTRAEXEMPLO que define o limite: a Grafana diz "We are a 100% remote company with
# 1,600+ team members across 40+ countries" E TAMBÉM "This role is available for
# candidates located in the UK, Germany, Spain, Ireland and Sweden". Discurso
# institucional NÃO é promessa de elegibilidade. Por isso "100% remote company" e
# "remote-first" ficam FORA da lista forte — só entram declarações de contratação.
# Bug 23: estes tres viviam aqui e passaram para match.py, porque o estagio 1
# precisa da mesma leitura. Uma definicao so, importada nos dois lugares.
from match import GLOBAL_FORTE, GLOBAL_FALSO, GLOBAL_CONTEXTO


# Bug 32 — a citação de fato-de-empresa vinha cortada no meio da palavra.
# `fatos_empresa()` fatiava t[i-60:i+80] de uma string JÁ rebaixada para minúsculas
# e sem encostar em limite de frase. O que ficava gravado como prova de
# elegibilidade era coisa como:
#     "tribute to our nix-based work. what we offer - fully remote we hire globally"
# onde "tribute" é o fim de "a tribute to". Sete de sete citações desse tipo estavam
# assim, e elas sustentam a elegibilidade de sete vagas PRIORIDADE.
# O projeto inteiro se apoia em "a citação é o que um humano confere". Citação que
# começa no meio da palavra não é conferível — é ruído com aspas.
def recortar(corpo_original, frase, pos_min, antes=90, depois=130):
    """Devolve a frase inteira em torno do achado, no texto ORIGINAL e com maiúsculas."""
    t = limpar(corpo_original, 9000)
    i = t.lower().find(frase)
    if i < 0:
        i = pos_min
    ini = max(0, i - antes)
    corte = t.rfind(". ", ini, i)          # encosta no começo da frase
    ini = corte + 2 if corte != -1 else ini
    fim = min(len(t), i + depois)
    ponto = t.find(". ", i + len(frase))
    if ponto != -1 and ponto < i + depois + 80:
        fim = ponto + 1
    return t[ini:fim].strip()


def fatos_empresa(jobs):
    """Varre todos os anúncios e extrai declarações de contratação global por empresa."""
    fatos = {}
    for j in jobs:
        t = limpar(j.get("body"), 9000).lower()
        for f in GLOBAL_FORTE:
            i = t.find(f)
            if i < 0:
                continue
            janela = t[max(0, i-140):i+140]
            if GLOBAL_FALSO.search(janela):
                continue                      # e beneficio de workation, nao contratacao
            if not GLOBAL_CONTEXTO.search(janela):
                continue                      # Bug 19: e o produto ou o bloco de beneficio
            fatos.setdefault(j.get("company_slug"), recortar(j.get("body"), f, i))
            break
    return fatos


def aplicar_fatos(triagem_dict, empresa, fatos):
    """Fato da empresa só vale se a VAGA não impuser restrição própria."""
    if triagem_dict.get("explicit_blocker"):
        return triagem_dict
    if triagem_dict.get("hires_from_brazil") == "no":
        return triagem_dict          # restrição de vaga ganha do discurso da empresa
    cit = fatos.get(empresa)
    if cit and triagem_dict.get("hires_from_brazil") != "yes":
        triagem_dict["hires_from_brazil"] = "yes"
        triagem_dict["location_quote"] = f'(fato da empresa) "{cit[:110]}"'
        triagem_dict["_herdado_da_empresa"] = True
    return triagem_dict


# Localização que é o próprio Brasil — ver sub-caso do Bug 17 abaixo.
SO_BRASIL = re.compile(r"\b(brazil|brasil)\b", re.I)


# ---------------------------------------------------------------------------
# Bug 34 — `encaixe()` nao media STACK. Media cargo, anos e senioridade, e nada
# perguntava se o trabalho e o que ele sabe fazer. Resultado da auditoria manual de
# 12 vagas: 5 das 7 PRIORIDADE 1 sorteadas exigiam algo que ele nao tem — Spring
# Boot, Kotlin, Python avancado, React Native/iOS, experiencia previa de contador —
# e as sete receberam a MESMA nota FORTE. Enquanto isso a API Engineer da Supabase
# (TypeScript + NestJS + OAuth, o stack do projeto pessoal dele) ficou em PRIORIDADE
# 2 por pedir 5 anos. O funil premiava o anuncio silencioso e punia o especifico.
#
# A ASSIMETRIA AQUI E O CONTRARIO DA ELEGIBILIDADE, e isso muda o desenho.
# Prioridade declarada, textual: "quero gastar o minimo possivel de tempo com vagas
# em que tenho pouca chance". Em elegibilidade, errar para menos custa
# uma vaga viavel perdida — entao ali se erra para cima. Em encaixe, errar para cima
# custa o TEMPO DELE numa candidatura inutil. Entao FORTE passa a ser conservador.

# O que ele tem, extraido de stack_real no experiencia.json (arquivos que ele
# efetivamente commitou, nao o que o CV declara).
STACK_DELE = C.STACK_TEM

# O que ele NAO tem. Ausencia verificada: grep no experiencia.json inteiro.
# So entram itens que um dev nao supre em duas semanas — linguagem ou plataforma,
# nao biblioteca.
# ELIMINATORIO: linguagem ou plataforma PRIMARIA. Nao se supre ate a entrevista, e
# uma candidatura aqui gasta o tempo dele para nada.
STACK_ELIMINATORIO = C.STACK_ELIMINATORIO
# SECUNDARIO: ferramenta de infra/dados. Pesa, mas nao elimina — um backend que sabe
# AWS e Docker aprende Kubernetes no trabalho, e nenhuma dessas derruba na triagem
# como derruba nao saber a linguagem do time.
STACK_SECUNDARIO = C.STACK_SECUNDARIO
STACK_AUSENTE = {**STACK_ELIMINATORIO, **STACK_SECUNDARIO}

# Contexto de EXIGENCIA. Sem isso o detector confunde a secao "nosso stack" com
# requisito do candidato — foi exatamente assim que a vaga da Sezzle apareceu
# exigindo Kubernetes e React Native, que na verdade eram a lista de tecnologias da
# empresa. O bloco de stack da empresa e explicitamente excluido.
EXIGENCIA = re.compile(
    r"(experience|experienced|proficien\w+|knowledge|expertise|familiar\w*|strong|advanced|"
    r"solid|deep|hands-on|you have|you are|we require|required|must have|background in|"
    r"track record|comfortable with|skilled|fluent in)", re.I)
STACK_DA_EMPRESA = re.compile(
    r"(our (tech|technical|technology) stack|technical stack|tech stack|we use|our stack|"
    r"technologies we use|stack:|our toolbox)", re.I)


# Alternativa: "at least one of Python, Java, Go" ou "(AWS, Kubernetes, Docker)".
# Se a frase oferece ESCOLHA e ele atende um dos itens, nao ha lacuna. Sem isso o
# detector marcava Python como faltando numa vaga que aceita Java ou Go — os dois
# que ele tem. Era 460 falsos positivos so nesse termo.
ALTERNATIVA = re.compile(r"\b(at least one|one of|either|or|e\.g\.|such as|like|including)\b|[,/]")

# "modern web frameworks (Rails, Django, or similar)" — Rails e Django sao EXEMPLO,
# nao requisito. A Thanx escreve exatamente isso, e o detector marcava as duas como
# lacuna. Exemplificacao aberta desqualifica o termo por si so, sem precisar que ele
# atenda outro item da lista.
EXEMPLIFICACAO = re.compile(r"\b(or similar|or equivalent|or comparable|or another|"
                            r"e\.g\.|such as|for example|like)\b", re.I)


# O corpo dos anuncios quase nao tem ponto final: e lista de bullets separada por
# " /li ". Sem contar isso como fronteira, uma "frase" chegava a 640 caracteres e
# quase sempre continha alguma palavra de exigencia — o que tornava o teste inutil.
FRONTEIRA = re.compile(r"\.\s|/li|/ul|/p\b|•|\n")


def _frase(texto, i, raio=190):
    ini = max(0, i - raio)
    for m in FRONTEIRA.finditer(texto, ini, i):
        ini = m.end()
    fim = min(len(texto), i + raio)
    m = FRONTEIRA.search(texto, i, fim)
    if m:
        fim = m.start()
    return texto[ini:fim]


def _tem_dele(frase):
    return [n for n, rx in STACK_DELE.items() if re.search(rx, frase, re.I)]


# "interest in learning some Clojure" nao e requisito, e convite. A Metabase escreve
# exatamente isso na vaga de frontend, e o detector marcava Clojure como lacuna.
APRENDIVEL = re.compile(
    r"\b(interest in learning|willing(ness)? to learn|open to learning|eager to learn|"
    r"or learn|curiosity about|desire to learn|no prior experience)\b", re.I)


def _janela_e_exigencia(texto, m, checar_alternativa=True):
    """A ocorrencia e requisito DO CANDIDATO — nao a vitrine da empresa, nem item de
    lista onde ele ja atende outro, nem convite a aprender.

    As marcas de "desejavel" e de "alternativa" tem de ser lidas JUNTO AO TERMO, nao
    na frase inteira. A Kiwi.com escreve: "advanced knowledge of Python development,
    ... with working familiarity with Golang as a welcome plus". Lendo a frase toda,
    "plus" e "Golang" apareciam e Python era perdoado — mas o "plus" e do Golang, e
    Python e exigencia dura. Perder isso e o falso NEGATIVO que custa o tempo dele.
    """
    fr = _frase(texto, m.start())
    local = texto[max(0, m.start() - 55):m.end() + 45]
    if STACK_DA_EMPRESA.search(texto[max(0, m.start() - 600):m.start() + 60]):
        return False
    if DESEJAVEL.search(local) or APRENDIVEL.search(local) or APRENDIVEL.search(fr):
        return False
    if checar_alternativa and EXEMPLIFICACAO.search(local):
        return False
    if checar_alternativa and ALTERNATIVA.search(local) and _tem_dele(local):
        return False
    return bool(EXIGENCIA.search(fr))


# Bug 38 — a especialidade esta no TITULO, e o titulo e campo estruturado.
# A Sezzle "Mobile Engineer (Brazil, All Levels)" sobreviveu a todos os detectores de
# corpo porque o anuncio escreve "React Native or React (web) experience strongly
# preferred" — e "preferred" desqualifica como exigencia. Mas o corpo tambem diz
# "build out features in our React Native-based mobile app": a vaga E mobile, o
# adjetivo "preferred" so afrouxa o requisito, nao muda o trabalho.
# Mesma licao dos Bugs 21 e 22b: quando o campo estruturado e o titulo dizem uma
# coisa e a prosa relativiza, o campo estruturado ganha.
ESPECIALIDADE = [(n, re.compile(rx, re.I)) for n, rx in C.ESPECIALIDADES_FORA.items()]


def especialidade_fora(titulo):
    """Especialidade que o titulo declara e que nao e o trabalho dele."""
    for nome, rx in ESPECIALIDADE:
        if rx.search(titulo or ""):
            return nome
    return None


def analisar_stack(corpo):
    """(eliminatorios ausentes, secundarios ausentes, exigidos que ele TEM)."""
    t = limpar(corpo, 12000)
    falta, sec, tem = [], [], []
    for nome, rx in STACK_ELIMINATORIO.items():
        for m in re.finditer(rx, t, re.I):
            if _janela_e_exigencia(t, m):
                falta.append(nome); break
    for nome, rx in STACK_SECUNDARIO.items():
        for m in re.finditer(rx, t, re.I):
            if _janela_e_exigencia(t, m):
                sec.append(nome); break
    for nome, rx in STACK_DELE.items():
        for m in re.finditer(rx, t, re.I):
            if _janela_e_exigencia(t, m, checar_alternativa=False):
                tem.append(nome); break
    return falta, sec, tem


# Bug 35 — o funil so sabia subtrair. Nao havia um unico ponto em que TER algo
# somasse. A Kiwi.com pede "AI-native tools like Cursor or Claude Code" e os 85
# commits assinados dele valiam zero; a ElevenLabs Martech pede Meta CAPI e
# atribuicao, que e o dia dele, e chegou a PRIORIDADE 1 pela geografia.
DOMINIO_DELE = C.DOMINIO_RE
LLM_PEDIDO = re.compile(
    r"\b(ai-native|ai native|claude code|\bcursor\b|copilot|\bllm\b|generative ai|ai-assisted|"
    r"ai assisted|ai tools)\b", re.I)


def analisar_bonus(corpo):
    t = limpar(corpo, 12000)
    return {
        "dominio": bool(DOMINIO_DELE.search(t)),
        "llm": bool(LLM_PEDIDO.search(t)),
    }


# Bug 37 — pre-requisito de dominio NAO-TECNICO era invisivel ao schema.
# A vaga da Sezzle abre o bloco de requisitos com "Prior experience as an accountant
# or financial analyst" e diz no corpo que e "tailored for professionals who started
# their careers in accounting but pivoted to engineering". Nada disso virou
# explicit_blocker, razao de encaixe ou qualquer campo: o schema perguntava sobre
# visto, geografia, moeda, anos, senioridade e cargo, e NUNCA sobre profissao
# anterior, registro profissional, cidadania ou idioma nativo.
# Foi o pior erro isolado do projeto — uma PRIORIDADE 1 pedindo uma profissao que
# ele nunca exerceu, descoberta so quando fui escrever o CV.
#
# O campo entrou no SCHEMA para os proximos ciclos. Para o acervo ja lido, releitura
# das 1.209 sairia cara: este detector cobre as formas recorrentes, com citacao.
PREREQ = [
    ("profissão anterior", re.compile(
        r"(prior|previous|proven)\s+(work\s+)?experience\s+(as|working as)\s+an?\s+"
        r"(accountant|financial analyst|auditor|lawyer|attorney|nurse|physician|doctor|"
        r"teacher|recruiter|trader|actuary|pharmacist|architect\b)", re.I)),
    ("carreira iniciada em outra área", re.compile(
        r"started (their|your) careers? in (accounting|finance|law|medicine|teaching)", re.I)),
    # "CPA" sozinho NAO serve: no mundo dele CPA e Cost Per Acquisition, e o
    # detector marcou a PubMatic por causa de "CPI, CPA, ROAS". E o mesmo erro dos
    # Bugs 5, 14, 19 e 26 mais uma vez — a sigla existe, o referente e outro.
    # Exige-se contexto de credencial.
    ("registro ou certificação profissional", re.compile(
        r"\b(cpa|cfa|acca|oab|crc)\b[^.]{0,40}\b(certifi\w+|licen\w+|qualifi\w+|credential)\b|"
        r"\b(certified public accountant|chartered accountant)\b|"
        r"licensed (professional|engineer)|professional (licence|license) required", re.I)),
    ("cidadania ou credenciamento de segurança", re.compile(
        r"(security clearance|must be a (u\.?s\.?|us|canadian|australian|eu) citizen|"
        r"citizenship (is )?required|eligible for .{0,20}clearance)", re.I)),
    ("idioma que ele não fala", re.compile(
        r"(native|fluent|fluency|full professional proficiency)\s+(level\s+)?(in\s+)?"
        r"(german|dutch|french|spanish|polish|italian|swedish|danish|norwegian|finnish|"
        r"czech|hungarian|romanian|hebrew|japanese|mandarin|korean|arabic)\b", re.I)),
    ("diploma exigido explicitamente", re.compile(
        r"(bachelor'?s?|master'?s?|bsc|msc|university degree)[^.]{0,70}"
        r"\b(is )?(a )?(must|required|mandatory)\b|"
        r"degree in [a-z ]{3,30}\bis required\b", re.I)),
]


DESEJAVEL = re.compile(r"\b(plus|bonus|nice to have|preferred|preferably|would be|"
                       r"advantage|desirable|not required|a plus)\b", re.I)
TAGS = re.compile(r"\b(strong|em|li|ul|ol|p|br|div|span|h[1-6])\b\s*/?|/\s*(strong|em|li|ul|ol|p|div|span|h[1-6])\b", re.I)


def _limpar_citacao(x):
    x = TAGS.sub(" ", x)
    return re.sub(r"\s+", " ", x).strip(" -–—:;")


def prerequisito_dominio(corpo):
    """(rotulo, citacao literal) ou (None, ''). Detector para o acervo ja lido.

    Exigencia marcada como desejavel ("a plus", "nice to have", "preferred") NAO
    conta: derrubaria a vaga da Mozilla por um idioma que o anuncio pede como bonus.
    """
    t = limpar(corpo, 12000)
    for rotulo, rx in PREREQ:
        m = rx.search(t)
        if m:
            if DESEJAVEL.search(t[max(0, m.start()-90):m.end()+90]):
                continue
            ini = max(0, m.start() - 40)
            corte = t.rfind(". ", ini, m.start())
            ini = corte + 2 if corte != -1 else ini
            fim = min(len(t), m.end() + 60)
            return rotulo, _limpar_citacao(t[ini:fim])
    return None, ""


def elegibilidade(t):
    """Ele CONSEGUE ser contratado? Só isso. Não é sobre competência."""
    if t.get("explicit_blocker"):
        return "INVIAVEL", f'anúncio restringe: "{(t.get("blocker_quote") or "")[:70]}"'
    if t.get("hires_from_brazil") == "no" and t.get("visa_sponsorship") != "yes":
        q = (t.get("location_quote") or "")[:70]
        return "INVIAVEL", f'não contrata do Brasil e não patrocina visto ("{q}")'
    # Os dois caminhos pesam IGUAL: remoto em moeda forte e patrocínio de visto
    # atendem à prioridade do candidato por vias diferentes. Quem desempata é o encaixe.
    #
    # Bug 17 — a moeda é declarada MENOS que a contratação global, e exigi-la como
    # condição de elegibilidade afundava exatamente as melhores vagas. A Metabase
    # ("Fully remote, any timezone") e a ElevenLabs Martech ("This role is remote and
    # can be executed globally") não publicam faixa salarial: caíam em INCERTA e
    # viravam AVALIAR, enquanto uma vaga presencial europeia com "relocation support"
    # subia a VIÁVEL. É o Bug 8 um nível abaixo — assimetria de evidência, agora na
    # moeda em vez da geografia.
    # A pergunta da elegibilidade é "ele CONSEGUE ser contratado?", e moeda não
    # responde isso. O que de fato desqualifica é a moeda declarada ERRADA (a moeda local, ou
    # "other"); moeda ausente é uma pergunta de um e-mail, não um impedimento.
    # Assimetria do README: errar para menos num bônus custa posição no ranking;
    # errar num eliminatório custa uma candidatura impossível.
    if t.get("hires_from_brazil") == "yes" and t.get("currency") not in (C.MOEDA_LOCAL, "other"):
        herdado = " (fato da empresa)" if t.get("_herdado_da_empresa") else ""
        moeda = t.get("currency")
        if moeda in C.MOEDAS_OK:
            return "VIAVEL_REMOTO", f'contrata globalmente e paga em {moeda}{herdado}'
        # Sub-caso do Bug 17: a concessão vale para quem contrata DE FORA para o
        # Brasil ("Americas", "Global Remote"). Anúncio cuja localização é o próprio
        # Brasil e que não declara moeda é, na esmagadora maioria, contrato local em
        # a moeda local — exatamente o que o Bug 10 mandou arquivar. Sem valor declarado, essa
        # vaga fica INCERTA em vez de subir a PRIORIDADE 1.
        if not SO_BRASIL.search(t.get("location_quote") or ""):
            return "VIAVEL_REMOTO", ("contrata globalmente e moeda NÃO declarada no anúncio"
                              f" — confirmar antes de investir tempo{herdado}")
    # Bug 33 — VIAVEL juntava duas rotas que a prioridade dele SEPARA.
    # Textual: "primeiro de tudo uma vaga que pague em euro/dolar ... se for
    # realocação eu quero que seja pra europa". Ficar onde está recebendo em moeda
    # forte e largar o emprego para mudar de país são coisas diferentes, e uma vem
    # primeiro. Com o mesmo rótulo, a Sezzle (Brasil, remoto, USD) e a Kiwi.com
    # (Brno, mudança de país, CZK) apareciam idênticas no board.
    # Repare também que este ramo vem DEPOIS do teste de moeda e não passa por ele:
    # na rota do visto a moeda nunca foi checada. Foi assim que CZK chegou a
    # PRIORIDADE 1. Não é erro — realocação para a Chéquia cabe no que ele pediu —
    # mas tem de estar visível, não escondido sob o mesmo rótulo.
    if t.get("visa_sponsorship") == "yes":
        m = t.get("currency")
        extra = f" (paga em {m})" if m and m != "unclear" else ""
        return "VIAVEL_VISTO", f"patrocina visto — exige mudar de país{extra}"
    return "INCERTA", "elegibilidade não declarada no anúncio — confirmar antes de investir tempo"


# Ele tem 2,5 anos (início 03/2024). O anúncio costuma pedir mais do que o time aceita,
# mas 5+ com 2,5 é distância demais para valer a candidatura.
EXPERIENCIA_DELE = C.ANOS


def encaixe(t):
    """O trabalho e o que ele faz? Eixo separado da elegibilidade.

    Bug 36 — a razao era coletada e depois IGNORADA. `graves` so contava cargo e
    anos; senioridade entrava na lista de razoes e nunca podia rebaixar sozinha,
    porque o ramo exigia `len(razoes) >= 2`. Resultado: 170 registros com
    `_encaixe: FORTE` exibindo `['responsabilidades de nivel senior']` ao lado.
    O registro se contradizia na propria linha.

    A nota agora tem tres niveis de peso:
      ELIMINATORIO  o que ele nao supre estudando ate a entrevista
      GRAVE         o que provavelmente derruba na triagem deles
      LEVE          o que so encurta a chance
    e BONUS, que existe para nao punir a vaga especifica por ser especifica.
    """
    elim, graves, leves, bonus = [], [], [], []  # leves preenchido tambem no bloco grave

    # --- eliminatorio ---
    pre = t.get("prerequisito_dominio")
    if pre:
        elim.append(f"exige o que nao se estuda: {pre}")
    esp = t.get("_especialidade")
    if esp:
        elim.append(f"e vaga de {esp}, que nao e o trabalho dele")
    falta = t.get("_stack_falta") or []
    if falta:
        elim.append("exige stack que ele nao tem: " + ", ".join(falta[:3]))

    # --- grave ---
    tipo = t.get("role_type")
    if tipo != "product_dev":
        graves.append(f"cargo e {tipo}, nao desenvolvimento de produto")
    anos = t.get("years_required")
    if isinstance(anos, int) and anos - EXPERIENCIA_DELE >= 2.5:
        graves.append(f"pede {anos}+ anos, ele tem {EXPERIENCIA_DELE}")
    sec = t.get("_stack_sec") or []
    if len(sec) >= 2:
        graves.append("exige infra que ele nao operou: " + ", ".join(sec[:3]))
    elif sec:
        leves.append(f"exige {sec[0]}, que ele nao operou")

    # --- leve ---
    if isinstance(anos, int) and 0 < anos - EXPERIENCIA_DELE < 2.5:
        leves.append(f"pede {anos}+ anos (perto, vale tentar)")
    if t.get("real_seniority") in ("senior", "staff"):
        leves.append(f"responsabilidades de nivel {t.get('real_seniority')}")

    # --- bonus ---
    tem = t.get("_stack_tem") or []
    if len(tem) >= 3:
        bonus.append("stack pedido bate com o dele: " + ", ".join(tem[:4]))
    if t.get("_dominio_match"):
        bonus.append(f"domínio de {C.DOMINIO_ROTULO}, que é o dia a dia dele")
    if t.get("_llm_pedido") and C.USA_LLM:
        if True:
            bonus.append(f"pede uso de LLM no desenvolvimento — há {C.LLM_COMMITS} commits assinados no histórico")

    t["_bonus"] = bonus

    # Assimetria invertida: aqui o falso positivo custa o TEMPO dele.
    if elim:
        return "FRACO", elim + graves
    if len(graves) >= 2:
        return "FRACO", graves + leves
    if graves:
        return "MEDIO", graves + leves
    if leves:
        # Um bonus forte compensa UMA ressalva leve — senao a vaga que descreve bem
        # o que quer perde para a que nao descreve nada, que foi o defeito original.
        if len(leves) == 1 and len(bonus) >= 2:
            return "FORTE", [f"{leves[0]}, mas {bonus[0]}"]
        return "MEDIO", leves
    return "FORTE", bonus or ["cargo e senioridade compativeis"]


def veredito(t):
    """Combina os dois eixos. Elegibilidade manda: sem ela, encaixe não importa."""
    # Nota de arquivo escrita durante a leitura tem precedência sobre o cálculo.
    # O agente vê coisas que o schema não captura — domínio errado, vaga no Brasil
    # em a moeda local, exigência de diploma. Instrução do candidato: "em caso de dúvida arquive
    # com nota e siga em frente". Então a nota arquiva de fato.
    nota = t.get("_nota_arquivo") or ""
    if nota.startswith("ARQUIVADA:"):
        return "ARQUIVADA", nota[len("ARQUIVADA:"):].strip()[:150]

    # Bug 27 — moeda fraca tinha de ser lembrada, e nao era.
    # A prioridade numero 1 dele, textual: "eu quero primeiro de tudo uma vaga que pague
    # em euro/dolar". Mas `currency` era so informativo: quem arquivava vaga na moeda local era
    # a NOTA escrita a mao com o prefixo magico "ARQUIVADA:". Funcionou 38 vezes e falhou
    # 12 — as vagas da QuintoAndar e da VTEX no ciclo 6 chegaram a AVALIAR com currency
    # "a moeda local" carimbado no proprio registro, porque a nota nao tinha o prefixo. Regra que
    # depende de eu lembrar de um prefixo nao e regra.
    # ARQUIVADA e nao DESCARTAR: sao vagas legitimas e bem pagas para o mercado local —
    # o que elas nao sao e o que ele pediu. Se ele mudar de ideia, o filtro do painel
    # mostra tudo que esta arquivado.
    if t.get("currency") == C.MOEDA_LOCAL:
        return "ARQUIVADA", f"paga em {C.MOEDA_LOCAL} — a prioridade declarada é moeda forte"

    el, pel = elegibilidade(t)
    en, pen = encaixe(t)
    t["_elegibilidade"], t["_encaixe"] = el, en
    t["_encaixe_razoes"] = pen
    if el == "INVIAVEL":
        return "DESCARTAR", pel
    viavel = el in ("VIAVEL_REMOTO", "VIAVEL_VISTO")
    if viavel and en == "FORTE":
        return "PRIORIDADE 1", f"{pel}; {pen[0]}"
    if viavel:
        return "PRIORIDADE 2", f"{pel}, mas {pen[0]}"
    if en == "FORTE":
        return "AVALIAR", f"encaixe bom; {pel}"
    return "BAIXA", f"{pel}; {pen[0]}"


# ---------------- pipeline ----------------
def triar(jobs, backend="ollama", modelo="qwen3:8b", limite=None):
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    fn = BACKENDS[backend]
    novos = [j for j in jobs if chave(j) not in cache]
    if limite:
        novos = novos[:limite]
    print(f"{len(jobs)} vagas | {len(jobs)-len(novos)} em cache | {len(novos)} para ler", file=sys.stderr)

    for i, j in enumerate(novos, 1):
        p = PROMPT.format(schema=json.dumps(SCHEMA, ensure_ascii=False, indent=2),
                          title=j.get("title"), location=j.get("location"),
                          company=j.get("company_slug"), body=limpar(j.get("body")))
        try:
            d = validar(json.loads(fn(p, modelo)))
        except Exception as e:
            print(f"  [{i}/{len(novos)}] falhou: {type(e).__name__}", file=sys.stderr)
            continue
        if d:
            d["_veredito"], d["_porque"] = veredito(d)
            cache[chave(j)] = d
        if i % 10 == 0:
            json.dump(cache, open(CACHE, "w"), ensure_ascii=False, indent=1)
            print(f"  {i}/{len(novos)}", file=sys.stderr)

    json.dump(cache, open(CACHE, "w"), ensure_ascii=False, indent=1)
    return cache


def aplicar(jobs, cache):
    """Anexa a triagem a cada vaga e reordena por veredito."""
    ordem = {"PRIORIDADE 1": 0, "PRIORIDADE 2": 1, "AVALIAR": 2, "BAIXA": 3,
             "ARQUIVADA": 4, "DESCARTAR": 5}
    out = []
    for j in jobs:
        t = cache.get(chave(j))
        if not t:
            continue
        j = dict(j); j["triagem"] = t
        out.append(j)
    return sorted(out, key=lambda j: (ordem.get(j["triagem"]["_veredito"], 9), -j["score"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("entrada", nargs="?", default="resultado.json")
    ap.add_argument("--backend", default="agent", choices=list(BACKENDS)+["agent"])
    ap.add_argument("--modelo", default="qwen3:8b")
    ap.add_argument("--limite", type=int)
    ap.add_argument("--prepare", action="store_true", help="backend agent: escreve o lote para o agente ler")
    ap.add_argument("--merge", action="store_true", help="backend agent: incorpora as respostas do agente")
    a = ap.parse_args()
    jobs = json.load(open(a.entrada))

    if a.prepare:
        print(f"{preparar(jobs, a.limite)} vagas escritas em {PENDENTE}"); sys.exit(0)
    if a.merge:
        print(f"{merge()} vereditos incorporados ao cache")
        res = aplicar(jobs, json.load(open(CACHE)))
        json.dump(res, open("resultado_triado.json", "w"), ensure_ascii=False, indent=1, default=str)
        from collections import Counter
        print(Counter(j["triagem"]["_veredito"] for j in res)); sys.exit(0)

    cache = triar(jobs, a.backend, a.modelo, a.limite)
    res = aplicar(jobs, cache)
    json.dump(res, open("resultado_triado.json", "w"), ensure_ascii=False, indent=1, default=str)
    from collections import Counter
    print(Counter(j["triagem"]["_veredito"] for j in res))

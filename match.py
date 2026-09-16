#!/usr/bin/env python3
"""
Pontuação de vagas para o perfil do candidato.

Prioridade declarada por ele, nesta ordem:
  1. Pagar em moeda forte (EUR/USD) — remoto do Brasil serve
  2. Se for realocação, tem que ser Europa (qualquer país)
  3. Casar com a stack: Go, Node, TypeScript, Java, React

Restrição real: ~2,5 anos de experiência (03/2024 → hoje). Vagas de senior/staff
são penalizadas, não eliminadas — às vezes o anúncio pede mais do que o time aceita.
"""
import re
import config as C

EUROPA = """portugal lisbon lisboa porto spain madrid barcelona valencia germany berlin munich
munchen hamburg cologne frankfurt netherlands amsterdam rotterdam utrecht eindhoven ireland
dublin poland warsaw krakow wroclaw france paris lyon italy milan rome sweden stockholm
denmark copenhagen norway oslo finland helsinki austria vienna belgium brussels czech prague
switzerland zurich geneva romania bucharest bulgaria sofia estonia tallinn lithuania vilnius
latvia riga greece athens croatia zagreb hungary budapest slovakia slovenia luxembourg malta
cyprus emea europe european uk london manchester edinburgh scotland""".split()

REMOTO = ["remote", "remoto", "anywhere", "distributed", "work from anywhere", "fully remote"]
# "Remote - United States" NAO serve: remoto restrito a um pais onde ele nao pode trabalhar.
# Esse foi o falso positivo mais caro do segundo teste.
REMOTO_RESTRITO = ["united states", "usa", "u.s.", "us only", "canada", "uk only",
                   "australia", "india", "singapore", "japan"]
# Bug 12: "Remote - US" e "US - Remote" nao casavam com NENHUM item da lista acima,
# porque a sigla aparece sozinha e sem ponto. Eram 11 vagas escapando da penalidade
# de remoto-restrito e recebendo o bonus de remoto irrestrito (+28). Substring nao
# resolve — "us" casa com "Austin", "Belarus", "Brussels". Precisa de limite de
# palavra. Paises europeus ficam FORA desta lista de proposito: remoto escopado a
# UK/Irlanda/Alemanha continua sendo alvo de realocacao valido e e tratado pelo
# ramo "remoto dentro da Europa".
REMOTO_RESTRITO_RE = re.compile(
    r"\b(u\.?s\.?a?|united states|canada|australia|india|singapore|japan|mexico"
    r"|philippines|new zealand)\b", re.I)
LATAM = ["latam", "latin america", "south america", "brazil", "brasil", "americas", "global"]

# Sinais de que patrocina VISTO. Precisa de contexto: "sponsorship" sozinho casava
# com "home office equipment sponsorship" e "sponsored co-working hubs", que sao
# benefício de escritório, não imigração. Falso positivo pego pelo candidato na vaga
# da Alan (Espanha) — ver README.
VISA_FRASES = [
    "visa sponsor", "visa support", "sponsor a visa", "sponsor visas", "sponsoring visas",
    "work visa", "work permit", "blue card", "immigration support", "immigration assistance",
    "we sponsor", "willing to sponsor", "able to sponsor", "sponsorship available",
    "relocation package", "relocation assistance", "relocation support", "relocation bonus",
    "relocation allowance", "help you relocate", "support your relocation",
]
# sponsor* perto de termo de imigração (janela de 45 caracteres, nos dois sentidos)
VISA_PROX = re.compile(
    r"(sponsor\w*.{0,45}(visa|immigration|work permit|relocat|permit)"
    r"|(visa|immigration|work permit|relocat)\w*.{0,45}sponsor\w*)", re.I)
# sponsor* colado em benefício — mata o falso positivo
VISA_PERK = re.compile(
    r"(equipment|home.?office|office|co.?working|coworking|gym|lunch|meal|internet|"
    r"hardware|desk|chair|wellness|learning|training|conference|travel)\s*\w{0,14}\s*sponsor"
    r"|sponsor\w*\s+(co.?working|equipment|gym|lunch|meal)", re.I)


def sinal_de_visto(t):
    """Retorna a frase encontrada, ou None. Ignora patrocínio de benefício."""
    limpo = VISA_PERK.sub(" ", t)
    for f in VISA_FRASES:
        if f in limpo:
            return f
    m = VISA_PROX.search(limpo)
    return m.group(0)[:48] if m else None


# Eliminatórios: a vaga diz explicitamente que não patrocina ou que exige
# autorização que ele não tem. Erro aqui custa mais caro que qualquer outro —
# faz ele gastar tempo numa candidatura impossível.
# A SumUp (Golang/Sofia) era a #1 do primeiro painel e dizia no corpo:
# "requires the right to work in Bulgaria... not able to support visa applications
# or relocation". A lista antiga só tinha "must have the right to work" e não pegou.
BLOQUEIO_FRASES = [
    "must be eligible to work in", "must have the right to work",
    "requires the right to work", "require the right to work",
    "must already have the right to work", "must hold a valid work",
    "must be legally authorized", "must be authorised to work",
    "already authorized to work", "existing work authorization",
    "no visa sponsorship", "without sponsorship", "sponsorship is not available",
    "security clearance", "us citizen", "eu citizen", "citizens only",
    "must reside in", "must be located in", "must already be located",
]
# Forma negada: "not able to support visa", "unable to sponsor", "cannot offer relocation"
BLOQUEIO_NEG = re.compile(
    r"\b(not|unable|cannot|can.t|won.t|do not|does not|no)\b[^.]{0,40}"
    r"\b(sponsor\w*|support\s+visa|offer\s+visa|provide\s+visa|visa\s+application"
    r"|relocation|work\s+permit)", re.I)


def impedimento(t):
    for f in BLOQUEIO_FRASES:
        if f in t:
            return f
    m = BLOQUEIO_NEG.search(t)
    return m.group(0)[:60] if m else None


STACK = {
    # Personalization for Gabriel Carmona: Data Engineer / Fabric / Azure / Analytics
    "python": 5, "sql": 5, "pyspark": 5, "spark": 4, "azure": 5, "fabric": 5,
    "power bi": 4, "powerbi": 4, "kql": 4, "kusto": 4, "databricks": 4,
    "dbt": 4, "airflow": 3, "etl": 4, "elt": 4, "data pipeline": 4,
    "lakehouse": 4, "warehouse": 3, "delta": 3, "semantic model": 3,
    "synapse": 3, "data factory": 3, "azure sql": 3, "cosmos": 2,
    "postgres": 2, "postgresql": 2, "mysql": 2, "mongodb": 2, "redis": 2,
    "go": 3, "golang": 3, "node": 3, "node.js": 3, "nodejs": 3,
    "typescript": 3, "javascript": 2, "react": 2, "next.js": 2, "java": 3,
    "docker": 2, "kubernetes": 1, "aws": 2, "gcp": 2,
    "opentelemetry": 2, "observability": 2, "grpc": 2,
    "adtech": 2, "ad server": 2, "programmatic": 2, "martech": 2,
}

SENIOR = ["senior", "staff", "principal", "lead ", "head of", "manager", "director",
          "sr.", "sr ", "architect", "vp "]
JUNIOR = ["junior", "jr.", "entry", "graduate", "intern", "associate", "mid-level",
          "mid level", "intermediate"]

# Lista BRANCA: o titulo precisa parecer de engenharia. Lista negra vazava
# "Credit Risk Associate" e "Virtual Events Associate" no teste inicial.
# Cargos com "engineer" no titulo que NAO sao desenvolvimento de produto.
# "Support Engineer" da Supabase subiu ao topo do primeiro painel por causa disso.
# Bug 13: a lista era casada por substring, entao a forma SINGULAR escapava.
# "Solution Engineer" (Quantexa, GoodData) nao contem "solutions engineer" — 3 vagas
# de pre-venda entraram no funil com score 46-53. O caminho inverso funciona sozinho
# ("solutions engineers" contem "solutions engineer"), so o singular precisa de entrada.
# Bug 18: "Success Engineer" (Metabase) e "Customer Success Engineer" (JetBrains)
# nao estavam na lista. A vaga da Metabase diz o que faz: "Talk to our users...
# Solve complex problems and troubleshoot customer issues" — e suporte tecnico ao
# cliente, exatamente o que "support engineer" ja cobria. Quatro vagas entraram no
# funil do ciclo 3 (2 Metabase, 2 JetBrains) com 45-62 pontos. Mesma classe do
# Bug 13: a lista e casada por substring e nao tinha a VARIANTE do nome.
ENG_FALSO = ["support engineer", "solutions engineer", "solution engineer",
             "success engineer", "customer success",
             "sales engineer", "customer engineer",
             # "demo engineer" (Bloomreach) passou no ciclo 1: o proprio anuncio diz
             # "This is not a traditional engineering role. You are not maintaining
             # production systems or working through a standard product backlog."
             "demo engineer", "presales", "pre-sales",
             "field engineer", "implementation engineer", "partner engineer",
             "developer advocate", "developer relations", "technical account"]

ENG = ["engineer", "engineering", "developer", "programmer", "sre", "devops",
       "backend", "back-end", "frontend", "front-end", "fullstack", "full-stack",
       "full stack", "software", "platform", "infrastructure", "architect",
       "desenvolvedor", "engenheiro"]


# Termos que qualificam "engineer" como SOFTWARE. Sem um deles no título, exigimos
# sinal de stack no corpo. A "The Exploration Company" (aeroespacial) inundou o
# painel com "Turbopump AIT Engineer", "Combustion Engineer" e "Propulsion CFD
# Engineer" — engenharia de verdade, só que mecânica.
SOFTWARE_NO_TITULO = ["software", "developer", "backend", "back-end", "frontend", "front-end",
                      "fullstack", "full-stack", "full stack", "web", "mobile", "ios", "android",
                      "sre", "devops", "platform", "cloud", "data", "data engineer", "analytics engineer",
                      "fabric", "power bi", "kql", "sql", "spark", "pyspark", "dbt", "airflow",
                      "warehouse", "lakehouse", "semantic model", "azure", "ml ", "machine learning",
                      "sdet", "qa engineer", "test automation", "security", "api", "sdk",
                      "infrastructure", "golang", "python", "java", "node", "react", "desenvolvedor"]
# Sinais de que o corpo fala de software de verdade.
#
# Bug 24 — o vocabulario nao tinha banco de dados.
# A guarda do Bug 9 ("engineer" sozinho pode ser aeroespacial) exige 4 termos de stack
# distintos no corpo quando o titulo nao tem marcador de software. Mas a lista nunca
# teve postgres, redis, kafka, graphql, terraform. Resultado na regressao do Bug 21:
# "Multigres Engineer" da Supabase — Postgres distribuido, sharding, Raft/Paxos, CDC,
# com "Postgres" escrito 5 vezes — extraiu UM unico termo ("backend") e foi rejeitada
# como se fosse engenharia civil. Era um dos 10 casos julgados a mao no gabarito,
# derrubado por vocabulario faltando, nao por criterio.
# Adicionar termo de banco/infra e seguro para a guarda: anuncio de engenharia
# aeroespacial nao tem quatro de {postgres, kafka, redis, graphql, terraform}.
STACK_NO_CORPO = re.compile(
    r"\b(python|golang|\bgo\b|java|javascript|typescript|node\.?js|react|kubernetes|docker|"
    r"aws|gcp|azure|sql|api|microservic|git\b|ci/cd|backend|frontend|linux|"
    r"postgres(?:ql)?|mysql|redis|kafka|graphql|grpc|terraform|mongodb|elasticsearch|"
    r"fabric|power bi|powerbi|kql|kusto|spark|pyspark|dbt|airflow|lakehouse|warehouse|"
    r"semantic model|data factory|synapse|databricks|delta|sql server|dax|"
    r"rust|ruby|rails|kotlin|swift|scala|\.net|c#|spring boot|django|distributed system)\b", re.I)


# ---------------------------------------------------------------------------
# Bug 21 — a geografia declarada no campo `location` nao tinha peso PROPRIO.
#
# O Bug 1 mandou ler geografia do campo `location` e nunca do corpo. Isso foi
# feito, mas a pontuacao continuou sendo montada em torno do eixo REMOTO: todo
# bonus geografico exigia que a palavra "remote" aparecesse no location. Uma vaga
# cujo location e "Sua Cidade, Brazil" ou "South America" nao tem "remote"
# escrito, entao caia no ramo final `else: -20 "nem Europa nem remoto"` — a
# geografia MAIS desejada do funil recebia a PENALIDADE de geografia indesejada.
#
# Medida do estrago, no acervo do ciclo 5:
#   Speechify "Software Engineer, Platform - Sua Cidade, Brazil"  ->  -6
#   TRM Labs  "Senior SWE, Backend | Product Engineering / South America" ->  32
#   Sezzle    "Software Engineer II (Brazil) / Brazil, Remote"        ->  84
# As tres sao a MESMA coisa do ponto de vista do candidato (empresa estrangeira
# contratando de onde ele mora); a unica diferenca e se a palavra "remote" foi
# datilografada no campo. A terceira virou PRIORIDADE 1; as duas primeiras so
# foram lidas porque o ciclo 5 varreu o campo `location` A MAO, ignorando o score.
# Nove das dezoito PRIORIDADE 1 daquele ciclo sairam dessa varredura manual.
#
# Nao e bug pontual, e lacuna estrutural: o motor tratava "remoto" como o fato
# geografico primario e o pais como acessorio, quando a prioridade declarada e o
# contrario — "receber em moeda forte, trabalhando do Brasil ou de qualquer lugar".
#
# -> `geografia_do_location()` decide SO pelo campo estruturado, com faixa propria
#    e dominante, e a palavra "remote" deixa de ser condicao necessaria. O corpo do
#    anuncio continua sem voto (Bug 1) e a penalidade de remoto restrito continua
#    ganhando de tudo (Bug 12).

# Bug 22 — "America Latina" nao e um lugar so, e ele mora em UM deles.
# O Bug 21 juntou num regex unico as REGIOES ("LatAm", "South America", "Americas")
# e os PAISES vizinhos ("Argentina", "Colombia", "Bogota", "Santiago"). Sao coisas
# diferentes para ele. "Latin America - Remote" e uma empresa dizendo que contrata na
# regiao, e o Brasil esta dentro. "Bogota, Colombia" e uma vaga presencial na Colombia,
# e ele precisaria de autorizacao de trabalho colombiana exatamente como precisaria de
# uma alema. A regressao do Bug 21 mostrou o custo: das 254 vagas que passaram a entrar
# so pela geografia, 20 tinham location "Argentina", 9 "Colombia", 5 "Bogota, Colombia".
# A propria Sezzle publica a MESMA vaga em "Brazil, Remote" e em "Argentina, Remote" —
# a triagem do ciclo 6 arquivou a versao argentina a mao, uma por uma.
#
# -> pais vizinho so conta quando vem ACOMPANHADO de uma regiao ("Latin America -
#    Remote, Bogota") ou da palavra "remote" sem restricao. Sozinho, e vaga local.
LOC_REGIAO = re.compile(
    r"\b(brazil|brasil|latam|latin america|south america|americas|s[aã]o paulo|"
    r"rio de janeiro|belo horizonte|curitiba|porto alegre|florian[oó]polis|recife|"
    r"salvador|bras[ií]lia)\b", re.I)

LOC_PAIS_VIZINHO = re.compile(
    r"\b(argentina|buenos aires|colombia|bogot[aá]|chile|santiago|"
    r"peru|lima|uruguay|montevideo|paraguay|asunci[oó]n|ecuador|quito)\b", re.I)


def loc_americas(l):
    """True quando o location declara a geografia DELE, nao a de um vizinho.

    Regiao vale sozinha. Pais vizinho so vale acompanhado de regiao — senao e uma
    vaga presencial num pais onde ele nao tem autorizacao de trabalho.
    """
    if LOC_REGIAO.search(l or ""):
        return True
    return False


# Mantido para compatibilidade com quem importa o nome antigo (c6_varredura.py).
LOC_AMERICAS = LOC_REGIAO

# Remoto sem pais: "Global", "Worldwide", "Anywhere". "Global" sozinho so vale se
# for o location INTEIRO — a DoubleVerify escreve "NYC Global HQ", que e o endereco
# da sede em Nova York, nao uma promessa de contratacao global. Mesma classe do
# Bug 19: a palavra existe, o referente e outro.
LOC_GLOBAL = re.compile(
    r"\b(worldwide|anywhere|global remote|remote\s*[-–]\s*global|any timezone)\b", re.I)



# ---------------------------------------------------------------------------
# Declaracao de contratacao global no CORPO, com as duas guardas dos Bugs 14 e 19.
# Vivia em triage.py e passou para ca no Bug 23, porque agora os DOIS estagios
# precisam da mesma leitura — e duas copias do mesmo regex divergem, que foi
# exatamente o Bug 8 (assimetria de evidencia entre visto e remoto).
# triage.py importa daqui.
# ---------------------------------------------------------------------------
GLOBAL_FORTE = ["we hire globally", "hire from anywhere", "anywhere in the world",
                "we hire from anywhere", "hire people anywhere"]

# Bug 14 — "anywhere in the world" tambem e o texto do beneficio de WORKATION.
# A RTB House (DSP polonesa, times so na Polonia) escreve "work abroad from anywhere
# in the world for up to two months each year"; a Quantexa, "Spend up to 2 months
# working outside of your country of employment ... 'Work from Anywhere' policy"; a
# Synthesia, "you can work from anywhere (within reason) in the world for up to 60
# days per year". Nenhuma das tres contrata de qualquer lugar — as tres oferecem
# ferias trabalhando. Como o fato de empresa se PROPAGA para todas as vagas dela,
# um unico casamento errado contamina o board inteiro daquela empresa.
# Mesma classe do Bug 5 (patrocinio de coworking lido como visto): a frase existe,
# o contexto e outro. Aqui o marcador do contexto errado e o LIMITE DE DURACAO.
GLOBAL_FALSO = re.compile(
    r"(up to|for)\s+(\d+|one|two|three|four|five|six|a|an)\s*[\w-]{0,10}\s*"
    r"(day|days|week|weeks|month|months)"
    r"|\b(per|each|every|a)\s+(year|month)\b"
    r"|workation|temporarily|while (you )?travel|on vacation|during your holiday",
    re.I)


# Bug 19 — "anywhere in the world" tambem e o texto do PRODUTO e do bloco de beneficios.
# GLOBAL_FALSO (Bug 14) so pega o contexto de workation, porque procura LIMITE DE DURACAO.
# Nao pega os dois outros contextos errados, que o ciclo 4 encontrou:
#   Tailscale: "securely connect people, devices, and workloads anywhere in the world"
#     — e a descricao do PRODUTO. Marcou a empresa inteira como contratante global.
#   Replit: "the apps and agents they ship can transact reliably anywhere in the world"
#     — idem, e o produto que transaciona, nao a empresa que contrata.
#   Hostinger: "Work on your terms, whether from the comfort of home or anywhere in the
#     world. With a home office budget..." — e o bloco de BENEFICIO, e todas as vagas
#     dela dizem "Based in Lithuania" / "Based in Poland" no proprio titulo.
# Nao da para enumerar os contextos errados; da para exigir o contexto CERTO. A frase so
# vale como fato de contratacao se a janela falar de contratacao, vaga ou localizacao.
# Mesma classe dos Bugs 5, 8 e 14: a frase existe, o referente e outro.
GLOBAL_CONTEXTO = re.compile(
    r"\b(we hire|hiring|candidates?|applicants?|this role|this position|remote|location"
    r"|you can be (located|based)|employees|team members|work from|new hires|join us from)\b",
    re.I)



# Bug 23 — o campo `location` pode estar ERRADO, e o corpo as vezes diz isso.
# A regressao do Bug 21 derrubou duas vagas ja confirmadas como PRIORIDADE 2:
#   verve, location "US - Remote", corpo: "This position is a contract role and can
#     work remotely anywhere in the US or outside of the US."
#   remotecom, location "Remote-Canada", corpo: "Location: Anywhere in the world"
# Nos dois casos o campo estruturado nomeia um pais e o TEXTO desmente. O Bug 12
# (penalidade de remoto restrito) esta certo por padrao — foi ele que tirou dezenas de
# "Remote - US" do funil. Mas ele nao pode ser inapelavel quando o proprio anuncio
# declara o contrario em frase explicita.
#
# O resgate reusa as guardas do Bug 19: a frase global so conta se NAO for workation
# (GLOBAL_FALSO) e se a janela ao redor falar de contratacao (GLOBAL_CONTEXTO). Sem
# essas duas guardas isto reabriria o Bug 1 — geografia lida do corpo.
def desmentido_pelo_corpo(job):
    """Frase global explicita, em contexto de contratacao, contra um location restrito."""
    t = str(job.get("body") or "").lower()
    if not t:
        return None
    for f in GLOBAL_FORTE + ["outside of the us", "anywhere in the world"]:
        i = t.find(f)
        if i < 0:
            continue
        janela = t[max(0, i - 140):i + 140]
        if GLOBAL_FALSO.search(janela):
            continue
        if not GLOBAL_CONTEXTO.search(janela):
            continue
        return t[max(0, i - 60):i + 80].strip()
    return None



# ---------------------------------------------------------------------------
# Bug 25 — geografia certa, moeda errada: escritorio local nao paga em dolar.
#
# O Bug 21 deu peso dominante a geografia declarada, com a premissa escrita no proprio
# comentario: "empresa ESTRANGEIRA dizendo onde contrata". A coleta das 22 empresas
# novas do ciclo 6 quebrou a premissa. Nubank com location "Sao Paulo" pontuou 59;
# QuintoAndar "Brasil", 60; Wildlife Studios "Sao Paulo, Sao Paulo, Brazil", 54; Brex
# "Sao Paulo, Sao Paulo, Brazil". Sao dezenas de vagas no topo do funil que sao CLT em
# REAIS — exatamente o que a prioridade numero 1 dele exclui: "uma vaga que pague em
# euro/dolar".
#
# A primeira tentativa foi inferir a NACIONALIDADE da empresa pela composicao do board.
# Nao funciona e nem e a pergunta certa: o Brex e americano e a vaga dele em Sao Paulo
# tambem paga na moeda local, porque existe entidade juridica brasileira contratando. O que
# decide nao e de onde a empresa e — e se a vaga esta num ESCRITORIO no Brasil ou numa
# declaracao REMOTA de onde a empresa contrata.
#
#   "Sao Paulo" / "Sao Paulo, SP, Brazil" / "Brasil" ....... escritorio -> CLT na moeda local
#   "Brazil, Remote" / "Remote - Brazil" / "Latin America" .. alcance estrangeiro -> USD
#
# A diferenca esta escrita no proprio campo: a palavra "remote". Sezzle escreve
# "Brazil, Remote"; Constructor, "Remote - Brazil"; Thanx, "Remote - Brazil & Argentina".
# Nubank escreve "Sao Paulo". Nenhuma inferencia externa e necessaria.
# O marcador de escritorio e a CIDADE, nao o pais. Pais sozinho e ambiguo e tem de
# ficar de fora: a Mindrift publica "Brazil" para trabalho freelance remoto pago em
# moeda forte, e a primeira versao deste fix derrubou essa vaga junto com as do Nubank.
# Cidade nomeada sem a palavra "remote" e endereco de escritorio; pais nomeado sozinho
# e so o pais. Na duvida, o bonus fica — falso positivo custa uma leitura, falso
# negativo custa uma vaga.
BR_CIDADE = re.compile(
    r"\b(s[aã]o paulo|rio de janeiro|belo horizonte|curitiba|porto alegre|"
    r"florian[oó]polis|recife|salvador|bras[ií]lia|campinas|osasco|barueri)\b", re.I)
BR_PAIS = re.compile(r"\b(brazil|brasil)\b", re.I)


def escritorio_no_brasil(loc):
    """Cidade brasileira nomeada SEM declaracao de remoto — escritorio, paga na moeda local."""
    l = (loc or "").lower()
    if not BR_CIDADE.search(l):
        return False
    return not any(w in l for w in REMOTO)


def geografia_do_location(loc, remote_flag=False, desmentido=None, titulo=""):
    """Pontua a geografia SO pelo campo estruturado `location`.

    Devolve (pontos, motivo, alerta, eh_europa, eh_remoto). A ordem dos ramos e a
    ordem de prioridade declarada pelo candidato: (1) moeda forte sem visto, (2) Europa.
    """
    l = (loc or "").strip()
    ll = l.lower()
    eh_europa = any(w in ll for w in EUROPA)
    cidade_especifica = bool(re.search(r",\s*[A-Z]{2}\b|\(hq\)", l, re.I))
    eh_remoto = any(w in ll for w in REMOTO) or (bool(remote_flag) and not cidade_especifica)
    restrito = (any(w in ll for w in REMOTO_RESTRITO)
                or bool(REMOTO_RESTRITO_RE.search(ll)))
    americas = loc_americas(ll)
    vizinho = bool(LOC_PAIS_VIZINHO.search(ll)) and not americas
    # Bug 22b: a empresa costuma carimbar a regiao no TITULO — a Upgrade publica
    # "Senior QA Automation Engineer - Product (LATAM)" com location "Argentina
    # (Remote)". O titulo e campo estruturado tanto quanto o location, entao a regiao
    # nomeada nele RESGATA o pais vizinho. Nao reabre o Bug 1: o titulo nao CRIA
    # geografia onde nao ha, so desempata um location de pais vizinho.
    if vizinho and LOC_REGIAO.search(titulo or ""):
        americas, vizinho = True, False
    global_ = bool(LOC_GLOBAL.search(ll)) or ll in ("global", "remote (global)", "remote, global")

    # Restrito ganha de tudo, menos quando as Americas estao nomeadas junto
    # ("Latam or Europe", "Americas / Canada"). Bug 12 continua valendo.
    if restrito and not americas and not global_:
        if desmentido:
            # Bug 23: o corpo desmente o campo. Nao vai para a faixa das Americas —
            # vai para a faixa do "remoto sem pais", porque a declaracao existe mas o
            # campo estruturado continua dizendo outra coisa. Quem decide e a triagem.
            return 28, f"location diz '{l}' mas o corpo declara contratação global: \"{desmentido[:90]}\"", \
                   f"campo location e corpo se contradizem — confirmar", eh_europa, True
        return -35, None, f"remoto restrito a '{l}' — exige autorização de trabalho local", eh_europa, eh_remoto

    if americas:
        # A palavra "remote" nao e exigida: o campo location de uma empresa
        # estrangeira nomeando Brasil/LatAm JA e a declaracao de onde ela contrata.
        p = 45 if eh_remoto else 40
        return p, f"location declara as Américas ('{l}') — contratação de onde ele mora", None, eh_europa, True
    if global_:
        # Remoto global e tao bom quanto as Americas: nao depende de visto nem de fuso.
        return 45, f"location declara remoto global ('{l}')", None, eh_europa, True
    if vizinho:
        # Bug 22: pais latino-americano vizinho, sem regiao junto. Se e remoto, ainda
        # pode ser que contratem do Brasil, mas nao esta declarado — vale menos que
        # "remoto sem pais", porque o pais nomeado e um sinal ATIVO de onde eles querem
        # a pessoa. Se e presencial, esta fora: ele precisaria de visto argentino.
        if eh_remoto:
            return 20, None, f"location nomeia país vizinho ('{l}') — pode exigir residência local", eh_europa, True
        return -25, None, f"presencial em '{l}' — exige autorização de trabalho local, como a Europa", eh_europa, False
    if eh_remoto and eh_europa:
        return 35, f"remoto dentro da Europa ('{l}')", None, eh_europa, True
    if eh_remoto:
        return 28, f"remoto sem país declarado ('{l}') — confirmar se contrata do Brasil", None, eh_europa, True
    if eh_europa:
        return 30, f"presencial/híbrido na Europa ('{l}') — exige realocação", None, eh_europa, False
    if not l:
        return 0, None, "campo location vazio — geografia não pôde ser lida", False, False
    return -20, None, f"location '{l}' não é Europa, não é remoto e não é as Américas", eh_europa, eh_remoto


def _txt(job):
    return " ".join(str(job.get(k) or "") for k in ("title", "location", "body")).lower()


def score(job):
    t = _txt(job)
    titulo = (job.get("title") or "").lower()
    loc = (job.get("location") or "").lower()
    pts, motivos, alertas = 0, [], []

    # Precisa parecer vaga de engenharia
    if not any(k in titulo for k in ENG):
        return None
    # "engineer" sozinho não basta: pode ser engenharia mecânica, civil, aeroespacial.
    if not any(k in titulo for k in SOFTWARE_NO_TITULO):
        corpo = str(job.get("body") or "")
        if len(set(m.lower() for m in STACK_NO_CORPO.findall(corpo))) < 4:
            return None

    # ...e ser desenvolvimento de produto, nao suporte/pre-venda
    if any(k in titulo for k in ENG_FALSO):
        pts -= 30
        alertas.append("cargo de suporte/pré-venda, não desenvolvimento de produto")

    # --- Geografia (prioridade 1) — Bug 21 ---
    # Geografia sai do campo `location`, nunca do corpo (Bug 1), e agora tem faixa
    # propria: o campo estruturado decide sozinho, sem depender da palavra "remote".
    _desm = None
    if REMOTO_RESTRITO_RE.search(loc) and not loc_americas(loc):
        _desm = desmentido_pelo_corpo(job)
    gpts, gmotivo, galerta, eh_europa, eh_remoto = geografia_do_location(
        job.get("location"), job.get("remote"), _desm, job.get("title"))
    # Bug 25: escritorio no Brasil, sem declaracao de remoto, e vaga local na moeda local.
    # O bonus de geografia existe para a empresa que ALCANCA o Brasil de fora.
    if escritorio_no_brasil(loc):
        gpts = min(gpts, 0)
        gmotivo = None
        galerta = ("vaga presencial/hibrida em escritorio no Brasil — "
                   "provavel CLT na moeda local, nao moeda forte")
    pts += gpts
    if gmotivo:
        motivos.append(gmotivo)
    if galerta:
        alertas.append(galerta)

    # O corpo so entra como CONFIRMACAO de uma vaga que ja e remota pelo location —
    # nunca como fonte primaria. Bonus pequeno, para nao reabrir o Bug 1.
    if eh_remoto and not loc_americas(loc):
        if re.search(r"(hire|employ|work).{0,60}(latam|latin america|brazil|anywhere)", t):
            # +17 sobre os 28 do "remoto sem pais" fecha em 45 — a mesma faixa das
            # Americas. E o caso da Supabase ("We hire globally", location so "Remote"):
            # sem esse bonus a declaracao de contratacao global no corpo nao valeria nada,
            # e quatro PRIORIDADE 1 dela cairiam abaixo do corte.
            pts += 17
            motivos.append("corpo confirma contratação em LatAm/qualquer lugar")

    # --- Visto e realocação ---
    achou_visa = sinal_de_visto(t)
    if achou_visa and (eh_europa or eh_remoto):
        pts += 15; motivos.append(f"sinal de visto/realocação: \"{achou_visa}\"")
    elif achou_visa:
        motivos.append(f"menciona \"{achou_visa}\" mas a vaga não é Europa nem remota")

    bloq = impedimento(t)
    if bloq:
        pts -= 60
        alertas.append(f"IMPEDIMENTO no texto: \"{bloq}\"")

    # --- Stack ---
    casou = [(k, v) for k, v in STACK.items() if re.search(rf"\b{re.escape(k)}", t)]
    stack_pts = min(sum(v for _, v in casou), 30)
    pts += stack_pts
    if casou:
        top = sorted(casou, key=lambda x: -x[1])[:6]
        motivos.append("stack: " + ", ".join(k for k, _ in top))

    # --- Senioridade vs 2,5 anos ---
    if any(k in titulo for k in SENIOR):
        pts -= 12; alertas.append("anúncio pede senior/staff — você tem ~2,5 anos")
    if any(k in titulo for k in JUNIOR):
        pts += 12; motivos.append("nível compatível com seu tempo de casa")
    m = re.search(r"(\d+)\+?\s*(?:\+|to|-)?\s*(?:years|yrs|anos)", t)
    if m:
        anos = int(m.group(1))
        if anos >= 5:
            pts -= 15; alertas.append(f"pede {anos}+ anos")
        elif anos >= 4:
            pts -= 8; alertas.append(f"pede {anos}+ anos")
        elif anos <= 3:
            pts += 8; motivos.append(f"pede {anos}+ anos — você atende")

    job = dict(job)
    job.update(score=pts, motivos=motivos, alertas=alertas,
               europa=eh_europa, remoto=eh_remoto)
    return job


# --- Filtro duro planejado: sponsors reconhecidos pelo IND (Holanda) ---
# O esquema Highly Skilled Migrant so funciona se o EMPREGADOR estiver no registro
# publico do IND (~12 mil empresas, atualizado mensalmente). Empresa fora da lista
# nao consegue patrocinar, por melhor que a vaga pareca.
# Registro: https://ind.nl/en/public-register-recognised-sponsors/public-register-regular-labour-and-highly-skilled-migrants
# TODO: baixar o registro, normalizar razao social e casar com o nome da empresa.
IND_SPONSORS = set()  # preencher


def sponsor_holandes(empresa):
    """None = registro ainda nao carregado; True/False quando estiver."""
    if not IND_SPONSORS:
        return None
    return empresa.strip().lower() in IND_SPONSORS


def geografia_dominante(job):
    """True quando o campo `location` sozinho ja justifica a leitura da vaga.

    Bug 21, segunda metade: nao basta pontuar melhor a geografia declarada — ela
    precisa poder ENTRAR no funil sozinha. O corte de 45 e calibrado para stack e
    senioridade; quando a evidencia mais forte do anuncio e o campo `location`, o
    corte trabalha CONTRA a prioridade numero 1 do candidato. As oito PRIORIDADE 1 que
    ainda ficam abaixo de 45 depois do Bug 21 (Sticker Mule, Tether, TRM Labs,
    Constructor x2, Thanx, Bitso x2) sao todas assim: geografia perfeita, penalizadas
    por "senior" no titulo ou por stack pouco citada.

    O ciclo 5 fez essa varredura A MAO e tirou dela 9 das 18 PRIORIDADE 1 do ciclo.
    Aqui ela vira codigo.
    """
    loc = (job.get("location") or "")
    l = loc.lower()
    if escritorio_no_brasil(l):
        return False                                  # Bug 25
    if REMOTO_RESTRITO_RE.search(l) and not loc_americas(l):
        return bool(desmentido_pelo_corpo(job))      # Bug 23
    if loc_americas(l) or LOC_GLOBAL.search(l):
        return True
    if LOC_PAIS_VIZINHO.search(l) and LOC_REGIAO.search(job.get("title") or ""):
        return True                                   # Bug 22b
    if l.strip() in ("global", "remote (global)", "remote, global"):
        return True
    # Remoto SEM pais nomeado tambem entra: e a forma mais comum de escrever a
    # geografia que mais interessa a ele (nao depende de visto), e o corte de 45
    # derrubava quatro PRIORIDADE 1 escritas exatamente assim — Sticker Mule
    # ("Fully remote from 40+ countries", $150-250k USD), a Tether "Bare Developer
    # (100% Remote - Worldwide)" e duas da Constructor com faixa em USD publicada.
    return bool(re.fullmatch(r"(100% )?remote( job| work| position| \(global\))?", l.strip()))


def rank(jobs, minimo=45):
    out = [s for s in (score(j) for j in jobs)
           if s and (s["score"] >= minimo or geografia_dominante(s))]
    return sorted(out, key=lambda j: -j["score"])

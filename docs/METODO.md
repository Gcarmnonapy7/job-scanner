# O método

Três ideias sustentam o projeto. Se você for mudar alguma coisa, mude sabendo
qual delas está mexendo.

## 1. Citação literal ou o campo não vale

Todo campo que a triagem preenche precisa de uma **frase literal do anúncio** que
o sustente. Sem citação, `validar()` rebaixa o campo para `unclear`.

Parece burocracia até você ver a taxa de erro sem isso. Estes foram todos erros
reais, e todos têm a mesma forma — **a palavra existe, o referente é outro**:

| o que o filtro leu | o que o anúncio dizia |
|---|---|
| patrocínio de visto | *"home office equipment **sponsorship**"* |
| contratação global | *"work from **anywhere in the world** for up to 60 days"* (workation) |
| contratação global | *"connect workloads **anywhere in the world**"* (descrição do produto) |
| exige contador (CPA) | *"CPI, **CPA**, ROAS"* (Cost Per Acquisition, em adtech) |
| a empresa certa | slug plausível trouxe outra empresa de nome parecido |

A citação é o que permite conferir de olho. Citação cortada no meio da palavra
não serve — foi um bug (nº 32) e a correção foi encostar o recorte no limite da
frase.

## 2. Dois eixos, não um score só

```
elegibilidade  →  você CONSEGUE ser contratado?   (geografia, visto, moeda)
encaixe        →  o trabalho é o que você faz?    (stack, cargo, senioridade)
```

Elegibilidade manda: sem ela, encaixe não importa. E os dois **não** viram uma
nota única, porque respondem perguntas diferentes e erram de formas diferentes.

A elegibilidade se divide ainda em duas rotas, que a maioria dos projetos junta e
que fazem toda a diferença:

- `VIAVEL_REMOTO` — você continua onde está, recebendo em moeda forte
- `VIAVEL_VISTO` — você muda de país

Juntar as duas faz uma vaga remota em dólar e uma mudança para outro continente
aparecerem idênticas na lista.

## 3. A assimetria se inverte entre os dois eixos

Esta é a parte que quase ninguém acerta de primeira, e é o que mais mudou o
resultado.

**Em elegibilidade, erre para cima.** Um falso negativo apaga uma vaga viável que
você nunca mais vê. Um falso positivo custa uma leitura. Então moeda ausente não
elimina: é uma pergunta de um e-mail, não um impedimento.

**Em encaixe, erre para baixo.** Um falso positivo custa o seu tempo numa
candidatura inútil — escrever carta, ajustar CV, preencher formulário, esperar.
Então `FORTE` é conservador: exigência de linguagem primária que você não tem, ou
de profissão anterior, elimina de saída.

Ignorar isso produziu o pior sintoma do projeto: numa amostra de 7 vagas lidas à
mão no topo da lista, **5 exigiam algo que o candidato não tinha** — e as 7
tinham a mesma nota máxima. Ao mesmo tempo, a vaga cujo stack era idêntico ao
dele estava um degrau abaixo, rebaixada por pedir mais anos.

## O que NÃO automatizar

Autorização de trabalho, necessidade de patrocínio de visto, status migratório e
demografia. Resposta errada nesses campos não é bug: é declaração falsa em nome
de alguém, e pode contaminar um processo de visto depois. O dossiê marca com ⚠ e
deixa em branco de propósito.

## Onde o dinheiro é gasto

Buscar é grátis: centenas de boards saem em um minuto. O custo inteiro está em
**quantos anúncios um modelo precisa ler**. Toda otimização que vale a pena se
mede em "quantas leituras isso evita sem perder uma vaga boa".

Três que valeram, medidas num acervo de ~1.200 vagas lidas:

- **Deduplicar por conteúdo, não por URL** — 19% das leituras eram o mesmo
  anúncio republicado em várias cidades.
- **Digest antes de ler** — as frases que decidem cabem em 18% do corpo bruto.
- **Elegibilidade é da empresa, encaixe é da vaga** — `visa_sponsorship` é
  constante em 92% das empresas. Deduzir uma vez por empresa em vez de uma vez
  por anúncio.

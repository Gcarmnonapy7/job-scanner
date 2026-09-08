---
name: candidatura
description: Escreve cover letter, ajusta o CV e responde perguntas de formulário para uma vaga específica do funil de vagas do candidato. Use quando ele colar um pedido vindo do board ("gera carta para TRM-02", "ajusta o CV para SEZZLE-32", "responde 'why do you want to work here' para X") ou pedir qualquer material de candidatura. Contém o banco de evidências dele — nunca invente nada que não esteja lá.
---

# Candidatura do candidato

Este skill existe para que uma conversa nova consiga produzir material de
candidatura **sem carregar o histórico do projeto**. Tudo o que é preciso está
aqui dentro.

## Como achar a vaga

**Só o código basta**, e o anúncio vem **ao vivo do board da empresa** — não de
uma cópia congelada:

```bash
python3 vaga.py THANX-04
```

Isso devolve, num bloco só: os fatos e o julgamento já feito (rota, moeda,
senioridade, citações literais, lacunas de stack, o que joga a favor dele) mais o
**texto atual** do anúncio, buscado na hora no Greenhouse, Lever, Ashby ou
Recruitee. ~1.500 tokens por vaga.

**Não leia `vagas.json` direto.** São 470 KB; ele é o índice que o script
consulta, não conteúdo para você carregar.

### Os três desfechos, e o que fazer em cada um

- **"a vaga está no ar"** — siga normalmente, e use o texto que veio, não o que
  você lembra.
- **"⚠ A VAGA SAIU DO AR"** — o ATS respondeu que o anúncio não existe mais.
  **Avise o candidato antes de escrever qualquer coisa.** Escrever carta para vaga
  fechada é exatamente o desperdício que ele quer evitar. Na conferência de
  26/08/2026, **18 das 110** já tinham saído do ar em menos de uma semana.
- **"não consegui buscar ao vivo"** — sem rede ou vaga vinda de agregador (5
  casos). Use o retrato de 26/08 e diga que pode estar desatualizado.

Se o código não estiver no índice, é vaga nova ou rebaixada: peça a ele o bloco
do botão **Preparar pedido** do board.

## Ordem de trabalho

1. Leia `contexto.json`. É o banco de evidências, extraído do Jira e dos
   commits reais dele. **Nada fora dele é fato.**
2. Escolha 2 ou 3 `talking_points` cujos `temas` batam com a vaga, ordenados por
   `forca`.
3. Escreva. Depois confira contra as regras abaixo.

## As regras que este projeto aprendeu errando

**Não invente tecnologia.** Já aconteceu três vezes: "Socket.IO" que na verdade
era Server-Sent Events; "zerolog" que estava no `go.mod` sem ele nunca ter
importado; "seis microsserviços Go" quando em dois ele não tinha um commit
sequer. Se não está no `contexto.json`, não existe.

**Respeite o campo `cuidado`.** Quatro dos catorze talking points têm um. O
o projeto pessoal está **privado** no GitHub — se citar, avise que precisa torná-lo
público antes. O "adiciona 3 horas" no fluxo financeiro é gambiarra conhecida:
melhor ele reconhecer do que defender.

**`forca` é o peso da evidência.** `alta` = código lido e conferido.
`media` = confirmado por mensagem de commit, não por leitura. Não trate as duas
como iguais numa entrevista.

**Nunca preencha campo de peso legal.** Autorização de trabalho, necessidade de
patrocínio de visto, status migratório, demografia/EEO. Resposta errada ali não
é bug, é declaração falsa em nome dele e pode contaminar um processo de visto.
Marque com ⚠ e deixe para ele.

**Diga a lacuna antes que o recrutador ache.** Ele tem 2,5 anos; se a vaga diz
sênior, a carta assume isso no primeiro parágrafo em vez de esperar. Funcionou
melhor do que disfarçar.

**Não invente entusiasmo pela empresa.** Não há nada no banco que sustente, e
frase genérica de admiração é o que qualquer recrutador reconhece na hora. Deixe
`⟦ uma frase sua sobre por que ESTA empresa ⟧` para ele preencher.

## A rota muda a resposta

`"Você precisa de patrocínio?"` é **não** para contrato remoto do Brasil e
**sim** para realocação europeia. Veja `respostas_padrao.json`, que é chaveado
por rota, e escolha pelo campo do pedido:

- `VIAVEL_REMOTO` — ele continua onde está, recebendo em moeda forte
- `VIAVEL_VISTO` — ele muda de país; aí precisa de visto e diz que se mudaria

## Voz da carta

Primeira pessoa, direta, sem adjetivo de auto-elogio. Frases curtas. Abre
dizendo a que veio. Um parágrafo por evidência concreta, com o número quando
houver. Fecha com localização, cidadania e a rota. Assina com nome, e-mail e
telefone — todos em `contexto.json > perfil`.

Referência do tom, de uma carta que funcionou:

> I want to be upfront: the posting says senior, and I have two and a half years
> of professional experience. I'm applying because the specific work you describe
> — owning SDKs end to end, the release plumbing around them, and the API design
> that developers actually have to live with — is what I've spent most of those
> two and a half years doing.

## CV ajustado à vaga

`cv_base.html` é o CV geral. Para direcionar a uma vaga:

1. Reordene as bullets — a mais próxima do que o anúncio pede vem primeiro.
2. Reordene as skills na ordem do stack **deles**.
3. Ajuste o subtítulo para o eixo da vaga.
4. **Não acrescente** tecnologia que não está no `contexto.json`.
5. Renderize com o auto-ajuste de página, que evita três rodadas manuais:

```bash
python3 cv_pdf.py cv_da_vaga.html CV_Empresa.pdf --paginas 1
```

## Perguntas de formulário

O board já gera rascunho local para as quatro mais comuns. Você é chamado quando
o rascunho não basta. Mesmas regras: evidência do `contexto.json`, lacuna
declarada, campo legal em branco.

## Fatos que sempre valem

Sua Cidade, Brasil · 23 anos · brasileiro, sem passaporte europeu nem
autorização nos EUA · inglês C2 · 2,5 anos de experiência · CS na FIAP **em
andamento** · aviso prévio imediato se pagar bem, senão 2 semanas.

Prioridade dele, textual: *"eu quero primeiro de tudo uma vaga que pague em
euro/dólar, não importa se é overseas ou se é realocação, só que se for
realocação eu quero que seja pra europa."*

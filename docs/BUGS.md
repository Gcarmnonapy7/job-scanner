# Catálogo de erros

38 bugs corrigidos, quase todos encontrados por leitura manual depois que o funil
já dava a resposta errada com confiança. Estão aqui porque **é a parte cara**: o
código você reescreve numa tarde, esta lista custou semanas.

Uma família domina o catálogo, e vale nomeá-la: **a palavra existe, o referente é
outro.** Se você for adaptar este projeto, é o erro que você vai cometer.

## Geografia e elegibilidade

| # | O erro | A correção |
|---|---|---|
| 1 | Geografia lida do corpo do anúncio, onde compete com boilerplate | Geografia só do campo `location` |
| 3 | Confiar no `isRemote` do ATS | Ignorar; ler o texto |
| 4 | "Remote" tratado como global | Remoto tem país até prova em contrário |
| 5 | `sponsorship` casando com *"home office equipment sponsorship"* | Frase, não palavra; contexto de imigração |
| 6 | Frases de impedimento em variantes não previstas, e negadas | Lista de frases + regex de negação |
| 8 | Evidência exigida para visto, dispensada para remoto | Mesmo rigor nos dois |
| 12 | `"Remote - US"` escapando da penalidade | Remoto restrito a país perde de tudo |
| 14 | *"anywhere in the world"* que era **workation** | Exigir ausência de limite de duração |
| 17 | Moeda exigida como eliminatória afundava as melhores vagas | Moeda ausente ≠ moeda errada |
| 19 | *"anywhere in the world"* na descrição do **produto** e no bloco de **benefício** | Exigir contexto de contratação na janela |
| 21 | Campo `location` sem peso próprio: vaga em "Rio de Janeiro" pontuava **−6** | Faixa própria e dominante para o campo estruturado |
| 22 | Região ("LatAm") e país vizinho ("Bogotá") no mesmo regex | Separar: região vale, país vizinho exige remoto |
| 23 | `location` dizia "US - Remote" e o corpo dizia *"or outside of the US"* | Resgate quando o corpo desmente, com as guardas do 19 |
| 25 | "São Paulo" publicado por empresa local = salário local | Cidade sem "remote" é escritório, não alcance |
| 33 | `VIAVEL` juntava "trabalha de onde está" e "muda de país" | Duas rotas separadas |

## Cargo e encaixe

| # | O erro | A correção |
|---|---|---|
| 2 | Lista negra de títulos em vez de lista branca | Whitelist |
| 9 | "Engineer" aeroespacial entrando como software | Exigir marcador de software no título ou stack no corpo |
| 13, 18 | "Solution Engineer", "Success Engineer" — pré-venda | Lista de cargos comerciais |
| 24 | Vocabulário de stack sem banco de dados: uma vaga de Postgres distribuído extraía **um** termo | Adicionar postgres, redis, kafka, graphql, terraform |
| 34 | Encaixe não media stack: mobile e iOS recebiam nota máxima | Eixo de stack, com eliminatório separado de secundário |
| 35 | O sistema só sabia subtrair | Bônus por stack que bate, domínio e uso de LLM |
| 36 | Razão coletada e **ignorada**: 170 registros diziam `FORTE` exibindo a penalidade ao lado | Senioridade rebaixa sozinha |
| 37 | Pré-requisito não-técnico invisível ao schema (*"prior experience as an accountant"*) | Campo novo + detector |
| 38 | Especialidade declarada no **título** escapava do detector de corpo | Título é campo estruturado; mobile/ML/embarcado eliminam |

### O detector de stack levou quatro rodadas

Primeira versão: 935 de 1.209 vagas com "stack ausente". As três causas, todas da
mesma família:

- **Vitrine da empresa lida como requisito** — a seção "nosso stack" listava
  Kubernetes oito itens depois do cabeçalho, fora da janela de exclusão.
- **Lista com alternativa** — *"at least one of Python, Java, Go"* marcava Python
  como lacuna numa vaga que aceita Java ou Go. Sozinho, 460 falsos positivos.
- **Exemplificação aberta** — *"modern web frameworks (Rails, Django, or similar)"*.

E a correção gerou um falso **negativo**: *"advanced knowledge of Python
development, ... with familiarity with Golang as a welcome plus"*. Lendo a frase
inteira, o "plus" perdoava o Python — mas o "plus" era do Golang. Marca de
desejável passou a ser lida **junto ao termo**, não na frase toda.

## Descoberta de empresas

| # | O erro | A correção |
|---|---|---|
| 16 | Slug plausível trazia empresa errada, e ela entrava no registro **permanente** | Nome de 2+ palavras tem de aparecer como frase no board |
| 26 | A exceção do 16 ("nome de uma palavra, não há o que conferir") era o próprio buraco | Host próprio, ou menção em 90%+ dos anúncios |
| 27 | Moeda local dependia de eu lembrar de escrever um prefixo mágico na nota | Regra estrutural no veredito |

## Dados e infraestrutura

| # | O erro | A correção |
|---|---|---|
| 7 | Truncar só o começo perdia visto e moeda, que ficam no rodapé | Cabeça + cauda |
| 10 | Nota de arquivo sem precedência sobre o cálculo | Nota manda |
| 11 | Campo `lists[].content` do Lever descartado | Concatenar |
| 15 | Dossiê sobrescrito **em silêncio** quando duas vagas tinham empresa+título iguais | Desempate por hash da URL |
| 20 | Uma vaga com score negativo estourava `StopIteration` e **nenhum** painel era gerado | Passo aberto embaixo |
| 28 | `id` duplicado em dois elementos: a página tentava descomprimir o texto de um botão | Checagem de `id` duplicado na geração |
| 29 | Publicar recarrega a aba; o board voltava ao filtro inicial e a vaga "sumia" | Vista salva e restaurada |
| 30 | Gravar a cada clique = uma recarga por caixinha marcada | Gravação explícita |
| 31 | Ler a lista criava 800 registros vazios de estado | Leitura sem efeito colateral |
| 32 | Citação de fato-de-empresa cortada no meio da palavra | Recorte em limite de frase, no texto original |

## O que os erros ensinam

1. **Campo estruturado ganha da prosa.** `location` e o título são declarações da
   empresa; o corpo é marketing.
2. **A mesma frase muda de sentido conforme quem a escreve e onde.** "Brasil"
   publicado por empresa estrangeira e por empresa local são mercados opostos.
3. **Erro silencioso é o caro.** Dossiê sobrescrito, empresa errada no registro,
   estado apagado por republicação — nenhum deu mensagem.
4. **Meça antes de corrigir.** Metade das "correções óbvias" testadas aqui piorou
   o resultado, e só a medição mostrou.

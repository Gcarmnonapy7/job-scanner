# vagas-scanner

Um funil para procurar vaga de dev em moeda forte — remota ou com realocação —
varrendo as APIs públicas dos ATS em vez de sites de emprego, e lendo cada
anúncio com **citação literal obrigatória** antes de dar qualquer veredito.

Não é um agregador. É um filtro com opinião, calibrado por leitura manual, que
existe para responder uma pergunta só: **em quais vagas vale gastar o seu tempo?**

## Por que não é mais um scraper

| | |
|---|---|
| **Fonte** | APIs JSON públicas de Greenhouse, Lever, Ashby, Recruitee, SmartRecruiters, Workable, Personio — não HTML |
| **Veredito** | dois eixos separados: *consegue ser contratado?* e *o trabalho é o que você faz?* |
| **Prova** | todo campo precisa de uma frase literal do anúncio; sem ela, vira `unclear` |
| **Viés** | erra para cima na elegibilidade, para baixo no encaixe — [e o porquê importa](docs/METODO.md) |
| **Saída** | um board HTML que guarda o seu progresso e monta os pedidos de CV e carta |

O valor real não está no código, está em [`docs/BUGS.md`](docs/BUGS.md): **38
erros documentados**, quase todos da mesma família — *a palavra existe no
anúncio, mas o referente é outro*. `sponsorship` que era de equipamento de home
office. `anywhere in the world` que era férias trabalhando. `CPA` que em adtech é
Cost Per Acquisition, não contador.

## Começando

```bash
git clone <este-repo> && cd vagas-scanner
pip install -r requirements.txt

cp perfil.exemplo.json perfil.json          # o ÚNICO arquivo com os seus dados
cp exemplos/experiencia.exemplo.json experiencia.json
```

`perfil.json` é onde vive tudo o que é seu: stack que você tem, stack que você
não tem, moedas aceitas, seu domínio, quantos anos de experiência. O código não
tem nada pessoal dentro — foi tirado de propósito.

Seja honesto no campo `stack.nao_tem_eliminatorio`. Inflar ali devolve para a
sua lista vagas que você não passa, que é exatamente o custo que este projeto
existe para cortar.

### O ciclo

```bash
python3 descobrir.py arquivo candidatos.txt   # 1. nomes de empresa -> boards
python3 coleta.py                             # 2. baixa as vagas dos boards
python3 match.py                              # 3. filtro determinístico e barato
python3 triagem.py --prepare                  # 4. escreve o lote para leitura
#    um modelo lê triagem_pendente.json e escreve triagem_respostas.json
python3 triagem.py --merge                    # 5. valida citações e dá o veredito
python3 reavaliar.py                          # 6. eixos de stack, domínio, bônus
python3 board.py                              # 7. gera o board
python3 regressao.py                          # 8. confere que nada bom caiu
```

Buscar é grátis — centenas de boards saem em um minuto. **O custo inteiro é
quantos anúncios um modelo precisa ler**, e é por isso que os passos 3 e 6 são
determinísticos: eles existem para o passo 4 ler menos.

### A triagem não exige API de LLM

`triagem.py --prepare` escreve o lote em disco; o modelo que você já usa lê o
arquivo e escreve as respostas; `--merge` valida. Serve para Claude Code, para um
modelo local via Ollama (`--backend ollama`) ou para qualquer coisa que leia e
escreva JSON. Foi desenhado assim porque o autor não queria depender de chave
de API para o pipeline rodar.

## O board

`board.py` gera uma página autocontida com as vagas dentro. Publicada como
artefato do Claude, ela **guarda o seu progresso na própria página**: seleção,
situação da candidatura, datas, notas e as respostas que você editar.

- Filtro por rota: *sem sair do país* × *com mudança de país*
- As citações literais na tela, que é onde elas servem
- **"Por que isso pode te custar tempo"** — especialidade errada, stack ausente,
  pré-requisito não-técnico
- Dossiês embutidos e baixáveis
- Botões que montam o pedido de CV ou carta para colar numa conversa nova

O truque de auto-reprodução está comentado no `board.py`: a página carrega uma
cópia de si mesma em base64 e se remonta ao gravar. Tem teste de ponto fixo — se
quebrar, cada gravação corrompe a página.

## O skill

`skill/` é um skill de Claude que escreve carta, ajusta o CV e responde
formulário para **uma** vaga, buscando o anúncio **ao vivo** no ATS. Se a vaga
saiu do ar, ele avisa antes de você escrever qualquer coisa — numa conferência
real, 18 de 110 vagas já tinham fechado em menos de uma semana.

Ele carrega o seu banco de evidências e a regra que não se negocia: **nada que
não esteja no banco entra no texto**.

## O que este projeto se recusa a fazer

**Não preenche campo de peso legal.** Autorização de trabalho, necessidade de
patrocínio de visto, status migratório, demografia. Resposta errada ali não é
bug: é declaração falsa em seu nome, e pode contaminar um processo de visto
depois. O dossiê marca com ⚠ e deixa em branco.

**Não envia candidatura sozinho.** ATS detecta submissão automatizada, e o
gargalo de quem procura vaga é precisão, não volume. O funil termina com o
material pronto ao lado do formulário — o botão de enviar é seu.

**Não inventa.** Nem tecnologia no CV, nem entusiasmo pela empresa na carta.
Onde falta base, fica um marcador para você preencher.

## Aviso

Os números citados na documentação vêm de uma execução real, com um perfil real,
num acervo de ~25 mil vagas. O seu vai ser diferente. As **proporções** (quanto
custa ler, quanto se perde por não medir) devem se manter; os absolutos, não.

Rode `regressao.py` depois de mexer em qualquer regra de pontuação. A pergunta
certa nem sempre é *"nada caiu?"* — quando você aperta o encaixe de propósito,
a pergunta é *"caíram as certas?"*.

## Licença

MIT.

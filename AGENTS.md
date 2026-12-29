# ladder-cnab240: guia para agentes e novos desenvolvedores

Biblioteca Python que gera arquivo de remessa e lê arquivo de retorno de
cobrança no padrão CNAB 240. Sem dependências em tempo de execução.

| O quê | Nome |
|---|---|
| Pacote no PyPI | `ladder-cnab240` |
| Módulo importado | `cnab240` |
| Repositório | `laddertech/cnab240`, branch `main` |
| Python | 3.10 ou superior |

Escreva código, documentação e commits em português. O repositório é público:
nunca inclua dados reais de clientes, pagadores ou contas em testes e exemplos.

## Comandos

```bash
python -m unittest discover          # testes, os mesmos do CI
python -m unittest tests.test_remessa_bancoob   # um arquivo só
uvx --from build pyproject-build     # monta o pacote em dist/ (ou: python -m build)
```

Os 9 testes pulados (`@unittest.skip`) já eram assim no projeto original.
`tox.ini`, `.travis.yml`, `run_tests.sh` e `requirements_dev.txt` são herança
do projeto original e não são usados: o que vale é `.github/workflows/ci-cd.yml`.

## Como funciona

- `cnab240/bancos/<banco>/specs/*.json`: o leiaute de cada banco. Cada JSON é
  um registro (header, segmentos P, Q, R, S, T, U, trailers) e lista os campos
  com posição, formato, decimais e valor padrão.
- `cnab240/registro.py`: transforma os JSON em classes e valida e formata os
  campos.
- `cnab240/tipos.py`: `Arquivo` > `Lote` > `Evento` (uma cobrança) > segmentos.
  É a entrada da biblioteca.
- `cnab240/errors.py`: exceções.
- `cnab240/eventos/` e `cnab240/lotes/`: código antigo, fora do fluxo de `Arquivo`.

`cnab240/bancos/__init__.py` carrega cada pasta de banco e cria
`banco.registros`. Pasta sem `specs` importa, mas não gera nem lê arquivo:
hoje `bnb`, `bradesco`, `brb`, `cecred`, `sicred` e `unicred`.
O Sicoob é o módulo `bancoob`.

A biblioteca só cuida do leiaute. Nosso número, dígitos verificadores, código
de barras, linha digitável, impressão do boleto e interpretação das
ocorrências do retorno são de quem a usa.

Para ver os campos de um registro:

```python
from cnab240.bancos import bancoob

for campo in bancoob.registros.SegmentoP()._campos.values():
    print(campo.nome, campo.inicio + 1, campo.fim, campo.formato, campo.decimais, campo.default)
```

## Cuidados

- **Nome de campo desconhecido é ignorado sem erro.** Confira a grafia no JSON.
- Campos `controle_*`, `servico_*` e `vazio*` passados por quem chama também
  são ignorados; a exceção é `servico_codigo_movimento` em `incluir_cobranca`.
- Campo sem `default` e não informado gera `CampoObrigatorioError`, mas só na
  hora de escrever o arquivo.
- Campo com decimais recebe `Decimal` com o número exato de casas:
  `Decimal('10.50')`, não `Decimal('10.5')`. Data é inteiro `DDMMAAAA`.
- Grave a remessa com `escrever()` ou `para_bytes()` (ANSI, cp1252, CR+LF).
  Gravar `str(arquivo)` em UTF-8 desloca as posições quando há acento.
- Para ler o retorno, abra com `codecs.open(caminho, encoding='cp1252')`. Com o
  `open()` comum, o arquivo não é lido e nenhum erro aparece.
- No retorno só são lidos os lotes de cobrança e os segmentos T e U.
- As mensagens de erro trazem o valor do campo, que pode ser dado pessoal:
  não grave em log.

## Alterar ou incluir um banco

1. Use o manual do banco como fonte. Não copie posições de outro banco nem as
   deduza de um arquivo de exemplo.
2. Crie ou edite os JSON em `specs/`. Os campos são escritos **na ordem
   alfabética das chaves** (`"01.3P"`, `"02.3P"`…), e não pela posição: a ordem
   das chaves tem que ser a das posições, sem buracos, somando 240.
3. Banco novo também precisa do `__init__.py` na pasta.
4. Para renomear um campo, mantenha o nome anterior em `"nomes_antigos"`.
5. Se o banco pede totais no trailer do lote, defina `TOTAIS_DO_LOTE` no
   `__init__.py` dele (exemplo: `bancoob`).
6. Inclua teste com dados fictícios que confira o tamanho de 240 e as posições.
7. Homologue com o banco antes de usar em produção.

## Pendências conhecidas

Precisam do manual do banco para corrigir:

- Caixa: a remessa não é gerada (header de lote incompleto).
- Santander: trailer de lote com 233 posições.
- Banco do Brasil: segmento S com 237 posições.

A remessa do Sicoob foi conferida com o leiaute oficial, mas ainda não passou
pelo validador do banco (dezembro de 2026).

## Publicar uma versão

A publicação sai pelo GitHub Actions, por Trusted Publishing: não há token nem
senha, e não se usa `twine upload` da máquina local.

1. Aumente `version` no `pyproject.toml` (único lugar com a versão).
2. Rode os testes, faça o commit e o push na `main` e espere o CI passar.
3. Crie a release, com a tag igual à versão e um `v` na frente:

   ```bash
   gh release create v0.2.1 --repo laddertech/cnab240 --target main \
     --title v0.2.1 --notes "O que mudou"
   ```

4. Acompanhe em `gh run list --repo laddertech/cnab240 --event release` e
   confira em https://pypi.org/project/ladder-cnab240/.

**Publicar não tem volta:** um número de versão não pode ser reutilizado, nem
depois de apagado. Agente só cria release com autorização explícita. Push na
`main` só testa e monta; quem publica é a release. O workflow não confere se a
tag bate com o `version`: vale o do `pyproject.toml`.

Se o `deploy` falhar, confira no PyPI se a versão chegou a sair. Se não saiu,
corrija a causa e rode de novo com `gh run rerun <id> --failed`. Se a correção for no código ou no workflow,
é preciso uma release nova. Erro `invalid-publisher` indica que o cadastro no
PyPI não bate com: owner `laddertech`, repositório `cnab240`, workflow
`ci-cd.yml`, ambiente `pypi`. Renomear qualquer um deles quebra a publicação.

# ladder-cnab240

Geração de arquivo de remessa e leitura de arquivo de retorno de cobrança no
padrão CNAB 240. Mantido pela Ladder a partir do projeto
[cnab240](https://github.com/TracyWebTech/cnab240), da Tracy Web Technologies.

```bash
pip install ladder-cnab240
```

O módulo continua se chamando `cnab240`. Não instale junto com o pacote
`cnab240` do PyPI (o projeto original): os dois usam o mesmo nome de módulo.

## Uso

```python
import codecs

from cnab240.bancos import bancoob  # Sicoob
from cnab240.tipos import Arquivo

# remessa
arquivo = Arquivo(bancoob, **dados_do_beneficiario)
arquivo.incluir_cobranca(**dados_do_titulo)
arquivo.escrever('remessa.rem')   # ANSI (cp1252), 240 posições por registro
conteudo = arquivo.para_bytes()   # ou os bytes, sem gravar em disco

# retorno
with codecs.open('retorno.ret', encoding='cp1252') as retorno:
    arquivo = Arquivo(bancoob, arquivo=retorno)
for lote in arquivo.lotes:
    for evento in lote.eventos:
        print(evento.codigo_evento, evento.nosso_numero)
```

Os nomes dos campos estão em `cnab240/bancos/<banco>/specs`.

## Bancos com leiaute

Banco do Brasil, Caixa, Cresol, HSBC, Itaú, Santander e Sicoob (`bancoob`).
Homologue com o banco antes de usar em produção.

Pendências conhecidas na remessa: Caixa (header de lote incompleto),
trailer de lote do Santander (233 posições) e segmento S do Banco do Brasil
(237 posições).

## Desenvolvimento e publicação

Estrutura do código, cuidados, inclusão de bancos e passo a passo para publicar
no PyPI: [AGENTS.md](https://github.com/laddertech/cnab240/blob/main/AGENTS.md).

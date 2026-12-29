# -*- coding: utf-8 -*-

import codecs
import os
import tempfile
import unittest
from decimal import Decimal, localcontext

from cnab240 import errors
from cnab240.bancos import bancoob, itau
from cnab240.tipos import Arquivo
from tests.data.itau_data import ARQS_DIRPATH, get_itau_data_from_dict

ARQUIVO = {
    'cedente_inscricao_tipo': 2,
    'cedente_inscricao_numero': 11222333000181,
    'cedente_agencia': 3007,
    'cedente_agencia_dv': '0',
    'cedente_conta': 12345,
    'cedente_conta_dv': '6',
    'cedente_nome': 'ESCOLA FICTICIA LTDA',
    'arquivo_data_de_geracao': 5012027,
    'arquivo_hora_de_geracao': 101500,
    'arquivo_sequencia': 1,
}


def cobranca(**campos):
    """Cobranca ficticia completa: o que o spec exige e nao foi informado
    recebe um valor qualquer do tipo certo."""
    dados = dict(ARQUIVO)
    dados.update(
        carteira_numero=1,
        valor_titulo=Decimal('10.50'),
        sacado_nome='PAGADOR FICTICIO',
        data_limite_pagamento=6032027,
    )
    dados.update(campos)
    for letra in 'PQRS':
        segmento = getattr(bancoob.registros, 'Segmento' + letra)
        for nome, campo in segmento._campos_cls.items():
            if campo.default is not None or nome in dados or \
                    nome.startswith(('controle_', 'servico_')):
                continue
            if campo.formato == 'alfa':
                dados[nome] = 'X'
            elif campo.decimais:
                dados[nome] = Decimal('0.00')
            else:
                dados[nome] = 1
    return dados


def remessa(*cobrancas):
    arquivo = Arquivo(bancoob, **ARQUIVO)
    for dados in cobrancas:
        arquivo.incluir_cobranca(**dados)
    return arquivo


def linhas(arquivo):
    return str(arquivo).split('\r\n')[:-1]


class TestRemessaBancoob(unittest.TestCase):
    def test_registros_com_240_posicoes(self):
        geradas = linhas(remessa(cobranca(), cobranca()))
        self.assertEqual({len(linha) for linha in geradas}, {240})

    def test_cobrancas_no_mesmo_lote(self):
        arquivo = remessa(cobranca(), cobranca(),
                          cobranca(servico_codigo_movimento=2))
        self.assertEqual(len(arquivo.lotes), 1)

        geradas = linhas(arquivo)
        detalhes = [linha for linha in geradas if linha[7] == '3']
        self.assertEqual([linha[13] for linha in detalhes], list('PQR' * 3))
        self.assertEqual([int(linha[8:13]) for linha in detalhes],
                         list(range(1, 10)))
        self.assertEqual({linha[3:7] for linha in detalhes}, {'0001'})
        self.assertEqual([linha[15:17] for linha in detalhes],
                         ['01'] * 6 + ['02'] * 3)
        # header e trailer do lote entram na conta dele; os do arquivo, na dele
        self.assertEqual(geradas[-2][17:23], '000011')
        self.assertEqual(geradas[-1][17:29], '000001' + '000013')

    def test_incluir_depois_de_escrever_usa_o_mesmo_lote(self):
        arquivo = remessa(cobranca())
        str(arquivo)
        arquivo.incluir_cobranca(**cobranca())
        self.assertEqual(len(arquivo.lotes), 1)

    def test_totais_do_lote(self):
        trailer = linhas(remessa(
            cobranca(), cobranca(valor_titulo=Decimal('4.25'))))[-2]
        self.assertEqual(trailer[23:29], '000002')
        self.assertEqual(trailer[29:46], '00000000000001475')
        self.assertEqual(set(trailer[46:115]), {'0'})

    def test_carteira_sem_mapa_nao_totaliza(self):
        trailer = linhas(remessa(cobranca(carteira_numero=9)))[-2]
        self.assertEqual(set(trailer[23:115]), {'0'})

    def test_data_limite_de_pagamento(self):
        segmento_r = linhas(remessa(cobranca()))[4]
        self.assertEqual(segmento_r[13], 'R')
        self.assertEqual(segmento_r[199:207], '06032027')

    def test_nome_antigo_da_data_limite(self):
        dados = cobranca(codigo_ocorrencia_sacado=7032027)
        del dados['data_limite_pagamento']
        self.assertEqual(linhas(remessa(dados))[4][199:207], '07032027')

        segmento = bancoob.registros.SegmentoR(data_limite_pagamento=6032027)
        self.assertEqual(segmento.codigo_ocorrencia_sacado, 6032027)

    def test_dois_nomes_vale_o_atual(self):
        for nomes in (('data_limite_pagamento', 'codigo_ocorrencia_sacado'),
                      ('codigo_ocorrencia_sacado', 'data_limite_pagamento')):
            valores = {'data_limite_pagamento': 6032027,
                       'codigo_ocorrencia_sacado': 7032027}
            segmento = bancoob.registros.SegmentoR(
                **{nome: valores[nome] for nome in nomes})
            self.assertEqual(segmento.data_limite_pagamento, 6032027)

    def test_total_que_nao_cabe(self):
        dados = cobranca(valor_titulo=Decimal('9999999999999.99'))
        with self.assertRaises(errors.NumDigitosExcedidoError):
            str(remessa(*[dados] * 101))

    def test_totais_acompanham_a_alteracao(self):
        arquivo = remessa(cobranca())
        str(arquivo)
        arquivo.incluir_cobranca(**cobranca())
        segmento_p = arquivo.lotes[0].eventos[0].segmentos[0]
        segmento_p.valor_titulo = Decimal('20.00')
        self.assertEqual(linhas(arquivo)[-2][23:46],
                         '000002' + '00000000000003050')

    def test_totais_depois_de_escrever_sem_totalizar(self):
        arquivo = remessa(cobranca(carteira_numero=9))
        str(arquivo)
        arquivo.incluir_cobranca(**cobranca())
        self.assertEqual(linhas(arquivo)[-2][23:46],
                         '000001' + '00000000000001050')

    def test_escrever_o_trailer_nao_zera_os_totais(self):
        arquivo = remessa(cobranca())
        antes = str(arquivo)
        str(arquivo.lotes[0].trailer)
        self.assertEqual(str(arquivo), antes)

    def test_total_informado_por_quem_chama(self):
        arquivo = remessa(cobranca())
        arquivo.lotes[0].trailer.cobrancasimples_quantidade_titulos = 7
        for _ in range(2):
            self.assertEqual(linhas(arquivo)[-2][23:46],
                             '000007' + '00000000000001050')

    def test_totais_nao_dependem_da_precisao_do_decimal(self):
        with localcontext() as contexto:
            contexto.prec = 5
            arquivo = remessa(cobranca(valor_titulo=Decimal('1234.56')))
            self.assertEqual(linhas(arquivo)[-2][29:46], '00000000000123456')

    def test_titulo_sem_valor_diz_o_campo(self):
        dados = cobranca()
        del dados['valor_titulo']
        arquivo = remessa(dados)
        with self.assertRaises(errors.CampoObrigatorioError) as contexto:
            str(arquivo)
        self.assertIn('valor_titulo', str(contexto.exception))

    def test_lote_cheio_abre_outro(self):
        arquivo = remessa(cobranca())
        cheio = arquivo.lotes[0]
        cheio.trailer.quantidade_registros = 99999 + 2 - 3
        arquivo.incluir_cobranca(**cobranca())
        self.assertEqual(cheio.eventos[-1].segmentos[-1]
                         .servico_numero_registro, 99999)
        arquivo.incluir_cobranca(**cobranca())
        self.assertEqual([len(lote.eventos) for lote in arquivo.lotes], [2, 1])
        self.assertEqual(arquivo.lotes[1].codigo, 2)

    def test_quebra_de_linha_no_campo(self):
        with self.assertRaises(errors.TipoError):
            cobranca_ruim = cobranca(sacado_nome='A\r\nB')
            remessa(cobranca_ruim)

    def test_nao_inclui_em_lote_de_retorno(self):
        caminho = os.path.join(ARQS_DIRPATH, 'cobranca_bancoob.ret')
        with codecs.open(caminho, encoding='latin-1') as retorno:
            arquivo = Arquivo(bancoob, arquivo=retorno)
        lidos = len(arquivo.lotes)
        self.assertIs(arquivo.encontrar_lote(1), arquivo.lotes[0])
        eventos = len(arquivo.lotes[0].eventos)
        arquivo.incluir_cobranca(**cobranca(cedente_agencia_conta_dv=''))
        self.assertEqual(len(arquivo.lotes), lidos + 1)
        self.assertEqual(len(arquivo.lotes[0].eventos), eventos)

    def test_escrever_em_ansi(self):
        arquivo = remessa(cobranca(sacado_nome=u'Jos\u00e9 Concei\u00e7\u00e3o'))
        with tempfile.TemporaryDirectory() as pasta:
            caminho = os.path.join(pasta, 'remessa.rem')
            arquivo.escrever(caminho)
            with open(caminho, 'rb') as gravado:
                conteudo = gravado.read()
        self.assertEqual(conteudo, arquivo.para_bytes())
        self.assertNotIn(b'\r\r\n', conteudo)
        registros = conteudo.split(b'\r\n')
        self.assertEqual(registros.pop(), b'')
        self.assertEqual({len(registro) for registro in registros}, {240})
        self.assertIn(u'Jos\u00e9 Concei\u00e7\u00e3o'.encode('cp1252'),
                      registros[3])

    def test_caractere_fora_do_ansi_nao_deixa_arquivo_pela_metade(self):
        arquivo = remessa(cobranca(sacado_nome=u'\u4e2d'))
        with tempfile.TemporaryDirectory() as pasta:
            caminho = os.path.join(pasta, 'remessa.rem')
            with self.assertRaises(UnicodeEncodeError):
                arquivo.escrever(caminho)
            self.assertFalse(os.path.exists(caminho))

    def test_erro_diz_o_campo(self):
        with self.assertRaises(errors.NumDigitosExcedidoError) as contexto:
            remessa(cobranca(sacado_nome='N' * 41))
        self.assertIn('sacado_nome', str(contexto.exception))
        self.assertIn('sacado_nome', repr(contexto.exception))


class TestOutrosBancos(unittest.TestCase):
    def test_itau_mesmo_lote_sem_totais(self):
        dados = get_itau_data_from_dict()
        arquivo = Arquivo(itau, **dados['arquivo'])
        arquivo.incluir_cobranca(**dados['cobranca'])
        arquivo.incluir_cobranca(**dados['cobranca'])
        self.assertEqual(len(arquivo.lotes), 1)
        self.assertEqual(set(linhas(arquivo)[-2][23:115]), {'0'})


if __name__ == '__main__':
    unittest.main()

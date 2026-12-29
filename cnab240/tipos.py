# -*- coding: utf-8 -*-

import codecs

from datetime import datetime
from decimal import Decimal
from cnab240 import errors

# o numero sequencial do registro no lote tem 5 posicoes
MAXIMO_REGISTROS_LOTE = 99999


class Evento(object):

    def __init__(self, banco, codigo_evento):
        self._segmentos = []
        self.banco = banco 
        self.codigo_evento = codigo_evento
        self._codigo_lote = None
        
    def adicionar_segmento(self, segmento):
        self._segmentos.append(segmento) 
        for segmento in self._segmentos:
            segmento.servico_codigo_movimento = self.codigo_evento
 
    @property
    def segmentos(self):    
        return self._segmentos
    
    def __getattribute__(self, name):
        for segmento in object.__getattribute__(self, '_segmentos'):
            if hasattr(segmento, name):
                return getattr(segmento, name)
        return object.__getattribute__(self, name)
    
    def __str__(self):
        return '\r\n'.join(str(seg) for seg in self._segmentos)

    def __len__(self):
        return len(self._segmentos)

    @property
    def codigo_lote(self):
        return self._codigo_lote

    @codigo_lote.setter
    def codigo_lote(self, valor):
        self._codigo_lote = valor
        for segmento in self._segmentos:
            segmento.controle_lote = valor  
    
    def atualizar_codigo_registros(self, last_id):
        current_id = last_id 
        for segmento in self._segmentos:
            current_id += 1
            segmento.servico_numero_registro = current_id
        return current_id


class Lote(object):

    def __init__(self, banco, header=None, trailer=None):
        self.banco = banco
        self.header = header
        self.trailer = trailer 
        self._codigo = None
        self.trailer.quantidade_registros = 2
        self._eventos = [] 

    @property
    def codigo(self):
        return self._codigo   

    @codigo.setter
    def codigo(self, valor):
        self._codigo = valor
        self.header.controle_lote = valor
        self.trailer.controle_lote = valor
        self.atualizar_codigo_eventos()

    def atualizar_codigo_eventos(self):
        for evento in self._eventos:
            evento.codigo_lote = self._codigo

    def atualizar_codigo_registros(self):
        last_id = 0
        for evento in self._eventos:       
            last_id = evento.atualizar_codigo_registros(last_id)
 
    @property
    def eventos(self):
        return self._eventos   
 
    def adicionar_evento(self, evento):
        if not isinstance(evento, Evento):
            raise TypeError

        # numera so o evento novo: os anteriores ja tem numero
        evento.atualizar_codigo_registros(self.quantidade_detalhes)
        if self._codigo:
            evento.codigo_lote = self._codigo

        self._eventos.append(evento)
        self.trailer.quantidade_registros += len(evento)

    @property
    def quantidade_detalhes(self):
        # sem o header e o trailer do lote
        return self.trailer.quantidade_registros - 2

    def cabe(self, evento):
        return self.quantidade_detalhes + len(evento) <= MAXIMO_REGISTROS_LOTE

    @property
    def de_retorno(self):
        return self.header.servico_operacao == 'T'

    def totais(self):
        """Totais dos titulos por campo do trailer, para o banco que os pede
        (``TOTAIS_DO_LOTE`` no modulo do banco). Campo preenchido por quem
        chama nao entra: vale o que foi informado. Zero e o padrao que a
        escrita do trailer deixa no campo, e nao um valor informado."""
        prefixos = getattr(self.banco, 'TOTAIS_DO_LOTE', {})
        if not prefixos or self.de_retorno:
            return {}

        somas = {}
        for evento in self._eventos:
            prefixo = prefixos.get(getattr(evento, 'carteira_numero', None))
            if prefixo is not None:
                quantidade, centavos = somas.get(prefixo, (0, 0))
                # em centavos, para nao depender da precisao do Decimal
                somas[prefixo] = (
                    quantidade + 1,
                    centavos + int(str(evento.valor_titulo).replace('.', '')))

        campos = {}
        for prefixo, (quantidade, centavos) in somas.items():
            campos[prefixo + '_quantidade_titulos'] = quantidade
            campos[prefixo + '_valor_titulos'] = Decimal(
                '{0}.{1:02d}'.format(*divmod(centavos, 100)))
        return {nome: valor for nome, valor in campos.items()
                if not getattr(self.trailer, nome)}

    def _trailer_str(self):
        totais = self.totais()
        anteriores = {nome: getattr(self.trailer, nome) for nome in totais}
        try:
            for nome, valor in totais.items():
                setattr(self.trailer, nome, valor)
            return str(self.trailer)
        finally:
            # nao guarda: a proxima escrita soma de novo
            for nome, valor in anteriores.items():
                self.trailer._campos[nome]._valor = valor

    def __str__(self):
        if not self._eventos:
            raise errors.NenhumEventoError()
    
        result = list()
        result.append(str(self.header))
        result.extend(str(evento) for evento in self._eventos)
        result.append(self._trailer_str())
        return '\r\n'.join(result)

    def __len__(self):
        return self.trailer.quantidade_registros


class Arquivo(object):

    def __init__(self, banco, **kwargs):
        """Arquivo Cnab240."""

        self._lotes = []
        self.banco = banco
        arquivo = kwargs.get('arquivo')
        if isinstance(arquivo, codecs.StreamReaderWriter):
            self.carregar_retorno(arquivo)
        else:
            self.header = self.banco.registros.HeaderArquivo(**kwargs)
            self.trailer = self.banco.registros.TrailerArquivo(**kwargs)
            self.trailer.totais_quantidade_lotes = 0
            self.trailer.totais_quantidade_registros = 2

            now = datetime.now()
            if self.header.arquivo_data_de_geracao is None:
                self.header.arquivo_data_de_geracao = int(now.strftime("%d%m%Y"))

            # necessario pois o santander nao tem hora de geracao
            try:
                if self.header.arquivo_hora_de_geracao is None:
                    self.header.arquivo_hora_de_geracao = int(now.strftime("%H%M%S"))
            except AttributeError:
                pass

    def carregar_retorno(self, arquivo):
        
        lote_aberto = None 
        evento_aberto = None

        for linha in arquivo:
            tipo_registro = linha[7]

            if tipo_registro == '0':
                self.header = self.banco.registros.HeaderArquivo()
                self.header.carregar(linha)

            elif tipo_registro == '1':
                codigo_servico = linha[9:11]

                if codigo_servico == '01':
                    header_lote = self.banco.registros.HeaderLoteCobranca()
                    header_lote.carregar(linha)
                    trailer_lote = self.banco.registros.TrailerLoteCobranca()
                    lote_aberto = Lote(self.banco, header_lote, trailer_lote)
                    self._lotes.append(lote_aberto)
    
            elif tipo_registro == '3':
                tipo_segmento = linha[13]
                codigo_evento = linha[15:17]
 
                if tipo_segmento == 'T':                    
                    seg_t = self.banco.registros.SegmentoT()
                    seg_t.carregar(linha)

                    evento_aberto = Evento(self.banco, int(codigo_evento))
                    lote_aberto._eventos.append(evento_aberto)
                    evento_aberto._segmentos.append(seg_t)

                elif tipo_segmento == 'U':
                    seg_u = self.banco.registros.SegmentoU()
                    seg_u.carregar(linha)
                    evento_aberto._segmentos.append(seg_u)
                    evento_aberto = None

            elif tipo_registro == '5':
                if trailer_lote is not None:
                    lote_aberto.trailer.carregar(linha)
                else:
                    raise Exception 

            elif tipo_registro == '9':            
                self.trailer = self.banco.registros.TrailerArquivo()
                self.trailer.carregar(linha)

    @property
    def lotes(self):
        return self._lotes

    def incluir_cobranca(self, **kwargs):
        # 1 eh o codigo de cobranca
        codigo_evento = kwargs.get('servico_codigo_movimento', 1)
        evento = Evento(self.banco, codigo_evento) 
            
        seg_p = self.banco.registros.SegmentoP(**kwargs)
        evento.adicionar_segmento(seg_p)
            
        seg_q = self.banco.registros.SegmentoQ(**kwargs)
        evento.adicionar_segmento(seg_q)
        
        seg_r = self.banco.registros.SegmentoR(**kwargs)
        if seg_r.necessario():
            evento.adicionar_segmento(seg_r)

        segmentos = ['S']
        for segmento in segmentos:
            seg_x_class = getattr(self.banco.registros, 'Segmento{}'.format(segmento), None)
            if seg_x_class is not None:
                seg_x = seg_x_class(**kwargs)
                if seg_x.necessario():
                    evento.adicionar_segmento(seg_x)

        # o lote e do servico de cobranca (1), qualquer que seja o movimento
        lote_cobranca = self.encontrar_lote(1, evento)

        if lote_cobranca is None:
            header = self.banco.registros.HeaderLoteCobranca(**self.header.todict())
            trailer = self.banco.registros.TrailerLoteCobranca()
            lote_cobranca = Lote(self.banco, header, trailer) 
            self.adicionar_lote(lote_cobranca)

            if header.controlecob_numero is None:
                header.controlecob_numero = int('{0}{1:02}'.format(
                    self.header.arquivo_sequencia,
                    lote_cobranca.codigo))

            if header.controlecob_data_gravacao is None:
                header.controlecob_data_gravacao = self.header.arquivo_data_de_geracao
   
        lote_cobranca.adicionar_evento(evento)
        # Incrementar numero de registros no trailer do arquivo
        self.trailer.totais_quantidade_registros += len(evento)
 
    def encontrar_lote(self, codigo_servico, evento=None):
        """Lote do servico; com ``evento``, um de remessa em que ele caiba."""
        for lote in self.lotes:
            if evento is not None and (
                    lote.de_retorno or not lote.cabe(evento)):
                continue
            servico = lote.header.servico_servico
            if servico is None:
                # ainda nao escrito: vale o padrao do spec
                servico = lote.header._campos['servico_servico'].default
            if servico == codigo_servico:
                return lote
 
    def adicionar_lote(self, lote):
        if not isinstance(lote, Lote):
            raise TypeError('Objeto deve ser instancia de "Lote"')

        self._lotes.append(lote)
        lote.codigo = len(self._lotes)

        # Incrementar numero de lotes no trailer do arquivo
        self.trailer.totais_quantidade_lotes += 1

        # Incrementar numero de registros no trailer do arquivo
        self.trailer.totais_quantidade_registros += len(lote)

    def para_bytes(self, encoding='cp1252'):
        """Conteudo do arquivo com um byte por caractere (ANSI): em UTF-8 a
        letra acentuada ocupa dois e desloca as posicoes do registro."""
        return str(self).encode(encoding)

    def escrever(self, file_, encoding='cp1252'):
        # converte antes de abrir: um erro nao deixa arquivo pela metade
        conteudo = self.para_bytes(encoding)
        with open(file_, 'wb') as arquivo:
            arquivo.write(conteudo)

    def __str__(self):
        if not self._lotes:
            raise errors.ArquivoVazioError()
        
        result = []
        result.append(str(self.header))
        result.extend(str(lote) for lote in self._lotes)
        result.append(str(self.trailer))
        # Adicionar elemento vazio para arquivo terminar com \r\n
        result.append('')
        return '\r\n'.join(result)

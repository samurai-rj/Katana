"""Microfone Limpo: mic → filtro → gate → EQ → compressor → limitador → VB-Cable. (etapa 2)"""
from ...core.modules import Module


class CleanMic(Module):
    id = "clean_mic"
    name = "Microfone Limpo"
    desc = ("Tira o barulho de fundo e deixa a voz no mesmo volume, para o Discord e os jogos. "
            "Funciona com qualquer placa de vídeo.")
    icon = "mic"
    ready = False

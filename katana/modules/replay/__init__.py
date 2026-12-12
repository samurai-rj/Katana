"""Replay de Áudio: guarda os últimos segundos do som do PC; um atalho salva. (etapa 3)"""
from ...core.modules import Module


class Replay(Module):
    id = "replay"
    name = "Replay de Áudio"
    desc = ("Aperte um atalho e salve os últimos 30 ou 60 segundos do som do PC "
            "(call, jogo, live), com ou sem a sua voz.")
    icon = "replay"
    ready = False

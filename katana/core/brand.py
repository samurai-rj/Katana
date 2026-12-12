"""Identidade visual: cores e o ícone da katana (desenhado em código, sem arquivo externo)."""
from __future__ import annotations

from PIL import Image, ImageDraw

RED = (229, 50, 45)
STEEL = (226, 229, 234)
INK = (21, 22, 25)
GREY = (110, 116, 124)


def icon(size: int = 64, accent=RED) -> Image.Image:
    """Lâmina na diagonal com guarda e cabo vermelhos. Desenha em 256 px e reduz (lê bem em 16 px)."""
    S = 256
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, S - 8, S - 8), radius=56, fill=INK + (255,))
    # lâmina: do cabo (embaixo à esquerda) até a ponta (em cima à direita), levemente curva
    # lâmina reta: um quadrilátero com ponta afiada (do cabo até a ponta, em 45°)
    d.polygon([(76, 166), (92, 182), (206, 68), (226, 30), (188, 50)], fill=STEEL + (255,))
    d.line([(92, 182), (206, 68)], fill=(150, 156, 164, 255), width=5)  # fio
    # guarda (tsuba) e cabo (tsuka)
    d.line([(58, 150), (106, 198)], fill=accent + (255,), width=20)
    d.line([(80, 176), (34, 222)], fill=accent + (255,), width=26)
    for t in (0.3, 0.6):  # amarração do cabo
        x, y = 80 - 46 * t, 176 + 46 * t
        d.line([(x - 10, y - 10), (x + 10, y + 10)], fill=INK + (255,), width=6)
    return img.resize((size, size), Image.LANCZOS)


def save_ico(path) -> None:
    icon(256).save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])

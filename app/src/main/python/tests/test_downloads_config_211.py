"""Downloads, Mais, Configurações e Sistema no bloco 7.0.

Essas telas eram as últimas com cartão de gradiente e cartão dentro de cartão.
Aqui ficam garantidos:

  - superfície chapada com borda de 1px em todos os cartões dessas telas;
  - um único nível de cartão (o agrupador não é cartão);
  - ícones de grupo em chip, sem linha divisória;
  - títulos legíveis no tema claro;
  - todos os ids e ações preservados.
"""
import re
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
ASSETS = RAIZ.parent / "assets" / "bot-musica"
HTML = (ASSETS / "painel.html").read_text(encoding="utf-8")
CSS = (ASSETS / "css" / "painel.css").read_text(encoding="utf-8")

BLOCO = CSS[CSS.index("7.0 — Downloads, Mais, Configurações e Sistema"):]


def _regra(seletor):
    achado = re.search(r"(?m)^" + re.escape(seletor) + r"\{", BLOCO)
    if not achado:
        raise AssertionError(f"regra ausente: {seletor}")
    return BLOCO[achado.start():BLOCO.index("}", achado.start())]


class CartaoTests(unittest.TestCase):
    def test_cartoes_sem_sombra_nem_gradiente(self):
        regra = BLOCO[BLOCO.index("#tab-downloads .card,"):]
        regra = regra[:regra.index("}")]
        self.assertIn("box-shadow:none", regra)
        self.assertNotIn("gradient", regra)
        self.assertIn("border:1px solid var(--ln)", regra)

    def test_mais_nao_e_cartao_duplo(self):
        self.assertIn("#tab-mais .more-page{background:none;border:0;border-radius:0;box-shadow:none;padding:0}", BLOCO)
        self.assertIn("#tab-mais .more-grid{border:1px solid var(--ln);border-radius:16px;background:var(--s1);padding:0 12px}", BLOCO)

    def test_hero_de_sistema_e_arquivos_sem_cartao(self):
        regra = _regra("#tab-sis .more-hero,#tab-arq .more-hero")
        for prop in ("background:none", "border:0", "box-shadow:none"):
            self.assertIn(prop, regra)

    def test_downloads_nao_e_cartao(self):
        regra = _regra("#tab-downloads .dl-head")
        for prop in ("background:none", "border:0", "box-shadow:none"):
            self.assertIn(prop, regra)


class GrupoTests(unittest.TestCase):
    def test_icone_de_grupo_em_chip(self):
        regra = BLOCO[BLOCO.index("#tab-cfg .gp .ic,"):]
        regra = regra[:regra.index("}")]
        self.assertIn("background:var(--s2)", regra)
        self.assertIn("color:var(--ac)", regra)
        self.assertIn("border-radius:10px", regra)

    def test_sem_linha_divisoria_no_cabecalho(self):
        regra = BLOCO[BLOCO.index("#tab-cfg .gp,#tab-sis .gp"):]
        regra = regra[:regra.index("}")]
        self.assertIn("border:0", regra)

    def test_campos_usam_superficie_do_tema(self):
        self.assertIn("background:var(--s2);border-color:var(--ln)", BLOCO)


class TemaClaroTests(unittest.TestCase):
    def test_titulo_do_item_tem_cor_do_tema(self):
        self.assertIn("#tab-mais .more-item b{font-size:14px;font-weight:700;color:var(--tx)}", BLOCO)

    def test_interruptor_de_modo_offline_visivel(self):
        self.assertIn('html[data-claro="1"] #tab-downloads .offline-mode-row input{background:rgba(0,0,0,.22)}', BLOCO)


class GanchosTests(unittest.TestCase):
    def test_acoes_de_downloads_intactas(self):
        for ident in ("downloads-refresh", "downloads-verificar", "downloads-delete-all",
                      "offline-mode", "downloads-summary"):
            self.assertIn(f'id="{ident}"', HTML, ident)

    def test_acoes_de_configuracoes_intactas(self):
        for ident in ("bnome", "bcfg", "ap_reset", "ap_nav", "live-mode", "vol"):
            self.assertIn(f'id="{ident}"', HTML, ident)

    def test_destinos_da_central_intactos(self):
        for tab in ("imp", "downloads", "cfg", "sis"):
            self.assertIn(f'data-tab="{tab}"', HTML, tab)

    def test_chevron_verdadeiro_na_lista(self):
        self.assertNotIn('<svg class="ic chevron"><use href="#i-skip"/>', HTML)
        self.assertNotIn('<svg class="ic chev"><use href="#i-skip"/>', HTML)
        # Contar chevrons no arquivo inteiro quebra a cada item que entra ou sai do
        # menu; o que importa é que todo item do menu "mais" tenha o dele.
        itens = re.findall(r'<button[^>]*class="more-item[^"]*"[^>]*>(.*?)</button>', HTML, re.S)
        self.assertGreaterEqual(len(itens), 6)
        for bloco in itens:
            self.assertIn('href="#i-chevron"', bloco, bloco[:80])


if __name__ == "__main__":
    unittest.main()

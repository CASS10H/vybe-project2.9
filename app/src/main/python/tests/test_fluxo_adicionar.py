"""Fluxo de adicionar música (1.0.4): playlist, fila e ícone que faltava.

Testes de contrato do painel: garantem que tocar uma linha no modo "adicionar à
playlist" adiciona (em vez de tocar) e que o "+" de fila nunca chama /api/tocar.
Nada depende de rede.
"""
from __future__ import annotations

import shutil
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]          # app/src/main
PAINEL = RAIZ / "assets" / "bot-musica" / "painel.html"
JS = RAIZ / "assets" / "bot-musica" / "js" / "painel.js"
CSS = RAIZ / "assets" / "bot-musica" / "css" / "vybe-1-8-4-adapt.css"


def bloco(js: str, inicio: str, fim: str) -> str:
    trecho = js[js.index(inicio):]
    return trecho[:trecho.index(fim)]


class TestModoPlaylist(unittest.TestCase):
    def setUp(self):
        self.js = JS.read_text(encoding="utf-8")

    def test_clique_na_linha_adiciona_no_modo_playlist(self):
        trecho = bloco(self.js, "document.addEventListener('click', async e => {\n  const card=e.target.closest('article[data-vid]')", "tocarAgora(id)")
        self.assertIn("if (plAddMode)", trecho)
        self.assertIn("adicionarNaPlaylist(", trecho)

    def test_modo_liga_e_desliga(self):
        abrir = bloco(self.js, "async function openPlaylistAddMode", "async function closePlaylistAddMode")
        self.assertIn("plAddMode = true", abrir)
        self.assertIn("plAddVids = new Set(", abrir)
        fechar = bloco(self.js, "function resetPlaylistAddMode", "async function closePlaylistAddMode")
        self.assertIn("plAddMode = false", fechar)
        self.assertIn("plAddVids = new Set()", fechar)

    def test_sair_da_aba_encerra_o_modo(self):
        trecho = bloco(self.js, "function navigateTab(tab,", "currentTab = tab;")
        self.assertIn("resetPlaylistAddMode()", trecho)

    def test_card_do_modo_playlist_nao_tem_botao_de_fila(self):
        trecho = bloco(self.js, "const cardLibPlaylist = (f, i) => {", "const cardLib = (f, i) =>")
        self.assertIn("data-pladd", trecho)
        self.assertNotIn("data-lib", trecho)
        self.assertNotIn("data-radio", trecho)

    def test_card_do_modo_playlist_marca_quem_ja_esta(self):
        trecho = bloco(self.js, "const cardLibPlaylist = (f, i) => {", "const cardLib = (f, i) =>")
        self.assertIn("plAddVids.has(String(f.id))", trecho)
        self.assertIn("na playlist", trecho)

    def test_funcao_compartilhada_usa_o_endpoint_da_playlist(self):
        trecho = bloco(self.js, "async function adicionarNaPlaylist", "async function closePlaylistAddMode")
        self.assertIn("/api/playlists/' + encodeURIComponent(activePlaylistId) + '/tracks'", trecho)
        self.assertIn("ja_existe", trecho)

    def test_botao_pladd_usa_a_mesma_funcao(self):
        trecho = bloco(self.js, "else if (d.pladd !== undefined)", "else if (d.pltdel !== undefined)")
        self.assertIn("adicionarNaPlaylist(lib[+d.pladd], b)", trecho)


class TestFilaNaoInterrompe(unittest.TestCase):
    def setUp(self):
        self.js = JS.read_text(encoding="utf-8")

    def test_recomendacoes_so_entram_na_fila_por_acao_explicita(self):
        for marca in ("d.recadd", "d.descadd", "data-recadd", "data-descadd", "/api/recomendacoes/feedback"):
            self.assertIn(marca, self.js)
        self.assertIn("async function enfileirarSelecaoPersonalizada", self.js)
        self.assertIn("home-reco-queue", self.js)

    def test_botao_de_fila_da_biblioteca_enfileira(self):
        trecho = bloco(self.js, "else if (d.add !== undefined || d.lib !== undefined)", "else if (d.radio !== undefined)")
        self.assertIn("api('/api/add'", trecho)
        self.assertIn("api('/api/usar'", trecho)
        self.assertNotIn("api('/api/tocar'", trecho)

    def test_somente_tocar_agora_usa_api_tocar(self):
        # 1.0.5: a chamada crua ao /api/tocar ficou só dentro de tocarAgora(), que ainda
        # espera a troca da faixa para o som começar na hora em vez de no refresh de 3 s.
        usos = [linha for linha in self.js.splitlines() if "api('/api/tocar'" in linha]
        self.assertEqual(len(usos), 1, usos)
        self.assertIn("async function tocarAgora", self.js)
        chamadas = [linha for linha in self.js.splitlines()
                    if "tocarAgora(" in linha and "async function" not in linha]
        # Quatro intenções explícitas: card, destaque da Home, download e playlist.
        self.assertEqual(len(chamadas), 4, chamadas)
        for linha in chamadas:
            for marca in ("d.add", "d.lib", "d.pladd"):
                self.assertNotIn(marca, linha)


class TestIconeEVisual(unittest.TestCase):
    def setUp(self):
        self.html = PAINEL.read_text(encoding="utf-8")
        self.css = CSS.read_text(encoding="utf-8")

    def test_icone_list_plus_existe_no_sprite(self):
        self.assertIn('id="i-list-plus"', self.html)

    def test_atalho_de_adicionar_no_cabecalho_da_playlist(self):
        self.assertIn('id="bpl_add_musicas"', self.html)
        js = JS.read_text(encoding="utf-8")
        self.assertIn("['#bpl_add_musicas', 'pladdOpen']", js)

    def test_texto_do_modo_playlist(self):
        self.assertIn("Toque na música para adicionar", self.html)

    def test_estilos_do_modo_playlist(self):
        for classe in (".mc.pl-add-card", ".mc.pl-add-card.naplaylist", ".ib.done", ".chip.ok"):
            self.assertIn(classe, self.css, f"falta {classe} no CSS")


class TestSintaxe(unittest.TestCase):
    def test_sintaxe_do_painel(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node não está instalado")
        r = subprocess.run([node, "--check", str(JS)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()

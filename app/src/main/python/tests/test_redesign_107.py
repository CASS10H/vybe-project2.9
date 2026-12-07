"""Redesenho da tela de reprodução e da Home (1.0.7).

O que fica preso aqui:
- a camada visual nova (`vybe-redesign.css`) entra por último e veste as duas telas;
- os controles novos (aleatório e repetir) existem no HTML, são ligados no JS e falam
  com o servidor de verdade — nada de botão decorativo;
- o servidor sabe guardar os modos fora de uma playlist (`/api/modos`) e repetir a fila
  comum no fim (`repor_fila`).
"""
from __future__ import annotations

import asyncio
import os
import pathlib
import tempfile
import time
import unittest
from types import SimpleNamespace

os.environ.setdefault("BOT_DATA_DIR", tempfile.mkdtemp(prefix="vybe-redesign-"))

import bot  # noqa: E402

RAIZ = pathlib.Path(__file__).resolve().parents[2] / "assets" / "bot-musica"
HTML = (RAIZ / "painel.html").read_text(encoding="utf-8")
JS = (RAIZ / "js" / "painel.js").read_text(encoding="utf-8")
CSS = (RAIZ / "css" / "vybe-redesign.css").read_text(encoding="utf-8")
BOT = pathlib.Path(bot.__file__).read_text(encoding="utf-8")


def _usuario(nome: str) -> int:
    cur = bot.db.execute(
        "INSERT INTO usuarios(nome, senha, sal, cfg, overlay, criado) VALUES(?,?,?,?,?,?)",
        (nome, "hash", "sal", "{}", "{}", time.time()))
    bot.db.commit()
    return cur.lastrowid


def _pedido(sessao_uid: int, corpo: dict):
    token = f"teste-{time.time_ns()}"
    bot.db.execute("INSERT INTO sessoes(token, uid, criada) VALUES(?,?,?)",
                   (token, sessao_uid, time.time()))
    bot.db.commit()
    s = bot.Sessao(bot.db.execute("SELECT * FROM usuarios WHERE id=?", (sessao_uid,)).fetchone())
    bot.SESSOES[sessao_uid] = s

    async def json():
        return corpo

    return s, SimpleNamespace(cookies={"sessao": token}, json=json)


class CamadaVisualTests(unittest.TestCase):
    def test_css_novo_carrega_por_ultimo(self):
        ordem = [HTML.index('css/design-1-8-4.css"'),
                 HTML.index('css/vybe-1-8-4-adapt.css"'),
                 HTML.index('css/vybe-redesign.css"')]
        self.assertEqual(ordem, sorted(ordem))

    def test_css_novo_e_so_css(self):
        self.assertNotIn("<script", CSS)
        self.assertNotIn("painel.js", CSS)

    def test_identidade_preta_e_verde(self):
        self.assertIn("--vy-bg: #050706", CSS)
        self.assertIn("#vybe-fullplayer .vfp-bg", CSS)
        self.assertIn("rgba(30, 215, 96, .22)", CSS)

    def test_capa_com_cantos_e_halo(self):
        self.assertIn("--vy-cover-r: 22px", CSS)
        self.assertIn("#vybe-fullplayer .vfp-stage:before", CSS)

    def test_acoes_inferiores_em_pilula(self):
        self.assertIn("#vybe-fullplayer .vfp-bottom", CSS)
        self.assertIn("#vybe-fullplayer .vfp-sep", CSS)

    def test_home_com_atalhos_e_prateleiras(self):
        for trecho in ("#tab-fila .home-grid", "#tab-fila .home-tile",
                       "#tab-fila .rec-head h2:before", "#tab-fila .rail .mc"):
            self.assertIn(trecho, CSS, trecho)

    def test_responsivo_e_animacao_controlada(self):
        self.assertIn("@media (max-height: 600px)", CSS)
        self.assertIn('html[data-anim="desligada"]', CSS)
        self.assertIn("prefers-reduced-motion", CSS)


class PlayerMarkupTests(unittest.TestCase):
    def test_controles_novos_no_html(self):
        for ident in ("vfp-shuffle", "vfp-repeat"):
            self.assertIn(f'id="{ident}"', HTML, ident)

    def test_botoes_antigos_continuam(self):
        for ident in ("vfp-close", "vfp-more", "vfp-cover", "vfp-title", "vfp-artist",
                      "vfp-fav", "vfp-seek", "vfp-bar", "vfp-prev", "vfp-play", "vfp-next",
                      "vfp-download", "vfp-queue"):
            self.assertIn(f'id="{ident}"', HTML, ident)

    def test_mini_player_tem_barra_de_progresso(self):
        self.assertIn('id="vmp-bar"', HTML)

    def test_cabecalho_tem_avatar_e_configuracoes(self):
        self.assertIn('class="top-avatar"', HTML)
        self.assertIn('class="top-gear"', HTML)
        self.assertIn('id="nome"', HTML)
        self.assertIn('id="con"', HTML)


class CabecalhoTests(unittest.TestCase):
    def test_engrenagem_abre_configuracoes(self):
        self.assertIn("$('.top-gear')?.addEventListener('click',()=>navigateTab('cfg'))", JS)

    def test_avatar_e_decorativo_nao_e_botao(self):
        self.assertIn('<span class="top-avatar" aria-hidden="true">', HTML)


class BotoesDoPlayerTests(unittest.TestCase):
    """Nenhum botão do player pode ser decorativo: todos precisam de ligação no JS."""

    def test_todos_os_botoes_tem_ligacao(self):
        import re
        ids = re.findall(r'<button[^>]*id="(vfp-[a-z]+)"', HTML)
        self.assertGreaterEqual(len(ids), 9)
        for ident in ids:
            self.assertIn(f"$('#{ident}')", JS, ident)


class PlayerScriptTests(unittest.TestCase):
    def test_alem_de_pintar_os_modos(self):
        self.assertIn("function pintarModosPlayer", JS)
        self.assertIn("pintarModosPlayer(s)", JS)

    def test_botoes_chamam_o_servidor(self):
        for ident in ("#vfp-shuffle", "#vfp-repeat"):
            inicio = JS.index(f"$('{ident}').addEventListener")
            self.assertIn("/api/modos", JS[inicio:inicio + 400], ident)

    def test_barra_do_mini_acompanha_o_progresso(self):
        self.assertIn("$('#vmp-bar').style.width = $('#pbar').style.width", JS)


class ModosDoServidorTests(unittest.TestCase):
    def setUp(self):
        self.uid = _usuario(f"modos{time.time_ns() % 10**9}")

    def test_aleatorio_liga_e_embaralha_a_fila(self):
        s, pedido = _pedido(self.uid, {"shuffle": True})
        s.fila = [{"id": f"f{i}", "titulo": str(i)} for i in range(12)]
        antes = [x["id"] for x in s.fila]
        r = asyncio.run(bot.api_modos(pedido))
        self.assertTrue(r["ok"])
        self.assertTrue(r["shuffle"])
        self.assertEqual(len(s.fila), len(antes))
        self.assertEqual(sorted(x["id"] for x in s.fila), sorted(antes))

    def test_repetir_cicla_e_desliga(self):
        s, pedido = _pedido(self.uid, {"repeat_playlist": True})
        asyncio.run(bot.api_modos(pedido))
        self.assertTrue(s.repeat_playlist)
        s2, pedido2 = _pedido(self.uid, {"repeat_track": True, "repeat_playlist": False})
        asyncio.run(bot.api_modos(pedido2))
        self.assertTrue(s2.repeat_track)
        self.assertFalse(s2.repeat_playlist)
        self.assertIsNone(s2.playlist_repeat_id)


class RepetirFilaTests(unittest.TestCase):
    def setUp(self):
        self.uid = _usuario(f"fila{time.time_ns() % 10**9}")
        self.s = bot.Sessao(bot.db.execute(
            "SELECT * FROM usuarios WHERE id=?", (self.uid,)).fetchone())

    def test_sem_modo_nao_mexe_na_fila(self):
        self.s.fila = []
        self.s._ciclo = [{"id": "a"}]
        self.assertFalse(self.s.repor_fila({"id": "a"}))
        self.assertEqual(self.s.fila, [])

    def test_repetir_uma_recoloca_a_mesma_faixa(self):
        self.s.repeat_track = True
        self.s.fila = []
        self.assertTrue(self.s.repor_fila({"id": "a", "titulo": "A"}))
        self.assertEqual([x["id"] for x in self.s.fila], ["a"])

    def test_repetir_tudo_recomeca_a_rodada(self):
        self.s.repeat_playlist = True
        self.s.fila = []
        self.s._ciclo = [{"id": "a"}, {"id": "b"}]
        self.assertTrue(self.s.repor_fila({"id": "b"}))
        self.assertEqual([x["id"] for x in self.s.fila], ["a", "b"])
        self.assertEqual(self.s._ciclo, [], "a rodada é contada de novo")

    def test_rodada_e_registrada_ao_tocar(self):
        self.assertIn("self._ciclo.append(", BOT)

    def test_endpoint_existe(self):
        self.assertIn('@app.post("/api/modos")', BOT)


if __name__ == "__main__":
    unittest.main()

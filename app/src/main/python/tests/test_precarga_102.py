"""Pré-carga da próxima faixa (1.0.6).

Duas camadas para o pulo não esperar o stream abrir:
- servidor: quando uma faixa começa, a seguinte é resolvida em segundo plano, então o
  /audio/ dela já tem o link quando chegar a vez (camada A);
- player: o ExoPlayer recebe a próxima na timeline e a prepara enquanto a atual toca,
  e o "seq" que o servidor confirma só é registrado (camada B).

Aqui ficam presos os contratos que sustentam isso nos três lados.
"""
import asyncio
import os
import pathlib
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("BOT_DATA_DIR", tempfile.mkdtemp(prefix="vybe-precarga-"))

import bot  # noqa: E402

APP = pathlib.Path(__file__).resolve().parents[2] / "java/br/com/botmusica/app"
PAINEL = pathlib.Path(__file__).resolve().parents[2] / "assets/bot-musica/js/painel.js"


def _sessao(fila):
    return SimpleNamespace(fila=fila, offline_mode=False)


class AquecimentoTests(unittest.TestCase):
    def test_aquece_a_proxima_da_fila(self):
        s = _sessao([{"id": "proxima01", "titulo": "B"}])
        chamados = []

        def fake_bg(coro):
            chamados.append(coro)
            coro.close()

        with patch.object(bot, "_AQUECENDO", set()), \
                patch.object(bot, "mime_resolvido", lambda vid: ""), \
                patch.object(bot, "arquivo_baixado_app", lambda vid: None), \
                patch.object(bot, "bg", fake_bg):
            bot.Sessao.aquecer_proxima(s)
        self.assertEqual(len(chamados), 1)

    def test_nao_aquece_o_que_ja_esta_resolvido(self):
        s = _sessao([{"id": "quente001", "titulo": "B"}])
        chamados = []
        with patch.object(bot, "_AQUECENDO", set()), \
                patch.object(bot, "mime_resolvido", lambda vid: "audio/mp4"), \
                patch.object(bot, "bg", lambda coro: chamados.append(coro)):
            bot.Sessao.aquecer_proxima(s)
        self.assertEqual(chamados, [])

    def test_nao_aquece_faixa_baixada(self):
        s = _sessao([{"id": "baixada01", "titulo": "B"}])
        chamados = []
        with patch.object(bot, "_AQUECENDO", set()), \
                patch.object(bot, "mime_resolvido", lambda vid: ""), \
                patch.object(bot, "arquivo_baixado_app", lambda vid: "/dados/audio.m4a"), \
                patch.object(bot, "bg", lambda coro: chamados.append(coro)):
            bot.Sessao.aquecer_proxima(s)
        self.assertEqual(chamados, [])

    def test_modo_offline_nao_aquece(self):
        s = SimpleNamespace(fila=[{"id": "proxima01"}], offline_mode=True)
        chamados = []
        with patch.object(bot, "bg", lambda coro: chamados.append(coro)):
            bot.Sessao.aquecer_proxima(s)
        self.assertEqual(chamados, [])

    def test_fila_vazia_nao_aquece(self):
        s = _sessao([])
        chamados = []
        with patch.object(bot, "bg", lambda coro: chamados.append(coro)):
            bot.Sessao.aquecer_proxima(s)
        self.assertEqual(chamados, [])

    def test_nao_abre_duas_resolucoes_da_mesma_faixa(self):
        s = _sessao([{"id": "repetida01"}])
        chamados = []
        with patch.object(bot, "_AQUECENDO", {"repetida01"}), \
                patch.object(bot, "mime_resolvido", lambda vid: ""), \
                patch.object(bot, "arquivo_baixado_app", lambda vid: None), \
                patch.object(bot, "bg", lambda coro: chamados.append(coro)):
            bot.Sessao.aquecer_proxima(s)
        self.assertEqual(chamados, [])


class ProximoNoEstadoTests(unittest.TestCase):
    def test_resumo_traz_tipo_e_cache(self):
        s = _sessao([{"id": "proxima01", "titulo": "B", "artista": "Cantor",
                      "duracao": 210}])
        with patch.object(bot, "mime_resolvido", lambda vid: "audio/mp4"):
            d = bot.Sessao.proximo_resumo(s, {"outra0001"})
        self.assertEqual(d, {"id": "proxima01", "titulo": "B", "artista": "Cantor",
                             "duracao": 210, "mime": "audio/mp4", "baixada": False})

    def test_resumo_marca_faixa_baixada(self):
        s = _sessao([{"id": "proxima01"}])
        with patch.object(bot, "mime_resolvido", lambda vid: ""):
            d = bot.Sessao.proximo_resumo(s, {"proxima01"})
        self.assertTrue(d["baixada"])

    def test_fila_vazia_nao_tem_proxima(self):
        self.assertIsNone(bot.Sessao.proximo_resumo(_sessao([]), set()))

    def test_estado_publica_a_proxima(self):
        s = SimpleNamespace(atual={"id": "abc", "titulo": "A"}, tocando=True, pausado=False,
                            volume=80, autoplay=False, conectado=False,
                            fila=[{"id": "proxima01", "titulo": "B"}], log=[], imp=[],
                            seq=3, tiktok=False, repeat_track=False, repeat_playlist=False,
                            shuffle=False, playlist_repeat_id=None, offline_mode=False,
                            velocidade=1.0, posicao=lambda: 0.0, pos_seq=0,
                            soneca_ate=0.0, soneca_fim=False, nao_tocadas=[],
                            disponibilidade=lambda baixados=None: {})
        s.proximo_resumo = lambda baixados=None: bot.Sessao.proximo_resumo(s, baixados)
        with patch.object(bot, "mime_resolvido", lambda vid: "audio/mp4"):
            estado = bot.Sessao.estado(s)
        self.assertEqual(estado["proximo"]["id"], "proxima01")
        self.assertEqual(estado["proximo"]["mime"], "audio/mp4")


class ContratosDoPlayerTests(unittest.TestCase):
    """O texto do Kotlin e do painel é o contrato entre servidor, ponte e ExoPlayer."""

    def _ler(self, caminho):
        return caminho.read_text(encoding="utf-8")

    def test_player_anexa_a_proxima_na_timeline(self):
        t = self._ler(APP / "Player.kt")
        self.assertIn("fun anexarProxima()", t)
        self.assertIn("addMediaItem(item)", t)
        self.assertIn("fun proxima(json: String)", t)
        self.assertIn("FaixaProxima.de(", t)

    def test_pulo_para_a_pre_carregada_nao_recarrega(self):
        t = self._ler(APP / "Player.kt")
        self.assertIn("id == PlayerHub.idPreCarregado", t)
        self.assertIn("seekToNextMediaItem()", t)

    def test_servico_pre_carrega_depois_de_60_por_cento(self):
        t = self._ler(APP / "PlaybackService.kt")
        self.assertIn("preCarregar(player)", t)
        self.assertIn("dur * 6", t)
        self.assertIn("MEDIA_ITEM_TRANSITION_REASON_AUTO", t)

    def test_painel_manda_a_proxima_ao_player_nativo(self):
        t = self._ler(PAINEL)
        self.assertIn("window.VybePlayer.proxima(prox)", t)
        self.assertIn("s.proximo ? JSON.stringify(s.proximo) : 'null'", t)


if __name__ == "__main__":
    unittest.main()

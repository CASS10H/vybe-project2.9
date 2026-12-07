"""Fila que não trava e troca de faixa sem atraso (1.0.5).

O relato era: a música demora a começar e, quando o player é interrompido, o app fica
mudo até trocar de faixa. Aqui ficam presas as três garantias do conserto:
- o tipo do áudio vai no /api/estado, então o player nativo não sonda o /audio/ antes
  de cada música (a sonda resolvia a faixa de novo no servidor);
- a espera pelo fim da faixa tem prazo e desiste quando o player para de dar sinal;
- o player nativo pode avisar /api/falhou, e o servidor segue a fila em vez de esperar.
"""
import asyncio
import os
import pathlib
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("BOT_DATA_DIR", tempfile.mkdtemp(prefix="vybe-fila-"))

import bot  # noqa: E402


class _AsyncioSemEspera:
    """wait_for que nunca espera: simula o relógio passando entre as fatias de 10 s."""

    TimeoutError = asyncio.TimeoutError

    def __init__(self, evento=None, fim_apos=None):
        self.evento = evento
        self.fim_apos = fim_apos
        self.chamadas = 0

    async def wait_for(self, alvo, timeout):
        alvo.close()
        self.chamadas += 1
        if self.evento is not None and self.evento.is_set():
            return True
        if self.fim_apos is not None and self.chamadas >= self.fim_apos:
            self.evento.set()
            return True
        raise asyncio.TimeoutError


class _Tempo:
    """Substitui o módulo time dentro do bot (o relógio global fica intacto)."""

    def __init__(self, relogio):
        self.relogio = relogio

    def time(self):
        return self.relogio.time()


class _Relogio:
    def __init__(self, passo=20.0):
        self.agora = 1_000.0
        self.passo = passo

    def time(self):
        self.agora += self.passo
        return self.agora


def _sessao(pos_t, dur=0, pausado=False, seq=7):
    s = SimpleNamespace(evt_fim=asyncio.Event(), seq=seq, pausado=pausado,
                        pos_t=pos_t, pos=0.0, pos_dur=dur)
    s.posicao = lambda: 0.0
    return s


class EsperaDoFimTests(unittest.TestCase):
    def test_fim_avaliado_pelo_player_encerra_a_espera(self):
        s = _sessao(pos_t=time.time())
        s.evt_fim.set()
        with patch.object(bot, "asyncio", _AsyncioSemEspera(s.evt_fim)):
            self.assertTrue(asyncio.run(bot.Sessao._aguardar_fim(s, {"duracao": 200}, 7)))

    def test_player_que_nunca_comeca_e_abandonado(self):
        relogio = _Relogio()
        s = _sessao(pos_t=relogio.time())
        with patch.object(bot, "asyncio", _AsyncioSemEspera(s.evt_fim)), \
                patch.object(bot, "time", _Tempo(relogio)):
            self.assertFalse(asyncio.run(bot.Sessao._aguardar_fim(s, {"duracao": 0}, 7)))

    def test_player_que_para_de_dar_sinal_e_abandonado(self):
        relogio = _Relogio(passo=10.0)
        inicio = relogio.time()
        s = _sessao(pos_t=inicio + 5)      # já tocou: a posição chegou ao servidor
        with patch.object(bot, "asyncio", _AsyncioSemEspera(s.evt_fim)), \
                patch.object(bot, "time", _Tempo(relogio)):
            self.assertFalse(asyncio.run(bot.Sessao._aguardar_fim(s, {"duracao": 300}, 7)))

    def test_faixa_pausada_nao_e_tratada_como_travada(self):
        relogio = _Relogio(passo=500.0)
        s = _sessao(pos_t=relogio.time(), pausado=True)
        falso = _AsyncioSemEspera(s.evt_fim, fim_apos=4)
        with patch.object(bot, "asyncio", falso), \
                patch.object(bot, "time", _Tempo(relogio)):
            self.assertTrue(asyncio.run(bot.Sessao._aguardar_fim(s, {"duracao": 60}, 7)))


class MimeNoEstadoTests(unittest.TestCase):
    def test_estado_leva_o_tipo_ja_resolvido(self):
        s = SimpleNamespace(atual={"id": "abc", "titulo": "Faixa"}, tocando=True, pausado=False,
                            volume=80, autoplay=False, conectado=False, fila=[], log=[], imp=[],
                            seq=3, tiktok=False, repeat_track=False, repeat_playlist=False,
                            shuffle=False, playlist_repeat_id=None, offline_mode=False,
                            velocidade=1.0, posicao=lambda: 0.0, pos_seq=0,
                            soneca_ate=0.0, soneca_fim=False, nao_tocadas=[],
                            disponibilidade=lambda baixados=None: {"disponivel_offline": False,
                                                                   "fila_offline": 0,
                                                                   "fila_baixada": []})
        s.proximo_resumo = lambda baixados=None: bot.Sessao.proximo_resumo(s, baixados)
        with patch.object(bot, "mime_resolvido", lambda vid: "audio/mp4"):
            estado = bot.Sessao.estado(s)
        self.assertEqual(estado["atual"]["mime"], "audio/mp4")
        # o dicionário original da fila não ganha o campo
        self.assertNotIn("mime", s.atual)

    def test_mime_do_info_reconhece_os_formatos_do_stream(self):
        self.assertEqual(bot._mime_do_info({"ext": "m4a"}), "audio/mp4")
        self.assertEqual(bot._mime_do_info({"ext": "webm"}), "audio/webm")
        self.assertEqual(bot._mime_do_info({"ext": "", "acodec": "opus"}), "audio/ogg")
        self.assertEqual(bot._mime_do_info({"ext": "?", "acodec": "?"}), "")


class FalhouTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        self.sessao = SimpleNamespace(seq=11, evt_fim=asyncio.Event(), atual={"id": "xyz"},
                                      falhas=[],
                                      registrar_falha=lambda item, motivo: self.sessao.falhas.append((item["id"], motivo)))
        self._auth = bot.auth
        bot.auth = lambda req: self.sessao
        self.cliente = TestClient(bot.app)

    def tearDown(self):
        bot.auth = self._auth

    def test_aviso_do_player_pula_a_faixa(self):
        r = self.cliente.post("/api/falhou", json={"seq": 11, "motivo": "link recusado"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertTrue(self.sessao.evt_fim.is_set())
        self.assertEqual(self.sessao.falhas, [("xyz", "link recusado")])

    def test_aviso_de_outra_faixa_e_ignorado(self):
        r = self.cliente.post("/api/falhou", json={"seq": 10})
        self.assertFalse(r.json()["ok"])
        self.assertFalse(self.sessao.evt_fim.is_set())
        self.assertEqual(self.sessao.falhas, [])


if __name__ == "__main__":
    unittest.main()


class PainelETelaDeCarregamentoTests(unittest.TestCase):
    """Contratos de texto nos arquivos que o APK empacota (JS do painel e Kotlin da tela)."""

    RAIZ = pathlib.Path(__file__).resolve().parents[2]

    def ler(self, *partes):
        return (self.RAIZ.joinpath(*partes)).read_text(encoding="utf-8")

    def test_painel_manda_o_tipo_da_faixa_para_o_player_nativo(self):
        js = self.ler("assets", "bot-musica", "js", "painel.js")
        self.assertIn("st.mime = (a && a.mime) || ''", js)
        self.assertIn("Number(st.duracao) || 0, seq, st.mime || ''", js)

    def test_painel_nao_espera_o_refresh_de_3s_para_tocar(self):
        js = self.ler("assets", "bot-musica", "js", "painel.js")
        self.assertIn("async function tocarAgora(id)", js)
        self.assertIn("await tocarAgora(", js)
        self.assertNotIn("api('/api/tocar',{id}).then(", js)

    def test_servico_vigia_travamento_e_avisa_o_servidor(self):
        kt = self.ler("java", "br", "com", "botmusica", "app", "PlaybackService.kt")
        self.assertIn("private fun vigiarTravamento(", kt)
        self.assertIn("Backend.falhou(seq", kt)
        self.assertIn("Backend.posicao(seq", kt)

    def test_tela_de_carregamento_so_abre_com_o_backend_de_pe(self):
        kt = self.ler("java", "br", "com", "botmusica", "app", "MainActivity.kt")
        self.assertIn("private fun montarSplash()", kt)
        self.assertIn('ServidorLocal.url("/health")', kt)
        self.assertIn("iniciarServidorEEntrar()", kt)
        self.assertNotIn('Toast.makeText(this@MainActivity, "Iniciando o VYBE…"', kt)

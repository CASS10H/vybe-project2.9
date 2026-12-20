"""API do motor de recomendações v2: preferências, feedback, rádio e descobertas offline.

Os testes não tocam a rede: `buscar_auto` e o catálogo são dublês, então o que está
sob teste é o encanamento dos endpoints (validação, banco, cache e motivos).
"""
from __future__ import annotations

import os
import tempfile
import time
import unittest

os.environ.setdefault("BOT_DATA_DIR", tempfile.mkdtemp(prefix="vybe-recoapi-"))

import bot  # noqa: E402
import recomendador  # noqa: E402


def _usuario(nome: str) -> int:
    cur = bot.db.execute(
        "INSERT INTO usuarios(nome, senha, sal, cfg, overlay, criado) VALUES(?,?,?,?,?,?)",
        (nome, "hash", "sal", "{}", "{}", time.time()))
    bot.db.commit()
    return cur.lastrowid


def _faixa(vid: str, titulo: str, artista: str = "Artista", duracao: int = 180) -> None:
    bot.db.execute("INSERT OR REPLACE INTO faixas(id,titulo,artista,duracao,arquivo,tamanho,usada) "
                   "VALUES(?,?,?,?,NULL,0,0)", (vid, titulo, artista, duracao))
    bot.db.commit()


def _biblioteca(uid: int, vid: str, tocadas: int = 1, favorita: int = 0) -> None:
    bot.db.execute("INSERT OR REPLACE INTO biblioteca(uid,vid,tocadas,ultima,favorita) "
                   "VALUES(?,?,?,?,?)", (uid, vid, tocadas, time.time(), favorita))
    bot.db.commit()


class _ComCliente(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient

        recomendador.invalida_cache()
        self.uid = _usuario(f"r{time.time_ns() % 10**9}")
        self.sessao = bot.Sessao(bot.db.execute(
            "SELECT * FROM usuarios WHERE id=?", (self.uid,)).fetchone())
        self._orig_auth = bot.auth
        bot.auth = lambda req: self.sessao
        self.cliente = TestClient(bot.app)
        self._orig_buscar = bot.buscar_auto
        self._orig_descobertas = bot._descobertas_cache
        bot._descobertas_cache = {}

    def tearDown(self):
        bot.auth = self._orig_auth
        bot.buscar_auto = self._orig_buscar
        bot._descobertas_cache = self._orig_descobertas
        recomendador.invalida_cache()


class PreferenciasTests(_ComCliente):
    def test_le_o_padrao(self):
        r = self.cliente.get("/api/recomendacoes/preferencias")
        self.assertEqual(r.status_code, 200)
        dados = r.json()
        self.assertEqual(dados["modo"], "automatico")
        self.assertEqual(dados["diversidade"], "media")
        self.assertTrue(dados["incluir_descobertas"])
        self.assertEqual(dados["banidos"], [])

    def test_salva_modo_e_diversidade(self):
        r = self.cliente.put("/api/recomendacoes/preferencias",
                             json={"modo": "explorar", "diversidade": "alta"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["modo"], "explorar")
        self.assertEqual(r.json()["diversidade"], "alta")

    def test_recusa_modo_invalido(self):
        r = self.cliente.put("/api/recomendacoes/preferencias", json={"modo": "aleatorio"})
        self.assertEqual(r.status_code, 400)

    def test_sementes_do_cold_start(self):
        r = self.cliente.put("/api/recomendacoes/preferencias",
                             json={"sementes": ["Daft Punk", "Justice", "Kavinsky", "Extra"]})
        self.assertEqual(r.json()["sementes"], ["Daft Punk", "Justice", "Kavinsky"])

    def test_recomecar_zera_o_gosto(self):
        _faixa("rec001", "Faixa", "Ana")
        _biblioteca(self.uid, "rec001", tocadas=4)
        self.cliente.post("/api/recomendacoes/feedback",
                          json={"vid": "rec001", "acao": "gostei"})
        r = self.cliente.put("/api/recomendacoes/preferencias", json={"recomecar": True})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(bot.db.execute(
            "SELECT COUNT(*) c FROM eventos WHERE uid=?", (self.uid,)).fetchone()["c"], 0)
        self.assertEqual(bot.db.execute(
            "SELECT COUNT(*) c FROM biblioteca WHERE uid=?", (self.uid,)).fetchone()["c"], 1,
            "a coleção não é tocada")


class FeedbackTests(_ComCliente):
    def test_gostei_grava_favor(self):
        _faixa("fb0001", "Faixa", "Ana")
        r = self.cliente.post("/api/recomendacoes/feedback", json={"vid": "fb0001", "acao": "gostei"})
        self.assertEqual(r.status_code, 200)
        tipos = {x["tipo"] for x in bot.db.execute(
            "SELECT tipo FROM eventos WHERE uid=?", (self.uid,))}
        self.assertIn("favor", tipos)

    def test_nao_gostei_grava_desfavor(self):
        _faixa("fb0002", "Faixa", "Ana")
        self.cliente.post("/api/recomendacoes/feedback", json={"vid": "fb0002", "acao": "nao_gostei"})
        tipos = {x["tipo"] for x in bot.db.execute(
            "SELECT tipo FROM eventos WHERE uid=?", (self.uid,))}
        self.assertIn("desfavor", tipos)

    def test_banir_e_desbanir_artista(self):
        r = self.cliente.post("/api/recomendacoes/feedback",
                              json={"acao": "banir_artista", "artista": "Artista Ruim"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("artista ruim", recomendador.artistas_banidos(bot.db, self.uid))
        self.cliente.post("/api/recomendacoes/feedback",
                          json={"acao": "desbanir_artista", "artista": "Artista Ruim"})
        self.assertEqual(recomendador.artistas_banidos(bot.db, self.uid), set())

    def test_banir_sem_artista_da_erro(self):
        r = self.cliente.post("/api/recomendacoes/feedback", json={"acao": "banir_artista"})
        self.assertEqual(r.status_code, 400)

    def test_acao_invalida_da_erro(self):
        r = self.cliente.post("/api/recomendacoes/feedback", json={"vid": "x", "acao": "voar"})
        self.assertEqual(r.status_code, 400)

    def test_gostei_sem_vid_da_erro(self):
        r = self.cliente.post("/api/recomendacoes/feedback", json={"acao": "gostei"})
        self.assertEqual(r.status_code, 400)


class RecomendacoesTests(_ComCliente):
    def test_lista_respeita_modo_pedido(self):
        for i in range(3):
            _faixa(f"rq{i:04d}", f"F{i}", f"Artista {i}")
            _biblioteca(self.uid, f"rq{i:04d}", tocadas=3)
        r = self.cliente.get("/api/recomendacoes", params={"modo": "explorar", "limite": 2})
        self.assertEqual(r.status_code, 200)
        self.assertLessEqual(len(r.json()), 2)
        self.assertTrue(all(item["motivo"] for item in r.json()))

    def test_listagem_grava_impressao(self):
        _faixa("imp001", "Faixa", "Ana")
        _biblioteca(self.uid, "imp001", tocadas=2)
        self.cliente.get("/api/recomendacoes", params={"superficie": "inicio"})
        linha = bot.db.execute("SELECT COUNT(*) c FROM impressoes_reco WHERE uid=?",
                               (self.uid,)).fetchone()
        self.assertGreaterEqual(linha["c"], 1)

    def test_biblioteca_vazia_cai_no_popular(self):
        outro = _usuario(f"o{time.time_ns() % 10**9}")
        _faixa("pop001", "Hit", "Ana")
        _biblioteca(outro, "pop001", tocadas=9)
        r = self.cliente.get("/api/recomendacoes")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()[0]["motivo"], "Popular no VYBE")
        self.assertTrue(r.json()[0]["cold_start"], "a UI deve oferecer a escolha de artistas-semente")


class DescobertasTests(_ComCliente):
    def test_offline_devolve_lista_vazia_sem_rede(self):
        self.sessao.offline_mode = True
        r = self.cliente.get("/api/descobertas")
        self.assertEqual(r.json(), [])

    def test_descobertas_desligadas_nas_preferencias(self):
        self.cliente.put("/api/recomendacoes/preferencias", json={"incluir_descobertas": False})
        r = self.cliente.get("/api/descobertas")
        self.assertEqual(r.json(), [])

    def test_motivo_e_id_do_video_apos_resolver(self):
        _faixa("dk0001", "One More Time", "Daft Punk")
        _biblioteca(self.uid, "dk0001", tocadas=6)

        async def catalogo_falso(nome, quantidade=12):
            return [{"titulo": "Aerodynamic", "artista": "Daft Punk", "duracao": 200,
                     "capa": "", "popularidade": 800000, "artista_id": "27"}]

        async def resolver_falso(consulta, n=1):
            return [{"id": "yt0001", "titulo": "Aerodynamic", "duracao": 200}]

        bot.catalogo_faixas_artista = catalogo_falso
        bot.catalogo_relacionados = lambda nome, limite=5: _vazio()
        bot.catalogo_albuns = lambda nome, limite=2: _vazio()
        bot.catalogo_generos = lambda: _vazio()
        bot.catalogo_generos_artista = lambda nome: _vazio()
        bot.buscar_auto = resolver_falso
        try:
            r = self.cliente.get("/api/descobertas", params={"forcar": 1})
            itens = r.json()
            self.assertEqual([i["id"] for i in itens], ["yt0001"])
            self.assertEqual(itens[0]["motivo"], "Mais de Daft Punk")
        finally:
            bot.catalogo_faixas_artista = _ORIGINAIS["catalogo_faixas_artista"]
            bot.catalogo_relacionados = _ORIGINAIS["catalogo_relacionados"]
            bot.catalogo_albuns = _ORIGINAIS["catalogo_albuns"]
            bot.catalogo_generos = _ORIGINAIS["catalogo_generos"]
            bot.catalogo_generos_artista = _ORIGINAIS["catalogo_generos_artista"]

    def test_resolucao_fica_em_cache(self):
        _faixa("dk0002", "Digital Love", "Daft Punk")
        _biblioteca(self.uid, "dk0002", tocadas=5)
        chamadas = []

        async def catalogo_falso(nome, quantidade=12):
            return [{"titulo": "Something About Us", "artista": "Daft Punk", "duracao": 230,
                     "capa": "", "popularidade": 700000}]

        async def resolver_falso(consulta, n=1):
            chamadas.append(consulta)
            return [{"id": "yt0002", "titulo": "Something About Us", "duracao": 230}]

        bot.catalogo_faixas_artista = catalogo_falso
        bot.catalogo_relacionados = lambda nome, limite=5: _vazio()
        bot.catalogo_albuns = lambda nome, limite=2: _vazio()
        bot.catalogo_generos = lambda: _vazio()
        bot.catalogo_generos_artista = lambda nome: _vazio()
        bot.buscar_auto = resolver_falso
        try:
            self.cliente.get("/api/descobertas", params={"forcar": 1})
            primeira = len(chamadas)
            bot._descobertas_cache = {}
            self.cliente.get("/api/descobertas", params={"forcar": 1})
            self.assertEqual(len(chamadas), primeira, "a segunda rodada veio do cache do banco")
        finally:
            bot.catalogo_faixas_artista = _ORIGINAIS["catalogo_faixas_artista"]
            bot.catalogo_relacionados = _ORIGINAIS["catalogo_relacionados"]
            bot.catalogo_albuns = _ORIGINAIS["catalogo_albuns"]
            bot.catalogo_generos = _ORIGINAIS["catalogo_generos"]
            bot.catalogo_generos_artista = _ORIGINAIS["catalogo_generos_artista"]

    def test_duracao_diferente_recusa_o_video(self):
        _faixa("dk0003", "One More Time", "Daft Punk")
        _biblioteca(self.uid, "dk0003", tocadas=5)

        async def catalogo_falso(nome, quantidade=12):
            return [{"titulo": "Get Lucky", "artista": "Daft Punk", "duracao": 369,
                     "capa": "", "popularidade": 900000}]

        async def resolver_falso(consulta, n=1):
            return [{"id": "yt0003", "titulo": "Get Lucky (1 hour loop)", "duracao": 3600}]

        bot.catalogo_faixas_artista = catalogo_falso
        bot.catalogo_relacionados = lambda nome, limite=5: _vazio()
        bot.catalogo_albuns = lambda nome, limite=2: _vazio()
        bot.catalogo_generos = lambda: _vazio()
        bot.catalogo_generos_artista = lambda nome: _vazio()
        bot.buscar_auto = resolver_falso
        try:
            r = self.cliente.get("/api/descobertas", params={"forcar": 1})
            self.assertEqual(r.json(), [])
            status = bot.db.execute(
                "SELECT status FROM resolucoes_catalogo WHERE youtube_id='' "
                "ORDER BY ts DESC LIMIT 1").fetchone()
            self.assertIn(status["status"], ("duracao_estranha", "duracao_diferente"))
        finally:
            bot.catalogo_faixas_artista = _ORIGINAIS["catalogo_faixas_artista"]
            bot.catalogo_relacionados = _ORIGINAIS["catalogo_relacionados"]
            bot.catalogo_albuns = _ORIGINAIS["catalogo_albuns"]
            bot.catalogo_generos = _ORIGINAIS["catalogo_generos"]
            bot.catalogo_generos_artista = _ORIGINAIS["catalogo_generos_artista"]


class RadioTests(_ComCliente):
    def test_radio_traz_o_artista_local(self):
        _faixa("rd0001", "Faixa Um", "Daft Punk")
        _faixa("rd0002", "Faixa Dois", "Daft Punk")
        _biblioteca(self.uid, "rd0001", tocadas=2)
        r = self.cliente.get("/api/radio", params={"artista": "Daft Punk"})
        self.assertEqual(r.status_code, 200)
        dados = r.json()
        self.assertEqual(dados["artista"], "Daft Punk")
        self.assertIn("rd0001", [f["id"] for f in dados["faixas"]])

    def test_radio_sem_artista_da_erro(self):
        r = self.cliente.get("/api/radio")
        self.assertEqual(r.status_code, 400)

    def test_radio_usa_o_vid_para_descobrir_o_artista(self):
        _faixa("rd0003", "Faixa", "Kavinsky")
        _biblioteca(self.uid, "rd0003", tocadas=1)
        r = self.cliente.get("/api/radio", params={"vid": "rd0003"})
        self.assertEqual(r.json()["artista"], "Kavinsky")


class LgpdTests(_ComCliente):
    def test_exportacao_leva_as_preferencias_do_motor(self):
        self.cliente.put("/api/recomendacoes/preferencias", json={"modo": "familiar"})
        r = self.cliente.get("/api/conta/dados")
        dados = r.json()
        self.assertEqual(dados["recomendacoes"]["preferencias"]["modo"], "familiar")
        self.assertIn("impressoes", dados["recomendacoes"])

    def test_exclusao_apaga_preferencias_e_bans(self):
        self.cliente.put("/api/recomendacoes/preferencias", json={"modo": "explorar"})
        self.cliente.post("/api/recomendacoes/feedback",
                          json={"acao": "banir_artista", "artista": "Ruim"})
        bot._apagar_dados_conta(self.uid)
        self.assertEqual(bot.db.execute(
            "SELECT COUNT(*) c FROM preferencias_reco WHERE uid=?", (self.uid,)).fetchone()["c"], 0)
        self.assertEqual(bot.db.execute(
            "SELECT COUNT(*) c FROM artistas_banidos WHERE uid=?", (self.uid,)).fetchone()["c"], 0)

    def test_backup_leva_recomendacoes(self):
        self.cliente.put("/api/recomendacoes/preferencias", json={"modo": "explorar"})
        self.cliente.post("/api/recomendacoes/feedback",
                          json={"acao": "banir_artista", "artista": "Ruim"})
        dados = bot.montar_backup(self.uid)
        self.assertEqual(dados["recomendacoes"]["preferencias"]["modo"], "explorar")
        self.assertIn("ruim", dados["recomendacoes"]["banidos"])


async def _vazio():
    return []


# originais do módulo bot, guardados antes de qualquer dublê
_ORIGINAIS = {nome: getattr(bot, nome) for nome in
              ("catalogo_faixas_artista", "catalogo_relacionados", "catalogo_albuns",
               "catalogo_generos", "catalogo_generos_artista")}


if __name__ == "__main__":
    unittest.main()

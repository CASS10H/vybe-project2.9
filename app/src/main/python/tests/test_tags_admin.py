"""Gerenciamento de tags: catálogo `member_tags` + concessão por admin.

O Supabase é simulado por um servidor local que aplica as regras que importam:
leitura do catálogo é livre para conta autenticada, escrita só com papel admin,
e `user_tags` só aceita tag que existe e é concedível.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import tempfile
import threading
import time
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

os.environ.setdefault("BOT_DATA_DIR", tempfile.mkdtemp(prefix="vybe-tags-"))

import bot  # noqa: E402
import social  # noqa: E402

CATALOGO_PADRAO = [
    {"codigo": "membro", "rotulo": "MEMBRO", "descricao": "Conta registrada", "ordem": 1, "concedivel": True},
    {"codigo": "beta", "rotulo": "BETA TESTER", "descricao": "Testes", "ordem": 2, "concedivel": True},
    {"codigo": "staff", "rotulo": "STAFF", "descricao": "Equipe", "ordem": 5, "concedivel": True},
]


def _token(papel: str = "admin", uid: str = "") -> str:
    """JWT de mentira: só o payload é lido (`eh_admin`)."""
    def b64(dados):
        return base64.urlsafe_b64encode(json.dumps(dados).encode()).decode().rstrip("=")
    # Montado fora do f-string: aspas iguais dentro de {} só valem a partir do 3.12,
    # e o app roda em 3.11 (Chaquopy).
    cabecalho = b64({"alg": "none"})
    corpo = b64({"sub": uid or str(uuid.uuid4()), "app_metadata": {"role": papel}})
    return f"{cabecalho}.{corpo}.assinatura"


class Nuvem:
    def __init__(self):
        self.member_tags = [dict(t) for t in CATALOGO_PADRAO]
        self.profiles = {}
        self.user_tags = []
        self.admins = set()
        self.chamadas = []
        self.falhar_member_tags = False

    def conta(self, handle, tags=()):
        uid = str(uuid.uuid4())
        self.profiles[uid] = {"id": uid, "handle": handle, "display_name": handle.title()}
        for tag in tags:
            self.user_tags.append({"user_id": uid, "tag": tag, "revoked_at": None})
        return uid


class _Handler(BaseHTTPRequestHandler):
    nuvem: Nuvem = None

    def log_message(self, *a):
        pass

    # ---------------------------------------------------------------- utilidades
    def _admin(self) -> bool:
        token = self.headers.get("Authorization", "").replace("Bearer ", "", 1)
        try:
            parte = token.split(".")[1]
            parte += "=" * (-len(parte) % 4)
            dados = json.loads(base64.urlsafe_b64decode(parte))
        except (IndexError, ValueError):
            return False
        return (dados.get("app_metadata") or {}).get("role") == "admin"

    def _responder(self, dados, status=200):
        corpo = b"" if dados is None else json.dumps(dados).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        if corpo:
            self.wfile.write(corpo)

    def _erro(self, status, codigo, mensagem):
        self._responder({"code": codigo, "message": mensagem}, status)

    def _filtros(self, query):
        return {k: v[0] for k, v in parse_qs(query).items()}

    def _lista(self, linhas, filtros):
        saida = []
        for linha in linhas:
            ok = True
            for chave, valor in filtros.items():
                if chave in ("select", "order", "limit", "offset"):
                    continue
                if valor == "is.null":
                    if linha.get(chave) is not None:
                        ok = False
                elif valor.startswith("eq."):
                    if str(linha.get(chave)) != valor[3:]:
                        ok = False
                elif valor.startswith("in.("):
                    if str(linha.get(chave)) not in valor[4:-1].split(","):
                        ok = False
                elif valor.startswith("ilike."):
                    if valor[6:].strip("*").lower() not in str(linha.get(chave, "")).lower():
                        ok = False
            if ok:
                saida.append({k: v for k, v in linha.items()
                              if not filtros.get("select") or k in filtros["select"].split(",")})
        if filtros.get("limit"):
            saida = saida[: int(filtros["limit"])]
        return saida

    def _corpo(self):
        tamanho = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(tamanho) or b"{}")

    # ---------------------------------------------------------------- verbos
    def do_GET(self):
        partes = urlparse(self.path)
        filtros = self._filtros(partes.query)
        tabela = partes.path.split("/rest/v1/", 1)[-1].split("?")[0]
        nuvem = self.nuvem
        nuvem.chamadas.append(("GET", tabela, filtros))
        if tabela == "member_tags":
            if nuvem.falhar_member_tags:
                return self._erro(404, "PGRST205", "tabela não encontrada")
            return self._responder(self._lista(nuvem.member_tags, filtros))
        if tabela == "user_tags":
            return self._responder(self._lista(nuvem.user_tags, filtros))
        if tabela == "profiles":
            return self._responder(self._lista(list(nuvem.profiles.values()), filtros))
        return self._erro(404, "PGRST205", "tabela desconhecida: " + tabela)

    def do_POST(self):
        partes = urlparse(self.path)
        tabela = partes.path.split("/rest/v1/", 1)[-1].split("?")[0]
        nuvem = self.nuvem
        corpo = self._corpo()
        nuvem.chamadas.append(("POST", tabela, corpo))
        if not self._admin():
            return self._erro(403, "42501", "row-level security")
        if tabela == "member_tags":
            for linha in nuvem.member_tags:
                if linha["codigo"] == corpo.get("codigo"):
                    linha.update(corpo)
                    return self._responder(None, 204)
            nuvem.member_tags.append(dict(corpo))
            return self._responder(None, 204)
        if tabela == "user_tags":
            tag = next((t for t in nuvem.member_tags if t["codigo"] == corpo.get("tag")), None)
            if not tag or not tag.get("concedivel", True):
                return self._erro(403, "42501", "row-level security")
            nuvem.user_tags.append({"user_id": corpo["user_id"], "tag": corpo["tag"], "revoked_at": None})
            return self._responder(None, 204)
        return self._erro(404, "PGRST205", "tabela desconhecida: " + tabela)

    def do_PATCH(self):
        partes = urlparse(self.path)
        filtros = self._filtros(partes.query)
        tabela = partes.path.split("/rest/v1/", 1)[-1].split("?")[0]
        nuvem = self.nuvem
        corpo = self._corpo()
        nuvem.chamadas.append(("PATCH", tabela, corpo))
        if not self._admin():
            return self._erro(403, "42501", "row-level security")
        if tabela == "user_tags":
            for linha in nuvem.user_tags:
                if str(linha["user_id"]) == filtros.get("user_id", "")[3:] \
                        and linha["tag"] == filtros.get("tag", "")[3:]:
                    linha.update(corpo)
            return self._responder(None, 204)
        return self._erro(404, "PGRST205", "tabela desconhecida: " + tabela)

    def do_DELETE(self):
        partes = urlparse(self.path)
        filtros = self._filtros(partes.query)
        tabela = partes.path.split("/rest/v1/", 1)[-1].split("?")[0]
        nuvem = self.nuvem
        nuvem.chamadas.append(("DELETE", tabela, filtros))
        if not self._admin():
            return self._erro(403, "42501", "row-level security")
        if tabela == "member_tags":
            codigo = filtros.get("codigo", "")[3:]
            nuvem.member_tags = [t for t in nuvem.member_tags if t["codigo"] != codigo]
            nuvem.user_tags = [t for t in nuvem.user_tags if t["tag"] != codigo]
            return self._responder(None, 204)
        return self._erro(404, "PGRST205", "tabela desconhecida: " + tabela)


def async_(rotina):
    return asyncio.run(rotina)


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nuvem = Nuvem()
        cls.servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        _Handler.nuvem = cls.nuvem
        threading.Thread(target=cls.servidor.serve_forever, daemon=True).start()
        cls._url = os.environ.get("VYBE_SUPABASE_URL")
        os.environ["VYBE_SUPABASE_URL"] = f"http://127.0.0.1:{cls.servidor.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.servidor.shutdown()
        cls.servidor.server_close()
        if cls._url is None:
            os.environ.pop("VYBE_SUPABASE_URL", None)
        else:
            os.environ["VYBE_SUPABASE_URL"] = cls._url

    def setUp(self):
        self.nuvem.member_tags = [dict(t) for t in CATALOGO_PADRAO]
        self.nuvem.profiles.clear()
        self.nuvem.user_tags.clear()
        self.nuvem.chamadas.clear()
        self.nuvem.falhar_member_tags = False
        social._catalogo_cache.update({"quando": 0.0, "dados": None})
        self.admin = _token("admin")
        self.comum = _token("user")


class CatalogoTests(_Base):
    def test_le_rotulos_e_ordem_do_banco(self):
        self.nuvem.member_tags[1]["rotulo"] = "TESTADOR"
        catalogo = async_(social.catalogo_tags(self.admin, forcar=True))
        self.assertEqual(catalogo["beta"]["rotulo"], "TESTADOR")
        self.assertEqual(catalogo["membro"]["simbolo"], "user")
        self.assertEqual(catalogo["membro"]["classe"], "t-membro")

    def test_tag_criada_pelo_admin_ganha_cor_estavel(self):
        self.nuvem.member_tags.append({"codigo": "dj", "rotulo": "DJ", "descricao": "",
                                       "ordem": 9, "concedivel": True})
        catalogo = async_(social.catalogo_tags(self.admin, forcar=True))
        self.assertEqual(catalogo["dj"]["rotulo"], "DJ")
        self.assertEqual(catalogo["dj"]["classe"], "t-custom")
        self.assertEqual(catalogo["dj"]["cor"], social.cor_da_tag("dj"))
        self.assertIn(catalogo["dj"]["cor"], social.CORES_TAG)

    def test_sem_tabela_cai_para_as_tags_de_fabrica(self):
        self.nuvem.falhar_member_tags = True
        catalogo = async_(social.catalogo_tags(self.admin, forcar=True))
        self.assertEqual(set(catalogo), set(social.TAGS_CONHECIDAS))

    def test_cache_evita_ir_na_nuvem_toda_hora(self):
        async_(social.catalogo_tags(self.admin, forcar=True))
        antes = len([c for c in self.nuvem.chamadas if c[1] == "member_tags"])
        async_(social.catalogo_tags(self.admin))
        depois = len([c for c in self.nuvem.chamadas if c[1] == "member_tags"])
        self.assertEqual(antes, depois)

    def test_perfil_mostra_tag_customizada(self):
        uid = self.nuvem.conta("ana", ["membro", "dj"])
        self.nuvem.member_tags.append({"codigo": "dj", "rotulo": "DJ", "descricao": "",
                                       "ordem": 9, "concedivel": True})
        tags = async_(social._tags_por_usuario(self.admin, [uid]))
        self.assertEqual([t["rotulo"] for t in tags[uid]], ["MEMBRO", "DJ"])
        self.assertEqual(tags[uid][1]["classe"], "t-custom")

    def test_tag_fora_do_catalogo_nao_quebra(self):
        uid = self.nuvem.conta("bia", ["fantasma"])
        tags = async_(social._tags_por_usuario(self.admin, [uid]))
        self.assertEqual(tags[uid][0]["rotulo"], "FANTASMA")
        self.assertEqual(tags[uid][0]["classe"], "t-custom")


class EscritaTests(_Base):
    def test_cria_tag(self):
        tag = async_(social.salvar_tag(self.admin, {"rotulo": "  DJ  ", "ordem": 7}, "dj"))
        self.assertEqual(tag["codigo"], "dj")
        self.assertEqual(tag["rotulo"], "DJ")
        self.assertEqual([t["codigo"] for t in self.nuvem.member_tags][-1], "dj")

    def test_atualiza_rotulo_sem_duplicar(self):
        async_(social.salvar_tag(self.admin, {"rotulo": "MEMBRO VYBE"}, "membro"))
        membros = [t for t in self.nuvem.member_tags if t["codigo"] == "membro"]
        self.assertEqual(len(membros), 1)
        self.assertEqual(membros[0]["rotulo"], "MEMBRO VYBE")

    def test_recusa_codigo_invalido(self):
        for codigo in ("", "1abc", "a", "com espaço", "x" * 30):
            with self.subTest(codigo=codigo):
                with self.assertRaises(social.SocialError):
                    async_(social.salvar_tag(self.admin, {"rotulo": "Teste"}, codigo))

    def test_recusa_rotulo_curto(self):
        with self.assertRaises(social.SocialError):
            async_(social.salvar_tag(self.admin, {"rotulo": " x "}, "dj"))

    def test_corta_rotulo_e_descricao(self):
        tag = async_(social.salvar_tag(self.admin, {"rotulo": "y" * 90, "descricao": "z" * 400}, "dj"))
        self.assertEqual(len(tag["rotulo"]), social.TAG_ROTULO_MAX)
        self.assertEqual(len(tag["descricao"]), social.TAG_DESCRICAO_MAX)

    def test_apaga_tag_sem_uso(self):
        self.nuvem.member_tags.append({"codigo": "dj", "rotulo": "DJ", "descricao": "",
                                       "ordem": 9, "concedivel": True})
        async_(social.apagar_tag(self.admin, "dj"))
        self.assertNotIn("dj", [t["codigo"] for t in self.nuvem.member_tags])

    def test_recusa_apagar_tag_em_uso(self):
        self.nuvem.conta("ana", ["beta"])
        with self.assertRaises(social.SocialError) as ctx:
            async_(social.apagar_tag(self.admin, "beta"))
        self.assertIn("ainda usam", str(ctx.exception))
        self.assertIn("beta", [t["codigo"] for t in self.nuvem.member_tags])

    def test_recusa_apagar_membro(self):
        with self.assertRaises(social.SocialError):
            async_(social.apagar_tag(self.admin, "membro"))

    def test_uso_conta_so_tags_ativas(self):
        self.nuvem.conta("ana", ["beta"])
        uid = self.nuvem.conta("bia", ["beta"])
        self.nuvem.user_tags.append({"user_id": uid, "tag": "staff",
                                     "revoked_at": "2026-01-01T00:00:00Z"})
        uso = async_(social.uso_das_tags(self.admin))
        self.assertEqual(uso["beta"], 2)
        self.assertNotIn("staff", uso)

    def test_busca_pessoas_por_handle(self):
        self.nuvem.conta("aninha", ["beta"])
        self.nuvem.conta("outra", ["membro"])
        pessoas = async_(social.usuarios_com_tags(self.admin, "@anin"))
        self.assertEqual([p["handle"] for p in pessoas], ["aninha"])
        self.assertEqual(pessoas[0]["tags"][0]["codigo"], "beta")


class RotasTests(_Base):
    def setUp(self):
        super().setUp()
        from fastapi.testclient import TestClient
        cur = bot.db.execute("INSERT INTO usuarios(nome,senha,sal,cfg,overlay,criado) VALUES(?,?,?,?,?,?)",
                             (f"t{time.time_ns() % 10**9}", "h", "s", "{}", "{}", time.time()))
        bot.db.commit()
        self.sessao = bot.Sessao(bot.db.execute("SELECT * FROM usuarios WHERE id=?", (cur.lastrowid,)).fetchone())
        self.sessao.supabase_uid = str(uuid.uuid4())
        self.sessao.supabase_token = self.admin
        self._auth = bot.auth
        bot.auth = lambda req: self.sessao
        self.cliente = TestClient(bot.app)

    def tearDown(self):
        bot.auth = self._auth
        super().tearDown()

    def test_lista_catalogo_com_contagem(self):
        self.nuvem.conta("ana", ["beta"])
        r = self.cliente.get("/api/admin/tags")
        self.assertEqual(r.status_code, 200)
        dados = r.json()
        self.assertTrue(dados["ok"])
        por_codigo = {t["codigo"]: t for t in dados["catalogo"]}
        self.assertEqual(por_codigo["beta"]["usuarios"], 1)
        self.assertEqual(por_codigo["membro"]["usuarios"], 0)
        self.assertEqual(por_codigo["beta"]["rotulo"], "BETA TESTER")

    def test_nao_admin_recebe_403(self):
        self.sessao.supabase_token = self.comum
        corpo = {"rotulo": "DJ", "handle": "ana"}
        for metodo, caminho in (("get", "/api/admin/tags"),
                                ("get", "/api/admin/tags/usuarios"),
                                ("put", "/api/admin/tags/dj"),
                                ("delete", "/api/admin/tags/dj"),
                                ("post", "/api/admin/tags")):
            with self.subTest(caminho=caminho):
                chamada = getattr(self.cliente, metodo)
                r = chamada(caminho, json=corpo) if metodo in ("put", "post") else chamada(caminho)
                self.assertEqual(r.status_code, 403)
                self.assertIn("administrador", r.json()["erro"])

    def test_cria_e_edita_tag(self):
        r = self.cliente.put("/api/admin/tags/dj", json={"rotulo": "DJ", "ordem": 8})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["tag"]["codigo"], "dj")
        r2 = self.cliente.put("/api/admin/tags/dj", json={"rotulo": "DJ VYBE"})
        self.assertEqual(r2.json()["tag"]["rotulo"], "DJ VYBE")
        self.assertEqual(len([t for t in self.nuvem.member_tags if t["codigo"] == "dj"]), 1)

    def test_codigo_invalido_volta_400(self):
        r = self.cliente.put("/api/admin/tags/9x", json={"rotulo": "DJ"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("código", r.json()["erro"])

    def test_apaga_tag(self):
        self.nuvem.member_tags.append({"codigo": "dj", "rotulo": "DJ", "descricao": "",
                                       "ordem": 9, "concedivel": True})
        r = self.cliente.delete("/api/admin/tags/dj")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn("dj", [t["codigo"] for t in self.nuvem.member_tags])

    def test_concede_tag_nova_e_revoga(self):
        self.cliente.put("/api/admin/tags/dj", json={"rotulo": "DJ"})
        uid = self.nuvem.conta("ana")
        r = self.cliente.post("/api/admin/tags", json={"handle": "ana", "tag": "dj"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(any(t["user_id"] == uid and t["tag"] == "dj" for t in self.nuvem.user_tags))
        r2 = self.cliente.delete("/api/admin/tags/dj/ana")
        self.assertEqual(r2.status_code, 200, r2.text)
        linha = [t for t in self.nuvem.user_tags if t["tag"] == "dj"][0]
        self.assertIsNotNone(linha["revoked_at"])

    def test_recusa_tag_nao_concedivel(self):
        self.nuvem.member_tags.append({"codigo": "premium", "rotulo": "PREMIUM", "descricao": "",
                                       "ordem": 9, "concedivel": False})
        self.nuvem.conta("ana")
        r = self.cliente.post("/api/admin/tags", json={"handle": "ana", "tag": "premium"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("não pode ser concedida", r.json()["erro"])

    def test_recusa_tag_desconhecida(self):
        self.nuvem.conta("ana")
        r = self.cliente.post("/api/admin/tags", json={"handle": "ana", "tag": "nada"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("desconhecida", r.json()["erro"])

    def test_busca_usuarios_para_atribuir(self):
        self.nuvem.conta("aninha", ["beta"])
        r = self.cliente.get("/api/admin/tags/usuarios", params={"busca": "anin"})
        self.assertEqual(r.status_code, 200, r.text)
        pessoas = r.json()["pessoas"]
        self.assertEqual([p["handle"] for p in pessoas], ["aninha"])
        self.assertEqual(pessoas[0]["tags"][0]["rotulo"], "BETA TESTER")

    def test_social_tags_responde_catalogo(self):
        self.nuvem.member_tags.append({"codigo": "dj", "rotulo": "DJ", "descricao": "",
                                       "ordem": 9, "concedivel": True})
        social._catalogo_cache.update({"quando": 0.0, "dados": None})
        r = self.cliente.get("/api/social/tags")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["conhecidas"]["dj"], "DJ")
        self.assertTrue(r.json()["sou_admin"])


if __name__ == "__main__":
    unittest.main()

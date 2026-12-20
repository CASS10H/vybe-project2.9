import sqlite3
import unittest

import migracoes
import recomendador as rec

AGORA = 1_800_000_000.0
DIA = 86400.0


def banco():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
CREATE TABLE faixas(id TEXT PRIMARY KEY, titulo TEXT, artista TEXT, duracao INTEGER);
CREATE TABLE biblioteca(uid INTEGER, vid TEXT, tocadas INTEGER DEFAULT 0,
                        ultima REAL DEFAULT 0, favorita INTEGER DEFAULT 0,
                        PRIMARY KEY(uid, vid));
CREATE TABLE playlist_tracks_local(id TEXT PRIMARY KEY, playlist_id TEXT, uid INTEGER,
                        vid TEXT, titulo TEXT, artista TEXT);
""")
    rec.garantir_schema(conn)
    migracoes._passo_4(conn)      # tabelas novas, do mesmo jeito que a migração real
    return conn


def faixa(conn, vid, titulo, artista, tocadas=0, dias=3.0, favorita=0, uid=1):
    conn.execute("INSERT OR REPLACE INTO faixas(id,titulo,artista,duracao) VALUES(?,?,?,200)",
                 (vid, titulo, artista))
    conn.execute("INSERT OR REPLACE INTO biblioteca(uid,vid,tocadas,ultima,favorita) "
                 "VALUES(?,?,?,?,?)", (uid, vid, tocadas, AGORA - dias * DIA, favorita))


class Base(unittest.TestCase):
    def setUp(self):
        rec.invalida_cache()
        self.db = banco()

    def tearDown(self):
        self.db.close()

    def recomendar(self, **kw):
        kw.setdefault("agora", AGORA)
        return rec.recomendar(self.db, 1, **kw)


class TestPreferencias(Base):
    def test_padrao_quando_nao_ha_nada_salvo(self):
        prefs = rec.preferencias(self.db, 1)
        self.assertEqual(prefs["modo"], "automatico")
        self.assertEqual(prefs["diversidade"], "media")
        self.assertEqual(prefs["incluir_descobertas"], "1")

    def test_salva_e_le_de_volta(self):
        rec.salvar_preferencias(self.db, 1, {"modo": "explorar", "diversidade": "alta"})
        prefs = rec.preferencias(self.db, 1)
        self.assertEqual(prefs["modo"], "explorar")
        self.assertEqual(prefs["diversidade"], "alta")

    def test_recusa_valor_invalido(self):
        with self.assertRaises(ValueError):
            rec.salvar_preferencias(self.db, 1, {"modo": "aleatorio"})
        with self.assertRaises(ValueError):
            rec.salvar_preferencias(self.db, 1, {"diversidade": "extrema"})

    def test_chave_desconhecida_e_ignorada(self):
        rec.salvar_preferencias(self.db, 1, {"inventada": "x"})
        self.assertNotIn("inventada", rec.preferencias(self.db, 1))

    def test_incluir_descobertas_vira_0_ou_1(self):
        prefs = rec.salvar_preferencias(self.db, 1, {"incluir_descobertas": "nao"})
        self.assertEqual(prefs["incluir_descobertas"], "0")


class TestBanidos(Base):
    def test_artista_banido_some_da_lista(self):
        for i in range(3):
            faixa(self.db, f"x{i}", f"X{i}", "Artista Chato", tocadas=5)
        faixa(self.db, "bom", "Bom", "Outro Artista", tocadas=1)
        rec.banir_artista(self.db, 1, "Artista Chato")
        ids = [i["id"] for i in self.recomendar(limite=10)]
        self.assertNotIn("x0", ids)
        self.assertIn("bom", ids)

    def test_desbanir_traz_de_volta(self):
        faixa(self.db, "x", "X", "Artista Chato", tocadas=5)
        rec.banir_artista(self.db, 1, "Artista Chato")
        self.assertEqual(self.recomendar(), [])
        self.assertTrue(rec.desbanir_artista(self.db, 1, "Artista Chato"))
        self.assertEqual(len(self.recomendar()), 1)

    def test_banido_nao_entra_nas_descobertas(self):
        faixa(self.db, "x", "X", "Daft Punk", tocadas=5)
        rec.banir_artista(self.db, 1, "Justice")
        itens = rec.descobertas(self.db, 1, [
            {"titulo": "D.A.N.C.E.", "artista": "Justice", "duracao": 200, "via": "Daft Punk"},
            {"titulo": "Nightcall", "artista": "Kavinsky", "duracao": 200, "via": "Daft Punk"},
        ], agora=AGORA)
        self.assertEqual([i["artista"] for i in itens], ["Kavinsky"])


class TestImpressoes(Base):
    def test_mostrado_e_ignorado_derruba_a_faixa(self):
        faixa(self.db, "a", "A", "Artista 1", tocadas=4)
        faixa(self.db, "b", "B", "Artista 2", tocadas=4)
        for _ in range(4):
            rec.registrar_impressao(self.db, 1, ["a"], "inicio", agora=AGORA - DIA)
        itens = {i["id"]: i for i in self.recomendar()}
        self.assertGreater(itens["b"]["score"], itens["a"]["score"])

    def test_clique_reduz_o_castigo(self):
        faixa(self.db, "a", "A", "Artista 1", tocadas=4)
        for _ in range(4):
            rec.registrar_impressao(self.db, 1, ["a"], "inicio", agora=AGORA - DIA)
        sem_clique = rec._ignorados(self.db, 1, AGORA)["a"]
        for _ in range(4):
            rec.registrar_impressao(self.db, 1, ["a"], "inicio", agora=AGORA - DIA)
            rec.registrar_clique(self.db, 1, "a", agora=AGORA - DIA)
        com_clique = rec._ignorados(self.db, 1, AGORA)["a"]
        self.assertGreater(sem_clique, com_clique)

    def test_uma_impressao_so_nao_pune(self):
        faixa(self.db, "a", "A", "Artista 1", tocadas=4)
        rec.registrar_impressao(self.db, 1, ["a"], "inicio", agora=AGORA - DIA)
        self.assertEqual(rec._ignorados(self.db, 1, AGORA), {})


class TestTransicoesECoocorrencia(Base):
    def test_transicao_conta_o_par_da_sessao(self):
        faixa(self.db, "a", "A", "X")
        faixa(self.db, "b", "B", "Y")
        rec.registrar(self.db, 1, "a", "play", 1.0, ts=AGORA - 600)
        rec.registrar(self.db, 1, "b", "play", 1.0, ts=AGORA - 540)
        pares = rec.transicoes(self.db, 1, AGORA)
        self.assertGreater(pares.get(("a", "b"), 0.0), 0.0)

    def test_transicao_ignora_quebra_de_sessao(self):
        faixa(self.db, "a", "A", "X")
        faixa(self.db, "b", "B", "Y")
        rec.registrar(self.db, 1, "a", "play", 1.0, ts=AGORA - 4 * 3600)
        rec.registrar(self.db, 1, "b", "play", 1.0, ts=AGORA - 3600)
        self.assertNotIn(("a", "b"), rec.transicoes(self.db, 1, AGORA))

    def test_transicao_entra_como_sinal(self):
        faixa(self.db, "a", "A", "X", tocadas=2)
        faixa(self.db, "b", "B", "Y")
        faixa(self.db, "c", "C", "Z")
        faixa(self.db, "d", "D", "W")
        rec.registrar(self.db, 1, "b", "play", 1.0, ts=AGORA - 5000)
        rec.registrar(self.db, 1, "a", "play", 1.0, ts=AGORA - 4000)
        rec.registrar(self.db, 1, "b", "play", 1.0, ts=AGORA - 3000)
        rec.registrar(self.db, 1, "a", "play", 1.0, ts=AGORA - 200)
        itens = {i["id"]: i for i in self.recomendar(limite=10)}
        self.assertGreater(itens["b"]["sinais"]["transicao"], 0.0)

    def test_coocorrencia_entre_contas(self):
        faixa(self.db, "a", "A", "X")
        faixa(self.db, "b", "B", "Y")
        faixa(self.db, "c", "C", "Z")
        faixa(self.db, "z", "Z", "W", uid=2)
        faixa(self.db, "b", "B", "Y", uid=2)
        faixa(self.db, "c", "C", "Z", uid=2)
        mapa = rec.coocorrencia(self.db, 1, AGORA)
        self.assertGreater(mapa["b"]["c"], 0.0)
        self.assertGreater(mapa["b"]["z"], 0.0)

    def test_coocorrencia_nao_usa_a_propria_biblioteca(self):
        faixa(self.db, "a", "A", "X")
        faixa(self.db, "b", "B", "Y")
        self.assertEqual(rec.coocorrencia(self.db, 1, AGORA), {})


class TestModosEDiversidade(Base):
    def test_modo_automatico_com_pouco_historico_permanece_equilibrado(self):
        faixa(self.db, "a", "A", "X")
        for i in range(5):
            rec.registrar(self.db, 1, "a", "play", 1.0, ts=AGORA - i * 60)
        self.assertEqual(rec.escolher_modo_automatico(self.db, 1, AGORA), "equilibrado")

    def test_modo_automatico_prioriza_familiar_com_pulos_rapidos(self):
        for i in range(2):
            faixa(self.db, f"s{i}", f"S{i}", f"Artista {i}")
        for i in range(10):
            vid = f"s{i % 2}"
            rec.registrar(self.db, 1, vid, "play", 1.0, ts=AGORA - i * 60)
            rec.registrar(self.db, 1, vid, "pulou", 0.8, ts=AGORA - i * 60 + 10)
        self.assertEqual(rec.escolher_modo_automatico(self.db, 1, AGORA), "familiar")

    def test_modo_automatico_explora_quando_escuta_varios_artistas(self):
        for i in range(12):
            faixa(self.db, f"d{i}", f"D{i}", f"Artista {i}")
            rec.registrar(self.db, 1, f"d{i}", "play", 1.0, ts=AGORA - i * 60)
            if i % 3 == 0:
                rec.registrar(self.db, 1, f"d{i}", "fim", 1.0, ts=AGORA - i * 60 + 50)
        self.assertEqual(rec.escolher_modo_automatico(self.db, 1, AGORA), "explorar")

    def _montar(self):
        faixa(self.db, "a", "A", "X", tocadas=10)
        faixa(self.db, "b", "B", "Y")
        faixa(self.db, "c", "C", "Z", uid=2)
        faixa(self.db, "b", "B", "Y", uid=2)

    def test_explorar_sobe_novidade_e_familiar_sobe_afinidade(self):
        self._montar()
        familiar = {i["id"]: i["score"] for i in self.recomendar(modo="familiar")}
        explorar = {i["id"]: i["score"] for i in self.recomendar(modo="explorar")}
        self.assertGreater(familiar["a"], explorar["a"], "afinidade pesa mais no familiar")
        self.assertGreater(explorar["b"], familiar["b"], "novidade pesa mais no explorar")

    def test_diversidade_alta_nao_repete_artista(self):
        for i in range(6):
            faixa(self.db, f"x{i}", f"X{i}", "Mesmo Artista", tocadas=5)
        for i in range(3):
            faixa(self.db, f"y{i}", f"Y{i}", f"Outro {i}", tocadas=1)
        ids = [i["id"] for i in self.recomendar(limite=4, diversidade="alta")]
        self.assertEqual(len(ids), 4)
        self.assertEqual(sum(1 for i in ids if i.startswith("x")), 1)

    def test_diversidade_baixa_permite_mais_do_mesmo_artista(self):
        for i in range(6):
            faixa(self.db, f"x{i}", f"X{i}", "Mesmo Artista", tocadas=5)
        for i in range(3):
            faixa(self.db, f"y{i}", f"Y{i}", f"Outro {i}", tocadas=1)
        ids = [i["id"] for i in self.recomendar(limite=4, diversidade="baixa")]
        self.assertEqual(len(ids), 4)
        self.assertLessEqual(sum(1 for i in ids if i.startswith("x")), 3)

    def test_modo_das_preferencias_vale_quando_nao_pedem_outro(self):
        self._montar()
        padrao = {i["id"]: i["score"] for i in self.recomendar()}
        rec.salvar_preferencias(self.db, 1, {"modo": "explorar"})
        com_pref = {i["id"]: i["score"] for i in self.recomendar()}
        explicito = {i["id"]: i["score"] for i in self.recomendar(modo="explorar")}
        self.assertEqual(com_pref, explicito)
        self.assertGreater(com_pref["b"], padrao["b"])


class TestPerfilEGenero(Base):
    def test_genero_vem_do_metadado_do_artista(self):
        faixa(self.db, "a", "A", "Daft Punk", tocadas=5)
        rec.gravar_meta_artista(self.db, "Daft Punk", "27", "Electronic")
        perfil = rec.perfil_gosto(self.db, 1, AGORA)
        self.assertEqual(perfil["genero"].get("Electronic"), perfil["faixa"]["a"])

    def test_album_entra_no_mmr(self):
        for i in range(4):
            faixa(self.db, f"a{i}", f"A{i}", f"Artista {i}", tocadas=3)
            rec.gravar_meta_faixa(self.db, f"a{i}", "Mesmo Album")
        itens = self.recomendar(limite=4, diversidade="alta")
        self.assertEqual(len(itens), 4, "sem álbum alternativo a lista é completada")

    def test_contexto_guarda_hora_e_ultima(self):
        faixa(self.db, "a", "A", "X")
        rec.registrar(self.db, 1, "a", "play", 1.0, ts=AGORA - 60)
        ctx = rec.contexto(self.db, 1, AGORA)
        self.assertEqual(ctx["ultima"], "a")
        self.assertIn(ctx["periodo"], ("manhã", "tarde", "noite", "madrugada"))

    def test_perfil_generos_ordena_por_peso(self):
        faixa(self.db, "a", "A", "Daft Punk", tocadas=9)
        faixa(self.db, "b", "B", "The Weeknd", tocadas=1)
        rec.gravar_meta_artista(self.db, "Daft Punk", genero="Electronic")
        rec.gravar_meta_artista(self.db, "The Weeknd", genero="R&B")
        generos = rec.perfil_generos(self.db, 1, 2, AGORA)
        self.assertEqual(generos[0][0], "Electronic")


class TestMotivos(unittest.TestCase):
    def test_motivo_de_transicao(self):
        motivo = rec._motivo({"titulo": "B", "artista": "Y"}, {"transicao": 1.0}, "A")
        self.assertEqual(motivo, "Costuma vir depois de A")

    def test_motivo_de_genero(self):
        motivo = rec._motivo({"titulo": "B", "artista": "Y"}, {"genero": 1.0}, None, "Rock")
        self.assertEqual(motivo, "Do gênero Rock")

    def test_motivo_de_coocorrencia(self):
        motivo = rec._motivo({"titulo": "B", "artista": "Y"}, {"coocorrencia": 1.0}, None)
        self.assertEqual(motivo, "Combina com o que você ouve")

    def test_motivo_de_redescoberta(self):
        motivo = rec._motivo({"titulo": "B", "artista": "Y"}, {"frescor": 1.0}, None)
        self.assertEqual(motivo, "Redescubra")

    def test_motivo_vazio_e_generico(self):
        self.assertEqual(rec._motivo({"titulo": "B"}, {}, None), "Sugestão do VYBE")


class TestRecomecar(Base):
    def test_recomecar_apaga_sinais_mas_mantem_a_colecao(self):
        faixa(self.db, "a", "A", "X", tocadas=3)
        rec.registrar(self.db, 1, "a", "favor", 1.0, ts=AGORA)
        rec.banir_artista(self.db, 1, "Y")
        rec.salvar_preferencias(self.db, 1, {"modo": "explorar"})
        rec.registrar_impressao(self.db, 1, ["a"], "inicio", agora=AGORA)
        apagados = rec.recomecar_gosto(self.db, 1)
        self.assertGreater(apagados["eventos"], 0)
        self.assertEqual(rec.artistas_banidos(self.db, 1), set())
        self.assertEqual(rec.preferencias(self.db, 1)["modo"], "automatico")
        self.assertEqual(self.db.execute("SELECT COUNT(*) c FROM biblioteca").fetchone()["c"], 1)


class TestMigracaoQuatro(unittest.TestCase):
    def test_passo_4_cria_as_tabelas_e_e_idempotente(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        migracoes._passo_4(db)
        migracoes._passo_4(db)
        nomes = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for tabela in ("faixas_meta", "artistas_meta", "preferencias_reco", "artistas_banidos",
                       "impressoes_reco", "resolucoes_catalogo"):
            self.assertIn(tabela, nomes)
        db.close()

    def test_aplicar_leva_a_versao_para_4(self):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.executescript("""
CREATE TABLE usuarios(id INTEGER PRIMARY KEY, nome TEXT);
CREATE TABLE playlists_local(id TEXT PRIMARY KEY, uid INTEGER, nome TEXT);
""")
        self.assertEqual(migracoes.aplicar(db, extra=rec.garantir_schema), 4)
        db.close()


if __name__ == "__main__":
    unittest.main()

"""Manifesto gerado por `ferramentas/publicar.py`.

O `versoes.json` publicado na release é o canal de atualização: ele agora também
carrega `minima` (menor versionCode aceito) e `mensagem` (texto da tela de
bloqueio). Estes testes rodam o script de verdade, sem tocar na rede.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

RAIZ = Path(__file__).resolve().parents[5]
PUBLICAR = RAIZ / "ferramentas" / "publicar.py"


def _carregar_publicar():
    spec = importlib.util.spec_from_file_location("publicar_vybe", PUBLICAR)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


publicar = _carregar_publicar()


def _apk(pasta: Path, versao: str) -> Path:
    caminho = pasta / f"VYBE-{versao}.apk"
    caminho.write_bytes(b"apk-de-teste-" + versao.encode())
    return caminho


class MontarManifestoTests(unittest.TestCase):
    def setUp(self):
        self.pasta = TemporaryDirectory()
        self.dir = Path(self.pasta.name)

    def tearDown(self):
        self.pasta.cleanup()

    def test_grava_minima_e_mensagem(self):
        _apk(self.dir, "1.0.7")
        _apk(self.dir, "1.0.8")
        dados = publicar.montar_manifesto(
            self.dir, "1.0.8", {"1.0.7": 88, "1.0.8": 89},
            {"1.0.8": ["nota"]}, minima=89, mensagem="Atualize para continuar.")
        self.assertEqual(dados["minima"], 89)
        self.assertEqual(dados["mensagem"], "Atualize para continuar.")
        self.assertEqual(dados["atual"], "1.0.8")
        self.assertEqual([v["versao"] for v in dados["versoes"]], ["1.0.7", "1.0.8"])

    def test_sem_minima_publica_manifesto_compativel(self):
        _apk(self.dir, "1.0.8")
        dados = publicar.montar_manifesto(self.dir, "1.0.8", {"1.0.8": 89}, {})
        self.assertEqual(dados["minima"], 0)
        self.assertEqual(dados["mensagem"], "")

    def test_exige_o_apk_da_versao_publicada(self):
        _apk(self.dir, "1.0.7")
        with self.assertRaises(SystemExit):
            publicar.montar_manifesto(self.dir, "1.0.8", {"1.0.8": 89}, {})


class MainTests(unittest.TestCase):
    def setUp(self):
        self.pasta = TemporaryDirectory()
        self.dir = Path(self.pasta.name)
        _apk(self.dir, "1.0.7")
        _apk(self.dir, "1.0.8")
        self.argv = sys.argv
        sys.argv = ["publicar.py", "--pasta", str(self.dir),
                    "--versao", "1.0.8", "--code", "89",
                    "--codes", "1.0.7=88", "--notas", "primeira nota"]

    def tearDown(self):
        sys.argv = self.argv
        self.pasta.cleanup()

    def rodar(self):
        with redirect_stdout(StringIO()):
            self.assertEqual(publicar.main(), 0)
        return json.loads((self.dir / "versoes.json").read_text(encoding="utf-8"))

    def test_minima_e_mensagem_chegam_ao_json(self):
        sys.argv += ["--minima-code", "89", "--mensagem-obrigatoria", "Atualize para continuar."]
        dados = self.rodar()
        self.assertEqual(dados["minima"], 89)
        self.assertEqual(dados["mensagem"], "Atualize para continuar.")
        self.assertEqual(dados["atual"], "1.0.8")
        self.assertEqual(dados["versoes"][-1]["code"], 89)
        self.assertEqual(dados["versoes"][-1]["notas"], ["primeira nota"])

    def test_sem_flags_zera_os_campos(self):
        dados = self.rodar()
        self.assertEqual(dados["minima"], 0)
        self.assertEqual(dados["mensagem"], "")

    def test_mantem_valores_do_manifesto_anterior(self):
        (self.dir / "versoes.json").write_text(json.dumps(
            {"atual": "1.0.7", "minima": 88, "mensagem": "texto antigo", "versoes": [
                {"versao": "1.0.7", "code": 88, "bytes": 1, "sha256": "a" * 64,
                 "url": "https://github.com/x/y/releases/download/v1.0.7/VYBE-1.0.7.apk",
                 "notas": []}]}), encoding="utf-8")
        dados = self.rodar()
        self.assertEqual(dados["minima"], 88)
        self.assertEqual(dados["mensagem"], "texto antigo")

    def test_recusa_minima_maior_que_o_code_publicado(self):
        sys.argv += ["--minima-code", "99"]
        with self.assertRaises(SystemExit):
            with redirect_stdout(StringIO()):
                publicar.main()


if __name__ == "__main__":
    unittest.main()

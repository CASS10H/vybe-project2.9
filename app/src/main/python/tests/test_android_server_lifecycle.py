"""Ciclo de vida do backend local iniciado pelo serviço Android."""
from __future__ import annotations

import asyncio
import os
import sys
from types import SimpleNamespace
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("BOT_DATA_DIR", tempfile.mkdtemp(prefix="vybe-android-lifecycle-"))

import bot  # noqa: E402
import app as bootstrap  # noqa: E402


class AndroidServerLifecycleTest(unittest.TestCase):
    def tearDown(self):
        # Não deixa uma thread de backend de teste sobreviver ao caso.
        bot.android_stop()
        bot._android_stopped.wait(timeout=3)
        thread = bot._android_thread
        if thread and thread.is_alive():
            thread.join(timeout=1)
        with bot._android_lock:
            bot._android_thread = None
            bot._android_server = None
            bot._android_stop_requested = False
            bot._android_stopped.set()

    def test_inicia_para_e_reinicia_sem_criar_servidores_duplicados(self):
        inicios = []
        primeiro_inicio = threading.Event()
        segundo_inicio = threading.Event()

        async def servidor_falso():
            inicios.append(time.monotonic())
            (primeiro_inicio if len(inicios) == 1 else segundo_inicio).set()
            while True:
                with bot._android_lock:
                    parar = bot._android_stop_requested
                if parar:
                    return
                await asyncio.sleep(0.01)

        with patch.object(bot, "main", servidor_falso), \
             patch.object(bot.atualizacoes, "limpar_antigos"):
            bot.android_start()
            self.assertTrue(primeiro_inicio.wait(2), "backend inicial não iniciou")

            # Uma segunda solicitação enquanto está ativo não pode duplicar a thread.
            bot.android_start()
            time.sleep(0.05)
            self.assertEqual(len(inicios), 1)

            self.assertTrue(bot.android_stop())
            self.assertTrue(bot._android_stopped.wait(2), "backend não encerrou")

            bot.android_start()
            self.assertTrue(segundo_inicio.wait(2), "backend não reiniciou")
            self.assertEqual(len(inicios), 2)

            self.assertTrue(bot.android_stop())
            self.assertTrue(bot._android_stopped.wait(2), "backend reiniciado não encerrou")

    def test_parada_antes_da_thread_entrar_no_main_nao_deixa_backend_aberto(self):
        iniciou_main = threading.Event()

        async def servidor_falso():
            iniciou_main.set()
            while True:
                with bot._android_lock:
                    parar = bot._android_stop_requested
                if parar:
                    return
                await asyncio.sleep(0.01)

        with patch.object(bot, "main", servidor_falso), \
             patch.object(bot.atualizacoes, "limpar_antigos"):
            bot.android_start()
            bot.android_stop()
            self.assertTrue(bot._android_stopped.wait(2), "thread não sinalizou encerramento")
            # Se a thread já havia entrado no main, ela recebeu o sinal e retornou.
            if iniciou_main.is_set():
                self.assertTrue(bot._android_stop_requested)

    def test_parada_sinaliza_instancia_uvicorn_ativa(self):
        servidor = SimpleNamespace(should_exit=False)
        with bot._android_lock:
            bot._android_server = servidor
            bot._android_thread = None
            bot._android_stop_requested = False
        self.assertFalse(bot.android_stop())
        self.assertTrue(servidor.should_exit)
        self.assertTrue(bot._android_stop_requested)

    def test_bootstrap_stop_nao_importa_backend_antes_da_hora(self):
        with patch.dict(sys.modules, {"bot": None}):
            self.assertFalse(bootstrap.stop())

    def test_bootstrap_stop_delega_para_modulo_ja_carregado(self):
        fake = SimpleNamespace(android_stop=lambda: True)
        with patch.dict(sys.modules, {"bot": fake}):
            self.assertTrue(bootstrap.stop())


if __name__ == "__main__":
    unittest.main()

"""Bootstrap Chaquopy: configura armazenamento gravável antes de importar o bot."""
import json
import os
from pathlib import Path


def _config_spotdl(data_dir):
    """Liga o serviço SpotDL lendo <data_dir>/spotdl.json quando o ambiente não define.

    Formato: {"url": "https://...", "token": "..."} (também aceita as chaves
    SPOTDL_SERVICE_URL/SPOTDL_SERVICE_TOKEN). Sem esse arquivo o app segue só com
    yt-dlp e Wikimedia Commons.
    """
    if os.environ.get("SPOTDL_SERVICE_URL") and os.environ.get("SPOTDL_SERVICE_TOKEN"):
        return
    try:
        dados = json.loads((Path(data_dir) / "spotdl.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(dados, dict):
        return
    url = str(dados.get("url") or dados.get("SPOTDL_SERVICE_URL") or "").strip()
    token = str(dados.get("token") or dados.get("SPOTDL_SERVICE_TOKEN") or "").strip()
    if url and token:
        os.environ["SPOTDL_SERVICE_URL"] = url
        os.environ["SPOTDL_SERVICE_TOKEN"] = token


def start(data_dir, porta=8000):
    os.environ["BOT_DATA_DIR"] = str(data_dir)
    os.environ["HOST"] = "127.0.0.1"
    os.environ["PORT"] = str(int(porta))
    os.environ["BOT_LOCAL_ANDROID"] = "1"
    # Streaming é o padrão: o áudio passa direto, sem salvar nada. Download só pelo botão manual.
    os.environ.setdefault("BOT_STREAMING", "1")
    os.environ["BOT_CONVITE"] = "HENRI"
    os.environ["BOT_MAX_USUARIOS"] = "20"
    # Cache de músicas menor no celular (padrão do bot é 10 GB); pode ser sobrescrito.
    os.environ.setdefault("BOT_MAX_GB", "2")
    _config_spotdl(data_dir)
    import bot
    bot.android_start()


def stop():
    """Pede o encerramento do backend, sem importar bot antes da inicialização."""
    import sys
    modulo = sys.modules.get("bot")
    if modulo is None:
        return False
    return modulo.android_stop()

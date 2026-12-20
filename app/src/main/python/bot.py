"""
Bot de músicas para live do TikTok - versão MULTIUSUÁRIO (v3)
- Cada usuário tem conta própria, sua live do TikTok, fila, biblioteca e configurações.
- Os arquivos de áudio ficam em cache compartilhado (uma música baixada serve a todos).
- O som toca no navegador de cada usuário (painel aberto no aparelho ligado à caixa de som).

Variáveis de ambiente (todas opcionais, exceto trocar o convite):
  BOT_CONVITE       código exigido para criar conta   (padrão: troque-este-codigo)
  BOT_MAX_USUARIOS  limite de contas                  (padrão: 20)
  BOT_MAX_GB        limite de disco do cache          (padrão: 10)
  BOT_YT_COOKIES    caminho de um cookies.txt do YouTube (ajuda quando o servidor é bloqueado)
  BOT_STREAMING     padrão 1 = não salva NENHUM arquivo: o áudio passa direto pelo servidor até o painel
                    (0 = modo antigo, que baixa e guarda cada música no cache)
  BOT_SO_BIBLIOTECA 1 = não baixa nada novo: só toca o que já está salvo (busca também só na biblioteca)
  HOST / PORT       endereço e porta                  (padrão: 0.0.0.0 / 8000)
"""
import asyncio
import base64
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import io
import json
import os
import re
import random
import secrets
import sqlite3
import threading
import traceback
import time
import unicodedata
import uuid
from collections import deque
from pathlib import Path

import httpx
import uvicorn
import atualizacoes
import cofre
import perfil
import migracoes
import recomendador
import social
from conta_supabase import Conta, ContaError, eh_admin
from downloads import GerenciadorDownloads
from spotdl_bridge import SpotDLBridge, SpotDLIndisponivel, SpotDLProvider
from audio_providers import WikimediaCommonsProvider, ProviderError
from catalogo import (ErroCatalogo, albuns_do_artista as catalogo_albuns,
                      artistas_relacionados as catalogo_relacionados,
                      buscar as catalogo_buscar, detalhe as catalogo_detalhe,
                      faixas_do_album as catalogo_faixas_album,
                      faixas_do_artista as catalogo_faixas_artista,
                      faixas_por_genero as catalogo_faixas_genero,
                      generos as catalogo_generos,
                      generos_do_artista as catalogo_generos_artista)
import spotify_lookup
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
# TikTokLive é opcional para o servidor local/UI. Uma falha de importação
# não deve impedir o FastAPI, player, biblioteca e downloads de iniciarem.
try:
    from TikTokLive import TikTokLiveClient
    from TikTokLive.events import (CommentEvent, ConnectEvent, DisconnectEvent,
                                   FollowEvent, GiftEvent, JoinEvent)
    TIKTOK_IMPORT_ERROR = None
except Exception as _tiktok_import_exc:
    TikTokLiveClient = None
    CommentEvent = ConnectEvent = DisconnectEvent = None
    FollowEvent = GiftEvent = JoinEvent = None
    TIKTOK_IMPORT_ERROR = f"{type(_tiktok_import_exc).__name__}: {_tiktok_import_exc}"
    print(f"[VYBE] TikTokLive indisponível; funções locais continuarão: {TIKTOK_IMPORT_ERROR}")

HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8000"))
CONVITE = os.getenv("BOT_CONVITE", "HENRI")
MAX_USUARIOS = int(os.getenv("BOT_MAX_USUARIOS", "20"))
MAX_GB = float(os.getenv("BOT_MAX_GB", "10"))
YT_COOKIES = os.getenv("BOT_YT_COOKIES", "")
SO_BIBLIOTECA = os.getenv("BOT_SO_BIBLIOTECA", "") == "1"
STREAMING = os.getenv("BOT_STREAMING", "1") != "0"   # streaming é o padrão; BOT_STREAMING=0 volta ao cache antigo
SPOTDL = SpotDLBridge()  # serviço auxiliar de identificação e download (manual e automático)
SPOTDL_PROVIDER = SpotDLProvider(SPOTDL)
DOWNLOADS_SIMULTANEOS = 2

# Autoplay como rádio: mantém esta folga na fila para não haver silêncio entre faixas.
AUTOPLAY_FOLGA = 3

CFG_PADRAO = {"max_duracao": 600, "max_por_pessoa": 3, "votos_pular": 3,
              "bloqueadas": [], "mods": [], "autoplay": True, "volume": 80,
              "banidos": [], "cooldown_pedido": 10, "prioridade_presente": True}


# Transporte entre aparelhos da mesma conta: vai dentro de `user_settings.settings`,
# então nenhuma tabela nova é necessária e o RLS continua valendo.
FILA_CHAVE = "fila_dispositivos"
REMOTO_CHAVE = "comando_remoto"
FILA_SYNC_MAX = 100
COMANDOS_REMOTOS = ("play", "pause", "pular", "anterior", "volume")


def _lista_tids(valores):
    """Normaliza uma lista de @usuários para comparação (sem @ e em minúsculas)."""
    return [str(v or "").strip().lower().lstrip("@") for v in (valores or []) if str(v or "").strip()]


BASE = Path(os.getenv("BOT_DATA_DIR", str(Path(__file__).parent)))
CONTA = Conta(BASE / "conta.json")
COMMONS = WikimediaCommonsProvider()
MUSIC_DIR = BASE / "musicas"
APP_DOWNLOADS_DIR = BASE / "downloads"
APP_DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
HTML_PATH = BASE / "painel.html"
CHAT_PATH = BASE / "chat.html"
OVERLAY_PATH = BASE / "overlay.html"
UNIFICADO_PATH = BASE / "overlay-unificado.html"
MUSICAS_PATH = BASE / "overlay-musicas.html"
MIMES = {".m4a": "audio/mp4", ".mp4": "audio/mp4", ".webm": "audio/webm",
         ".opus": "audio/ogg", ".ogg": "audio/ogg", ".oga": "audio/ogg",
         ".mp3": "audio/mpeg", ".flac": "audio/flac", ".wav": "audio/wav",
         ".aac": "audio/aac"}


def download_local(vid):
    """Retorna (arquivo, iv) do download salvo pelo app; `iv` é None quando não há cifra."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", str(vid or "")):
        return None
    meta = APP_DOWNLOADS_DIR / f"{vid}.json"
    try:
        d = json.loads(meta.read_text(encoding="utf-8"))
        nome = str(d.get("arquivo") or "")
        # basename impede que metadados corrompidos escapem da pasta privada.
        if not nome or Path(nome).name != nome:
            return None
        audio = APP_DOWNLOADS_DIR / nome
        if not audio.is_file() or audio.stat().st_size <= 0:
            return None
        iv = str(d.get("iv") or "") if d.get("cifrado") == cofre.MARCA else ""
        return audio, (iv or None)
    except Exception:
        return None


def arquivo_baixado_app(vid):
    """Retorna o áudio salvo pelo aplicativo, sem depender da internet."""
    item = download_local(vid)
    return item[0] if item else None


_BAIXADOS = {"quando": 0.0, "vids": frozenset()}
BAIXADOS_TTL = 5.0


def vids_baixados(recarregar=False):
    """Ids com download íntegro, em cache curto: o painel pergunta isso a cada segundo."""
    agora = time.time()
    if not recarregar and agora - _BAIXADOS["quando"] < BAIXADOS_TTL:
        return _BAIXADOS["vids"]
    vids = {meta.stem for meta in APP_DOWNLOADS_DIR.glob("*.json")
            if download_local(meta.stem)}
    _BAIXADOS.update(quando=agora, vids=frozenset(vids))
    return _BAIXADOS["vids"]


BACKUPS_DIR = BASE / "backups"
BACKUP_VERSAO = 1
BACKUP_NOME_RE = re.compile(r"^vybe-[0-9T:-]{15,25}\.json$")


def _faixa_resumida(linha):
    return {"vid": str(linha["vid"]), "titulo": str(linha["titulo"] or ""),
            "artista": str(linha["artista"] or ""), "duracao": int(linha["duracao"] or 0)}


def montar_backup(uid):
    """Fotografia da coleção do usuário: playlists, favoritas e histórico de escuta."""
    playlists = []
    for pl in db.execute("SELECT id,nome,descricao,cover_url FROM playlists_local "
                         "WHERE uid=? ORDER BY nome", (uid,)).fetchall():
        faixas = db.execute(
            "SELECT vid,titulo,artista,album,duracao,artwork_url,source_url,position "
            "FROM playlist_tracks_local WHERE playlist_id=? AND uid=? ORDER BY position",
            (pl["id"], uid)).fetchall()
        playlists.append({"id": pl["id"], "nome": pl["nome"], "descricao": pl["descricao"] or "",
                          "cover_url": pl["cover_url"] or "",
                          "faixas": [{**_faixa_resumida(f), "album": f["album"] or "",
                                      "artwork_url": f["artwork_url"] or "",
                                      "source_url": f["source_url"] or "",
                                      "position": int(f["position"] or 0)} for f in faixas]})
    favoritas = [_faixa_resumida(r) for r in db.execute(
        "SELECT f.id vid,f.titulo,f.artista,f.duracao FROM biblioteca b JOIN faixas f ON f.id=b.vid "
        "WHERE b.uid=? AND b.favorita=1 ORDER BY f.titulo", (uid,)).fetchall()]
    historico = [{**_faixa_resumida(r), "tocadas": int(r["tocadas"] or 0),
                  "ultima": float(r["ultima"] or 0)} for r in db.execute(
        "SELECT f.id vid,f.titulo,f.artista,f.duracao,b.tocadas,b.ultima FROM biblioteca b "
        "JOIN faixas f ON f.id=b.vid WHERE b.uid=? AND b.tocadas>0 ORDER BY b.ultima DESC", (uid,)).fetchall()]
    try:
        prefs = recomendador.preferencias(db, uid)
        banidos = sorted(recomendador.artistas_banidos(db, uid))
    except sqlite3.Error:
        prefs, banidos = {}, []
    return {"app": "VYBE", "versao_backup": BACKUP_VERSAO, "exportado_em": utc_iso(),
            "playlists": playlists, "favoritas": favoritas, "historico": historico,
            "recomendacoes": {"preferencias": prefs, "banidos": banidos}}


def pasta_backups(uid):
    """Cada conta guarda os próprios snapshots; nenhuma lista a coleção da outra."""
    return BACKUPS_DIR / str(int(uid))


def gravar_backup(uid):
    dados = montar_backup(uid)
    pasta = pasta_backups(uid)
    pasta.mkdir(parents=True, exist_ok=True)
    nome = "vybe-" + time.strftime("%Y-%m-%dT%H-%M-%S") + ".json"
    destino = pasta / nome
    destino.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"nome": nome, "bytes": destino.stat().st_size, "criado_em": dados["exportado_em"],
            "resumo": {"playlists": len(dados["playlists"]),
                       "faixas": sum(len(p["faixas"]) for p in dados["playlists"]),
                       "favoritas": len(dados["favoritas"]),
                       "historico": len(dados["historico"])}}


def listar_backups(uid):
    pasta = pasta_backups(uid)
    if not pasta.is_dir():
        return []
    itens = []
    for arquivo in pasta.glob("*.json"):
        try:
            itens.append({"nome": arquivo.name, "bytes": arquivo.stat().st_size,
                          "modificado": arquivo.stat().st_mtime})
        except OSError:
            continue
    return sorted(itens, key=lambda x: -x["modificado"])


def _faixa_do_backup(linha):
    vid = str((linha or {}).get("vid") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", vid):
        return None
    try:
        duracao = max(0, int(linha.get("duracao") or 0))
    except (TypeError, ValueError):
        duracao = 0
    return {"vid": vid, "titulo": str(linha.get("titulo") or vid)[:200],
            "artista": str(linha.get("artista") or "")[:200], "duracao": duracao}


def _garantir_faixa(faixa):
    db.execute("INSERT OR IGNORE INTO faixas(id,titulo,artista,duracao,arquivo,tamanho,usada) "
               "VALUES(?,?,?,?,NULL,0,0)", (faixa["vid"], faixa["titulo"], faixa["artista"], faixa["duracao"]))


def restaurar_backup(uid, dados):
    """Mescla um backup na conta sem apagar nada: o que já existe é mantido como está."""
    if not isinstance(dados, dict) or dados.get("app") != "VYBE":
        raise ValueError("Este arquivo não é um backup do VYBE.")
    resumo = {"playlists": 0, "playlists_existentes": 0, "faixas": 0, "favoritas": 0,
              "historico": 0, "ignorados": 0}
    agora = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    for bruta in dados.get("playlists") or []:
        if not isinstance(bruta, dict):
            resumo["ignorados"] += 1
            continue
        nome = str(bruta.get("nome") or "").strip()[:80]
        if not nome:
            resumo["ignorados"] += 1
            continue
        pid = str(bruta.get("id") or "")
        existente = db.execute("SELECT id,uid FROM playlists_local WHERE id=?", (pid,)).fetchone() if pid else None
        if existente and existente["uid"] == uid:
            resumo["playlists_existentes"] += 1
        else:
            # Mesmo nome na conta = mesma playlist: restaurar duas vezes não duplica nada.
            mesma = db.execute("SELECT id FROM playlists_local WHERE uid=? AND lower(nome)=lower(?)",
                               (uid, nome)).fetchone()
            if mesma:
                pid = mesma["id"]
                resumo["playlists_existentes"] += 1
            else:
                # Id de outra conta não é reaproveitado, para não invadir a coleção alheia.
                pid = pid if (pid and not existente) else str(uuid.uuid4())
                db.execute("INSERT INTO playlists_local(id,uid,nome,descricao,cover_url,is_public,updated_at) "
                           "VALUES(?,?,?,?,?,0,?)", (pid, uid, nome, str(bruta.get("descricao") or "")[:300],
                                                     str(bruta.get("cover_url") or "")[:1000], agora))
                resumo["playlists"] += 1
        posicao = db.execute("SELECT COALESCE(MAX(position),-1)+1 FROM playlist_tracks_local "
                             "WHERE playlist_id=?", (pid,)).fetchone()[0]
        for linha in bruta.get("faixas") or []:
            faixa = _faixa_do_backup(linha)
            if not faixa:
                resumo["ignorados"] += 1
                continue
            if db.execute("SELECT 1 FROM playlist_tracks_local WHERE playlist_id=? AND uid=? AND vid=?",
                          (pid, uid, faixa["vid"])).fetchone():
                continue
            _garantir_faixa(faixa)
            db.execute("INSERT INTO playlist_tracks_local(id,playlist_id,uid,vid,titulo,artista,album,"
                       "duracao,artwork_url,source_url,position) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (str(uuid.uuid4()), pid, uid, faixa["vid"], faixa["titulo"], faixa["artista"],
                        str((linha or {}).get("album") or "")[:200], faixa["duracao"],
                        str((linha or {}).get("artwork_url") or "")[:1000],
                        str((linha or {}).get("source_url") or "")[:1000], posicao))
            posicao += 1
            resumo["faixas"] += 1
    for linha in dados.get("favoritas") or []:
        faixa = _faixa_do_backup(linha)
        if not faixa:
            resumo["ignorados"] += 1
            continue
        _garantir_faixa(faixa)
        db.execute("INSERT OR IGNORE INTO biblioteca(uid,vid,tocadas,ultima,favorita) VALUES(?,?,0,0,0)",
                   (uid, faixa["vid"]))
        db.execute("UPDATE biblioteca SET favorita=1 WHERE uid=? AND vid=?", (uid, faixa["vid"]))
        resumo["favoritas"] += 1
    for linha in dados.get("historico") or []:
        faixa = _faixa_do_backup(linha)
        if not faixa:
            resumo["ignorados"] += 1
            continue
        _garantir_faixa(faixa)
        try:
            tocadas = max(0, int((linha or {}).get("tocadas") or 0))
            ultima = max(0.0, float((linha or {}).get("ultima") or 0))
        except (TypeError, ValueError):
            tocadas, ultima = 0, 0.0
        atual = db.execute("SELECT tocadas,ultima FROM biblioteca WHERE uid=? AND vid=?",
                           (uid, faixa["vid"])).fetchone()
        if atual:
            # Nunca diminui o que a conta já tinha ouvido.
            db.execute("UPDATE biblioteca SET tocadas=?, ultima=? WHERE uid=? AND vid=?",
                       (max(int(atual["tocadas"] or 0), tocadas), max(float(atual["ultima"] or 0), ultima),
                        uid, faixa["vid"]))
        else:
            db.execute("INSERT INTO biblioteca(uid,vid,tocadas,ultima,favorita) VALUES(?,?,?,?,0)",
                       (uid, faixa["vid"], tocadas, ultima))
        resumo["historico"] += 1
    reco = dados.get("recomendacoes") if isinstance(dados.get("recomendacoes"), dict) else {}
    prefs = reco.get("preferencias") if isinstance(reco.get("preferencias"), dict) else {}
    dados_prefs = {k: v for k, v in prefs.items() if k in recomendador.PREFERENCIAS_PADRAO}
    if dados_prefs:
        try:
            recomendador.salvar_preferencias(db, uid, dados_prefs)
            resumo["preferencias"] = len(dados_prefs)
        except (ValueError, sqlite3.Error):
            resumo["ignorados"] += 1
    for artista in reco.get("banidos") or []:
        if recomendador.banir_artista(db, uid, str(artista)):
            resumo["banidos"] = resumo.get("banidos", 0) + 1
    db.commit()
    return resumo


PROVEDORES_ROTULO = {"spotdl": "SpotDL", "wikimedia commons": "Wikimedia Commons",
                     "provedor_autorizado": "Provedor licenciado", "local": "Importadas"}


def _rotulo_provedor(chave):
    chave = str(chave or "").strip()
    return PROVEDORES_ROTULO.get(chave.lower(), chave[:40] or "Outros")


def downloads_do_aparelho():
    """Downloads salvos neste aparelho, na forma (vid, metadados, áudio).

    A pasta é do aparelho, não da conta: o áudio continua tocando sem a sessão que o baixou
    (é isso que o modo offline usa), então a lista precisa mostrar o mesmo que
    `varre_downloads()` conta como íntegro. A marca `<id>.uid` só serve para apagar os dados
    de uma conta específica.
    """
    for meta in sorted(APP_DOWNLOADS_DIR.glob("*.json")):
        vid = meta.stem
        item = download_local(vid)
        if not item:
            continue
        try:
            d = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        yield vid, d, item[0]


def resumo_espaco():
    """Quanto do armazenamento cada provedor e cada artista ocupam, e os maiores arquivos."""
    total = 0
    por_provedor, por_artista, maiores = {}, {}, []
    for vid, d, audio in downloads_do_aparelho():
        tamanho = audio.stat().st_size
        total += tamanho
        chave = str(d.get("provedor") or "").strip().lower()
        registro = por_provedor.setdefault(chave, {"provedor": chave, "rotulo": _rotulo_provedor(chave),
                                                   "bytes": 0, "faixas": 0})
        registro["bytes"] += tamanho
        registro["faixas"] += 1
        artista = str(d.get("artista") or "").strip() or "Sem artista"
        registro_artista = por_artista.setdefault(artista, {"artista": artista, "bytes": 0, "faixas": 0})
        registro_artista["bytes"] += tamanho
        registro_artista["faixas"] += 1
        maiores.append({"id": vid, "titulo": str(d.get("titulo") or vid)[:200],
                        "artista": artista[:120], "bytes": tamanho,
                        "provedor": registro["rotulo"]})
    return {"ok": True, "total_bytes": total, "faixas": sum(x["faixas"] for x in por_provedor.values()),
            "por_provedor": sorted(por_provedor.values(), key=lambda x: -x["bytes"]),
            "por_artista": sorted(por_artista.values(), key=lambda x: -x["bytes"])[:8],
            "maiores": sorted(maiores, key=lambda x: -x["bytes"])[:10]}


def registrar_escuta(uid, vid, segundos):
    """Guarda o tempo realmente ouvido de uma faixa; some depois de um ano."""
    segundos = int(segundos or 0)
    if segundos <= 0:
        return
    db.execute("INSERT INTO escuta(uid,vid,quando,segundos) VALUES(?,?,?,?)",
               (uid, str(vid), time.time(), segundos))
    db.execute("DELETE FROM escuta WHERE uid=? AND quando<?", (uid, time.time() - 400 * 86400))
    db.commit()


def escuta_por_dia(uid, dias=7):
    """Minutos ouvidos em cada um dos últimos `dias` dias, do mais antigo para hoje."""
    hoje = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    baldes = []
    total = 0
    for i in range(dias - 1, -1, -1):
        inicio = hoje - timedelta(days=i)
        fim = inicio + timedelta(days=1)
        linha = db.execute("SELECT COALESCE(SUM(segundos),0) s, COUNT(DISTINCT vid) n FROM escuta "
                           "WHERE uid=? AND quando>=? AND quando<?",
                           (uid, inicio.timestamp(), fim.timestamp())).fetchone()
        segundos = int(linha["s"] or 0)
        total += segundos
        baldes.append({"data": inicio.strftime("%Y-%m-%d"),
                       "rotulo": ("hoje" if i == 0 else "ontem" if i == 1
                                  else inicio.strftime("%d/%m")),
                       "segundos": segundos, "faixas": int(linha["n"] or 0)})
    inicio_janela = hoje - timedelta(days=dias - 1)
    faixas = int(db.execute("SELECT COUNT(DISTINCT vid) n FROM escuta WHERE uid=? AND quando>=?",
                            (uid, inicio_janela.timestamp())).fetchone()["n"] or 0)
    return {"ok": True, "dias": baldes, "total_segundos": total, "total_faixas": faixas,
            "media_segundos": int(total / dias) if dias else 0}


def varre_downloads():
    """Separa o que está íntegro do que sobrou de transferências interrompidas.

    O Android grava `<id>-<nome>.<exto>` e publica o `<id>.json` no fim; sobra de
    download cancelado fica como `.part`, áudio sem `.json` ou `.json` sem áudio.
    """
    integros, problemas = [], {"sem_audio": [], "sem_metadado": [], "parcial": [],
                               "uid_orfao": []}
    com_metadado = set()
    for meta in sorted(APP_DOWNLOADS_DIR.glob("*.json")):
        vid = meta.stem
        com_metadado.add(vid)
        if download_local(vid):
            integros.append(vid)
        else:
            problemas["sem_audio"].append(vid)
    for arquivo in sorted(APP_DOWNLOADS_DIR.iterdir()):
        if not arquivo.is_file():
            continue
        nome, sufixo = arquivo.name, arquivo.suffix.lower()
        if sufixo == ".json":
            continue
        if sufixo == ".uid":
            if nome[:-4] not in com_metadado:
                problemas["uid_orfao"].append(nome[:-4])
            continue
        if sufixo == ".part":
            problemas["parcial"].append(nome)
            continue
        if nome.split("-", 1)[0] not in com_metadado:
            problemas["sem_metadado"].append(nome)
    return integros, problemas

# ---------------- banco de dados ----------------
class _ConexaoTravada(sqlite3.Connection):
    """Serializa a conexão única: rotas, threads de sessão e o atualizador a compartilham."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._trava = threading.RLock()

    def execute(self, *args, **kwargs):
        with self._trava:
            return super().execute(*args, **kwargs)

    def executemany(self, *args, **kwargs):
        with self._trava:
            return super().executemany(*args, **kwargs)

    def executescript(self, *args, **kwargs):
        with self._trava:
            return super().executescript(*args, **kwargs)

    def commit(self):
        with self._trava:
            return super().commit()


db = sqlite3.connect(BASE / "dados.db", check_same_thread=False, factory=_ConexaoTravada)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS usuarios(
  id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT UNIQUE, senha TEXT, sal TEXT,
  tiktok TEXT DEFAULT '', cfg TEXT, overlay TEXT, criado REAL);
CREATE TABLE IF NOT EXISTS sessoes(token TEXT PRIMARY KEY, uid INTEGER, criada REAL);
CREATE TABLE IF NOT EXISTS faixas(
  id TEXT PRIMARY KEY, titulo TEXT, artista TEXT, duracao INTEGER,
  arquivo TEXT, tamanho INTEGER DEFAULT 0, usada REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS biblioteca(
  uid INTEGER, vid TEXT, tocadas INTEGER DEFAULT 0, ultima REAL DEFAULT 0,
  favorita INTEGER DEFAULT 0, PRIMARY KEY(uid, vid));
CREATE TABLE IF NOT EXISTS playlists_local(
  id TEXT PRIMARY KEY, uid INTEGER NOT NULL, nome TEXT NOT NULL, descricao TEXT DEFAULT '',
  cover_url TEXT DEFAULT '', is_public INTEGER DEFAULT 0, updated_at TEXT);
CREATE TABLE IF NOT EXISTS playlist_tracks_local(
  id TEXT PRIMARY KEY, playlist_id TEXT NOT NULL, uid INTEGER NOT NULL, vid TEXT NOT NULL,
  titulo TEXT NOT NULL, artista TEXT DEFAULT '', album TEXT DEFAULT '', duracao INTEGER DEFAULT 0,
  artwork_url TEXT DEFAULT '', source_url TEXT DEFAULT '', position INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS sync_meta(chave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE IF NOT EXISTS favorite_changes(uid INTEGER NOT NULL, vid TEXT NOT NULL, is_favorite INTEGER NOT NULL, PRIMARY KEY(uid,vid));
CREATE TABLE IF NOT EXISTS playlist_deletions(uid INTEGER NOT NULL, playlist_id TEXT NOT NULL, PRIMARY KEY(uid,playlist_id));
CREATE TABLE IF NOT EXISTS playlist_track_deletions(uid INTEGER NOT NULL, track_id TEXT NOT NULL, PRIMARY KEY(uid,track_id));
""")
db.commit()


def _migrar():
    """Migrações numeradas (`migracoes.py`): preservam todos os dados existentes."""
    migracoes.aplicar(db, extra=recomendador.garantir_schema)


_migrar()

# ---------------- configuração do overlay unificado (salva por usuário) ----------------
OV_PADRAO = {"cor1": "#fe2c55", "cor2": "#25f4ee", "max": 4, "capas": True, "avatares": True,
             "pedido": True, "tempo": True, "escala": 100, "posicao": "ie", "margem": 36,
             "vel": 100, "espaco": 8, "estilo": "vidro", "auto_ocultar": 0}
OV_ENUMS = {"posicao": ("se", "sd", "ie", "id", "c"), "estilo": ("vidro", "solido", "minimo")}
OV_NUMS = {"max": (1, 8), "escala": (50, 150), "margem": (0, 200), "vel": (50, 200),
           "espaco": (0, 24), "auto_ocultar": (0, 3600)}


def limpar_ov(d, base):
    """Valida a configuração recebida; valores inválidos mantêm o que já existia."""
    out = dict(base)
    if not isinstance(d, dict):
        return out
    for k in ("cor1", "cor2"):
        v = d.get(k)
        if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            out[k] = v.lower()
    for k, (lo, hi) in OV_NUMS.items():
        try:
            out[k] = max(lo, min(hi, int(d[k])))
        except (KeyError, TypeError, ValueError):
            pass
    for k in ("capas", "avatares", "pedido", "tempo"):
        if isinstance(d.get(k), bool):
            out[k] = d[k]
    for k, ok in OV_ENUMS.items():
        if d.get(k) in ok:
            out[k] = d[k]
    return out


# ---------------- configuração do overlay de músicas (estilo lista, salva por usuário) ----------------
OVM_PADRAO = {
    "capa": 72, "espaco": 14, "tam_titulo": 22, "tam_info": 15, "raio": 10, "fonte": "sistema", "sombra": True,
    "cor_titulo": "#ffffff", "cor_artista": "#cfd2dc", "cor_pedido": "#25f4ee", "cor_tempo": "#ffd166",
    "posicao": "se", "pos_x": 3, "pos_y": 5, "margem": 32,
    "m_capas": True, "m_artistas": True, "m_pedido": True, "m_tempo": True, "m_inicio": True,
    "m_barra": True, "m_eq": True, "max": 5,
    "anim": True, "vel": 100, "t_entrada": 500, "t_saida": 350}
OVM_ENUMS = {"posicao": ("se", "sd", "ie", "id", "c", "pers"),
             "fonte": ("sistema", "arial", "verdana", "tahoma", "trebuchet", "georgia", "courier", "impact")}
OVM_NUMS = {"capa": (40, 160), "espaco": (0, 48), "tam_titulo": (12, 44), "tam_info": (10, 30), "raio": (0, 50),
            "pos_x": (0, 100), "pos_y": (0, 100), "margem": (0, 200), "max": (1, 10),
            "vel": (50, 200), "t_entrada": (100, 2000), "t_saida": (100, 2000)}
OVM_CORES = ("cor_titulo", "cor_artista", "cor_pedido", "cor_tempo")
OVM_BOOLS = ("sombra", "m_capas", "m_artistas", "m_pedido", "m_tempo", "m_inicio", "m_barra", "m_eq", "anim")


def limpar_ovm(d, base):
    """Valida a configuração do overlay de músicas; valores inválidos mantêm o que já existia."""
    out = dict(base)
    if not isinstance(d, dict):
        return out
    for k in OVM_CORES:
        v = d.get(k)
        if isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            out[k] = v.lower()
    for k, (lo, hi) in OVM_NUMS.items():
        try:
            out[k] = max(lo, min(hi, int(float(d[k]))))
        except (KeyError, TypeError, ValueError):
            pass
    for k in OVM_BOOLS:
        if isinstance(d.get(k), bool):
            out[k] = d[k]
    for k, ok in OVM_ENUMS.items():
        if d.get(k) in ok:
            out[k] = d[k]
    return out


def solicitante_de(x):
    """Nome de quem pediu, vindo dos dados reais do pedido. Nunca inventa: sem nome => 'Desconhecido'."""
    por = str(x.get("por") or "").strip()
    if por == "painel":
        return "Administrador"
    if por == "autoplay":
        return "Autoplay"
    return por or "Desconhecido"


def avatar_de(user):
    """Primeira URL https de avatar do usuário do TikTok (tolerante a versões da lib)."""
    for attr in ("avatar_thumb", "avatar_medium", "avatar_large"):
        img = getattr(user, attr, None)
        for campo in ("urls", "url_list", "m_urls"):
            for u in (getattr(img, campo, None) or []) if img else []:
                if isinstance(u, str) and u.startswith("https://") and len(u) < 600:
                    return u
    return ""


def origem_de(por):
    return "auto" if por == "autoplay" else "admin" if por == "painel" else ("chat" if por else "")


sem_download = asyncio.Semaphore(DOWNLOADS_SIMULTANEOS)
baixando: dict = {}
_tarefas: set = set()
SESSOES: dict = {}
# Pedidos de exclusão de conta: uid -> (código de 6 dígitos, quando expira).
EXCLUSOES: dict = {}


def bg(coro):
    t = asyncio.create_task(coro)
    _tarefas.add(t)
    t.add_done_callback(_tarefas.discard)
    return t


# ---------------- busca e download (compartilhados) ----------------
def _opts_base():
    o = {"quiet": True, "no_warnings": True, "noplaylist": True}
    if YT_COOKIES and Path(YT_COOKIES).exists():
        o["cookiefile"] = YT_COOKIES
    return o


# Downloads MANUAIS (só quando o usuário clica): pasta temporária, apagada após a entrega.
def _youtube_dl_class():
    # Importação tardia: o player, a interface e a API local devem iniciar
    # mesmo quando a dependência de download está ausente/incompatível.
    import yt_dlp
    return yt_dlp.YoutubeDL


class _LazyYoutubeDL:
    def __new__(cls, *args, **kwargs):
        return _youtube_dl_class()(*args, **kwargs)


GER_DL = GerenciadorDownloads(BASE / "tmp_downloads", _LazyYoutubeDL, _opts_base,
                              providers={"commons": COMMONS, "spotdl": SPOTDL_PROVIDER})


def _buscar_sync(query, n):
    opts = {**_opts_base(), "extract_flat": True, "skip_download": True}
    with _youtube_dl_class()(opts) as y:
        if re.match(r"https?://", query):
            entries = [y.extract_info(query, download=False)]
        else:
            entries = (y.extract_info(f"ytsearch{n}:{query}", download=False).get("entries") or [])
    out = []
    for e in entries:
        if e and e.get("id"):
            out.append({"id": e["id"], "titulo": e.get("title") or "Sem título",
                        "artista": e.get("channel") or e.get("uploader") or "",
                        "duracao": int(e.get("duration") or 0)})
    return out


async def buscar(query, n=1):
    return await asyncio.to_thread(_buscar_sync, query, n)


def buscar_local(q, n=1):
    """Busca só nas músicas já salvas (modo sem downloads)."""
    termos = [t for t in q.split() if t][:6]
    if not termos:
        return []
    sql = "SELECT id,titulo,artista,duracao FROM faixas WHERE arquivo IS NOT NULL"
    args = []
    for t in termos:
        sql += " AND (titulo LIKE ? OR artista LIKE ?)"
        args += [f"%{t}%", f"%{t}%"]
    return [dict(r) for r in db.execute(sql + " ORDER BY usada DESC LIMIT ?", args + [n]).fetchall()]


async def buscar_auto(q, n=1):
    return buscar_local(q, n) if SO_BIBLIOTECA else await buscar(q, n)


# ---- modo streaming: nada é salvo em disco ----
_urls: dict = {}
# Faixas com aquecimento em andamento: evita duas resoluções do yt-dlp para a mesma música.
_AQUECENDO: set = set()


MIMES_STREAM = {"m4a": "audio/mp4", "mp4": "audio/mp4", "webm": "audio/webm",
                "mp3": "audio/mpeg", "ogg": "audio/ogg", "oga": "audio/ogg",
                "opus": "audio/ogg", "flac": "audio/flac", "wav": "audio/wav",
                "aac": "audio/aac", "m3u8": "application/vnd.apple.mpegurl"}


def _resolver_sync(vid):
    # Prefere stream progressivo: o /audio/ proxia os bytes, então um manifesto HLS
    # traria segmentos com URLs do CDN do YouTube, que não existem no servidor local.
    opts = {**_opts_base(),
            "format": "bestaudio[protocol^=http][ext=m4a]/bestaudio[protocol^=http]/bestaudio[ext=m4a]/bestaudio/best"}
    with _youtube_dl_class()(opts) as y:
        info = y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    return info["url"], info.get("http_headers") or {}, _mime_do_info(info)


def _mime_do_info(info):
    """Tipo do áudio resolvido, para o player nativo não precisar sondar o /audio/."""
    ext = str(info.get("ext") or "").lower()
    if ext in MIMES_STREAM:
        return MIMES_STREAM[ext]
    acodec = str(info.get("acodec") or "").lower()
    for chave, mime in (("mp4a", "audio/mp4"), ("opus", "audio/ogg"),
                        ("vorbis", "audio/ogg"), ("mp3", "audio/mpeg")):
        if chave in acodec:
            return mime
    return ""


def mime_resolvido(vid):
    """Tipo já conhecido da faixa (vazio se ela ainda não foi resolvida)."""
    c = _urls.get(vid)
    return (c[3] if c else "") or ""


async def resolver(vid):
    c = _urls.get(vid)
    if c and c[2] > time.time():
        return c[0], c[1]
    url, h, mime = await asyncio.to_thread(_resolver_sync, vid)
    if len(_urls) > 200:   # descarta links expirados para não crescer sem limite
        for k in [k for k, v in _urls.items() if v[2] <= time.time()]:
            _urls.pop(k, None)
    _urls[vid] = (url, h, time.time() + 3000, mime)
    return url, h


def salvar_meta(f):
    """Guarda só título/artista/duração (sem arquivo) para a biblioteca."""
    db.execute(
        """INSERT INTO faixas(id,titulo,artista,duracao,arquivo,tamanho,usada) VALUES(?,?,?,?,'',0,?)
           ON CONFLICT(id) DO UPDATE SET titulo=excluded.titulo, artista=excluded.artista,
             duracao=excluded.duracao""",
        (f["id"], f["titulo"], f["artista"], f["duracao"], time.time()))
    db.commit()


def _baixar_sync(vid):
    opts = {**_opts_base(), "format": "bestaudio[ext=m4a]/bestaudio/best",
            "outtmpl": str(MUSIC_DIR / "%(id)s.%(ext)s")}
    with _youtube_dl_class()(opts) as y:
        info = y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=True)
        reqs = info.get("requested_downloads") or [{}]
        arquivo = reqs[0].get("filepath") or y.prepare_filename(info)
    return info, arquivo


async def _baixar(vid):
    async with sem_download:
        info, arquivo = await asyncio.to_thread(_baixar_sync, vid)
    db.execute(
        """INSERT INTO faixas(id,titulo,artista,duracao,arquivo,tamanho,usada)
           VALUES(?,?,?,?,?,?,?)
           ON CONFLICT(id) DO UPDATE SET titulo=excluded.titulo, artista=excluded.artista,
             duracao=excluded.duracao, arquivo=excluded.arquivo, tamanho=excluded.tamanho""",
        (vid, info.get("title") or "Sem título", info.get("uploader") or "",
         int(info.get("duration") or 0), arquivo,
         os.path.getsize(arquivo) if os.path.exists(arquivo) else 0, time.time()))
    db.commit()
    limpar_disco()
    return arquivo


async def garantir_arquivo(vid):
    # Downloads internos têm prioridade; assim playlists baixadas tocam sem rede.
    local_app = arquivo_baixado_app(vid)
    if local_app:
        return str(local_app)
    if STREAMING:
        try:
            await resolver(vid)
            return "stream"
        except Exception as e:
            print(f"(stream {vid}) {str(e)[:200]}")
            return None
    r = db.execute("SELECT arquivo FROM faixas WHERE id=?", (vid,)).fetchone()
    if r and r["arquivo"] and Path(r["arquivo"]).exists():
        return r["arquivo"]
    if SO_BIBLIOTECA:
        return None
    t = baixando.get(vid)
    if not t:
        t = asyncio.create_task(_baixar(vid))
        baixando[vid] = t
        t.add_done_callback(lambda _, v=vid: baixando.pop(v, None))
    try:
        return await t
    except Exception as e:
        print(f"(download {vid}) {str(e)[:200]}")
        return None


def limpar_disco():
    """Apaga as músicas menos usadas quando o cache passa do limite."""
    limite = MAX_GB * 1024 ** 3
    total = db.execute("SELECT COALESCE(SUM(tamanho),0) FROM faixas").fetchone()[0]
    if total <= limite:
        return
    em_uso = {x["id"] for s in SESSOES.values() for x in s.fila + ([s.atual] if s.atual else [])}
    for r in db.execute("SELECT id,arquivo,tamanho FROM faixas ORDER BY usada ASC").fetchall():
        if total <= limite * 0.9:
            break
        if r["id"] in em_uso:
            continue
        try:
            Path(r["arquivo"]).unlink(missing_ok=True)
        except Exception:
            pass
        db.execute("DELETE FROM faixas WHERE id=?", (r["id"],))
        total -= r["tamanho"]
    db.commit()


# ---------------- sessão de cada usuário ----------------
class Sessao:
    def __init__(self, row):
        self.uid = row["id"]
        self.supabase_uid = row["supabase_uid"] if "supabase_uid" in row.keys() else None
        self.supabase_token = None
        self.supabase_expires_at = 0
        self.nome = row["nome"]
        self.tiktok = (row["tiktok"] or "").lstrip("@")
        self.overlay = row["overlay"]
        self.cfg = {**CFG_PADRAO, **json.loads(row["cfg"] or "{}")}
        try:
            self.ov = limpar_ov(json.loads(row["ovcfg"] or "{}"), OV_PADRAO)
        except Exception:
            self.ov = dict(OV_PADRAO)
        try:
            self.ovm = limpar_ovm(json.loads((row["ovmcfg"] if "ovmcfg" in row.keys() else None) or "{}"), OVM_PADRAO)
        except Exception:
            self.ovm = dict(OVM_PADRAO)
        self.fila = []
        self.atual = None
        self.tocando = False
        self.pausado = False
        self.volume = self.cfg["volume"]
        self.autoplay = self.cfg["autoplay"]
        self.offline_mode = False
        self.votos = set()
        self._ult_pedido = {}
        self.conectado = False
        self.seq = 0
        self.evt_fim = None
        self.acordar = asyncio.Event()
        self.log = deque(maxlen=60)
        self.eventos = deque(maxlen=300)   # chat, presentes, seguidores, entradas
        self.ev_id = 0
        self._ult_join = 0.0
        self.imp = {"rodando": False, "total": 0, "feitas": 0, "falhas": 0}
        self.t_player = None
        self.t_tiktok = None
        # posição da música (para o overlay): o painel informa; entre avisos o servidor estima
        self.pos, self.pos_t, self.pos_dur = 0.0, 0.0, 0
        self.historico = deque(maxlen=30)   # mais recente primeiro
        self.repeat_track = False
        self.repeat_playlist = False
        self.shuffle = False
        self.velocidade = 1.0
        self.soneca_ate = 0.0          # epoch em que a soneca pausa (0 = desligada)
        self.soneca_fim = False        # pausar ao terminar a faixa atual
        self.t_soneca = None
        self.pos_seq = 0               # seq que deve começar na posição `pos`
        self._retomar_pos = 0.0
        self._retomar_id = ""
        self._ultimo_salvar_player = 0.0
        self.playlist_repeat_tracks = []
        self.playlist_repeat_id = None
        self.active_playlist_id = None
        self._ciclo = []               # tocadas desta rodada: "repetir tudo" da fila
        self.nao_tocadas = []          # o que falhou ao tocar, para tentar de novo
        for r in db.execute(
                "SELECT f.id,f.titulo,f.artista,f.duracao,b.ultima FROM biblioteca b JOIN faixas f ON f.id=b.vid "
                "WHERE b.uid=? AND b.tocadas>0 ORDER BY b.ultima DESC LIMIT 30", (self.uid,)).fetchall():
            self.historico.append({"id": r["id"], "titulo": r["titulo"], "artista": r["artista"],
                                   "duracao": r["duracao"], "por": "", "quando": r["ultima"]})
        self.velocidade = max(0.5, min(2.0, float(self.cfg.get("velocidade") or 1.0)))
        self._carregar_player()

    # ---- util ----
    def say(self, msg):
        print(f"[{self.nome}] {msg}")
        self.log.appendleft(f"{time.strftime('%H:%M:%S')}  {msg}")

    def push(self, tipo, nome, txt="", qtd=0):
        self.ev_id += 1
        self.eventos.append({"id": self.ev_id, "t": tipo, "nome": str(nome)[:60],
                             "txt": str(txt)[:300], "qtd": qtd})

    def salvar(self):
        self.cfg["autoplay"] = self.autoplay
        self.cfg["volume"] = self.volume
        db.execute("UPDATE usuarios SET tiktok=?, cfg=? WHERE id=?",
                   (self.tiktok, json.dumps(self.cfg), self.uid))
        db.execute("INSERT INTO sync_meta(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                   ("settings_local_updated:" + str(self.supabase_uid or self.uid), utc_iso()))
        db.commit()

    def registrar_falha(self, item, motivo):
        """Guarda a faixa que não tocou em vez de deixá-la desaparecer da fila."""
        vid = item.get("id")
        self.nao_tocadas = [x for x in self.nao_tocadas if x["item"].get("id") != vid][-19:]
        self.nao_tocadas.append({"item": {**item, "motivo": motivo}, "motivo": motivo,
                                 "quando": time.time()})
        self.salvar_player(forcar=True)

    def _carregar_player(self):
        """Retoma fila e faixa em que o app foi fechado (1.9.1)."""
        try:
            r = db.execute("SELECT * FROM estado_player WHERE uid=?", (self.uid,)).fetchone()
        except sqlite3.Error:
            return
        if not r:
            return
        try:
            fila = json.loads(r["fila"] or "[]")
            atual = json.loads(r["atual"] or "null")
        except (TypeError, ValueError):
            return
        if isinstance(fila, list):
            self.fila = [dict(x) for x in fila if isinstance(x, dict) and x.get("id")]
        if not isinstance(atual, dict) or not atual.get("id"):
            return
        self._retomar_pos = max(0.0, float(r["pos"] or 0))
        duracao = int(atual.get("duracao") or 0)
        if duracao and self._retomar_pos >= duracao - 2:
            # A faixa já tinha acabado quando o app fechou: volta só a fila.
            self._retomar_pos = 0.0
            self.pausado = False
            return
        self._retomar_id = str(atual["id"])
        self.pausado = bool(r["pausado"]) or not bool(r["tocando"])
        self.fila.insert(0, dict(atual))
        self.say(f"↩️ Fila retomada: {atual.get('titulo', '?')} "
                 f"({len(self.fila)} na fila, {'pausado' if self.pausado else 'tocando'})")

    def salvar_player(self, forcar=False):
        """Grava fila e faixa atual no SQLite. Sem `forcar`, no máximo a cada 5 s."""
        agora = time.time()
        if not forcar and agora - self._ultimo_salvar_player < 5:
            return
        self._ultimo_salvar_player = agora
        try:
            db.execute(
                "INSERT INTO estado_player(uid, atual, fila, pos, tocando, pausado, velocidade, atualizado) "
                "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(uid) DO UPDATE SET atual=excluded.atual, "
                "fila=excluded.fila, pos=excluded.pos, tocando=excluded.tocando, "
                "pausado=excluded.pausado, velocidade=excluded.velocidade, atualizado=excluded.atualizado",
                (self.uid, json.dumps(self.atual, default=str) if self.atual else None,
                 json.dumps(self.fila[:500], default=str), round(self.posicao(), 1),
                 int(bool(self.tocando)), int(bool(self.pausado)), float(self.velocidade), agora))
            db.commit()
        except sqlite3.Error as exc:
            registrar_erro("estado_player", exc)

    def definir_velocidade(self, valor):
        self.velocidade = round(max(0.5, min(2.0, float(valor))), 2)
        self.cfg["velocidade"] = self.velocidade
        self.salvar()
        self.salvar_player(forcar=True)
        return self.velocidade

    def soneca(self, minutos):
        """minutos > 0 agenda a pausa; 0 desliga; negativo pausa no fim da faixa atual."""
        if self.t_soneca:
            self.t_soneca.cancel()
            self.t_soneca = None
        self.soneca_ate = 0.0
        self.soneca_fim = False
        if minutos == 0:
            return {"ate": 0, "fim": False}
        if minutos < 0:
            self.soneca_fim = True
            return {"ate": 0, "fim": True}
        self.soneca_ate = time.time() + minutos * 60
        self.t_soneca = asyncio.create_task(self._dormir(minutos * 60))
        return {"ate": self.soneca_ate, "fim": False}

    async def _dormir(self, segundos):
        await asyncio.sleep(max(0, segundos))
        if not self.soneca_ate:
            return
        self.soneca_ate = 0.0
        self.pausa(True)
        self.salvar_player(forcar=True)
        self.say("😴 Soneca: reprodução pausada")

    def iniciar(self):
        self.t_player = asyncio.create_task(self.loop_player())
        self.reiniciar_tiktok()

    def reiniciar_tiktok(self):
        if self.t_tiktok:
            self.t_tiktok.cancel()
            self.t_tiktok = None
        self.conectado = False
        if self.tiktok:
            self.t_tiktok = asyncio.create_task(self.loop_tiktok())

    def estado(self):
        # Cópia com o tipo do áudio: o player nativo carrega a faixa sem sondar o /audio/
        # (a sonda custava uma resolução inteira do yt-dlp antes de cada música).
        atual = dict(self.atual) if self.atual else None
        if atual:
            mime = mime_resolvido(str(atual.get("id") or ""))
            if mime:
                atual["mime"] = mime
        baixados = vids_baixados()
        return {"atual": atual, "proximo": self.proximo_resumo(baixados),
                "tocando": self.tocando, "pausado": self.pausado,
                "volume": self.volume, "autoplay": self.autoplay, "conectado": self.conectado,
                "fila": self.fila, "log": list(self.log)[:25], "imp": self.imp,
                "seq": self.seq, "tiktok": self.tiktok, "repeat_track": self.repeat_track,
                "repeat_playlist": self.repeat_playlist, "shuffle": self.shuffle,
                "playlist_repeat_id": self.playlist_repeat_id, "offline_mode": self.offline_mode,
                "velocidade": self.velocidade, "pos": round(self.posicao(), 1),
                "pos_seq": self.pos_seq,
                "soneca": {"ate": round(self.soneca_ate, 1), "fim": self.soneca_fim},
                **self.disponibilidade(baixados),
                "nao_tocadas": [{"id": x["item"].get("id"), "titulo": x["item"].get("titulo", ""),
                                 "motivo": x["motivo"]} for x in self.nao_tocadas]}

    def proximo_resumo(self, baixados=None):
        """Faixa que entra depois da atual, com tipo e cache: o player pré-carrega com isso."""
        if not self.fila:
            return None
        item = self.fila[0]
        vid = str(item.get("id") or "")
        if not vid:
            return None
        baixados = vids_baixados() if baixados is None else baixados
        return {"id": vid, "titulo": item.get("titulo", ""), "artista": item.get("artista", ""),
                "duracao": int(item.get("duracao") or 0), "mime": mime_resolvido(vid),
                "baixada": vid in baixados}

    def disponibilidade(self, baixados=None):
        """Quais faixas da fila tocam sem internet (usa o cache de downloads)."""
        baixados = vids_baixados() if baixados is None else baixados
        fila = [{"id": x.get("id"), "baixada": x.get("id") in baixados} for x in self.fila[:200]]
        return {"disponivel_offline": bool(self.atual and self.atual.get("id") in baixados),
                "fila_offline": sum(1 for x in fila if x["baixada"]),
                "fila_baixada": fila}

    # ---- fila ----
    async def enfileirar(self, f, por="painel", tid="painel", checar=False, avatar=""):
        c = self.cfg
        if checar:
            if c["max_duracao"] and f["duracao"] and f["duracao"] > c["max_duracao"]:
                return False, f"muito longa ({f['duracao'] // 60} min): {f['titulo']}"
            if sum(1 for x in self.fila if x.get("tid") == tid) >= c["max_por_pessoa"]:
                return False, f"{por} já tem {c['max_por_pessoa']} músicas na fila"
            if any(p.lower() in f["titulo"].lower() for p in c["bloqueadas"]):
                return False, f"título bloqueado: {f['titulo']}"
        if any(x["id"] == f["id"] for x in self.fila) or (self.atual and self.atual["id"] == f["id"]):
            return False, f"já está na fila: {f['titulo']}"
        if not (isinstance(avatar, str) and avatar.startswith("https://") and len(avatar) < 600):
            avatar = ""
        agora = time.time()
        self.fila.append({**f, "por": por, "tid": tid, "avatar": avatar, "pedido_em": agora})
        db.execute("INSERT INTO pedidos(uid,vid,titulo,artista,por,tid,quando) VALUES(?,?,?,?,?,?,?)",
                   (self.uid, f["id"], f["titulo"], f.get("artista", ""), por, tid, agora))
        if por != "autoplay":
            recomendador.registrar(db, self.uid, f["id"], "pediu")
        db.execute("DELETE FROM pedidos WHERE uid=? AND id <= (SELECT MAX(id) FROM pedidos WHERE uid=?) - 2000",
                   (self.uid, self.uid))
        if STREAMING:
            salvar_meta(f)
        db.execute("INSERT OR IGNORE INTO biblioteca(uid,vid) VALUES(?,?)", (self.uid, f["id"]))
        db.commit()
        self.acordar.set()
        bg(garantir_arquivo(f["id"]))  # baixa já, antes de chegar a vez
        return True, f"adicionada: {f['titulo']} (fila: {len(self.fila)})"

    def priorizar_por_presente(self, tid, nome):
        """Presente move para o topo o pedido que o fã já tinha na fila."""
        if not self.cfg.get("prioridade_presente"):
            return
        alvo = str(tid or "").strip().lower()
        if not alvo:
            return
        for i in range(len(self.fila) - 1, -1, -1):
            if str(self.fila[i].get("tid") or "").strip().lower() == alvo:
                item = self.fila.pop(i)
                self.fila.insert(0, item)
                self.say(f"🎁 {nome}: {item['titulo']} vai para o topo da fila")
                return

    async def pular(self):
        if self.tocando and self.evt_fim:
            if self.atual:
                ouvido = self.posicao() / self.pos_dur if self.pos_dur else 0.5
                pulado = max(0.0, min(1.0, 1.0 - ouvido))
                recomendador.registrar(db, self.uid, self.atual["id"], "pulou", pulado)
            self.evt_fim.set()
            self.say("⏭ Música pulada")
            return True
        return False

    def posicao(self):
        """Segundo atual da música (reportado pelo painel, estimado entre os avisos)."""
        if not self.atual or not self.tocando:
            return 0.0
        p = self.pos if self.pausado else self.pos + (time.time() - self.pos_t)
        return max(0.0, min(p, self.pos_dur)) if self.pos_dur else max(0.0, p)

    def dados_overlay(self):
        a = self.atual

        def mini(x):
            return {"id": x["id"], "titulo": x["titulo"], "artista": x.get("artista", ""),
                    "duracao": x.get("duracao", 0), "por": x.get("por", ""), "quando": x.get("quando", 0),
                    "tid": x.get("tid", "") if x.get("tid") not in ("painel", "autoplay") else "",
                    "avatar": x.get("avatar", ""), "pedido_em": x.get("pedido_em", 0),
                    "origem": origem_de(x.get("por", ""))}
        return {"titulo": a["titulo"] if a and self.tocando else "",   # campos originais
                "por": a["por"] if a else "",
                "atual": mini(a) if a else None, "tocando": self.tocando, "pausado": self.pausado,
                "cfg": self.ov,
                "seq": self.seq, "pos": round(self.posicao(), 2),
                "dur": self.pos_dur or (a.get("duracao", 0) if a else 0),
                "fila": [mini(x) for x in self.fila[:8]], "fila_total": len(self.fila),
                "historico": [mini(x) for x in list(self.historico)[:12]]}

    def dados_ovm(self):
        """Dados do overlay de músicas. 'inicia' = segundos até cada música da fila começar (a partir de agora)."""
        a = self.atual

        def mini(x):
            return {"id": x["id"], "titulo": x["titulo"], "artista": x.get("artista", ""),
                    "duracao": int(x.get("duracao") or 0), "por": solicitante_de(x),
                    "chave": f"{x['id']}:{x.get('pedido_em', 0)}"}
        dur = int(self.pos_dur or (a.get("duracao", 0) if a else 0) or 0)
        pos = self.posicao() if a else 0.0
        acum = max(0.0, dur - pos) if a else 0.0
        fila = []
        for x in self.fila[:10]:   # o overlay corta pelo "max" salvo; a prévia do painel pode pedir até 10
            m = mini(x)
            m["inicia"] = int(round(acum))
            fila.append(m)
            acum += m["duracao"]
        return {"atual": mini(a) if a else None, "tocando": self.tocando, "pausado": self.pausado,
                "seq": self.seq, "pos": round(pos, 2), "dur": dur, "fila": fila,
                "fila_total": len(self.fila), "cfg": self.ovm}

    def assinatura_ovm(self):
        """Muda só quando algo estrutural muda (não a cada segundo de música)."""
        d = self.dados_ovm()
        for x in d["fila"]:
            x.pop("inicia", None)
        d.pop("pos", None)
        return json.dumps(d, sort_keys=True, default=str)

    def pausa(self, forcar=None):
        if not self.tocando:
            # Parado por soneca ou fim da fila: "tocar" volta a andar a fila.
            if forcar is not True and self.fila:
                self.acordar.set()
                return True
            return False
        self.pos, self.pos_t = self.posicao(), time.time()
        self.pausado = (not self.pausado) if forcar is None else forcar
        self.pos_t = time.time()
        self.salvar_player(forcar=True)
        self.say("⏸ Pausado" if self.pausado else "▶️ Continuando")
        return True

    def definir_volume(self, v):
        self.volume = max(0, min(130, int(v)))
        self.salvar()

    def fila_para_sync(self):
        """Fila enxuta para o outro aparelho: só o que o painel precisa para tocar."""
        itens = []
        for item in list(self.fila)[:FILA_SYNC_MAX]:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            itens.append({k: item.get(k) for k in
                          ("id", "titulo", "artista", "duracao", "por", "tid")})
        return {"atualizado": utc_iso(), "itens": itens}

    def aplicar_fila_sync(self, itens):
        """Adota a fila do outro aparelho; ignora o que não existe mais na biblioteca."""
        validos = []
        for item in itens or []:
            if not isinstance(item, dict):
                continue
            vid = str(item.get("id") or "")
            if not vid or not db.execute("SELECT 1 FROM faixas WHERE id=?", (vid,)).fetchone():
                continue
            validos.append({"id": vid, "titulo": str(item.get("titulo") or "")[:200],
                            "artista": str(item.get("artista") or "")[:100],
                            "duracao": int(item.get("duracao") or 0),
                            "por": str(item.get("por") or "sincronizada")[:20],
                            "tid": str(item.get("tid") or "")[:40], "avatar": "",
                            "pedido_em": time.time()})
        self.fila = validos[:FILA_SYNC_MAX]
        self.salvar_player(forcar=True)
        self.acordar.set()
        return len(self.fila)

    # ---- autoplay: fila sempre com folga, mistura automática ----
    def _autoplay_disponivel(self, vid):
        if arquivo_baixado_app(vid):
            return True
        if self.offline_mode or SO_BIBLIOTECA:
            return False
        if STREAMING:
            return True
        linha = db.execute("SELECT arquivo FROM faixas WHERE id=?", (vid,)).fetchone()
        return bool(linha and linha["arquivo"] and Path(linha["arquivo"]).exists())

    def _autoplay_recentes(self):
        recentes = {x.get("id") for x in list(self.historico)[:8]}
        recentes |= {x.get("id") for x in self.fila}
        if self.atual:
            recentes.add(self.atual.get("id"))
        return recentes

    @staticmethod
    def _item_autoplay(faixa):
        # aceita dict do motor e sqlite3.Row da reserva
        dados = dict(faixa)
        return {"id": dados["id"], "titulo": dados.get("titulo") or "",
                "artista": dados.get("artista") or "",
                "duracao": int(dados.get("duracao") or 0), "por": "autoplay",
                "tid": "autoplay", "avatar": "", "pedido_em": time.time()}

    async def _descobertas_autoplay(self, quantidade):
        """Faixas de fora da biblioteca, já resolvidas (só com rede e streaming)."""
        if quantidade <= 0 or self.offline_mode or SO_BIBLIOTECA:
            return []
        try:
            itens = await _montar_descobertas(self, quantidade, None)
        except Exception:
            return []
        return [i for i in itens if self._autoplay_disponivel(i["id"])]

    async def _encher_autoplay(self, alvo=AUTOPLAY_FOLGA):
        """Deixa `alvo` faixas na fila: nada repetido, nada banido, nada impossível.

        A mistura é automática: o ranking da biblioteca mais uma descoberta a cada
        três faixas quando dá para tocar de fora (streaming, com rede e descobertas
        ligadas). Sem isso, só biblioteca — nunca silêncio.
        """
        faltam = alvo - len(self.fila)
        if faltam <= 0 or not self.autoplay:
            return 0
        recentes = self._autoplay_recentes()
        entraram = 0

        def adicionar(faixa):
            nonlocal entraram
            if entraram >= faltam or faixa["id"] in recentes:
                return
            recentes.add(faixa["id"])
            self.fila.append(self._item_autoplay(faixa))
            entraram += 1

        prefs = await asyncio.to_thread(recomendador.preferencias, db, self.uid)
        pode_descobrir = (prefs.get("incluir_descobertas") != "0"
                          and not self.offline_mode and not SO_BIBLIOTECA)
        if pode_descobrir and faltam >= 2:
            for item in await self._descobertas_autoplay(max(1, faltam // 3)):
                adicionar(item)

        sugestoes = await asyncio.to_thread(
            recomendador.recomendar, db, self.uid, (faltam + 4) * 2, tuple(recentes))
        for sugestao in sugestoes:
            if entraram >= faltam:
                break
            if self._autoplay_disponivel(sugestao["id"]):
                adicionar(sugestao)

        if pode_descobrir and entraram < faltam:
            for item in await self._descobertas_autoplay(faltam - entraram):
                adicionar(item)

        if entraram < faltam:
            # Reserva: biblioteca minúscula, tudo recente ou nada disponível agora.
            rows = db.execute(
                "SELECT f.*, b.favorita, b.tocadas, b.ultima FROM biblioteca b "
                "JOIN faixas f ON f.id=b.vid WHERE b.uid=? "
                "ORDER BY b.favorita DESC, b.ultima DESC LIMIT 120",
                (self.uid,)).fetchall()
            banidos = await asyncio.to_thread(recomendador.artistas_banidos, db, self.uid)
            elegiveis = [r for r in rows
                         if r["id"] not in recentes and self._autoplay_disponivel(r["id"])
                         and recomendador._artista_base(r["artista"]) not in banidos]
            if not elegiveis:   # biblioteca pequena: relaxa a exclusão de recentes
                elegiveis = [r for r in rows
                             if (not self.atual or r["id"] != self.atual.get("id"))
                             and self._autoplay_disponivel(r["id"])
                             and recomendador._artista_base(r["artista"]) not in banidos]
            while elegiveis and entraram < faltam:
                pesos = [max(1, 5 + (12 if r["favorita"] else 0)
                             - min(int(r["tocadas"] or 0), 8)) for r in elegiveis]
                r = random.choices(elegiveis, weights=pesos, k=1)[0]
                elegiveis = [x for x in elegiveis if x["id"] != r["id"]]
                adicionar(r)

        if entraram:
            self.acordar.set()
        return entraram

    async def _aguardar_fim(self, item, seq):
        """Espera o fim da faixa sem depender de um único cliente.

        O sinal normal é o /api/terminou do player. Se ele morrer (tela apagada, stream
        recusado, ExoPlayer travado), ninguém avisa e a fila ficava parada até o usuário
        trocar de música à mão. Aqui a espera é fatiada e desiste em três casos:
        fim estimado pela duração, silêncio do player (sem posição nova) e prazo estourado.
        """
        dur = int(item.get("duracao") or 0)
        # Sem duração conhecida não há como estimar: 12 min é o teto de uma faixa.
        prazo = max(150.0, dur * 1.6 + 90.0) if dur else 720.0
        inicio = time.time()
        comecou = False
        while True:
            try:
                await asyncio.wait_for(self.evt_fim.wait(), timeout=10)
                return True
            except asyncio.TimeoutError:
                pass
            if self.seq != seq:
                return True
            if self.pausado:      # pausa não conta como travamento
                inicio = time.time()
                continue
            # O player avisa a posição a cada poucos segundos, com a tela apagada inclusive.
            if self.pos_t > inicio:
                comecou = True
            if dur and self.posicao() >= dur - 2:
                return True       # terminou sem avisar: o relógio já passou do fim
            if not comecou:
                if time.time() - inicio > 45:
                    return False  # o player nunca abriu o stream desta faixa
            elif time.time() - self.pos_t > 90:
                return False      # tocou e parou de dar sinal: player morto
            if time.time() - inicio > prazo:
                return False

    def aquecer_proxima(self):
        """Resolve a URL da próxima faixa antes da vez: pular não espera o yt-dlp.

        O /audio/ só resolve quando alguém pede o stream. Aquecer a próxima faixa move
        esse custo (1–3 s de yt-dlp) para o meio da música atual, em segundo plano.
        """
        if self.offline_mode or not STREAMING or not self.fila:
            return
        vid = str(self.fila[0].get("id") or "")
        if not vid or mime_resolvido(vid) or arquivo_baixado_app(vid):
            return
        if vid in _AQUECENDO:
            return
        _AQUECENDO.add(vid)

        async def _aquecer():
            try:
                await garantir_arquivo(vid)
            except Exception as exc:
                print(f"(aquecer {vid}) {str(exc)[:200]}")
            finally:
                _AQUECENDO.discard(vid)

        bg(_aquecer())

    def repor_fila(self, item):
        """Modos de repetição no fim da faixa: recoloca o que deve voltar na fila."""
        if self.repeat_track:
            self.fila.insert(0, dict(item))
            return True
        if self.repeat_playlist and item.get("playlist_id") and item.get("playlist_id") == self.playlist_repeat_id:
            if not any(x.get("playlist_id") == self.playlist_repeat_id for x in self.fila):
                repetir = [dict(x) for x in self.playlist_repeat_tracks]
                if self.shuffle:
                    random.shuffle(repetir)
                self.fila.extend(repetir)
            return True
        if self.repeat_playlist and self._ciclo:
            # "Repetir tudo" numa fila comum: recomeça a rodada que acabou de tocar.
            repetir, self._ciclo = self._ciclo, []
            if self.shuffle:
                random.shuffle(repetir)
            self.fila.extend(repetir)
            return True
        return False

    async def loop_player(self):
        ultimo = None
        while True:
            # Enche antes de esvaziar: a fila nunca chega a zero com o autoplay ligado.
            if self.autoplay and len(self.fila) <= AUTOPLAY_FOLGA:
                try:
                    await self._encher_autoplay()
                except Exception as exc:      # motor indisponível não pode travar o player
                    self.log.append(f"autoplay: {exc}"[:200])
            if not self.fila:
                self.acordar.clear()
                try:
                    await asyncio.wait_for(self.acordar.wait(), timeout=60)
                except asyncio.TimeoutError:
                    pass
                continue
            item = self.fila.pop(0)
            self.atual, self.pausado = item, False
            self.votos.clear()
            if self.offline_mode:
                arquivo = await asyncio.to_thread(arquivo_baixado_app, item["id"])
            else:
                arquivo = await garantir_arquivo(item["id"])
            if arquivo:
                self.say(f"🎵 Tocando agora: {item['titulo']}")
                db.execute("UPDATE biblioteca SET tocadas=tocadas+1, ultima=? WHERE uid=? AND vid=?",
                           (time.time(), self.uid, item["id"]))
                db.execute("UPDATE faixas SET usada=? WHERE id=?", (time.time(), item["id"]))
                db.commit()
                ultimo = item["id"]
                self.seq += 1
                recomendador.registrar(db, self.uid, item["id"], "play")
                self.evt_fim = asyncio.Event()
                self.pos, self.pos_t, self.pos_dur = 0.0, time.time(), int(item.get("duracao") or 0)
                self.pos_seq = 0
                if self._retomar_pos > 0 and item.get("id") == self._retomar_id:
                    # Mesma faixa de quando o app foi fechado: o painel continua de onde parou.
                    self.pos, self.pos_t = self._retomar_pos, time.time()
                    self.pos_seq = self.seq
                self._retomar_pos, self._retomar_id = 0.0, ""
                self.tocando = True
                self.salvar_player(forcar=True)
                self.aquecer_proxima()
                seq = self.seq
                concluiu = await self._aguardar_fim(item, seq)
                self.tocando = False
                if not concluiu:
                    # Uma segunda chance: o CDN costuma recusar o primeiro pedido.
                    if not item.get("_retry") and not self.offline_mode:
                        self.fila.insert(0, {**item, "_retry": 1})
                        self.say(f"⚠️ {item['titulo']}: o player travou, tentando de novo")
                    else:
                        self.registrar_falha(item, "o player parou de responder")
                        self.say(f"⚠️ Pulei “{item['titulo']}”: o player travou")
                    self.atual = None
                    continue
                self.historico.appendleft({**item, "quando": time.time()})
                self._ciclo.append({k: v for k, v in item.items() if not k.startswith("_")})
                ouvidos = int(self.pos or 0) or int(self.pos_dur or item.get("duracao") or 0)
                if ouvidos >= 20:
                    # Faixa pulada nos primeiros segundos não conta como escuta.
                    try:
                        registrar_escuta(self.uid, item["id"],
                                         min(ouvidos, self.pos_dur or ouvidos))
                    except sqlite3.Error as exc:
                        registrar_erro("escuta", exc)
                if self.soneca_fim:
                    self.soneca_fim = False
                    self.salvar_player(forcar=True)
                    self.say("😴 Soneca: parei no fim da faixa")
                    self.acordar.clear()
                    await self.acordar.wait()
                    continue
                # Modos da playlist são aplicados sobre uma cópia da sequência;
                # a ordem persistida no banco nunca é alterada.
                self.repor_fila(item)
            else:
                motivo = "modo offline" if self.offline_mode else "não foi possível baixar"
                self.registrar_falha(item, motivo)
                if self.offline_mode:
                    self.say(f"📴 Fora do modo offline: {item['titulo']} não está baixada")
                else:
                    self.say(f"❌ Não consegui baixar: {item['titulo']} (veja os logs do servidor)")
            self.atual = None

    # ---- comandos do chat ----
    async def comando(self, texto, tid, nome, eh_mod, avatar=""):
        t = texto.strip()
        low = t.lower()
        c = self.cfg
        if not eh_mod and str(tid).lower().lstrip("@") in _lista_tids(c.get("banidos")):
            return
        if low in ("!help", "!ajuda", "!comandos"):
            base = "!song <música> · !fila · !atual · !remover · !favorita · !voteskip"
            mods = " · !skip/!pular · !pause · !play · !volume 0-100 · !banir @usuário · !liberar @usuário"
            self.say("🎵 VYBE: " + base + (mods if eh_mod else ""))
            return
        if low.startswith(("!banir ", "!liberar ")):
            if eh_mod:
                alvo = t.split(" ", 1)[1].strip().lstrip("@").lower()
                banidos = _lista_tids(c.get("banidos"))
                if low.startswith("!banir"):
                    if alvo and alvo not in banidos:
                        c["banidos"] = banidos + [alvo]
                        self.salvar()
                        self.say(f"🚫 @{alvo} não pode mais pedir músicas")
                elif alvo in banidos:
                    c["banidos"] = [b for b in banidos if b != alvo]
                    self.salvar()
                    self.say(f"✅ @{alvo} liberado")
            return
        if low.startswith(("!song ", "!tocar ")):
            q = t.split(" ", 1)[1].strip()
            if not q:
                return
            espera = float(c.get("cooldown_pedido") or 0)
            agora = time.time()
            restante = espera - (agora - self._ult_pedido.get(tid, 0))
            if not eh_mod and restante > 0:
                self.say(f"⏳ {nome}, espere {int(restante) + 1}s para pedir outra música")
                return
            self._ult_pedido[tid] = agora
            self.say(f"📩 Pedido de {nome}: {q}")
            try:
                res = await buscar_auto(q, 1)
            except Exception as e:
                self.say(f"❌ Erro na busca: {str(e)[:100]}")
                return
            if not res:
                self.say("❌ Não encontrei a música" + (" na biblioteca" if SO_BIBLIOTECA else ""))
                return
            ok, msg = await self.enfileirar(res[0], por=nome, tid=tid, checar=not eh_mod, avatar=avatar)
            self.say(("✅ " if ok else "⛔ ") + msg)
        elif low in ("!skip", "!pular"):
            if eh_mod:
                await self.pular()
        elif low == "!voteskip":
            if self.atual:
                self.votos.add(tid)
                self.say(f"🗳 Votos para pular: {len(self.votos)}/{c['votos_pular']}")
                if len(self.votos) >= c["votos_pular"]:
                    await self.pular()
        elif low == "!pause":
            if eh_mod:
                self.pausa(True)
        elif low in ("!play", "!continuar"):
            if eh_mod:
                self.pausa(False)
        elif low.startswith("!volume "):
            if eh_mod and low.split()[1].isdigit():
                self.definir_volume(low.split()[1])
        elif low == "!atual":
            self.say(f"🎵 Agora: {self.atual['titulo']}" if self.atual else "Nada tocando")
        elif low in ("!favorita", "!favoritar"):
            if not self.atual:
                self.say("Nada tocando para favoritar")
                return
            vid = self.atual.get("id")
            db.execute("INSERT INTO biblioteca(uid,vid,tocadas,ultima,favorita) VALUES(?,?,0,0,1) "
                       "ON CONFLICT(uid,vid) DO UPDATE SET favorita=1", (self.uid, vid))
            db.commit()
            self.say(f"💚 Favoritada: {self.atual.get('titulo') or vid}")
        elif low == "!remover":
            meus = [x for x in self.fila if x.get("tid") == tid]
            if meus:
                self.fila.remove(meus[-1])
                self.say(f"🗑 {nome} removeu: {meus[-1]['titulo']}")
        elif low == "!fila":
            self.say(f"📋 Fila ({len(self.fila)}): " + " | ".join(
                f"{i}. {x['titulo']}" for i, x in enumerate(self.fila[:8], 1)) if self.fila else "Fila vazia")

    def montar_cliente(self):
        if TikTokLiveClient is None or TIKTOK_IMPORT_ERROR:
            raise RuntimeError("TikTokLive não carregou: " + (TIKTOK_IMPORT_ERROR or "dependência ausente"))
        cli = TikTokLiveClient(unique_id="@" + self.tiktok)

        async def on_connect(ev: ConnectEvent):
            self.conectado = True
            self.say(f"✅ Conectado na live de @{self.tiktok}")

        async def on_disconnect(ev: DisconnectEvent):
            self.conectado = False
            self.say("⚠️ Conexão com a live caiu")

        async def on_comment(ev: CommentEvent):
            try:
                self.push("chat", ev.user.nickname, ev.comment)
                tid = ev.user.unique_id
                eh_mod = (getattr(ev.user, "is_moderator", False)
                          or tid.lower() == self.tiktok.lower()
                          or tid.lower() in [m.lower().lstrip("@") for m in self.cfg["mods"]])
                await self.comando(ev.comment, tid, ev.user.nickname, eh_mod, avatar_de(ev.user))
            except Exception as e:
                self.say(f"Erro no comando: {e}")

        cli.add_listener(ConnectEvent, on_connect)
        cli.add_listener(DisconnectEvent, on_disconnect)
        async def on_gift(ev: GiftEvent):
            try:
                g = ev.gift
                if getattr(g, "streakable", False) and getattr(ev, "streaking", False):
                    return  # só registra quando a sequência de presentes termina
                self.push("gift", ev.user.nickname, g.name, getattr(ev, "repeat_count", 1) or 1)
                self.priorizar_por_presente(ev.user.unique_id, ev.user.nickname)
            except Exception as e:
                print(f"[{self.nome}] (gift) {e}")

        async def on_follow(ev: FollowEvent):
            self.push("follow", ev.user.nickname)

        async def on_join(ev: JoinEvent):
            agora = time.time()
            if agora - self._ult_join >= 0.7:   # evita inundar em lives grandes
                self._ult_join = agora
                self.push("join", ev.user.nickname)

        cli.add_listener(CommentEvent, on_comment)
        cli.add_listener(GiftEvent, on_gift)
        cli.add_listener(FollowEvent, on_follow)
        cli.add_listener(JoinEvent, on_join)
        return cli

    async def loop_tiktok(self):
        if TikTokLiveClient is None or TIKTOK_IMPORT_ERROR:
            self.conectado = False
            self.say("TikTokLive indisponível; player local pode continuar. Corrija a dependência para ativar Live.")
            return
        while True:
            cli = self.montar_cliente()
            try:
                r = await cli.start()
                if r is not None and asyncio.isfuture(r):
                    await r
            except asyncio.CancelledError:
                try:
                    await cli.disconnect()
                except Exception:
                    pass
                raise
            except Exception as e:
                print(f"[{self.nome}] (tiktok) {type(e).__name__}: {e}")
            self.conectado = False
            self.say("Aguardando a live começar... (nova tentativa em 45s)")
            await asyncio.sleep(45)

    # ---- importação (Spotify) ----
    @staticmethod
    def parse_importacao(texto):
        linhas = [l for l in texto.splitlines() if l.strip()]
        if not linhas:
            return []
        if "track name" in linhas[0].lower():  # CSV do Exportify
            rd = csv.DictReader(io.StringIO(texto))
            ik = next(k for k in rd.fieldnames if "track name" in k.lower())
            ia = next((k for k in rd.fieldnames if "artist" in k.lower()), None)
            out = []
            for r in rd:
                art = re.split(r"[;,]", r.get(ia) or "")[0].strip() if ia else ""
                out.append(f"{art} {r[ik]}".strip())
            return out
        return [l.strip() for l in linhas]

    async def importar(self, qs, playlist_id=None):
        self.imp = {"rodando": True, "total": len(qs), "feitas": 0, "falhas": 0}
        self.say(f"📥 Importando {len(qs)} músicas...")
        for q in qs:
            try:
                res = await buscar(q, 1)
                if res and STREAMING:
                    salvar_meta(res[0])
                if not res or (not STREAMING and not await garantir_arquivo(res[0]["id"])):
                    raise RuntimeError("falhou")
                db.execute("INSERT OR IGNORE INTO biblioteca(uid,vid) VALUES(?,?)",
                           (self.uid, res[0]["id"]))
                if playlist_id:
                    pos=db.execute("SELECT COALESCE(MAX(position),-1)+1 FROM playlist_tracks_local WHERE playlist_id=?",(playlist_id,)).fetchone()[0]
                    db.execute("INSERT INTO playlist_tracks_local(id,playlist_id,uid,vid,titulo,artista,duracao,position) VALUES(?,?,?,?,?,?,?,?)",
                        (str(uuid.uuid4()),playlist_id,self.uid,res[0]["id"],res[0].get("titulo") or res[0].get("title") or "Música",res[0].get("artista") or res[0].get("artist") or "",int(res[0].get("duracao") or res[0].get("duration") or 0),pos))
                    db.execute("UPDATE playlists_local SET updated_at=? WHERE id=? AND uid=?",(utc_iso(),playlist_id,self.uid))
                db.commit()
            except Exception:
                self.imp["falhas"] += 1
            self.imp["feitas"] += 1
        self.imp["rodando"] = False
        self.say(f"📥 Importação concluída ({self.imp['falhas']} falhas)")


def criar_sessao(row):
    s = Sessao(row)
    SESSOES[s.uid] = s
    s.iniciar()
    return s


# ---------------- autenticação ----------------
def hash_senha(senha, sal):
    return hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(sal), 200_000).hex()


def erro(msg, code=400):
    return JSONResponse({"erro": msg}, status_code=code)


def entrar_como(uid):
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessoes(token,uid,criada) VALUES(?,?,?)", (token, uid, time.time()))
    db.commit()
    resp = JSONResponse({"ok": True})
    resp.set_cookie("sessao", token, httponly=True, samesite="lax", max_age=30 * 86400)
    return resp


def auth(req: Request) -> Sessao:
    tok = req.cookies.get("sessao")
    r = db.execute("SELECT uid FROM sessoes WHERE token=? AND criada>?", (tok, time.time() - 30 * 86400)).fetchone() if tok else None
    s = SESSOES.get(r["uid"]) if r else None
    if not s:
        raise HTTPException(401)
    if s.supabase_uid and s.supabase_token and s.supabase_expires_at and time.time() >= s.supabase_expires_at:
        raise HTTPException(401, "Sessão Supabase expirada. Renove o login.")
    return s


app = FastAPI()

ERROS = deque(maxlen=20)


def registrar_erro(onde, exc):
    """Últimos erros do servidor local, mostrados na tela de diagnóstico."""
    ERROS.append({"quando": time.strftime("%d/%m %H:%M:%S"), "onde": str(onde)[:120],
                  "erro": f"{type(exc).__name__}: {exc}"[:300]})


@app.exception_handler(Exception)
async def erro_inesperado(req: Request, exc: Exception):
    registrar_erro(f"{req.method} {req.url.path}", exc)
    traceback.print_exc()
    return JSONResponse({"erro": "Erro interno no servidor local."}, status_code=500)


@app.get("/health")
def health_check():
    return {"ok": True, "service": "VYBE"}

# Supabase: somente a publishable key fica no app; todas as operações REST usam o JWT do usuário
# e continuam protegidas pelas políticas RLS já instaladas no projeto.
SUPABASE_URL = "https://fpqzxqkgkpkbykfceihb.supabase.co"
SUPABASE_KEY = "sb_publishable_3B2nNM9mJqpXXYy5xQxVJw_tmkxaZhx"

def utc_iso():
    return datetime.now(timezone.utc).isoformat()


def timestamp_epoch(value):
    try:
        raw=str(value or "").replace("Z", "+00:00")
        dt=datetime.fromisoformat(raw)
        if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def _device_id(uid):
    """UUID da instalação, guardado no SQLite: é o que separa "eu" de "o outro aparelho"."""
    chave = "device_id:" + str(uid)
    linha = db.execute("SELECT valor FROM sync_meta WHERE chave=?", (chave,)).fetchone()
    if linha:
        return linha["valor"]
    novo = str(uuid.uuid4())
    db.execute("INSERT INTO sync_meta(chave,valor) VALUES(?,?)", (chave, novo))
    db.commit()
    return novo



def _voltar_anterior(s):
    """Volta uma música do histórico (usado pelo painel e pelo controle remoto)."""
    if not s.historico:
        return False
    anterior = s.historico.popleft()
    atual = dict(s.atual) if s.atual else None
    s.fila.insert(0, {"id": anterior["id"], "titulo": anterior["titulo"],
                      "artista": anterior.get("artista", ""),
                      "duracao": anterior.get("duracao", 0), "por": "historico",
                      "tid": "painel", "avatar": "", "pedido_em": time.time()})
    if atual:
        s.fila.insert(1, atual)
    if s.tocando and s.evt_fim:
        s.evt_fim.set()
    s.acordar.set()
    return True



def _executar_comando(s, remoto):
    """Aplica um comando vindo do outro aparelho. Devolve False quando não deu."""
    comando = str(remoto.get("comando") or "")
    if comando == "play":
        s.pausado = False
        s.acordar.set()
        s.salvar_player(forcar=True)
        return True
    if comando == "pause":
        return bool(s.pausa(True))
    if comando == "pular":
        bg(s.pular())
        return True
    if comando == "anterior":
        return _voltar_anterior(s)
    if comando == "volume":
        try:
            s.definir_volume(int(remoto.get("volume", s.volume)))
        except (TypeError, ValueError):
            return False
        s.acordar.set()
        return True
    return False



async def sb_request(token, method, table_or_path, params=None, payload=None, prefer=None):
    headers = {"apikey": SUPABASE_KEY, "Authorization": "Bearer " + token, "Content-Type": "application/json"}
    if prefer:
        headers["Prefer"] = prefer
    url = table_or_path if table_or_path.startswith("https://") else f"{SUPABASE_URL}/rest/v1/{table_or_path}"
    async with httpx.AsyncClient(timeout=20) as client:
        response = await client.request(method, url, params=params, json=payload, headers=headers)
    if response.status_code >= 400:
        raise RuntimeError(f"Supabase {response.status_code}: {response.text[:500]}")
    if response.status_code == 204 or not response.text.strip():
        return []
    try:
        return response.json()
    except Exception:
        return []

async def validar_supabase_token(token):
    headers = {"apikey": SUPABASE_KEY, "Authorization": "Bearer " + token}
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get(SUPABASE_URL + "/auth/v1/user", headers=headers)
    except httpx.RequestError:
        raise HTTPException(503, "Supabase indisponível. Verifique sua conexão.")
    if r.status_code in (401, 403):
        raise HTTPException(401, "Sessão Supabase inválida ou expirada")
    if r.status_code != 200:
        raise HTTPException(503, "Não foi possível validar a sessão na Supabase.")
    return r.json()



@app.post("/api/auth/supabase")
async def api_auth_supabase(req: Request):
    auth_header = req.headers.get("authorization", "")
    token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
    if not token:
        return erro("Sessão Supabase ausente.", 401)
    try:
        user = await validar_supabase_token(token)
    except HTTPException as e:
        return erro(str(e.detail), e.status_code)
    suid = str(user.get("id") or "")
    if not suid:
        return erro("A Supabase não retornou o ID do usuário.", 401)
    body = await req.json() if req.headers.get("content-length", "0") not in ("", "0") else {}
    meta = user.get("user_metadata") or {}
    nome = perfil.normalizar(body.get("nome") or meta.get("name") or meta.get("display_name")
                            or (user.get("email") or "usuario").split("@")[0]) or "usuario"
    senha_legada = str(body.get("senha") or "")
    row = db.execute("SELECT * FROM usuarios WHERE supabase_uid=?", (suid,)).fetchone()
    if not row:
        # Migra uma conta SQLite antiga somente se a senha local também for comprovada.
        candidate = db.execute("SELECT * FROM usuarios WHERE nome=? AND (supabase_uid IS NULL OR supabase_uid='')", (nome,)).fetchone()
        migrated = False
        if candidate and candidate["senha"] and senha_legada:
            legacy_hash = await asyncio.to_thread(hash_senha, senha_legada, candidate["sal"])
            if hmac.compare_digest(legacy_hash, candidate["senha"]):
                db.execute("UPDATE usuarios SET supabase_uid=? WHERE id=?", (suid, candidate["id"]))
                migrated = True
        if not migrated:
            base, suffix = nome, 1
            while db.execute("SELECT 1 FROM usuarios WHERE nome=?", (nome,)).fetchone():
                tail = str(suffix); nome = base[:20-len(tail)] + tail; suffix += 1
            salt = secrets.token_hex(16)
            cur = db.execute("INSERT INTO usuarios(nome,senha,sal,cfg,overlay,criado,supabase_uid) VALUES(?,?,?,?,?,?,?)",
                (nome, "", salt, json.dumps(CFG_PADRAO), secrets.token_urlsafe(12), time.time(), suid))
            db.commit()
            row = db.execute("SELECT * FROM usuarios WHERE id=?", (cur.lastrowid,)).fetchone()
        db.commit()
        row = db.execute("SELECT * FROM usuarios WHERE supabase_uid=?", (suid,)).fetchone()
    if not row:
        return erro("Não foi possível preparar o perfil local.", 500)
    s = SESSOES.get(row["id"]) or criar_sessao(row)
    s.supabase_uid, s.supabase_token = suid, token
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        s.supabase_expires_at = int(json.loads(base64.urlsafe_b64decode(payload.encode()).decode()).get("exp") or 0)
    except Exception:
        s.supabase_expires_at = 0
    # O perfil na nuvem nasce aqui também, e não só no sync: quem entra e nunca abre
    # a tela de sincronização continua com perfil (e @) válidos.
    try:
        await social.garantir_perfil(token, suid, nome)
    except Exception as exc:
        registrar_erro("perfil", exc)
    response = entrar_como(row["id"])
    response.headers["X-TikMusic-Auth"] = "supabase"
    return response

# ---------------- conta VYBE no PC ----------------
# O painel do PC não tem a ponte Kotlin `TikMusicAuth`; estas rotas fazem o mesmo
# trabalho (Supabase Auth + tabela convites) e só respondem ao próprio computador,
# porque o token fica guardado no disco desta máquina.
def _loopback(req: Request) -> bool:
    host = req.client.host if req.client else ""
    return host in ("127.0.0.1", "::1", "localhost")


def _sem_conta_local(req: Request):
    if _loopback(req):
        return None
    return erro("A conta VYBE só é usada no próprio PC. Abra por http://127.0.0.1.", 403)


async def _corpo(req: Request) -> dict:
    try:
        dados = await req.json()
    except Exception:
        return {}
    return dados if isinstance(dados, dict) else {}


@app.post("/api/conta/entrar")
async def api_conta_entrar(req: Request):
    if (bloqueio := _sem_conta_local(req)) is not None:
        return bloqueio
    d = await _corpo(req)
    try:
        return JSONResponse(await CONTA.entrar(d.get("email"), d.get("senha")))
    except ContaError as exc:
        return erro(str(exc), exc.status)


@app.post("/api/conta/registrar")
async def api_conta_registrar(req: Request):
    if (bloqueio := _sem_conta_local(req)) is not None:
        return bloqueio
    d = await _corpo(req)
    try:
        return JSONResponse(await CONTA.registrar(d.get("nome"), d.get("email"),
                                                  d.get("senha"), d.get("convite")))
    except ContaError as exc:
        return erro(str(exc), exc.status)


@app.post("/api/conta/recuperar")
async def api_conta_recuperar(req: Request):
    if (bloqueio := _sem_conta_local(req)) is not None:
        return bloqueio
    d = await _corpo(req)
    try:
        return JSONResponse(await CONTA.recuperar(d.get("email")))
    except ContaError as exc:
        return erro(str(exc), exc.status)


@app.post("/api/conta/redefinir")
async def api_conta_redefinir(req: Request):
    if (bloqueio := _sem_conta_local(req)) is not None:
        return bloqueio
    d = await _corpo(req)
    try:
        return JSONResponse(await CONTA.redefinir(d.get("link") or d.get("token"), d.get("senha")))
    except ContaError as exc:
        return erro(str(exc), exc.status)


@app.post("/api/conta/sair")
async def api_conta_sair(req: Request):
    if (bloqueio := _sem_conta_local(req)) is not None:
        return bloqueio
    try:
        return JSONResponse(await CONTA.sair())
    except ContaError as exc:
        return erro(str(exc), exc.status)


@app.get("/api/conta/token")
async def api_conta_token(req: Request):
    if (bloqueio := _sem_conta_local(req)) is not None:
        return bloqueio
    try:
        return JSONResponse({"token": await CONTA.token()})
    except ContaError as exc:
        return JSONResponse({"token": "", "erro": str(exc)}, status_code=200)


@app.get("/api/conta/sessao")
async def api_conta_sessao(req: Request):
    if (bloqueio := _sem_conta_local(req)) is not None:
        return bloqueio
    return JSONResponse(CONTA.resumo())


@app.get("/api/conta/convites")
async def api_conta_convites(req: Request):
    if (bloqueio := _sem_conta_local(req)) is not None:
        return bloqueio
    try:
        return JSONResponse(await CONTA.listar_convites())
    except ContaError as exc:
        return erro(str(exc), exc.status)


@app.post("/api/conta/convites")
async def api_conta_gerar_convites(req: Request):
    if (bloqueio := _sem_conta_local(req)) is not None:
        return bloqueio
    d = await _corpo(req)
    try:
        return JSONResponse(await CONTA.gerar_convites(d.get("quantidade", 1), d.get("dias", 0)))
    except ContaError as exc:
        return erro(str(exc), exc.status)


@app.post("/api/conta/convites/usados/apagar")
async def api_conta_apagar_usados(req: Request):
    if (bloqueio := _sem_conta_local(req)) is not None:
        return bloqueio
    try:
        return JSONResponse(await CONTA.apagar_usados())
    except ContaError as exc:
        return erro(str(exc), exc.status)


@app.post("/api/conta/convites/{codigo}/apagar")
async def api_conta_apagar_convite(codigo: str, req: Request):
    if (bloqueio := _sem_conta_local(req)) is not None:
        return bloqueio
    try:
        return JSONResponse(await CONTA.apagar_convite(codigo))
    except ContaError as exc:
        return erro(str(exc), exc.status)


@app.post("/api/supabase/sync")
async def api_supabase_sync(req: Request):
    s = auth(req)
    if not s.supabase_uid or not s.supabase_token:
        return erro("A sessão não está vinculada à Supabase. Entre novamente.", 401)
    token, uid = s.supabase_token, s.supabase_uid
    # A fila local precisa ser lida antes do merge de ajustes: o merge pode trazer o
    # JSON remoto inteiro e mascarar qual dos dois aparelhos tem a fila mais nova.
    fila_local_antes = s.cfg.get(FILA_CHAVE)
    fila_local_antes = fila_local_antes if isinstance(fila_local_antes, dict) else {}
    try:
        # Perfil e configurações: upsert com o JWT do usuário, respeitando RLS.
        # O perfil não bloqueia a sincronização: se a nuvem de perfis falhar, os
        # ajustes ainda sobem e o erro fica registrado no diagnóstico.
        try:
            await social.garantir_perfil(token, uid, s.nome)
        except Exception as exc:
            registrar_erro("perfil", exc)
        remote_settings = await sb_request(token, "GET", "user_settings", params={"select":"settings,updated_at", "user_id":f"eq.{uid}", "limit":"1"})
        local_mark = db.execute("SELECT valor FROM sync_meta WHERE chave=?", ("settings_local_updated:" + uid,)).fetchone()
        if remote_settings and isinstance(remote_settings[0].get("settings"), dict):
            remote_cfg = remote_settings[0]["settings"]
            remote_updated = str(remote_settings[0].get("updated_at") or "")
            local_updated = str(local_mark["valor"] if local_mark else "")
            if local_updated and timestamp_epoch(local_updated) > timestamp_epoch(remote_updated):
                await sb_request(token, "PATCH", "user_settings", params={"user_id":f"eq.{uid}"}, payload={"settings": s.cfg, "updated_at":utc_iso()}, prefer="return=minimal")
            else:
                s.cfg = {**CFG_PADRAO, **remote_cfg}
                s.volume = max(0, min(130, int(s.cfg.get("volume", 80))))
                s.autoplay = bool(s.cfg.get("autoplay", True))
                db.execute("UPDATE usuarios SET cfg=? WHERE id=?", (json.dumps(s.cfg), s.uid))
                db.execute("INSERT INTO sync_meta(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", ("settings_local_updated:" + uid, remote_updated or utc_iso()))
        else:
            now_iso=utc_iso()
            await sb_request(token, "POST", "user_settings", payload={"user_id":uid,"settings":s.cfg,"updated_at":now_iso}, prefer="return=minimal")
            db.execute("INSERT INTO sync_meta(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", ("settings_local_updated:" + uid, now_iso))

        # Fila entre aparelhos: o mesmo JSON de ajustes leva a fila de quem tocou por último.
        # Sem tabela nova, o RLS continua valendo e o "dono" do dado é sempre a mesma conta.
        remota_fila = {}
        if remote_settings and isinstance(remote_settings[0].get("settings"), dict):
            remota_fila = remote_settings[0]["settings"].get(FILA_CHAVE) or {}
        local_fila = fila_local_antes
        if (isinstance(remota_fila, dict) and isinstance(remota_fila.get("itens"), list)
                and timestamp_epoch(remota_fila.get("atualizado")) > timestamp_epoch(local_fila.get("atualizado"))):
            aplicados = s.aplicar_fila_sync(remota_fila.get("itens") or [])
            s.cfg[FILA_CHAVE] = {"atualizado": remota_fila.get("atualizado"), "itens": remota_fila.get("itens")}
            db.execute("UPDATE usuarios SET cfg=? WHERE id=?", (json.dumps(s.cfg), s.uid))
            db.commit()
            if aplicados:
                s.say(f"📱 Fila do outro aparelho: {aplicados} música(s).")
        else:
            s.cfg[FILA_CHAVE] = s.fila_para_sync()
            await sb_request(token, "PATCH", "user_settings", params={"user_id":f"eq.{uid}"},
                             payload={"settings": s.cfg, "updated_at": utc_iso()}, prefer="return=minimal")
            db.execute("UPDATE usuarios SET cfg=? WHERE id=?", (json.dumps(s.cfg), s.uid))
            db.commit()

        # Biblioteca/favoritos: importa favoritos remotos para o SQLite e envia os favoritos locais.
        pending_favs = db.execute("SELECT vid,is_favorite FROM favorite_changes WHERE uid=?", (s.uid,)).fetchall()
        for change in pending_favs:
            vid = change["vid"]
            if change["is_favorite"]:
                meta = db.execute("SELECT f.titulo,f.artista,f.duracao FROM faixas f WHERE f.id=?", (vid,)).fetchone()
                if meta:
                    payload={"user_id":uid,"track_key":vid,"title":meta["titulo"],"artist":meta["artista"],"duration_ms":int(meta["duracao"] or 0)*1000}
                    exists=await sb_request(token,"GET","favorites",params={"select":"track_key","user_id":f"eq.{uid}","track_key":f"eq.{vid}","limit":"1"})
                    if exists: await sb_request(token,"PATCH","favorites",params={"user_id":f"eq.{uid}","track_key":f"eq.{vid}"},payload=payload,prefer="return=minimal")
                    else: await sb_request(token,"POST","favorites",payload=payload,prefer="return=minimal")
            else:
                await sb_request(token,"DELETE","favorites",params={"user_id":f"eq.{uid}","track_key":f"eq.{vid}"},prefer="return=minimal")
        db.execute("DELETE FROM favorite_changes WHERE uid=?", (s.uid,))
        remote_favs = await sb_request(token, "GET", "favorites", params={"select":"track_key,title,artist,duration_ms", "user_id":f"eq.{uid}", "limit":"1000"})
        db.execute("UPDATE biblioteca SET favorita=0 WHERE uid=?", (s.uid,))
        for f in remote_favs:
            vid = str(f.get("track_key") or "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", vid): continue
            db.execute("INSERT OR IGNORE INTO faixas(id,titulo,artista,duracao) VALUES(?,?,?,?)", (vid, f.get("title") or vid, f.get("artist") or "", int((f.get("duration_ms") or 0)/1000)))
            db.execute("INSERT OR IGNORE INTO biblioteca(uid,vid) VALUES(?,?)", (s.uid, vid))
            db.execute("UPDATE biblioteca SET favorita=1 WHERE uid=? AND vid=?", (s.uid, vid))

        # Playlists e faixas são mantidas localmente mesmo quando o painel estiver offline.
        pending_deletes = db.execute("SELECT playlist_id FROM playlist_deletions WHERE uid=?", (s.uid,)).fetchall()
        for gone in pending_deletes:
            await sb_request(token, "DELETE", "playlist_tracks", params={"playlist_id":f"eq.{gone['playlist_id']}","user_id":f"eq.{uid}"}, prefer="return=minimal")
            await sb_request(token, "DELETE", "playlists", params={"id":f"eq.{gone['playlist_id']}","user_id":f"eq.{uid}"}, prefer="return=minimal")
        db.execute("DELETE FROM playlist_deletions WHERE uid=?", (s.uid,))
        remote_lists = await sb_request(token, "GET", "playlists", params={"select":"id,name,description,cover_url,is_public,updated_at", "user_id":f"eq.{uid}", "limit":"500"})
        remote_by_id = {str(x.get("id")):x for x in remote_lists}
        local_lists = db.execute("SELECT * FROM playlists_local WHERE uid=?", (s.uid,)).fetchall()
        for pl in local_lists:
            pid=str(pl["id"])
            remote_pl=remote_by_id.get(pid)
            local_updated=str(pl["updated_at"] or "")
            remote_updated=str((remote_pl or {}).get("updated_at") or "")
            seen=db.execute("SELECT valor FROM sync_meta WHERE chave=?",("playlist_seen:"+uid+":"+pid,)).fetchone()
            if not remote_pl and seen and timestamp_epoch(local_updated) <= timestamp_epoch(seen["valor"]):
                # A playlist existia na nuvem e foi apagada em outro aparelho.
                db.execute("DELETE FROM playlist_tracks_local WHERE playlist_id=? AND uid=?",(pid,s.uid))
                db.execute("DELETE FROM playlists_local WHERE id=? AND uid=?",(pid,s.uid))
                continue
            if not remote_pl or timestamp_epoch(local_updated) > timestamp_epoch(remote_updated):
                await sb_request(token, "POST", "playlists?on_conflict=id", payload={"id":pid,"user_id":uid,"name":pl["nome"],"description":pl["descricao"],"cover_url":pl["cover_url"],"is_public":bool(pl["is_public"]),"updated_at":local_updated or utc_iso()}, prefer="resolution=merge-duplicates,return=minimal")
        remote_lists = await sb_request(token, "GET", "playlists", params={"select":"id,name,description,cover_url,is_public,updated_at", "user_id":f"eq.{uid}", "limit":"500"})
        for pl in remote_lists:
            db.execute("INSERT INTO playlists_local(id,uid,nome,descricao,cover_url,is_public,updated_at) VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET nome=excluded.nome,descricao=excluded.descricao,cover_url=excluded.cover_url,is_public=excluded.is_public,updated_at=excluded.updated_at",
                (pl["id"],s.uid,pl.get("name") or "Playlist",pl.get("description") or "",pl.get("cover_url") or "",int(bool(pl.get("is_public"))),pl.get("updated_at")))
            db.execute("INSERT INTO sync_meta(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",("playlist_seen:"+uid+":"+str(pl["id"]),str(pl.get("updated_at") or utc_iso())))
        pending_track_deletes=db.execute("SELECT track_id FROM playlist_track_deletions WHERE uid=?",(s.uid,)).fetchall()
        for gone in pending_track_deletes:
            await sb_request(token,"DELETE","playlist_tracks",params={"id":f"eq.{gone['track_id']}","user_id":f"eq.{uid}"},prefer="return=minimal")
        db.execute("DELETE FROM playlist_track_deletions WHERE uid=?",(s.uid,))
        remote_tracks = await sb_request(token, "GET", "playlist_tracks", params={"select":"id,playlist_id,track_key,title,artist,album,duration_ms,artwork_url,source_url,position", "user_id":f"eq.{uid}", "limit":"5000"})
        remote_track_ids={str(x.get("id")) for x in remote_tracks}
        local_tracks = db.execute("SELECT * FROM playlist_tracks_local WHERE uid=?", (s.uid,)).fetchall()
        for tr in local_tracks:
            tid=str(tr["id"])
            seen=db.execute("SELECT 1 FROM sync_meta WHERE chave=?",("playlist_track_seen:"+uid+":"+tid,)).fetchone()
            if seen and tid not in remote_track_ids:
                # Faixa removida da playlist em outro dispositivo.
                db.execute("DELETE FROM playlist_tracks_local WHERE id=? AND uid=?",(tid,s.uid))
                continue
            await sb_request(token, "POST", "playlist_tracks?on_conflict=id", payload={"id":tid,"playlist_id":tr["playlist_id"],"user_id":uid,"track_key":tr["vid"],"title":tr["titulo"],"artist":tr["artista"],"album":tr["album"],"duration_ms":int(tr["duracao"] or 0)*1000,"artwork_url":tr["artwork_url"],"source_url":tr["source_url"],"position":tr["position"]}, prefer="resolution=merge-duplicates,return=minimal")
        remote_tracks = await sb_request(token, "GET", "playlist_tracks", params={"select":"id,playlist_id,track_key,title,artist,album,duration_ms,artwork_url,source_url,position", "user_id":f"eq.{uid}", "limit":"5000"})
        for tr in remote_tracks:
            if not db.execute("SELECT 1 FROM playlists_local WHERE id=? AND uid=?",(tr.get("playlist_id"),s.uid)).fetchone():
                continue
            db.execute("INSERT INTO sync_meta(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",("playlist_track_seen:"+uid+":"+str(tr.get("id")),"1"))
            vid = str(tr.get("track_key") or "")
            if not vid or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", vid): continue
            db.execute("INSERT OR IGNORE INTO faixas(id,titulo,artista,duracao) VALUES(?,?,?,?)", (vid,tr.get("title") or vid,tr.get("artist") or "",int((tr.get("duration_ms") or 0)/1000)))
            db.execute("INSERT INTO playlist_tracks_local(id,playlist_id,uid,vid,titulo,artista,album,duracao,artwork_url,source_url,position) VALUES(?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET titulo=excluded.titulo,artista=excluded.artista,position=excluded.position",
                (tr["id"],tr["playlist_id"],s.uid,vid,tr.get("title") or vid,tr.get("artist") or "",tr.get("album") or "",int((tr.get("duration_ms") or 0)/1000),tr.get("artwork_url") or "",tr.get("source_url") or "",int(tr.get("position") or 0)))

        # Histórico remoto é preservado; envia entradas locais ainda não vistas (fingerprint idempotente).
        remote_hist = await sb_request(token, "GET", "play_history", params={"select":"track_key,title,artist,played_at", "user_id":f"eq.{uid}", "order":"played_at.desc", "limit":"1000"})
        known_history = {(x.get("track_key"), str(x.get("played_at") or "")[:19]) for x in remote_hist}
        for h in list(s.historico)[:30]:
            played = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(h.get("quando") or time.time())))
            fingerprint = f"history:{uid}:{h['id']}:{played}"
            sent = db.execute("SELECT 1 FROM sync_meta WHERE chave=?", (fingerprint,)).fetchone()
            if not sent and (h["id"], played[:19]) not in known_history:
                await sb_request(token, "POST", "play_history", payload={"user_id":uid,"track_key":h["id"],"title":h.get("titulo"),"artist":h.get("artista"),"played_at":played}, prefer="return=minimal")
            db.execute("INSERT OR IGNORE INTO sync_meta(chave,valor) VALUES(?, '1')", (fingerprint,))
        # Traz também o histórico dos outros dispositivos para a biblioteca e o overlay local.
        remote_items=[]
        remote_play_counts={}
        for h in remote_hist:
            vid=str(h.get("track_key") or "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}",vid): continue
            db.execute("INSERT OR IGNORE INTO faixas(id,titulo,artista,duracao) VALUES(?,?,?,0)",(vid,h.get("title") or vid,h.get("artist") or ""))
            db.execute("INSERT OR IGNORE INTO biblioteca(uid,vid) VALUES(?,?)",(s.uid,vid))
            try: stamp=time.mktime(time.strptime(str(h.get("played_at"))[:19],"%Y-%m-%dT%H:%M:%S"))
            except Exception: stamp=time.time()
            remote_play_counts[vid]=remote_play_counts.get(vid,0)+1
            db.execute("UPDATE biblioteca SET ultima=MAX(ultima,?) WHERE uid=? AND vid=?",(stamp,s.uid,vid))
            remote_items.append({"id":vid,"titulo":h.get("title") or vid,"artista":h.get("artist") or "","duracao":0,"por":"","quando":stamp})
        for vid,count in remote_play_counts.items():
            db.execute("UPDATE biblioteca SET tocadas=MAX(tocadas,?) WHERE uid=? AND vid=?",(count,s.uid,vid))
        combined={x.get("id"):x for x in remote_items}
        for h in list(s.historico): combined.setdefault(h.get("id"),h)
        s.historico=deque(sorted(combined.values(),key=lambda x:float(x.get("quando") or 0),reverse=True)[:30],maxlen=30)

        # Um registro de dispositivo por instalação (UUID persistido no SQLite).
        device_id = _device_id(uid)
        await sb_request(token, "POST", "devices?on_conflict=id", payload={"id":device_id,"user_id":uid,"device_name":"VYBE Android","last_seen":utc_iso()}, prefer="resolution=merge-duplicates,return=minimal")
        db.commit()
        return {"ok":True,"favoritos":len(remote_favs),"playlists":len(remote_lists),"faixas_playlist":len(remote_tracks),"historico_remoto":len(remote_hist)}
    except Exception as e:
        db.rollback()
        print("[Supabase sync]", repr(e))
        return erro("Falha na sincronização: " + str(e)[:220], 502)


async def _settings_da_conta(token, uid):
    """JSON de ajustes da conta, ou None quando a consulta falha."""
    linhas = await sb_request(token, "GET", "user_settings",
                              params={"select": "settings", "user_id": f"eq.{uid}", "limit": "1"})
    if linhas and isinstance(linhas[0], dict) and isinstance(linhas[0].get("settings"), dict):
        return dict(linhas[0]["settings"])
    return None




@app.post("/api/remoto")
async def api_remoto_enviar(req: Request):
    """Manda um comando para o outro aparelho da mesma conta (play, pause, pular...)."""
    s = auth(req)
    d = await req.json()
    comando = str(d.get("comando") or "").strip().lower()
    if comando not in COMANDOS_REMOTOS:
        return erro("Comando remoto inválido.")
    if not (s.supabase_uid and s.supabase_token):
        return erro("Entre na conta VYBE para controlar outro aparelho.", 401)
    if comando == "volume":
        try:
            volume = max(0, min(130, int(d.get("volume", s.volume))))
        except (TypeError, ValueError):
            return erro("Volume inválido.")
    try:
        # Lê antes de gravar: o JSON também guarda ajustes e a fila do outro aparelho.
        atual = await _settings_da_conta(s.supabase_token, s.supabase_uid)
        existe = atual is not None
        atual = dict(atual or s.cfg)
        atual[REMOTO_CHAVE] = {"comando": comando, "de": _device_id(s.supabase_uid),
                               "ts": utc_iso(), "executado": False}
        if comando == "volume":
            atual[REMOTO_CHAVE]["volume"] = volume
        if existe:
            await sb_request(s.supabase_token, "PATCH", "user_settings",
                             params={"user_id": f"eq.{s.supabase_uid}"},
                             payload={"settings": atual}, prefer="return=minimal")
        else:
            # Primeira vez da conta: sem a linha, o PATCH não teria onde gravar.
            await sb_request(s.supabase_token, "POST", "user_settings?on_conflict=user_id",
                             payload={"user_id": s.supabase_uid, "settings": atual,
                                      "updated_at": utc_iso()},
                             prefer="resolution=merge-duplicates,return=minimal")
    except Exception as exc:
        registrar_erro("remoto_enviar", exc)
        return erro("Não foi possível enviar o comando agora.", 502)
    return {"ok": True, "comando": comando}




@app.get("/api/remoto")
async def api_remoto_receber(req: Request):
    """Consultado pelo aparelho que obedece: executa o comando pendente uma única vez."""
    s = auth(req)
    if not (s.supabase_uid and s.supabase_token):
        return {"ok": True, "comando": ""}
    try:
        atual = await _settings_da_conta(s.supabase_token, s.supabase_uid)
    except Exception as exc:
        registrar_erro("remoto_receber", exc)
        return {"ok": False, "comando": "", "erro": "Não foi possível consultar agora."}
    remoto = (atual or {}).get(REMOTO_CHAVE)
    if not isinstance(remoto, dict) or not remoto.get("comando"):
        return {"ok": True, "comando": ""}
    if remoto.get("executado") or remoto.get("de") == _device_id(s.supabase_uid):
        return {"ok": True, "comando": ""}
    aplicado = _executar_comando(s, remoto)
    atual[REMOTO_CHAVE] = {**remoto, "executado": True, "executado_em": utc_iso()}
    try:
        await sb_request(s.supabase_token, "PATCH", "user_settings",
                         params={"user_id": f"eq.{s.supabase_uid}"},
                         payload={"settings": atual}, prefer="return=minimal")
    except Exception as exc:
        registrar_erro("remoto_marcar", exc)
    return {"ok": True, "comando": str(remoto.get("comando")), "aplicado": aplicado}




@app.get("/api/admin/usuarios")
async def api_admin_usuarios(req: Request):
    """Contas e uso (playlists, escutas, último acesso). Só o papel admin do JWT entra."""
    s = auth(req)
    if not s.supabase_token or not eh_admin(s.supabase_token):
        return erro("Apenas o administrador pode ver a lista de usuários.", 403)
    token = s.supabase_token
    try:
        perfis = await sb_request(token, "GET", "profiles",
                                  params={"select": "id,display_name", "limit": "200"})
    except Exception as exc:
        registrar_erro("admin_perfis", exc)
        return erro("Não foi possível listar as contas.", 502)

    def contar(tabela, campo="user_id"):
        async def _conta():
            try:
                linhas = await sb_request(token, "GET", tabela,
                                          params={"select": campo, "limit": "1000"})
            except Exception as exc:
                registrar_erro("admin_" + tabela, exc)
                return {}
            total = {}
            for linha in linhas or []:
                chave = str(linha.get(campo) or "")
                if chave:
                    total[chave] = total.get(chave, 0) + 1
            return total
        return _conta()

    playlists = await contar("playlists")
    escutas = await contar("play_history")
    dispositivos = await contar("devices")
    usuarios = [{"id": str(p.get("id") or ""),
                 "nome": str(p.get("display_name") or "(sem nome)")[:60],
                 "playlists": playlists.get(str(p.get("id") or ""), 0),
                 "escutas": escutas.get(str(p.get("id") or ""), 0),
                 "dispositivos": dispositivos.get(str(p.get("id") or ""), 0),
                 "sou_eu": str(p.get("id") or "") == s.supabase_uid}
                for p in (perfis or [])]
    aviso = ""
    if len(usuarios) <= 1:
        aviso = ("O Supabase devolveu só a sua conta: para listar todas, crie a política de "
                 "leitura para administradores (supabase/LEIA-ME.md, seção 4).")
    return {"ok": True, "usuarios": usuarios, "total": len(usuarios), "aviso": aviso}


# ---------------- Social Music: perfis, seguir, feed, playlists públicas e ranking ----------------
# Tudo passa pelo JWT do usuário: quem autoriza é o RLS do Supabase (`supabase/social/`).
async def _social(req, acao):
    s = auth(req)
    if not s.supabase_uid or not s.supabase_token:
        # 409 (e não 401) para a tela não confundir "sem conta na nuvem" com sessão expirada.
        return erro("O Social precisa da sua conta VYBE na nuvem. Saia e entre de novo.", 409)
    try:
        return await acao(s)
    except social.SocialError as exc:
        return erro(str(exc), exc.status)
    except Exception as exc:
        registrar_erro("social", exc)
        return erro("O Social não respondeu agora. Tente de novo em instantes.", 502)


@app.get("/api/social/eu")
async def api_social_eu(req: Request):
    async def acao(s):
        await social.garantir_perfil(s.supabase_token, s.supabase_uid, s.nome)
        return await social.eu(s.supabase_token, s.supabase_uid)

    return await _social(req, acao)


@app.post("/api/social/eu")
async def api_social_salvar_eu(req: Request):
    d = await req.json()

    async def acao(s):
        perfil = await social.atualizar_perfil(s.supabase_token, s.supabase_uid,
                                               d if isinstance(d, dict) else {}, s.nome)
        if perfil.get("handle"):
            db.execute("INSERT INTO sync_meta(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                       ("social_handle:" + str(s.supabase_uid), perfil["handle"]))
            db.commit()
        return perfil

    return await _social(req, acao)


@app.get("/api/social/perfil/{handle}")
async def api_social_perfil(handle: str, req: Request):
    async def acao(s):
        perfil = await social.perfil_publico(s.supabase_token, s.supabase_uid, handle)
        perfil["playlists"] = [p for p in await social.minhas_publicas(s.supabase_token, perfil["id"]) if p["publica"]]
        return perfil

    return await _social(req, acao)


@app.get("/api/social/pessoas")
async def api_social_pessoas(req: Request, q: str = "", limite: int = 20):
    async def acao(s):
        pessoas = await social.buscar_pessoas(s.supabase_token, s.supabase_uid, q, limite)
        if not q:
            pessoas = await social.sugestoes(s.supabase_token, s.supabase_uid, limite)
        return {"pessoas": pessoas, "termo": q}

    return await _social(req, acao)


@app.get("/api/social/sugestoes")
async def api_social_sugestoes(req: Request, limite: int = 10):
    async def acao(s):
        return {"pessoas": await social.sugestoes(s.supabase_token, s.supabase_uid, limite)}

    return await _social(req, acao)


@app.get("/api/social/seguindo")
async def api_social_seguindo(req: Request):
    async def acao(s):
        return {"pessoas": await social.quem_sigo(s.supabase_token, s.supabase_uid)}

    return await _social(req, acao)


@app.post("/api/social/seguir")
async def api_social_seguir(req: Request):
    d = await req.json()

    async def acao(s):
        return await social.seguir(s.supabase_token, s.supabase_uid, (d or {}).get("id"))

    return await _social(req, acao)


@app.post("/api/social/deixar")
async def api_social_deixar(req: Request):
    d = await req.json()

    async def acao(s):
        return await social.deixar_de_seguir(s.supabase_token, s.supabase_uid, (d or {}).get("id"))

    return await _social(req, acao)


@app.get("/api/social/feed")
async def api_social_feed(req: Request, aba: str = "seguindo", antes: str = "", limite: int = 20):
    async def acao(s):
        return await social.feed(s.supabase_token, s.supabase_uid, aba, limite, antes)

    return await _social(req, acao)


@app.post("/api/social/publicar")
async def api_social_publicar(req: Request):
    """Publica a faixa que está tocando agora; o áudio vem do estado do servidor."""
    d = await req.json()
    texto = (d or {}).get("texto")

    async def acao(s):
        faixa = s.atual if isinstance(s.atual, dict) else None
        if not faixa or not faixa.get("id"):
            return erro("Coloque uma música para tocar antes de compartilhar.", 400)
        return await social.publicar_faixa(s.supabase_token, s.supabase_uid, faixa, texto)

    return await _social(req, acao)


@app.delete("/api/social/publicacoes/{post_id}")
async def api_social_apagar(post_id: str, req: Request):
    async def acao(s):
        return await social.apagar_post(s.supabase_token, s.supabase_uid, post_id)

    return await _social(req, acao)


@app.get("/api/social/minhas-playlists")
async def api_social_minhas_playlists(req: Request):
    async def acao(s):
        return {"playlists": await social.minhas_publicas(s.supabase_token, s.supabase_uid)}

    return await _social(req, acao)


@app.post("/api/social/publicar-playlist")
async def api_social_publicar_playlist(req: Request):
    d = await req.json()
    playlist_id = str((d or {}).get("playlist_id") or "")
    publica = bool((d or {}).get("publica", True))

    async def acao(s):
        if not db.execute("SELECT id FROM playlists_local WHERE id=? AND uid=?", (playlist_id, s.uid)).fetchone():
            return erro("Playlist não encontrada neste aparelho.", 404)
        # O espelho na nuvem é o que vale para o Social: garante que a playlist exista lá.
        await sincronizar_playlist_nuvem(s, playlist_id)
        return await social.definir_publica(s.supabase_token, s.supabase_uid, playlist_id, publica)

    return await _social(req, acao)


async def sincronizar_playlist_nuvem(s, playlist_id):
    """Empurra uma playlist local para a nuvem antes de publicá-la no Social.

    O `/api/supabase/sync` completo é caro; aqui vai só a playlist pedida e suas faixas,
    para o Social nunca publicar uma playlist que ainda não existe do outro lado.
    """
    lista = db.execute("SELECT id,nome,descricao,cover_url,is_public,updated_at FROM playlists_local "
                       "WHERE id=? AND uid=?", (playlist_id, s.uid)).fetchone()
    if not lista:
        return False
    await social._pedido(s.supabase_token, "POST", "playlists?on_conflict=id",
                         corpo={"id": lista["id"], "user_id": s.supabase_uid, "name": lista["nome"],
                                "description": lista["descricao"], "cover_url": lista["cover_url"],
                                "is_public": bool(lista["is_public"]),
                                "updated_at": lista["updated_at"] or utc_iso()},
                         prefer="resolution=merge-duplicates,return=minimal")
    faixas = db.execute("SELECT * FROM playlist_tracks_local WHERE playlist_id=? AND uid=? ORDER BY position",
                        (playlist_id, s.uid)).fetchall()
    for faixa in faixas:
        await social._pedido(s.supabase_token, "POST", "playlist_tracks?on_conflict=id",
                             corpo={"id": faixa["id"], "playlist_id": playlist_id, "user_id": s.supabase_uid,
                                    "track_key": faixa["vid"], "title": faixa["titulo"],
                                    "artist": faixa["artista"], "album": faixa["album"],
                                    "duration_ms": int(faixa["duracao"] or 0) * 1000,
                                    "artwork_url": faixa["artwork_url"], "source_url": faixa["source_url"],
                                    "position": int(faixa["position"] or 0)},
                             prefer="resolution=merge-duplicates,return=minimal")
    return True


def _chave_salva(uid, playlist_id):
    return "social_salva:" + str(uid) + ":" + str(playlist_id)


@app.get("/api/social/playlist/{playlist_id}")
async def api_social_playlist(playlist_id: str, req: Request):
    async def acao(s):
        dados = await social.playlist_compartilhada(s.supabase_token, playlist_id)
        salva = db.execute("SELECT valor FROM sync_meta WHERE chave=?", (_chave_salva(s.supabase_uid, playlist_id),)).fetchone()
        local = salva["valor"] if salva else ""
        dados["salva_local"] = local if local and db.execute(
            "SELECT id FROM playlists_local WHERE id=? AND uid=?", (local, s.uid)).fetchone() else ""
        dados["sou_dono"] = dados["dono"].get("id") == str(s.supabase_uid)
        return dados

    return await _social(req, acao)


@app.post("/api/social/salvar-playlist")
async def api_social_salvar_playlist(req: Request):
    """Copia uma playlist compartilhada para a biblioteca local, sem duplicar faixa."""
    d = await req.json()
    playlist_id = str((d or {}).get("id") or "")

    async def acao(s):
        dados = await social.playlist_compartilhada(s.supabase_token, playlist_id)
        chave = _chave_salva(s.supabase_uid, playlist_id)
        marcado = db.execute("SELECT valor FROM sync_meta WHERE chave=?", (chave,)).fetchone()
        local = str(marcado["valor"]) if marcado else ""
        if not local or not db.execute("SELECT id FROM playlists_local WHERE id=? AND uid=?", (local, s.uid)).fetchone():
            local = str(uuid.uuid4())
            nome_copia = dados["nome"][:80] or "Playlist"
            db.execute("INSERT INTO playlists_local(id,uid,nome,descricao,cover_url,is_public,updated_at) VALUES(?,?,?,?,?,0,?)",
                       (local, s.uid, nome_copia, dados["descricao"][:300], dados["capa"][:1000],
                        time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
        existentes = {r["vid"] for r in db.execute(
            "SELECT vid FROM playlist_tracks_local WHERE playlist_id=? AND uid=?", (local, s.uid)).fetchall()}
        pos = db.execute("SELECT COALESCE(MAX(position),-1)+1 FROM playlist_tracks_local WHERE playlist_id=?",
                         (local,)).fetchone()[0]
        novas = 0
        for faixa in dados["faixas"]:
            vid = faixa["id"]
            if vid in existentes:
                continue
            db.execute("INSERT OR IGNORE INTO faixas(id,titulo,artista,duracao) VALUES(?,?,?,?)",
                       (vid, faixa["titulo"] or vid, faixa["artista"], faixa["duracao"]))
            db.execute("INSERT INTO playlist_tracks_local(id,playlist_id,uid,vid,titulo,artista,album,duracao,artwork_url,source_url,position) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                       (str(uuid.uuid4()), local, s.uid, vid, faixa["titulo"] or vid, faixa["artista"],
                        faixa["album"], faixa["duracao"], faixa["artwork_url"], faixa["source_url"], pos))
            pos += 1
            novas += 1
        db.execute("INSERT INTO sync_meta(chave,valor) VALUES(?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor",
                   (chave, local))
        db.execute("UPDATE playlists_local SET updated_at=? WHERE id=? AND uid=?",
                   (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), local, s.uid))
        db.commit()
        return {"ok": True, "id": local, "novas": novas, "faixas": len(dados["faixas"]),
                "nome": dados["nome"], "sou_dono": dados["dono"].get("id") == str(s.supabase_uid)}

    return await _social(req, acao)


@app.get("/api/social/em-alta")
async def api_social_em_alta(req: Request, limite: int = 20):
    async def acao(s):
        return await social.em_alta(s.supabase_token, limite)

    return await _social(req, acao)


@app.post("/api/social/tocar")
async def api_social_tocar(req: Request):
    """Toca uma faixa que veio do Social, cadastrando os metadados mínimos no aparelho."""
    s = auth(req)
    d = await req.json() or {}
    vid = str(d.get("id") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", vid):
        return erro("Faixa inválida.")
    if not db.execute("SELECT id FROM faixas WHERE id=?", (vid,)).fetchone():
        db.execute("INSERT OR IGNORE INTO faixas(id,titulo,artista,duracao) VALUES(?,?,?,?)",
                   (vid, str(d.get("titulo") or vid)[:200], str(d.get("artista") or "")[:200],
                    int(d.get("duracao") or 0)))
        db.commit()
    f = db.execute("SELECT * FROM faixas WHERE id=?", (vid,)).fetchone()
    s.fila.insert(0, {"id": f["id"], "titulo": f["titulo"], "artista": f["artista"],
                      "duracao": f["duracao"], "por": "social", "tid": "social",
                      "avatar": "", "pedido_em": time.time()})
    s.salvar_player(forcar=True)
    if s.tocando and s.evt_fim:
        s.evt_fim.set()
    s.acordar.set()
    return {"ok": True, "msg": "Reprodução iniciada"}


# ---------------- tags (catálogo e concessão: só administração) ----------------
def _somente_admin(req: Request, acao: str):
    """Devolve a sessão quando é admin; caso contrário, a resposta de erro."""
    s = auth(req)
    if not s.supabase_token or not eh_admin(s.supabase_token):
        return s, erro(f"Apenas o administrador {acao} tags.", 403)
    return s, None


@app.get("/api/social/tags")
async def api_social_tags(req: Request):
    s = auth(req)
    if not s.supabase_token:
        return {"conhecidas": {k: v["rotulo"] for k, v in social.TAGS_CONHECIDAS.items()},
                "sou_admin": False}
    catalogo = await social.catalogo_tags(s.supabase_token)
    return {"conhecidas": {k: v["rotulo"] for k, v in catalogo.items()},
            "sou_admin": eh_admin(s.supabase_token)}


@app.get("/api/admin/tags")
async def api_admin_tags_listar(req: Request):
    s, falha = _somente_admin(req, "gerencia")
    if falha:
        return falha

    async def acao(_s):
        catalogo = await social.catalogo_tags(s.supabase_token, forcar=True)
        uso = await social.uso_das_tags(s.supabase_token)
        lista = [{**tag, "usuarios": uso.get(tag["codigo"], 0)} for tag in catalogo.values()]
        lista.sort(key=lambda tag: (tag["ordem"], tag["codigo"]))
        return {"ok": True, "catalogo": lista}

    return await _social(req, acao)


@app.put("/api/admin/tags/{codigo}")
async def api_admin_tag_salvar(codigo: str, req: Request):
    s, falha = _somente_admin(req, "edita")
    if falha:
        return falha
    d = await req.json() or {}

    async def acao(_s):
        tag = await social.salvar_tag(s.supabase_token, d, codigo)
        return {"ok": True, "tag": tag}

    return await _social(req, acao)


@app.delete("/api/admin/tags/{codigo}")
async def api_admin_tag_apagar(codigo: str, req: Request):
    s, falha = _somente_admin(req, "apaga")
    if falha:
        return falha

    async def acao(_s):
        return await social.apagar_tag(s.supabase_token, codigo)

    return await _social(req, acao)


@app.get("/api/admin/tags/usuarios")
async def api_admin_tags_usuarios(req: Request, busca: str = ""):
    s, falha = _somente_admin(req, "consulta")
    if falha:
        return falha

    async def acao(_s):
        pessoas = await social.usuarios_com_tags(s.supabase_token, busca)
        return {"ok": True, "pessoas": pessoas}

    return await _social(req, acao)


@app.post("/api/admin/tags")
async def api_admin_tag_conceder(req: Request):
    s, falha = _somente_admin(req, "concede")
    if falha:
        return falha
    d = await req.json() or {}
    handle = social.normalizar_handle(d.get("handle"))
    tag = str(d.get("tag") or "").strip().lower()
    motivo = str(d.get("motivo") or "")[:200]

    async def acao(_s):
        catalogo = await social.catalogo_tags(s.supabase_token)
        alvo_tag = catalogo.get(tag)
        if not alvo_tag:
            raise social.SocialError("Tag desconhecida.", 400)
        if not alvo_tag.get("concedivel", True):
            raise social.SocialError("Essa tag não pode ser concedida.", 400)
        alvo = await social._lista(s.supabase_token, "profiles", select="id,handle", handle=f"eq.{handle}", limit=1)
        if not alvo:
            raise social.SocialError("Perfil não encontrado.", 404)
        await social._pedido(s.supabase_token, "POST", "user_tags",
                             corpo={"user_id": alvo[0]["id"], "tag": tag, "granted_by": s.supabase_uid,
                                    "motivo": motivo}, prefer="resolution=merge-duplicates,return=minimal")
        return {"ok": True, "handle": handle, "tag": tag}

    return await _social(req, acao)


@app.delete("/api/admin/tags/{tag}/{handle}")
async def api_admin_tag_revogar(tag: str, handle: str, req: Request):
    s = auth(req)
    if not s.supabase_token or not eh_admin(s.supabase_token):
        return erro("Apenas o administrador revoga tags.", 403)

    async def acao(_s):
        alvo = await social._lista(s.supabase_token, "profiles", select="id", handle=f"eq.{social.normalizar_handle(handle)}", limit=1)
        if not alvo:
            raise social.SocialError("Perfil não encontrado.", 404)
        await social._pedido(s.supabase_token, "PATCH", "user_tags",
                             params={"user_id": f"eq.{alvo[0]['id']}", "tag": f"eq.{str(tag).lower()}"},
                             corpo={"revoked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                    "revoked_by": s.supabase_uid}, prefer="return=minimal")
        return {"ok": True}

    return await _social(req, acao)


@app.get("/api/playlists")
async def api_playlists(req: Request):
    s=auth(req)
    return [dict(r) for r in db.execute("SELECT p.id,p.nome,p.descricao,p.cover_url,p.is_public,p.shuffle,p.repeat_playlist,p.repeat_track,(SELECT COUNT(*) FROM playlist_tracks_local t WHERE t.playlist_id=p.id AND t.uid=p.uid) AS track_count FROM playlists_local p WHERE p.uid=? ORDER BY p.nome",(s.uid,)).fetchall()]

@app.post("/api/playlists")
async def api_playlist_criar(req: Request):
    s=auth(req); d=await req.json(); nome=str(d.get("nome") or "").strip()[:80]
    if not nome: return erro("Informe o nome da playlist.")
    pid=str(uuid.uuid4())
    db.execute("INSERT INTO playlists_local(id,uid,nome,descricao,cover_url,is_public,updated_at) VALUES(?,?,?,?,?,?,?)",(pid,s.uid,nome,str(d.get("descricao") or "")[:300],str(d.get("cover_url") or "")[:1000],int(bool(d.get("is_public"))),time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())))
    db.commit()
    return {"ok":True,"id":pid}

@app.put("/api/playlists/{playlist_id}")
async def api_playlist_renomear(playlist_id: str, req: Request):
    s=auth(req)
    d=await req.json()
    nome=str(d.get("nome") or "").strip()[:80] if "nome" in d else None
    cover_url=d.get("cover_url") if "cover_url" in d else None
    if nome is not None and not nome:
        return erro("Informe um nome para a playlist.")
    if cover_url is not None:
        cover_url=str(cover_url).strip()
        # Aceita capa HTTPS ou imagem JPEG/PNG/WebP em data URI, com limite para não inflar o banco/sync.
        valid_data=cover_url.startswith("data:image/jpeg;base64,") or cover_url.startswith("data:image/png;base64,") or cover_url.startswith("data:image/webp;base64,")
        if cover_url and not (cover_url.startswith("https://") or valid_data):
            return erro("Capa deve ser HTTPS ou imagem local codificada.")
        if len(cover_url)>220000:
            return erro("Imagem muito grande. Use uma capa menor.")
    row=db.execute("SELECT id FROM playlists_local WHERE id=? AND uid=?",(playlist_id,s.uid)).fetchone()
    if not row:
        return erro("Playlist não encontrada.",404)
    sets=[]; vals=[]
    if nome is not None: sets.append("nome=?"); vals.append(nome)
    if cover_url is not None: sets.append("cover_url=?"); vals.append(cover_url)
    if not sets: return erro("Nenhuma alteração informada.")
    sets.append("updated_at=?"); vals.append(time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()))
    vals.extend([playlist_id,s.uid])
    db.execute("UPDATE playlists_local SET "+", ".join(sets)+" WHERE id=? AND uid=?",vals)
    db.commit()
    return {"ok":True,"id":playlist_id,"nome":nome or "","cover_updated":cover_url is not None}


@app.delete("/api/playlists/{playlist_id}")
async def api_playlist_excluir(playlist_id: str, req: Request):
    s=auth(req)
    row=db.execute("SELECT id FROM playlists_local WHERE id=? AND uid=?",(playlist_id,s.uid)).fetchone()
    if not row: return erro("Playlist não encontrada.",404)
    db.execute("INSERT OR IGNORE INTO playlist_deletions(uid,playlist_id) VALUES(?,?)",(s.uid,playlist_id))
    db.execute("DELETE FROM playlist_tracks_local WHERE playlist_id=? AND uid=?",(playlist_id,s.uid))
    db.execute("DELETE FROM playlists_local WHERE id=? AND uid=?",(playlist_id,s.uid)); db.commit()
    return {"ok":True}

@app.post("/api/playlists/{playlist_id}/tracks")
async def api_playlist_add_track(playlist_id: str, req: Request):
    s=auth(req); d=await req.json()
    pl=db.execute("SELECT id FROM playlists_local WHERE id=? AND uid=?",(playlist_id,s.uid)).fetchone()
    if not pl: return erro("Playlist não encontrada.",404)
    vid=str(d.get("id") or "")
    f=db.execute("SELECT * FROM faixas WHERE id=?",(vid,)).fetchone()
    if not f: return erro("Música não encontrada na biblioteca.",404)
    existing=db.execute("SELECT id FROM playlist_tracks_local WHERE playlist_id=? AND uid=? AND vid=? LIMIT 1",(playlist_id,s.uid,vid)).fetchone()
    if existing: return {"ok":True,"ja_existe":True,"id":existing["id"]}
    tid=str(uuid.uuid4()); pos=db.execute("SELECT COALESCE(MAX(position),-1)+1 FROM playlist_tracks_local WHERE playlist_id=?",(playlist_id,)).fetchone()[0]
    db.execute("INSERT INTO playlist_tracks_local(id,playlist_id,uid,vid,titulo,artista,duracao,position) VALUES(?,?,?,?,?,?,?,?)",(tid,playlist_id,s.uid,vid,f["titulo"],f["artista"],f["duracao"],pos))
    db.execute("UPDATE playlists_local SET updated_at=? WHERE id=? AND uid=?",(time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),playlist_id,s.uid)); db.commit()
    recomendador.registrar(db, s.uid, vid, "add_playlist")
    return {"ok":True,"id":tid,"position":pos}

@app.post("/api/playlists/{playlist_id}/tracks/externo")
async def api_playlist_add_externo(playlist_id: str, req: Request):
    """Adiciona à playlist uma faixa que veio da busca na internet (ainda sem áudio baixado)."""
    s = auth(req); d = await req.json()
    if not db.execute("SELECT id FROM playlists_local WHERE id=? AND uid=?", (playlist_id, s.uid)).fetchone():
        return erro("Playlist não encontrada.", 404)
    vid = str(d.get("id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{5,24}", vid):
        return erro("Música inválida.")
    titulo = str(d.get("titulo") or "").strip()[:200] or "Sem título"
    artista = str(d.get("artista") or "").strip()[:200]
    try:
        duracao = max(0, int(d.get("duracao") or 0))
    except (TypeError, ValueError):
        duracao = 0
    db.execute("INSERT OR IGNORE INTO faixas(id,titulo,artista,duracao,arquivo,tamanho,usada) VALUES(?,?,?,?,NULL,0,0)",
               (vid, titulo, artista, duracao))
    if db.execute("SELECT id FROM playlist_tracks_local WHERE playlist_id=? AND uid=? AND vid=? LIMIT 1",
                  (playlist_id, s.uid, vid)).fetchone():
        return {"ok": True, "ja_existe": True}
    tid = str(uuid.uuid4())
    pos = db.execute("SELECT COALESCE(MAX(position),-1)+1 FROM playlist_tracks_local WHERE playlist_id=?",
                     (playlist_id,)).fetchone()[0]
    db.execute("INSERT INTO playlist_tracks_local(id,playlist_id,uid,vid,titulo,artista,duracao,position) VALUES(?,?,?,?,?,?,?,?)",
               (tid, playlist_id, s.uid, vid, titulo, artista, duracao, pos))
    db.execute("UPDATE playlists_local SET updated_at=? WHERE id=? AND uid=?",
               (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), playlist_id, s.uid))
    db.commit()
    return {"ok": True, "id": tid, "position": pos}


@app.post("/api/spotify/playlist")
async def api_spotify_playlist(req: Request):
    auth(req)
    d = await req.json()
    link = str(d.get("url") or "").strip()[:300]
    try:
        dados = await asyncio.to_thread(spotify_lookup.playlist, link, 60)
    except spotify_lookup.ErroSpotify as exc:
        return erro(str(exc))
    except Exception:
        return erro("Não foi possível ler a playlist do Spotify agora.")
    return {"ok": True, **dados}


@app.delete("/api/playlists/{playlist_id}/tracks/{track_id}")
async def api_playlist_track_excluir(playlist_id: str, track_id: str, req: Request):
    s=auth(req)
    row=db.execute("SELECT id FROM playlist_tracks_local WHERE id=? AND playlist_id=? AND uid=?",(track_id,playlist_id,s.uid)).fetchone()
    if not row: return erro("Música não encontrada nesta playlist.",404)
    db.execute("INSERT OR IGNORE INTO playlist_track_deletions(uid,track_id) VALUES(?,?)",(s.uid,track_id))
    db.execute("DELETE FROM playlist_tracks_local WHERE id=? AND playlist_id=? AND uid=?",(track_id,playlist_id,s.uid))
    db.execute("UPDATE playlists_local SET updated_at=? WHERE id=? AND uid=?",(utc_iso(),playlist_id,s.uid)); db.commit()
    return {"ok":True}

@app.patch("/api/faixas/{vid}")
async def api_faixa_editar(vid: str, req: Request):
    """Corrige título/artista de uma faixa e propaga para as playlists da conta."""
    s = auth(req)
    try:
        d = await req.json()
    except Exception:
        return erro("Corpo JSON inválido.")
    if not isinstance(d, dict):
        return erro("Corpo JSON inválido.")
    if not db.execute("SELECT 1 FROM faixas WHERE id=?", (vid,)).fetchone():
        return erro("Música não encontrada na biblioteca.", 404)
    titulo = str(d.get("titulo") or "").strip()[:200]
    artista = str(d.get("artista") or "").strip()[:200]
    if not titulo:
        return erro("O título não pode ficar vazio.")
    db.execute("UPDATE faixas SET titulo=?, artista=? WHERE id=?", (titulo, artista, vid))
    db.execute("UPDATE playlist_tracks_local SET titulo=?, artista=? WHERE vid=? AND uid=?",
               (titulo, artista, vid, s.uid))
    db.commit()
    return {"ok": True, "id": vid, "titulo": titulo, "artista": artista}


@app.post("/api/faixas/{vid}/feedback")
async def api_faixa_feedback(vid: str, req: Request):
    """Gosta/não gosta explícito: vira sinal `favor`/`desfavor` do recomendador."""
    s = auth(req)
    d = await _corpo(req)
    if "gostei" not in d:
        return erro("Informe se gostou da música.")
    if not db.execute("SELECT 1 FROM faixas WHERE id=?", (vid,)).fetchone():
        return erro("Música não encontrada na biblioteca.", 404)
    gostei = bool(d.get("gostei"))
    recomendador.registrar(db, s.uid, vid, "favor" if gostei else "desfavor")
    return {"ok": True, "id": vid, "gostei": gostei}


def _chave_duplicado(titulo, artista):
    """Chave sem acento, caixa e pontuação: "Café!" e "cafe" caem na mesma."""
    def chave(valor):
        texto = unicodedata.normalize("NFKD", str(valor or "")).encode("ascii", "ignore").decode()
        return " ".join(_normalizar_termo(texto))
    return chave(titulo) + "|" + chave(artista)


@app.post("/api/playlists/{playlist_id}/duplicados/remover")
async def api_playlist_duplicados_remover(playlist_id: str, req: Request):
    """Remove repetições (mesmo título e artista) mantendo a primeira ocorrência."""
    s = auth(req)
    if not db.execute("SELECT 1 FROM playlists_local WHERE id=? AND uid=?",
                      (playlist_id, s.uid)).fetchone():
        return erro("Playlist não encontrada.", 404)
    linhas = db.execute("SELECT id,vid,titulo,artista FROM playlist_tracks_local "
                        "WHERE playlist_id=? AND uid=? ORDER BY position, rowid",
                        (playlist_id, s.uid)).fetchall()
    vistos, repetidos = set(), []
    for linha in linhas:
        chave = _chave_duplicado(linha["titulo"], linha["artista"]) or str(linha["vid"])
        if chave in vistos:
            repetidos.append(linha["id"])
        else:
            vistos.add(chave)
    for tid in repetidos:
        db.execute("INSERT OR IGNORE INTO playlist_track_deletions(uid,track_id) VALUES(?,?)", (s.uid, tid))
        db.execute("DELETE FROM playlist_tracks_local WHERE id=? AND playlist_id=? AND uid=?",
                   (tid, playlist_id, s.uid))
    if repetidos:
        db.execute("UPDATE playlists_local SET updated_at=? WHERE id=? AND uid=?",
                   (utc_iso(), playlist_id, s.uid))
        db.commit()
    return {"ok": True, "removidos": len(repetidos), "restantes": len(linhas) - len(repetidos)}


@app.get("/api/playlists/{playlist_id}/tracks")
async def api_playlist_tracks(playlist_id: str, req: Request):
    s=auth(req)
    if not db.execute("SELECT 1 FROM playlists_local WHERE id=? AND uid=?",(playlist_id,s.uid)).fetchone(): return erro("Playlist não encontrada.",404)
    return [dict(r) for r in db.execute("SELECT * FROM playlist_tracks_local WHERE playlist_id=? AND uid=? ORDER BY position",(playlist_id,s.uid)).fetchall()]

@app.post("/api/playlists/{playlist_id}/play")
async def api_playlist_play(playlist_id: str, req: Request):
    s=auth(req)
    d=await req.json() if req.headers.get("content-length") else {}
    if not db.execute("SELECT 1 FROM playlists_local WHERE id=? AND uid=?",(playlist_id,s.uid)).fetchone():
        return erro("Playlist não encontrada.",404)
    rows=db.execute("SELECT * FROM playlist_tracks_local WHERE playlist_id=? AND uid=? ORDER BY position",(playlist_id,s.uid)).fetchall()
    tracks=[]
    for r in rows:
        vid=r["vid"]
        f=db.execute("SELECT * FROM faixas WHERE id=?",(vid,)).fetchone()
        if f:
            tracks.append({"id":f["id"],"titulo":f["titulo"],"artista":f["artista"],"duracao":f["duracao"],"por":"playlist","tid":"playlist","avatar":"","pedido_em":time.time(),"playlist_id":playlist_id})
        elif vid:
            tracks.append({"id":vid,"titulo":r["titulo"],"artista":r["artista"],"duracao":r["duracao"] or 0,"por":"playlist","tid":"playlist","avatar":"","pedido_em":time.time(),"playlist_id":playlist_id})
    if not tracks:
        return erro("Esta playlist não possui músicas reproduzíveis.")
    s.shuffle=bool(d.get("shuffle",False))
    s.repeat_playlist=bool(d.get("repeat_playlist",False))
    s.repeat_track=bool(d.get("repeat_track",False))
    db.execute("UPDATE playlists_local SET shuffle=?,repeat_playlist=?,repeat_track=?,updated_at=? WHERE id=? AND uid=?",
               (int(s.shuffle),int(s.repeat_playlist),int(s.repeat_track),utc_iso(),playlist_id,s.uid))
    db.commit()
    s.playlist_repeat_id=playlist_id if s.repeat_playlist else None
    s.active_playlist_id=playlist_id
    s.playlist_repeat_tracks=[dict(x) for x in tracks]
    play_order=[dict(x) for x in tracks]
    if s.shuffle:
        random.shuffle(play_order)
    # A seleção explícita substitui a fila pendente e inicia pela primeira faixa.
    s.fila=play_order
    if s.tocando and s.evt_fim:
        s.evt_fim.set()
    s.acordar.set()
    return {"ok":True,"count":len(tracks),"shuffle":s.shuffle,"repeat_playlist":s.repeat_playlist,"repeat_track":s.repeat_track}

@app.post("/api/playlist-modes")
async def api_playlist_modes(req: Request):
    s=auth(req); d=await req.json()
    s.shuffle=bool(d.get("shuffle",s.shuffle))
    s.repeat_playlist=bool(d.get("repeat_playlist",s.repeat_playlist))
    s.repeat_track=bool(d.get("repeat_track",s.repeat_track))
    playlist_id=str(d.get("playlist_id") or "")
    if playlist_id:
        cur=db.execute("UPDATE playlists_local SET shuffle=?,repeat_playlist=?,repeat_track=?,updated_at=? WHERE id=? AND uid=?",
                       (int(s.shuffle),int(s.repeat_playlist),int(s.repeat_track),utc_iso(),playlist_id,s.uid))
        if not cur.rowcount: return erro("Playlist não encontrada.",404)
        db.commit()
        s.playlist_repeat_id=playlist_id if s.repeat_playlist else None
        s.active_playlist_id=playlist_id
        if s.repeat_playlist and not s.playlist_repeat_tracks:
            rows=db.execute("SELECT * FROM playlist_tracks_local WHERE playlist_id=? AND uid=? ORDER BY position",(playlist_id,s.uid)).fetchall()
            s.playlist_repeat_tracks=[{"id":r["vid"],"titulo":r["titulo"],"artista":r["artista"],"duracao":r["duracao"] or 0,"por":"playlist","tid":"playlist","avatar":"","pedido_em":time.time(),"playlist_id":playlist_id} for r in rows]
    if s.shuffle and s.active_playlist_id:
        pendentes=[x for x in s.fila if x.get("playlist_id")==s.active_playlist_id]
        outros=[x for x in s.fila if x.get("playlist_id")!=s.active_playlist_id]
        random.shuffle(pendentes)
        s.fila=outros+pendentes
    if not s.repeat_playlist:
        s.playlist_repeat_id=None
        s.playlist_repeat_tracks=[]
    return {"ok":True,"shuffle":s.shuffle,"repeat_playlist":s.repeat_playlist,"repeat_track":s.repeat_track}

@app.post("/api/modos")
async def api_modos(req: Request):
    """Aleatório e repetir do player quando não há playlist em foco.

    Fora de uma playlist os modos valem para a fila inteira: ligar o aleatório
    embaralha o que ainda vai tocar, e "repetir tudo" recomeça a rodada no fim.
    """
    s = auth(req)
    d = await req.json()
    embaralhar = bool(d.get("shuffle", s.shuffle)) and not s.shuffle
    s.shuffle = bool(d.get("shuffle", s.shuffle))
    s.repeat_playlist = bool(d.get("repeat_playlist", s.repeat_playlist))
    s.repeat_track = bool(d.get("repeat_track", s.repeat_track))
    if embaralhar:
        random.shuffle(s.fila)
    if not s.repeat_playlist:
        s.playlist_repeat_id = None
        s.playlist_repeat_tracks = []
    s.salvar_player(forcar=True)
    return {"ok": True, "shuffle": s.shuffle, "repeat_playlist": s.repeat_playlist,
            "repeat_track": s.repeat_track, "fila": len(s.fila)}


@app.post("/api/tocar")
async def api_tocar(req: Request):
    s=auth(req); d=await req.json(); vid=str(d.get("id") or "")
    f=db.execute("SELECT * FROM faixas WHERE id=?",(vid,)).fetchone()
    if not f: return erro("Música não encontrada na biblioteca.",404)
    item={"id":f["id"],"titulo":f["titulo"],"artista":f["artista"],"duracao":f["duracao"],"por":"painel","tid":"painel","avatar":"","pedido_em":time.time()}
    recomendador.registrar_clique(db, s.uid, vid)
    s.fila.insert(0,item)
    s.salvar_player(forcar=True)
    if s.tocando and s.evt_fim: s.evt_fim.set()
    s.acordar.set()
    return {"ok":True,"msg":"Reprodução iniciada"}

@app.post("/api/anterior")
async def api_anterior(req: Request):
    s=auth(req)
    if not _voltar_anterior(s):
        return {"ok":False,"msg":"Não há música anterior no histórico."}
    return {"ok":True}

@app.post("/api/registrar")
async def api_registrar(req: Request):
    d = await req.json()
    # Mesma normalização do @ na nuvem: "Cássio Teste" vira "cassio_teste".
    nome = social.normalizar_handle(str(d.get("nome", "")))
    senha = str(d.get("senha", ""))
    if os.getenv("BOT_LOCAL_ANDROID", "") != "1" and not hmac.compare_digest(str(d.get("convite", "")).encode(), CONVITE.encode()):
        return erro("código de convite inválido")
    if not re.fullmatch(r"[a-z0-9_.]{3,20}", nome):
        return erro("nome de usuário: 3 a 20 letras, números, ponto ou _")
    if len(senha) < 6:
        return erro("a senha precisa ter pelo menos 6 caracteres")
    if db.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] >= MAX_USUARIOS:
        return erro("limite de usuários atingido")
    if db.execute("SELECT 1 FROM usuarios WHERE nome=?", (nome,)).fetchone():
        return erro("esse nome já existe")
    sal = secrets.token_hex(16)
    h = await asyncio.to_thread(hash_senha, senha, sal)
    cur = db.execute(
        "INSERT INTO usuarios(nome,senha,sal,cfg,overlay,criado) VALUES(?,?,?,?,?,?)",
        (nome, h, sal, json.dumps(CFG_PADRAO), secrets.token_urlsafe(12), time.time()))
    db.commit()
    criar_sessao(db.execute("SELECT * FROM usuarios WHERE id=?", (cur.lastrowid,)).fetchone())
    return entrar_como(cur.lastrowid)


@app.post("/api/entrar")
async def api_entrar(req: Request):
    d = await req.json()
    r = db.execute("SELECT * FROM usuarios WHERE nome=?", (social.normalizar_handle(str(d.get("nome", ""))),)).fetchone()
    await asyncio.sleep(0.8)  # atrapalha tentativas em massa
    if not r:
        return erro("usuário ou senha incorretos", 401)
    h = await asyncio.to_thread(hash_senha, str(d.get("senha", "")), r["sal"])
    if not hmac.compare_digest(h, r["senha"]):
        return erro("usuário ou senha incorretos", 401)
    # Sem a sessão em memória o cookie não vale nada: o login local precisa criá-la.
    if r["id"] not in SESSOES:
        await asyncio.to_thread(criar_sessao, r)
    return entrar_como(r["id"])


@app.post("/api/sair")
async def api_sair(req: Request):
    tok = req.cookies.get("sessao")
    if tok:
        db.execute("DELETE FROM sessoes WHERE token=?", (tok,))
        db.commit()
    return {"ok": True}


@app.get("/api/eu")
async def api_eu(req: Request):
    s = auth(req)
    return {"nome": s.nome, "tiktok": s.tiktok, "cfg": s.cfg, "overlay": s.overlay, "ov": s.ov, "ovm": s.ovm}


@app.post("/api/perfil/nome")
async def api_perfil_nome(req: Request):
    s = auth(req)
    d = await req.json()
    try:
        nome = perfil.renomear(db, s.uid, d.get("nome"))
    except perfil.NomeEmUso as exc:
        return erro(str(exc), 409)
    except perfil.NomeInvalido as exc:
        return erro(str(exc), 400)
    s.nome = nome
    if s.supabase_token:
        # espelha no Supabase para o nome valer também num aparelho novo
        try:
            await sb_request(s.supabase_token, "PUT", f"{SUPABASE_URL}/auth/v1/user",
                             payload={"data": {"name": nome, "display_name": nome}})
        except Exception:
            pass
    return {"ok": True, "nome": nome}


@app.post("/api/config")
async def api_config(req: Request):
    s = auth(req)
    d = await req.json()

    def num(k, lo, hi):
        try:
            s.cfg[k] = max(lo, min(hi, int(d.get(k, s.cfg[k]))))
        except (TypeError, ValueError):
            pass

    num("max_duracao", 0, 3600)
    num("max_por_pessoa", 1, 20)
    num("votos_pular", 1, 50)
    for k in ("bloqueadas", "mods"):
        v = d.get(k, s.cfg[k])
        if isinstance(v, str):
            v = v.split(",")
        s.cfg[k] = [x.strip() for x in v if str(x).strip()][:50]
    novo = str(d.get("tiktok", s.tiktok)).strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_.]{0,40}", novo):
        return erro("usuário do TikTok inválido")
    mudou = novo != s.tiktok
    s.tiktok = novo
    s.salvar()
    if mudou:
        s.reiniciar_tiktok()
    return {"ok": True, "msg": "salvo"}


# ---------------- diagnóstico ----------------
def _tamanho_bytes(caminho):
    total = 0
    for raiz, _, arquivos in os.walk(caminho):
        for nome in arquivos:
            try:
                total += os.path.getsize(os.path.join(raiz, nome))
            except OSError:
                continue
    return total


def _mb(valor):
    return round(valor / (1024 * 1024), 1)


def _diagnostico(s):
    def contar(sql, parametros=()):
        try:
            return int(db.execute(sql, parametros).fetchone()[0] or 0)
        except sqlite3.Error:
            return 0

    downloads = _tamanho_bytes(APP_DOWNLOADS_DIR)
    musicas = _tamanho_bytes(MUSIC_DIR)
    banco = BASE / "dados.db"
    banco_bytes = banco.stat().st_size if banco.is_file() else 0
    return {
        "versao": atualizacoes.versao_instalada(BASE),
        "servidor": {"host": os.getenv("HOST", ""),
                     "porta": int(os.getenv("PORT", "0") or 0),
                     "android": os.getenv("BOT_LOCAL_ANDROID") == "1"},
        "cofre": {"disponivel": cofre.disponivel(), "marca": cofre.MARCA},
        "espaco": {"downloads_mb": _mb(downloads), "musicas_mb": _mb(musicas),
                   "banco_mb": _mb(banco_bytes),
                   "total_mb": _mb(downloads + musicas + banco_bytes)},
        "biblioteca": {"faixas": contar("SELECT COUNT(*) FROM faixas"),
                       "playlists": contar("SELECT COUNT(*) FROM playlists_local WHERE uid=?", (s.uid,)),
                       "favoritas": contar("SELECT COUNT(*) FROM biblioteca WHERE uid=? AND favorita=1",
                                           (s.uid,))},
        "banco": {"migracao": migracoes.versao(db)},
        "erros": list(ERROS)[-5:],
        "log": list(s.log)[:15],
    }


@app.get("/api/diagnostico")
async def api_diagnostico(req: Request):
    s = auth(req)
    return {"ok": True, **_diagnostico(s)}


@app.get("/api/diagnostico/log")
async def api_diagnostico_log(req: Request):
    """Texto pronto para colar num relato de problema."""
    s = auth(req)
    d = _diagnostico(s)
    erros = [f"  {e['quando']} {e['onde']} - {e['erro']}" for e in d["erros"]] or ["  (nenhum)"]
    log = [f"  {linha}" for linha in d["log"]] or ["  (vazio)"]
    linhas = [
        "VYBE - diagnóstico",
        f"Versão: {d['versao']['versao']} (code {d['versao']['code']}, {d['versao']['plataforma']})",
        f"Servidor: {d['servidor']['host']}:{d['servidor']['porta']}",
        f"Cofre: {'disponível' if d['cofre']['disponivel'] else 'indisponível'} ({d['cofre']['marca']})",
        f"Espaço: downloads {d['espaco']['downloads_mb']} MB, músicas {d['espaco']['musicas_mb']} MB, "
        f"banco {d['espaco']['banco_mb']} MB (total {d['espaco']['total_mb']} MB)",
        f"Biblioteca: {d['biblioteca']['faixas']} faixas, {d['biblioteca']['playlists']} playlists, "
        f"{d['biblioteca']['favoritas']} favoritas",
        f"Migração do banco: {d['banco']['migracao']}",
        "",
        "Últimos erros:",
        *erros,
        "",
        "Últimas mensagens:",
        *log,
    ]
    return Response("\n".join(linhas) + "\n", media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="vybe-diagnostico.txt"'})


# ---------------- páginas ----------------
@app.get("/", response_class=HTMLResponse)
async def painel():
    # no-store: depois de uma atualização o WebView não pode servir o HTML antigo.
    return HTMLResponse(HTML_PATH.read_text(encoding="utf-8"),
                        headers={"Cache-Control": "no-store"})


PWA_DIR = HTML_PATH.parent


def _asset_painel(pasta, nome, media_type):
    """CSS/JS do painel ficam fora do HTML; só nome simples dentro de BASE."""
    if not re.fullmatch(r"[a-z0-9._-]{1,60}\.(css|js)", nome):
        return Response(status_code=404)
    caminho = PWA_DIR / pasta / nome
    if not caminho.is_file():
        return Response(status_code=404)
    return FileResponse(caminho, media_type=media_type,
                        headers={"Cache-Control": "no-store"})


@app.get("/css/{nome}")
async def css_painel(nome: str):
    return _asset_painel("css", nome, "text/css; charset=utf-8")


@app.get("/js/{nome}")
async def js_painel(nome: str):
    return _asset_painel("js", nome, "text/javascript; charset=utf-8")


@app.get("/fonts/{nome}")
async def fonte_painel(nome: str):
    # Fontes empacotadas (ex.: Inter) — só nome simples dentro de PWA_DIR/fonts.
    if not re.fullmatch(r"[a-z0-9._-]{1,60}\.(woff2|woff|ttf)", nome):
        return Response(status_code=404)
    caminho = PWA_DIR / "fonts" / nome
    if not caminho.is_file():
        return Response(status_code=404)
    return FileResponse(caminho, media_type="font/woff2",
                        headers={"Cache-Control": "no-store"})


@app.get("/manifest.webmanifest")
async def manifest_pwa():
    caminho = PWA_DIR / "manifest.webmanifest"
    if not caminho.is_file():
        return Response(status_code=404)
    return FileResponse(caminho, media_type="application/manifest+json")


@app.get("/icons/{nome}")
async def icone_pwa(nome: str):
    # Ícones do PWA (tela de início do iPhone/Android). Sem subir de pasta: só nome de arquivo.
    if not re.fullmatch(r"[a-z0-9._-]{1,40}\.png", nome):
        return Response(status_code=404)
    caminho = PWA_DIR / "icons" / nome
    if not caminho.is_file():
        return Response(status_code=404)
    return FileResponse(caminho, media_type="image/png")


@app.get("/chat", response_class=HTMLResponse)
async def pagina_chat():
    return CHAT_PATH.read_text(encoding="utf-8")


@app.get("/api/eventos")
async def api_eventos(req: Request, desde: int = 0, t: str = ""):
    if t:  # acesso por token (overlay), sem login
        s = next((x for x in SESSOES.values() if x.overlay == t), None)
        if not s:
            return Response(status_code=404)
    else:
        s = auth(req)
    return {"ultimo": s.ev_id, "eventos": [e for e in s.eventos if e["id"] > desde][-120:]}


def _overlay_html():
    return HTMLResponse(OVERLAY_PATH.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


@app.get("/overlay/{token}", response_class=HTMLResponse)
async def overlay(token: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        return Response(status_code=404)
    return _overlay_html()


@app.get("/overlay/{token}/{vista}", response_class=HTMLResponse)
async def overlay_vista(token: str, vista: str):
    """Mesmo token das outras páginas: /overlay/TOKEN/fila e /overlay/TOKEN/historico."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", token) or vista not in ("agora", "fila", "historico", "unificado", "musicas"):
        return Response(status_code=404)
    if vista == "musicas":
        return HTMLResponse(MUSICAS_PATH.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})
    if vista == "unificado":
        return HTMLResponse(UNIFICADO_PATH.read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})
    return _overlay_html()


@app.get("/api/overlay/{token}")
async def api_overlay(token: str):
    for s in SESSOES.values():
        if s.overlay == token:
            return JSONResponse(s.dados_overlay(), headers={"Cache-Control": "no-store"})
    return Response(status_code=404)


def sessao_por_token(token):
    """Cada token de overlay pertence a UM usuário; só ele (e quem tem o link) vê a fila dele."""
    if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", token):
        return None
    for x in SESSOES.values():
        if x.overlay and hmac.compare_digest(x.overlay.encode(), token.encode()):
            return x
    return None


async def fluxo_ovm(s, desconectou):
    """Server-Sent Events do overlay de músicas: só envia quando algo muda (ou a posição sai do previsto)."""
    sig, ult_t, ult_pos, ult_run = None, 0.0, 0.0, False
    ult_envio = 0.0
    while not await desconectou():
        agora = time.time()
        nova = s.assinatura_ovm()
        pos = s.posicao()
        previsto = ult_pos + (agora - ult_t) if ult_run else ult_pos
        if nova != sig or abs(pos - previsto) > 1.5 or agora - ult_envio > 20:
            d = s.dados_ovm()
            sig, ult_t, ult_pos, ult_run, ult_envio = nova, agora, d["pos"], bool(d["tocando"] and not d["pausado"]), agora
            yield f"data: {json.dumps(d, ensure_ascii=False)}\n\n"
        elif agora - ult_envio > 12:
            ult_envio = agora
            yield ": ping\n\n"
        await asyncio.sleep(0.4)


@app.get("/api/overlay-musicas/{token}")
async def api_ovm_snapshot(token: str):
    s = sessao_por_token(token)
    if not s:
        return Response(status_code=404)
    return JSONResponse(s.dados_ovm(), headers={"Cache-Control": "no-store"})


@app.get("/api/overlay-musicas/{token}/stream")
async def api_ovm_stream(token: str, req: Request):
    s = sessao_por_token(token)
    if not s:
        return Response(status_code=404)
    return StreamingResponse(fluxo_ovm(s, req.is_disconnected), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no",
                                      "Connection": "keep-alive"})


@app.get("/api/overlay-musicas-config")
async def api_ovm_get(req: Request):
    return auth(req).ovm


@app.post("/api/overlay-musicas-config")
async def api_ovm_set(req: Request):
    s = auth(req)
    try:
        d = await req.json()
    except Exception:
        return erro("dados inválidos")
    s.ovm = limpar_ovm(d, s.ovm)
    db.execute("UPDATE usuarios SET ovmcfg=? WHERE id=?", (json.dumps(s.ovm), s.uid))
    db.commit()
    return {"ok": True, "cfg": s.ovm, "msg": "overlay de músicas salvo"}


@app.get("/api/overlay-config")
async def api_ov_get(req: Request):
    return auth(req).ov


@app.post("/api/overlay-config")
async def api_ov_set(req: Request):
    s = auth(req)
    try:
        d = await req.json()
    except Exception:
        return erro("dados inválidos")
    s.ov = limpar_ov(d, s.ov)
    db.execute("UPDATE usuarios SET ovcfg=? WHERE id=?", (json.dumps(s.ov), s.uid))
    db.commit()
    return {"ok": True, "cfg": s.ov, "msg": "overlay salvo"}


@app.get("/api/stats")
async def api_stats(req: Request):
    s = auth(req)
    q = lambda sql, *a: [dict(r) for r in db.execute(sql, a).fetchall()]
    tot = db.execute("SELECT COALESCE(SUM(tocadas),0) t, COUNT(*) n, COALESCE(SUM(favorita),0) f "
                     "FROM biblioteca WHERE uid=?", (s.uid,)).fetchone()
    return {"tocadas": tot["t"], "biblioteca": tot["n"], "favoritas": tot["f"],
            "top": q("SELECT f.id,f.titulo,f.artista,b.tocadas FROM biblioteca b JOIN faixas f ON f.id=b.vid "
                     "WHERE b.uid=? AND b.tocadas>0 ORDER BY b.tocadas DESC, b.ultima DESC LIMIT 5", s.uid),
            "pedidores": q("SELECT MAX(por) por, COUNT(*) n FROM pedidos WHERE uid=? "
                           "AND tid NOT IN ('painel','autoplay') GROUP BY tid ORDER BY n DESC LIMIT 5", s.uid),
            "recentes": q("SELECT titulo,artista,por,tid,quando FROM pedidos WHERE uid=? ORDER BY id DESC LIMIT 8", s.uid)}


@app.post("/api/posicao")
async def api_posicao(req: Request):
    """O painel (que toca o áudio) informa em que segundo a música está."""
    s = auth(req)
    d = await req.json()
    if d.get("seq") == s.seq and s.tocando:
        try:
            s.pos, s.pos_t = max(0.0, float(d.get("pos", 0))), time.time()
            if d.get("dur"):
                s.pos_dur = int(float(d["dur"]))
            s.salvar_player()
        except (TypeError, ValueError):
            pass
    return {"ok": True}


def _audio_local(local, req):
    """Serve o download salvo no app; quando ele está cifrado, decifra durante o envio."""
    caminho, iv = local
    mime = MIMES.get(caminho.suffixes[0].lower() if len(caminho.suffixes) > 1 else caminho.suffix.lower(),
                     "application/octet-stream")
    if not iv:
        return FileResponse(caminho, media_type=mime)
    if not cofre.disponivel():
        # Sem a chave do Keystore (ex.: servidor de PC) o conteúdo não é decifrável.
        return Response(status_code=409, content="Áudio protegido: reprodução só no aplicativo Android.")
    total = caminho.stat().st_size
    pedido = req.headers.get("range")
    trecho = cofre.faixa(pedido, total) if pedido else None
    if pedido and trecho is None:
        return Response(status_code=416, headers={"Content-Range": f"bytes */{total}"})
    inicio, fim = trecho if trecho else (0, total - 1)
    tamanho = fim - inicio + 1
    cabecalhos = {"Accept-Ranges": "bytes", "Content-Length": str(tamanho), "Content-Type": mime}
    if trecho:
        cabecalhos["Content-Range"] = f"bytes {inicio}-{fim}/{total}"
    if req.method == "HEAD":
        return Response(status_code=206 if trecho else 200, headers=cabecalhos)

    def gerar():
        try:
            yield from cofre.ler(caminho, iv, inicio, tamanho)
        except Exception as exc:
            print(f"(cofre) falha ao decifrar {caminho.name}: {str(exc)[:140]}")

    return StreamingResponse(gerar(), status_code=206 if trecho else 200, headers=cabecalhos)


@app.api_route("/audio/{vid}", methods=["GET", "HEAD"])
async def audio(vid: str, req: Request):
    auth(req)
    local = download_local(vid)
    if local:
        return _audio_local(local, req)
    if STREAMING:
        try:
            url, h = await resolver(vid)
        except Exception:
            return Response(status_code=502)
        headers = {k: v for k, v in h.items() if k.lower() in ("user-agent", "accept", "accept-language")}
        # Sem "identity" o CDN comprime o manifesto HLS e os bytes crus chegariam ao player.
        headers["accept-encoding"] = "identity"
        if req.headers.get("range"):
            headers["Range"] = req.headers["range"]
        cli = httpx.AsyncClient(timeout=30, follow_redirects=True)
        try:
            up = await cli.send(cli.build_request("GET", url, headers=headers), stream=True)
        except Exception:
            await cli.aclose()
            _urls.pop(vid, None)
            return Response(status_code=502)
        if up.status_code >= 400:
            await up.aclose()
            await cli.aclose()
            _urls.pop(vid, None)
            return Response(status_code=502)
        hdr = {k: up.headers[k] for k in ("content-type", "content-length", "content-range",
                                          "accept-ranges", "content-encoding")
               if k in up.headers}

        async def gen():
            try:
                async for chunk in up.aiter_raw():
                    yield chunk
            except Exception:
                # Stream cortado no meio (rede mudou, link venceu): esquece o link para a
                # próxima tentativa resolver de novo, em vez de repetir o mesmo erro.
                _urls.pop(vid, None)
                raise
            finally:
                await up.aclose()
                await cli.aclose()

        return StreamingResponse(gen(), status_code=up.status_code, headers=hdr)
    r = db.execute("SELECT arquivo FROM faixas WHERE id=?", (vid,)).fetchone()
    if not r or not r["arquivo"] or not Path(r["arquivo"]).exists():
        return Response(status_code=404)
    return FileResponse(r["arquivo"], media_type=MIMES.get(Path(r["arquivo"]).suffix.lower(),
                                                           "application/octet-stream"))


# ---------------- SpotDL: identificação, metadados e download ----------------
@app.get("/api/spotdl/status")
async def api_spotdl_status(req: Request):
    auth(req)
    return {"ok": True, "configurado": SPOTDL.configurado,
            "funcao": "identificacao_e_download",
            "download_habilitado": True,
            "motor_download": "spotdl" if SPOTDL.configurado else "interno"}


@app.post("/api/spotdl/metadata")
async def api_spotdl_metadata(req: Request):
    auth(req)
    try:
        dados = await req.json()
    except Exception:
        return JSONResponse({"ok": False, "erro": "Corpo JSON inválido."}, status_code=400)
    url = str(dados.get("url") or "")[:500] if isinstance(dados, dict) else ""
    try:
        musicas = await SPOTDL.identificar(url)
        return {"ok": True, "musicas": musicas}
    except ValueError as exc:
        return JSONResponse({"ok": False, "erro": str(exc)}, status_code=422)
    except SpotDLIndisponivel as exc:
        return JSONResponse({"ok": False, "erro": str(exc)}, status_code=503)


# ---------------- catálogo e download autorizado Wikimedia Commons ----------------
@app.get("/api/commons/status")
async def api_commons_status(req: Request):
    auth(req)
    return {"ok": True, "configurado": True, "provedor": "Wikimedia Commons",
            "politica": "somente áudio com licença CC0, CC BY ou CC BY-SA e atribuição"}


@app.post("/api/commons/buscar")
async def api_commons_buscar(req: Request):
    auth(req)
    try:
        dados = await req.json()
    except Exception:
        return JSONResponse({"ok": False, "erro": "Corpo JSON inválido."}, status_code=400)
    if not isinstance(dados, dict):
        return JSONResponse({"ok": False, "erro": "Informe título e artista."}, status_code=400)
    titulo = str(dados.get("titulo") or "")[:140]
    artista = str(dados.get("artista") or "")[:140]
    try:
        resultados = await asyncio.to_thread(COMMONS.search, titulo, artista, 12)
        return {"ok": True, "resultados": resultados}
    except ValueError as exc:
        return JSONResponse({"ok": False, "erro": str(exc)}, status_code=422)
    except ProviderError as exc:
        return JSONResponse({"ok": False, "erro": str(exc)}, status_code=503)


@app.post("/api/download/commons/iniciar")
async def api_dl_commons_iniciar(req: Request):
    sessao = auth(req)
    try:
        dados = await req.json()
    except Exception:
        return JSONResponse({"ok": False, "erro": "Corpo JSON inválido."}, status_code=400)
    if not isinstance(dados, dict) or dados.get("confirmou_licenca") is not True:
        return JSONResponse({"ok": False, "erro": "Confirme que verificou a licença e a autoria na página do arquivo."}, status_code=400)
    try:
        # Reconsulta os metadados oficiais. O cliente não pode enviar uma URL arbitrária.
        item = await asyncio.to_thread(COMMONS.get_authorized_file, dados.get("page_id"))
        token, duplicado = GER_DL.iniciar_provedor(
            sessao.uid, "commons", item["id"], item["titulo"], item["artista"],
            item["album"], item["duracao"], item["licenca_url"], item["fonte_url"],
            item["atribuicao"], item["licenca_nome"])
        return {"ok": True, "token": token, "duplicado": duplicado,
                "titulo": item["titulo"], "artista": item["artista"],
                "licenca_url": item["licenca_url"], "fonte_url": item["fonte_url"],
                "atribuicao": item["atribuicao"], "licenca_nome": item["licenca_nome"]}
    except ValueError as exc:
        return JSONResponse({"ok": False, "erro": str(exc)}, status_code=422)
    except PermissionError as exc:
        return JSONResponse({"ok": False, "erro": str(exc)}, status_code=403)
    except ProviderError as exc:
        return JSONResponse({"ok": False, "erro": str(exc)}, status_code=503)


# ---------------- download MANUAL e AUTOMÁTICO ----------------
def _iniciar_download_spotdl(sessao, spotify_url, titulo, artista, duracao, origem):
    """Enfileira o download pelo SpotDL; a referência pode ser um link ou "artista - título"."""
    if not SPOTDL.configurado:
        return {"ok": False, "erro": "Serviço auxiliar SpotDL não configurado no VYBE."}
    referencia = str(spotify_url or "").strip()[:500]
    if not referencia:
        referencia = " - ".join(p for p in (str(artista or "").strip(), str(titulo or "").strip()) if p)[:500]
    if not referencia:
        return {"ok": False, "erro": "Informe o link do Spotify ou o nome da música."}
    try:
        token, duplicado = GER_DL.iniciar_provedor(
            sessao.uid, "spotdl", referencia, titulo, artista, "", duracao, origem=origem)
    except ValueError as exc:
        return {"ok": False, "erro": str(exc)}
    return {"ok": True, "token": token, "duplicado": duplicado, "motor": "spotdl"}


def _normalizar_termo(valor):
    return [t for t in re.sub(r"[^a-z0-9]+", " ", str(valor or "").lower()).split() if len(t) > 1]


def _escolher_candidato(candidatos, titulo, artista, duracao):
    """Escolhe a faixa do YouTube mais próxima do que o Spotify informou."""
    alvo_t, alvo_a = set(_normalizar_termo(titulo)), set(_normalizar_termo(artista))
    melhor, melhor_ponto = None, 0.0
    for item in candidatos:
        pontos = 2.0 * len(alvo_t & set(_normalizar_termo(item.get("titulo"))))
        pontos += 1.0 * len(alvo_a & set(_normalizar_termo(item.get("artista"))))
        if duracao and item.get("duracao"):
            diferenca = abs(int(item["duracao"]) - int(duracao))
            pontos += 2.0 if diferenca <= 5 else 1.0 if diferenca <= 20 else 0.0
        if pontos > melhor_ponto:
            melhor, melhor_ponto = item, pontos
    return melhor


async def _resolver_spotify(spotify_url, titulo, artista, duracao):
    """Converte um link do Spotify na faixa equivalente do YouTube, dentro do app."""
    try:
        meta = await asyncio.to_thread(spotify_lookup.metadados, spotify_url)
    except spotify_lookup.ErroSpotify as exc:
        if not (titulo or artista):
            raise ValueError(str(exc)) from exc
        meta = {"titulo": "", "artista": "", "duracao": 0}
    titulo = meta.get("titulo") or titulo
    artista = meta.get("artista") or artista
    duracao = int(meta.get("duracao") or duracao or 0)
    consulta = " ".join(p for p in (artista, titulo) if p).strip()
    if not consulta:
        raise ValueError("Informe o link do Spotify ou o nome da música.")
    candidatos = await asyncio.to_thread(_buscar_sync, consulta, 6)
    escolhido = _escolher_candidato(candidatos, titulo, artista, duracao)
    if not escolhido:
        raise ValueError(f'Não encontrei "{consulta}" no YouTube.')
    return escolhido, titulo, artista, duracao


@app.post("/api/download/iniciar")
async def api_dl_iniciar(req: Request):
    s = auth(req)
    d = await req.json()
    vid = str(d.get("id") or "")
    # O id vira nome de arquivo (<id>.json); sem validar aqui, um id com "../" leria fora da pasta.
    if vid and not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", vid):
        return {"ok": False, "erro": "Música inválida."}
    r = db.execute("SELECT titulo,artista,duracao FROM faixas WHERE id=?", (vid,)).fetchone()
    titulo = str(d.get("titulo") or (r["titulo"] if r else ""))[:200]
    artista = str(d.get("artista") or (r["artista"] if r else ""))[:120]
    try:
        duracao = max(0, int(d.get("duracao") or (r["duracao"] if r else 0) or 0))
    except (TypeError, ValueError):
        duracao = 0
    origem = str(d.get("origem") or "manual")
    # Se já existe no armazenamento interno do app, não iniciar outra transferência.
    meta_salvo = APP_DOWNLOADS_DIR / f"{vid}.json"
    if meta_salvo.is_file():
        try:
            salvo = json.loads(meta_salvo.read_text(encoding="utf-8"))
            arquivo_salvo = APP_DOWNLOADS_DIR / str(salvo.get("arquivo") or "")
            if arquivo_salvo.parent == APP_DOWNLOADS_DIR and arquivo_salvo.is_file() and arquivo_salvo.stat().st_size > 0:
                return {"ok": True, "ja_salvo": True, "nome": arquivo_salvo.name}
        except Exception:
            pass
    # SpotDL entra quando o cliente informa o link do Spotify ou pede esse motor
    # (preferência de download automático). O mesmo endpoint serve os dois fluxos.
    spotify_url = str(d.get("spotify_url") or "").strip()
    motor = str(d.get("motor") or "").strip().lower()
    if (spotify_url or motor == "spotdl") and SPOTDL.configurado:
        return _iniciar_download_spotdl(s, spotify_url, titulo, artista, duracao, origem)
    # Sem o serviço auxiliar: link do Spotify é resolvido aqui mesmo (metadados do
    # Spotify + busca no YouTube) e segue o download interno pelo yt-dlp.
    if spotify_url:
        try:
            escolhido, titulo, artista, duracao = await _resolver_spotify(
                spotify_url, titulo, artista, duracao)
        except ValueError as exc:
            return {"ok": False, "erro": str(exc)}
        vid = escolhido["id"]
        r = None
    # Registra a faixa local para que downloads internos também possam entrar na fila.
    db.execute("INSERT OR IGNORE INTO faixas(id,titulo,artista,duracao,arquivo,tamanho,usada) VALUES(?,?,?,?,NULL,0,0)", (vid, titulo, artista, duracao))
    if r is None:
        db.execute("INSERT OR IGNORE INTO biblioteca(uid,vid,tocadas,ultima,favorita) VALUES(?,?,0,0,0)", (s.uid, vid))
    db.commit()
    try:
        # Se o vídeo falhar, o gerenciador busca pelo nome da faixa e, por último,
        # recorre ao provedor SpotDL quando ele estiver configurado.
        consulta = " ".join(p for p in (artista, titulo) if p).strip()[:300]
        token, duplicado = GER_DL.iniciar(
            s.uid, vid, titulo, artista, origem, consulta=consulta,
            provedor_reserva="spotdl" if SPOTDL.configurado else "")
    except ValueError as e:
        return {"ok": False, "erro": str(e)}
    return {"ok": True, "token": token, "duplicado": duplicado,
            "motor": "interno" if spotify_url else "ytdlp"}


@app.get("/api/download/status/{token}")
async def api_dl_status(token: str, req: Request):
    st = GER_DL.status(auth(req).uid, token)
    return {"ok": True, **st} if st else {"ok": False, "erro": "download não encontrado"}


@app.post("/api/download/cancelar/{token}")
async def api_dl_cancelar(token: str, req: Request):
    return {"ok": GER_DL.descartar(auth(req).uid, token)}


@app.get("/dl/{token}")
async def dl_arquivo(token: str):
    # Sem cookie: quem lê é o código nativo do Android (127.0.0.1). O token é secreto, de uso
    # único e só existe para um download que o próprio usuário pediu.
    origem = GER_DL.origem_entrega(token)
    if origem and re.fullmatch(r"[A-Za-z0-9_-]{6,20}", origem["vid"]):
        # O Android grava o <id>.json depois; aqui fica o dono, para a lista respeitar a conta.
        try:
            (APP_DOWNLOADS_DIR / f"{origem['vid']}.uid").write_text(str(origem["uid"]), encoding="utf-8")
        except OSError:
            pass
    r = GER_DL.arquivo(token)
    if not r:
        return Response(status_code=404)
    p, nome = r
    return FileResponse(p, filename=nome, media_type=MIMES.get(p.suffix.lower(), "application/octet-stream"))


@app.post("/dl/{token}/fim")
async def dl_fim(token: str):
    GER_DL.entregue(token)   # o Android já copiou o arquivo: apaga a cópia temporária
    return {"ok": True}


# ---------------- cache antigo (músicas salvas por versões anteriores) ----------------
def _cache_info():
    arqs = [p for p in MUSIC_DIR.glob("*") if p.is_file()] if MUSIC_DIR.exists() else []
    return arqs, sum(p.stat().st_size for p in arqs)


@app.get("/api/cofre")
async def api_cofre(req: Request):
    """Estado da proteção dos downloads: quantos estão cifrados e se a chave responde."""
    auth(req)
    protegidos = abertos = 0
    for meta in APP_DOWNLOADS_DIR.glob("*.json"):
        try:
            d = json.loads(meta.read_text(encoding="utf-8"))
            arquivo = APP_DOWNLOADS_DIR / str(d.get("arquivo") or "")
            if arquivo.parent != APP_DOWNLOADS_DIR or not arquivo.is_file():
                continue
            if d.get("cifrado") == cofre.MARCA and d.get("iv"):
                protegidos += 1
            else:
                abertos += 1
        except Exception:
            continue
    return {"ok": True, "disponivel": cofre.disponivel(),
            "protegidos": protegidos, "sem_protecao": abertos}


@app.get("/api/cache")
async def api_cache(req: Request):
    auth(req)
    arqs, total = _cache_info()
    return {"ok": True, "streaming": STREAMING, "arquivos": len(arqs), "bytes": total}


@app.post("/api/cache/limpar")
async def api_cache_limpar(req: Request):
    """Apaga só os ARQUIVOS de áudio em cache. Biblioteca, histórico, favoritos e playlists ficam intactos."""
    auth(req)
    em_uso = {x["id"] for s in SESSOES.values() for x in s.fila + ([s.atual] if s.atual else [])} if not STREAMING else set()
    apagados, liberado = 0, 0
    for r in db.execute("SELECT id,arquivo FROM faixas WHERE arquivo IS NOT NULL AND arquivo<>''").fetchall():
        if r["id"] in em_uso:
            continue
        try:
            p = Path(r["arquivo"])
            if p.is_file():
                liberado += p.stat().st_size
                p.unlink()
                apagados += 1
            db.execute("UPDATE faixas SET arquivo='', tamanho=0 WHERE id=?", (r["id"],))
        except Exception as e:
            print(f"(cache) {str(e)[:120]}")
    db.commit()
    arqs, _ = _cache_info()
    for p in arqs:   # arquivos soltos que não estão no banco
        if p.stem in em_uso:
            continue
        try:
            liberado += p.stat().st_size
            p.unlink()
            apagados += 1
        except Exception:
            pass
    return {"ok": True, "apagados": apagados, "bytes": liberado}


# ---------------- API do painel ----------------
@app.get("/api/estado")
async def api_estado(req: Request):
    return auth(req).estado()


# ---------------- atualizações ----------------
@app.get("/api/atualizacao")
async def api_atualizacao(req: Request):
    auth(req)
    forcar = str(req.query_params.get("forcar") or "").lower() in {"1", "true", "sim"}
    return await asyncio.to_thread(atualizacoes.estado, BASE, forcar)


@app.get("/api/atualizacao/progresso")
async def api_atualizacao_progresso(req: Request):
    auth(req)
    return atualizacoes.progresso()


@app.post("/api/atualizacao/baixar")
async def api_atualizacao_baixar(req: Request):
    auth(req)
    try:
        d = await req.json()
    except Exception:
        d = {}
    dados = await asyncio.to_thread(atualizacoes.estado, BASE)
    if not dados.get("ok"):
        return erro(dados.get("erro") or "Servidor de atualizações indisponível.")
    pedida = str(d.get("versao") or "").strip()
    alvo = next((v for v in dados["versoes"] if v["versao"] == pedida), None) if pedida else dados["nova"]
    if not alvo:
        return erro("Essa versão não está disponível para download.", 404)
    return atualizacoes.baixar(BASE, alvo)


@app.post("/api/atualizacao/cancelar")
async def api_atualizacao_cancelar(req: Request):
    auth(req)
    atualizacoes.cancelar()
    return {"ok": True}


@app.post("/api/offline-mode")
async def api_offline_mode(req: Request):
    s = auth(req)
    d = await req.json()
    s.offline_mode = bool(d.get("enabled", False))
    if s.offline_mode:
        # A fila atual é mantida; faixas não baixadas serão ignoradas pelo player.
        s.say("📴 Modo offline ativado: somente músicas salvas no aparelho serão reproduzidas.")
    else:
        s.say("🌐 Modo online ativado.")
    return {"ok": True, "offline_mode": s.offline_mode}


def _buscar_local(s, termo, limite=6):
    """Busca só na biblioteca do usuário: é o que sobra quando não há conexão."""
    termo = str(termo or "").strip()
    if len(termo) < 2:
        return []
    like = f"%{termo}%"
    linhas = db.execute(
        "SELECT f.id, f.titulo, f.artista, f.duracao FROM faixas f "
        "JOIN biblioteca b ON b.vid = f.id AND b.uid = ? "
        "WHERE f.titulo LIKE ? COLLATE NOCASE OR f.artista LIKE ? COLLATE NOCASE "
        "ORDER BY b.tocadas DESC, f.titulo LIMIT ?",
        (s.uid, like, like, max(1, min(int(limite), 30)))).fetchall()
    return [{"id": l["id"], "titulo": l["titulo"], "artista": l["artista"] or "",
             "duracao": int(l["duracao"] or 0), "origem": "biblioteca"} for l in linhas]


@app.post("/api/buscar")
async def api_buscar(req: Request):
    s = auth(req)
    d = await req.json()
    termo = str(d.get("q", "")).strip()
    if d.get("local"):
        return _buscar_local(s, termo)
    try:
        return await buscar_auto(termo, 6)
    except Exception:
        # Sem rede a busca remota falha; a biblioteca local continua respondendo.
        return _buscar_local(s, termo)


@app.get("/api/offline/status")
async def api_offline_status(req: Request):
    """Quanto ainda está pendente de sincronizar e quantas faixas existem no aparelho."""
    s = auth(req)
    pendentes = {
        "favoritos": db.execute("SELECT COUNT(*) FROM favorite_changes WHERE uid=?", (s.uid,)).fetchone()[0],
        "playlists": db.execute("SELECT COUNT(*) FROM playlist_deletions WHERE uid=?", (s.uid,)).fetchone()[0],
        "faixas_playlist": db.execute("SELECT COUNT(*) FROM playlist_track_deletions WHERE uid=?", (s.uid,)).fetchone()[0],
    }
    baixadas = len(vids_baixados(recarregar=True))
    return {"ok": True, "conta": bool(s.supabase_uid and s.supabase_token),
            "modo_offline": bool(s.offline_mode), "pendentes": pendentes,
            "total_pendente": sum(pendentes.values()), "baixadas": baixadas}


# ---- catálogo: álbuns, playlists, artistas e gêneros ----
def _tipo_catalogo(d):
    tipo = str(d.get("tipo") or "").strip().lower()
    ident = str(d.get("id") or "").strip()
    return tipo, ident


async def _resolver_catalogo(faixas, concorrencia=4):
    """Converte metadados do catálogo nos vídeos que o player realmente toca."""
    sem = asyncio.Semaphore(concorrencia)

    async def um(faixa):
        async with sem:
            consulta = f"{faixa.get('titulo', '')} {faixa.get('artista', '')}".strip()
            try:
                achados = await buscar_auto(consulta, 1)
            except Exception:
                return None
            return achados[0] if achados else None

    itens, vistos = [], set()
    for faixa, achado in zip(faixas, await asyncio.gather(*(um(f) for f in faixas))):
        if not isinstance(achado, dict) or not achado.get("id") or achado["id"] in vistos:
            continue
        vistos.add(achado["id"])
        itens.append({**achado,
                      "titulo": faixa.get("titulo") or achado["titulo"],
                      "artista": faixa.get("artista") or achado.get("artista", ""),
                      "duracao": int(faixa.get("duracao") or achado.get("duracao") or 0)})
    return itens


@app.post("/api/catalogo/buscar")
async def api_catalogo_buscar(req: Request):
    auth(req)
    d = await req.json()
    try:
        return await catalogo_buscar(str(d.get("tipo") or ""), str(d.get("q") or ""))
    except ErroCatalogo as exc:
        return erro(str(exc), 502)
    except ValueError as exc:
        return erro(str(exc))


@app.post("/api/catalogo/detalhe")
async def api_catalogo_detalhe(req: Request):
    auth(req)
    tipo, ident = _tipo_catalogo(await req.json())
    try:
        return await catalogo_detalhe(tipo, ident)
    except ErroCatalogo as exc:
        return erro(str(exc), 502)
    except ValueError as exc:
        return erro(str(exc))


@app.post("/api/catalogo/tocar")
async def api_catalogo_tocar(req: Request):
    s = auth(req)
    d = await req.json()
    tipo, ident = _tipo_catalogo(d)
    try:
        det = await catalogo_detalhe(tipo, ident)
    except ErroCatalogo as exc:
        return erro(str(exc), 502)
    except ValueError as exc:
        return erro(str(exc))
    try:
        limite = min(40, max(1, int(d.get("limite") or 20)))
    except (TypeError, ValueError):
        limite = 20
    itens = await _resolver_catalogo(det["faixas"][:limite])
    if not itens:
        return erro("Não encontrei estas músicas no YouTube.", 404)
    agora = time.time()
    s.fila = [{**f, "por": "catálogo", "tid": "catalogo", "avatar": "", "pedido_em": agora} for f in itens]
    if s.tocando and s.evt_fim:
        s.evt_fim.set()
    s.acordar.set()
    s.say(f"💿 {det['grupo']['titulo']}: {len(itens)} música(s) na fila")
    return {"ok": True, "count": len(itens), "titulo": det["grupo"]["titulo"]}


@app.post("/api/catalogo/enfileirar")
async def api_catalogo_enfileirar(req: Request):
    s = auth(req)
    d = await req.json()
    tipo, ident = _tipo_catalogo(d)
    try:
        det = await catalogo_detalhe(tipo, ident)
    except ErroCatalogo as exc:
        return erro(str(exc), 502)
    except ValueError as exc:
        return erro(str(exc))
    try:
        limite = min(40, max(1, int(d.get("limite") or 20)))
    except (TypeError, ValueError):
        limite = 20
    itens = await _resolver_catalogo(det["faixas"][:limite])
    if not itens:
        return erro("Não encontrei estas músicas no YouTube.", 404)
    adicionadas = 0
    for item in itens:
        ok, _ = await s.enfileirar(item, por="catálogo", tid="catalogo")
        adicionadas += 1 if ok else 0
    s.say(f"💿 {det['grupo']['titulo']}: {adicionadas} música(s) na fila")
    return {"ok": True, "adicionadas": adicionadas, "total": len(itens), "titulo": det["grupo"]["titulo"]}


@app.post("/api/catalogo/faixa")
async def api_catalogo_faixa(req: Request):
    s = auth(req)
    d = await req.json()
    titulo = str(d.get("titulo") or "").strip()[:200]
    artista = str(d.get("artista") or "").strip()[:120]
    if not titulo:
        return erro("Faixa inválida.")
    try:
        duracao = max(0, int(d.get("duracao") or 0))
    except (TypeError, ValueError):
        duracao = 0
    itens = await _resolver_catalogo([{"titulo": titulo, "artista": artista, "duracao": duracao}])
    if not itens:
        return erro("Não encontrei esta música no YouTube.", 404)
    ok, msg = await s.enfileirar(itens[0], por="catálogo", tid="catalogo")
    return {"ok": ok, "msg": msg}


@app.post("/api/add")
async def api_add(req: Request):
    s = auth(req)
    try:
        d = await req.json()
        f = {"id": str(d["id"]), "titulo": str(d.get("titulo", ""))[:200],
             "artista": str(d.get("artista", ""))[:100], "duracao": int(d.get("duracao") or 0)}
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", f["id"]):
            raise ValueError
    except Exception:
        return erro("música inválida")
    ok, msg = await s.enfileirar(f)
    s.say(("✅ " if ok else "⛔ ") + msg)
    return {"ok": ok, "msg": msg}


@app.post("/api/pular")
async def api_pular(req: Request):
    s = auth(req)
    ok = await s.pular()
    s.salvar_player(forcar=True)
    return {"ok": ok}


@app.post("/api/pausa")
async def api_pausa(req: Request):
    return {"ok": auth(req).pausa()}


@app.post("/api/volume")
async def api_volume(req: Request):
    s = auth(req)
    s.definir_volume((await req.json())["v"])
    return {"ok": True}


@app.post("/api/autoplay")
async def api_autoplay(req: Request):
    s = auth(req)
    s.autoplay = bool((await req.json())["on"])
    s.salvar()
    s.acordar.set()
    return {"ok": True}


@app.post("/api/fila/proxima")
async def api_fila_proxima(req: Request):
    s = auth(req)
    try:
        i = int((await req.json()).get("i", -1))
    except Exception:
        return erro("posição inválida")
    if not 0 <= i < len(s.fila):
        return erro("música não encontrada na fila", 404)
    item = s.fila.pop(i)
    s.fila.insert(0, item)
    s.salvar_player(forcar=True)
    return {"ok": True}


@app.post("/api/fila/embaralhar")
async def api_fila_embaralhar(req: Request):
    s = auth(req)
    # Embaralha somente a fila pendente; a faixa atual e playlists salvas ficam intactas.
    random.shuffle(s.fila)
    s.salvar_player(forcar=True)
    return {"ok": True, "count": len(s.fila)}


@app.post("/api/fila/mover")
async def api_fila_mover(req: Request):
    """Arrastar na bandeja: tira o item de `de` e encaixa em `para`."""
    s = auth(req)
    try:
        dados = await req.json()
        origem = int(dados.get("de", -1))
        destino = int(dados.get("para", -1))
    except Exception:
        return erro("posições inválidas")
    if not (0 <= origem < len(s.fila) and 0 <= destino < len(s.fila)):
        return erro("posição fora da fila")
    if origem != destino:
        s.fila.insert(destino, s.fila.pop(origem))
        s.salvar_player(forcar=True)
    return {"ok": True, "fila": len(s.fila)}


@app.post("/api/fila/reordenar")
async def api_fila_reordenar(req: Request):
    return await api_fila_mover(req)


@app.post("/api/fila/retentar")
async def api_fila_retentar(req: Request):
    """Devolve ao topo da fila o que não tocou (uma faixa ou todas)."""
    s = auth(req)
    try:
        d = await req.json()
    except Exception:
        d = {}
    alvo = str((d or {}).get("id") or "")
    voltaram = []
    restantes = []
    for falha in s.nao_tocadas:
        item = falha["item"]
        if alvo and item.get("id") != alvo:
            restantes.append(falha)
            continue
        if any(x.get("id") == item.get("id") for x in s.fila) or (s.atual and s.atual.get("id") == item.get("id")):
            continue
        voltaram.append({k: v for k, v in item.items() if k != "motivo"})
    s.nao_tocadas = restantes
    s.fila[:0] = voltaram
    if voltaram:
        s.acordar.set()
    s.salvar_player(forcar=True)
    return {"ok": True, "voltaram": len(voltaram), "fila": len(s.fila)}


@app.post("/api/fila/descartar")
async def api_fila_descartar(req: Request):
    """Esquece o que não tocou (o usuário não quer mais essas faixas)."""
    s = auth(req)
    quantas = len(s.nao_tocadas)
    s.nao_tocadas = []
    return {"ok": True, "descartadas": quantas}


@app.post("/api/velocidade")
async def api_velocidade(req: Request):
    s = auth(req)
    try:
        valor = float((await req.json()).get("v", 1))
    except (TypeError, ValueError):
        return erro("velocidade inválida")
    return {"ok": True, "velocidade": s.definir_velocidade(valor)}


@app.post("/api/soneca")
async def api_soneca(req: Request):
    """0 desliga, negativo = fim da faixa, positivo = minutos."""
    s = auth(req)
    try:
        minutos = int((await req.json()).get("min", 0))
    except (TypeError, ValueError):
        return erro("tempo inválido")
    if minutos > 240:
        return erro("soneca máxima de 4 horas")
    return {"ok": True, **s.soneca(minutos)}


@app.post("/api/remover")
async def api_remover(req: Request):
    s = auth(req)
    try:
        i = int((await req.json())["i"])
    except Exception:
        return erro("posição inválida")
    if 0 <= i < len(s.fila):
        s.fila.pop(i)
        s.salvar_player(forcar=True)
    return {"ok": True}


@app.post("/api/limpar")
async def api_limpar(req: Request):
    s = auth(req)
    s.fila.clear()
    s.salvar_player(forcar=True)
    return {"ok": True}


@app.post("/api/falhou")
async def api_falhou(req: Request):
    """O player nativo avisa que esta faixa não tocou (link recusado, stream travado).

    Sem esse aviso o servidor ficava esperando o "terminou" de uma faixa que nunca
    começou, e a fila só andava quando o usuário escolhia outra música.
    """
    s = auth(req)
    d = await req.json()
    if d.get("seq") == s.seq and s.evt_fim and s.atual:
        s.registrar_falha(s.atual, str(d.get("motivo") or "o player não conseguiu tocar")[:120])
        s.evt_fim.set()
        return {"ok": True}
    return {"ok": False}


@app.post("/api/terminou")
async def api_terminou(req: Request):
    s = auth(req)
    d = await req.json()
    if d.get("seq") == s.seq and s.evt_fim:
        # O player só avisa "terminou" quando a faixa chegou ao fim de verdade (pular
        # passa pelo /api/pular), então é o sinal mais forte de que a música agradou.
        if s.atual:
            recomendador.registrar(db, s.uid, s.atual["id"], "fim", 1.0)
        s.evt_fim.set()
    return {"ok": True}


# ---- recomendações: motor v2 (biblioteca + contexto + diversidade) ----
def _limite_pedido(valor, padrao, teto):
    try:
        return max(1, min(int(valor), teto))
    except (TypeError, ValueError):
        return padrao


def _sementes_salvas(uid):
    """Artistas/gêneros escolhidos no cold start ("escolha 3 artistas")."""
    prefs = recomendador.preferencias(db, uid)
    try:
        lista = json.loads(prefs.get("sementes") or "[]")
    except ValueError:
        return []
    return [str(x)[:120] for x in lista if isinstance(x, str) and x.strip()][:3]


@app.get("/api/recomendacoes")
async def api_recomendacoes(req: Request, limite: int = 16, modo: str = "", superficie: str = ""):
    """Ranking híbrido v2: afinidade, artista, gênero, sessão, transição, coocorrência,
    popularidade e novidade, com o modo automático adaptativo ou a preferência manual do usuário."""
    s = auth(req)
    excluir = [x["id"] for x in s.fila[:8]]
    if s.atual:
        excluir.append(s.atual["id"])
    limite = _limite_pedido(limite, 16, 30)
    itens = await asyncio.to_thread(
        recomendador.recomendar, db, s.uid, limite=limite, excluir=tuple(excluir),
        modo=(modo or None))
    if itens:
        await asyncio.to_thread(recomendador.registrar_impressao, db, s.uid,
                                [i["id"] for i in itens], superficie or "inicio")
        return itens
    # Biblioteca vazia: mostra o que a casa toda mais ouve, como antes.
    rows = db.execute("SELECT f.id,f.titulo,f.artista,f.duracao,SUM(b.tocadas) AS tocadas,0 AS favorita,MAX(b.ultima) AS ultima FROM biblioteca b JOIN faixas f ON f.id=b.vid GROUP BY f.id ORDER BY SUM(b.tocadas) DESC,MAX(b.ultima) DESC LIMIT ?", (limite,)).fetchall()
    return [{**dict(r), "motivo": "Popular no VYBE", "score": 0.0, "sinais": {},
             "cold_start": True, "modo": "equilibrado", "modo_automatico": True} for r in rows]


@app.get("/api/recomendacoes/preferencias")
async def api_reco_preferencias(req: Request):
    """Modo, diversidade, artistas banidos e as sementes do cold start."""
    s = auth(req)
    prefs = await asyncio.to_thread(recomendador.preferencias, db, s.uid)
    banidos = sorted(await asyncio.to_thread(recomendador.artistas_banidos, db, s.uid))
    return {**prefs, "incluir_descobertas": prefs.get("incluir_descobertas") == "1",
            "banidos": banidos, "sementes": _sementes_salvas(s.uid),
            "modos": list(recomendador.MODOS),
            "diversidades": list(recomendador.DIVERSIDADES)}


@app.put("/api/recomendacoes/preferencias")
async def api_reco_preferencias_salvar(req: Request):
    s = auth(req)
    d = await req.json()
    if not isinstance(d, dict):
        return erro("Preferências inválidas.")
    if d.get("recomecar"):
        await asyncio.to_thread(recomendador.recomecar_gosto, db, s.uid)
    dados = {k: d[k] for k in ("modo", "diversidade", "incluir_descobertas") if k in d}
    if "sementes" in d:
        nomes = [str(x)[:120] for x in (d.get("sementes") or []) if str(x).strip()][:3]
        dados["sementes"] = json.dumps(nomes, ensure_ascii=False)
    try:
        await asyncio.to_thread(recomendador.salvar_preferencias, db, s.uid, dados)
    except ValueError as exc:
        return erro(str(exc))
    recomendador.invalida_cache(s.uid)
    return await api_reco_preferencias(req)


@app.post("/api/recomendacoes/feedback")
async def api_reco_feedback(req: Request):
    """Sinal explícito numa sugestão: gostei, não gostei, mais como isto, banir artista."""
    s = auth(req)
    d = await req.json()
    vid = str(d.get("vid") or "")[:40]
    acao = str(d.get("acao") or "").strip().lower()
    artista = str(d.get("artista") or "")[:120]
    if not artista and vid:
        linha = db.execute("SELECT artista FROM faixas WHERE id=?", (vid,)).fetchone()
        artista = str((linha["artista"] if linha else "") or "")
    if acao in ("gostei", "nao_gostei", "mais_como_isto", "clique") and not vid:
        return erro("Informe a música.")

    if acao == "gostei":
        await asyncio.to_thread(recomendador.registrar, db, s.uid, vid, "favor", 1.0)
        await asyncio.to_thread(recomendador.registrar_clique, db, s.uid, vid)
    elif acao == "nao_gostei":
        await asyncio.to_thread(recomendador.registrar, db, s.uid, vid, "desfavor", 1.0)
    elif acao == "mais_como_isto":
        await asyncio.to_thread(recomendador.registrar, db, s.uid, vid, "favor", 1.0)
        await asyncio.to_thread(recomendador.registrar_clique, db, s.uid, vid)
    elif acao == "clique":
        await asyncio.to_thread(recomendador.registrar_clique, db, s.uid, vid)
    elif acao == "banir_artista":
        if not artista:
            return erro("Informe o artista.")
        await asyncio.to_thread(recomendador.banir_artista, db, s.uid, artista)
    elif acao == "desbanir_artista":
        if not artista:
            return erro("Informe o artista.")
        await asyncio.to_thread(recomendador.desbanir_artista, db, s.uid, artista)
    else:
        return erro("Ação de feedback inválida.")

    recomendador.invalida_cache(s.uid)
    return {"ok": True, "acao": acao, "vid": vid, "artista": artista}


# ---- descobertas: faixas de fora da biblioteca ----
DESCOBERTAS_TTL = 2 * 3600          # o que já foi resolvido vale por 2 h
RESOLUCAO_OK = 7 * 86400            # acerto do resolvedor vale por 7 dias
RESOLUCAO_FALHA = 86400             # falha é tentada de novo no dia seguinte
_descobertas_cache: dict[int, tuple[float, list]] = {}
_relacionados_cache: dict[str, tuple[float, list]] = {}


async def _relacionados_de(nome):
    """Artistas parecidos pelo Deezer, com cache de um dia (a consulta é externa)."""
    guardado = _relacionados_cache.get(nome)
    if guardado and time.time() - guardado[0] < 86400:
        return guardado[1]
    try:
        nomes = await catalogo_relacionados(nome, 5)
    except Exception:
        return []
    _relacionados_cache[nome] = (time.time(), nomes)
    return nomes


def _chave_resolucao(titulo, artista):
    base_artista, base_titulo = recomendador._chave(titulo, artista)
    return f"{base_artista}|{base_titulo}"[:200]


def _resolucao_guardada(chave, agora):
    """Resolução recente do catálogo para o YouTube (evita buscar o mesmo vídeo de novo)."""
    try:
        linha = db.execute("SELECT * FROM resolucoes_catalogo WHERE chave=?", (chave,)).fetchone()
    except sqlite3.Error:
        return None
    if not linha:
        return None
    ttl = RESOLUCAO_OK if linha["status"] == "ok" else RESOLUCAO_FALHA
    if agora - float(linha["ts"] or 0) > ttl:
        return None
    return linha


def _gravar_resolucao(chave, youtube_id, titulo, artista, duracao, status, agora):
    try:
        db.execute("INSERT OR REPLACE INTO resolucoes_catalogo"
                   "(chave,youtube_id,titulo,artista,duracao,status,ts) VALUES(?,?,?,?,?,?,?)",
                   (chave, str(youtube_id or ""), str(titulo or "")[:200],
                    str(artista or "")[:200], int(duracao or 0), status, agora))
        db.commit()
    except sqlite3.Error:
        pass


def _duracao_combina(esperada, achada):
    """±8 s ou ±5% — o suficiente para pegar o vídeo certo e recusar compilado/trecho."""
    esperada, achada = int(esperada or 0), int(achada or 0)
    if not esperada or not achada:
        return True
    return abs(esperada - achada) <= max(8, int(0.05 * esperada))


async def _resolver_descobertas(s, itens, limite):
    """Troca os metadados do Deezer pelo vídeo que o player toca, mantendo o motivo.

    O que já foi resolvido fica em `resolucoes_catalogo` por 7 dias (1 dia para falha),
    então repetir a Início não dispara as mesmas buscas no YouTube.
    """
    sem = asyncio.Semaphore(4)
    bloqueados = {x.get("id") for x in s.fila}
    if s.atual:
        bloqueados.add(s.atual.get("id"))
    agora = time.time()

    async def um(item):
        chave = _chave_resolucao(item.get("titulo"), item.get("artista"))
        guardada = await asyncio.to_thread(_resolucao_guardada, chave, agora)
        if guardada and guardada["status"] == "ok" and guardada["youtube_id"]:
            return {**item, "id": guardada["youtube_id"],
                    "duracao": int(guardada["duracao"] or item.get("duracao") or 0)}
        if guardada and guardada["status"] != "ok":
            return None
        consulta = f"{item.get('titulo', '')} {item.get('artista', '')}".strip()
        async with sem:
            try:
                achados = await buscar_auto(consulta, 1)
            except Exception:
                return None
        achado = achados[0] if achados else None
        if not isinstance(achado, dict) or not achado.get("id"):
            await asyncio.to_thread(_gravar_resolucao, chave, "", item.get("titulo"),
                                    item.get("artista"), 0, "sem_resultado", agora)
            return None
        # Duração do vídeo manda: é ele que toca. Fora de 30 s–15 min, é vídeo errado
        # (compilado, tutorial, trecho), então a descoberta é descartada.
        durata = int(achado.get("duracao") or item.get("duracao") or 0)
        if achado.get("duracao") and not 30 <= durata <= 900:
            await asyncio.to_thread(_gravar_resolucao, chave, "", item.get("titulo"),
                                    item.get("artista"), durata, "duracao_estranha", agora)
            return None
        if not _duracao_combina(item.get("duracao"), achado.get("duracao")):
            await asyncio.to_thread(_gravar_resolucao, chave, "", item.get("titulo"),
                                    item.get("artista"), durata, "duracao_diferente", agora)
            return None
        titulo_video = str(achado.get("titulo") or "").lower()
        titulo_pedido = str(item.get("titulo") or "").lower()
        if ("cover" in titulo_video or "karaoke" in titulo_video) and \
                "cover" not in titulo_pedido and "karaoke" not in titulo_pedido:
            await asyncio.to_thread(_gravar_resolucao, chave, "", item.get("titulo"),
                                    item.get("artista"), durata, "versao_errada", agora)
            return None
        await asyncio.to_thread(_gravar_resolucao, chave, achado["id"], item.get("titulo"),
                                item.get("artista"), durata, "ok", agora)
        return {**item, "id": achado["id"], "duracao": durata}

    achados = await asyncio.gather(*(um(i) for i in itens[:limite * 2]))
    saida, ids, chaves = [], set(), set()
    for item in achados:
        if not item or item["id"] in ids or item["id"] in bloqueados:
            continue
        chave = (str(item.get("artista") or "").lower(), str(item.get("titulo") or "").lower())
        if chave in chaves:
            continue
        if db.execute("SELECT 1 FROM biblioteca WHERE uid=? AND vid=?",
                      (s.uid, item["id"])).fetchone():
            continue
        ids.add(item["id"])
        chaves.add(chave)
        saida.append({k: item.get(k) for k in ("id", "titulo", "artista", "duracao",
                                               "motivo", "score", "genero", "origem")})
        if len(saida) >= limite:
            break
    return saida


async def _faixas_do_artista_remoto(nome, origem, via, quantidade=12):
    try:
        achadas = await catalogo_faixas_artista(nome, quantidade)
    except Exception:
        return []
    return [{**f, "origem": origem, "via": via} for f in achadas]


async def _faixas_do_genero(nome_genero, quantidade=20):
    """Chart do gênero no Deezer. O id vem do /genre (uma chamada, com cache)."""
    try:
        lista = await catalogo_generos()
    except Exception:
        return []
    alvo = "".join(c for c in str(nome_genero or "").lower() if c.isalnum())
    ident = ""
    for g in lista:
        if "".join(c for c in str(g.get("titulo") or "").lower() if c.isalnum()) == alvo:
            ident = str(g.get("id") or "")
            break
    if not ident:
        return []
    try:
        achadas = await catalogo_faixas_genero(ident, quantidade)
    except Exception:
        return []
    return [{**f, "origem": "genero", "via": nome_genero} for f in achadas]


async def _faixas_do_album_de(nome_artista, quantidade=8):
    """Deep cuts: faixas de um álbum do artista que não estão nas top tracks."""
    try:
        albuns = await catalogo_albuns(nome_artista, 2)
    except Exception:
        return []
    if not albuns:
        return []
    album = albuns[0]
    try:
        achadas = await catalogo_faixas_album(album["id"], quantidade)
    except Exception:
        return []
    return [{**f, "origem": "album", "via": album["titulo"]} for f in achadas]


async def _enriquecer_meta(nome_artista):
    """Guarda o gênero do artista para o motor usar nos próximos rankings."""
    try:
        generos = await catalogo_generos_artista(nome_artista)
    except Exception:
        return
    if not generos:
        return
    primeiro = generos[0]
    await asyncio.to_thread(recomendador.gravar_meta_artista, db, nome_artista, "",
                            primeiro.get("nome", ""), primeiro.get("id", ""))


async def _montar_descobertas(s, limite, modo=None):
    """Candidatos de várias fontes: top tracks, relacionados, gênero, álbum e a casa toda."""
    sementes = await asyncio.to_thread(recomendador.perfil_artistas, db, s.uid, 5)
    generico = False
    if not sementes:                      # biblioteca sem histórico
        escolhidas = _sementes_salvas(s.uid)   # cold start: o que o usuário escolheu
        if escolhidas:
            sementes = [(nome, 1.0) for nome in escolhidas]
        else:
            generico = True
            sementes = [(r["artista"], 1.0) for r in db.execute(
                "SELECT f.artista AS artista, SUM(b.tocadas) AS t FROM biblioteca b "
                "JOIN faixas f ON f.id=b.vid WHERE COALESCE(f.artista,'')<>'' "
                "GROUP BY f.artista ORDER BY t DESC LIMIT 3")]
    sementes = [(nome, nota) for nome, nota in sementes if nome]
    if not sementes:
        return []

    ctx = await asyncio.to_thread(recomendador.contexto, db, s.uid)
    generos = await asyncio.to_thread(recomendador.perfil_generos, db, s.uid, 2)
    sem = asyncio.Semaphore(4)

    async def limitado(coro):
        async with sem:
            return await coro

    relacionados = await asyncio.gather(*(_relacionados_de(nome) for nome, _ in sementes[:3]))
    tarefas = []
    for nome, _nota in sementes:
        tarefas.append(limitado(_faixas_do_artista_remoto(nome, "artista", nome)))
    for (nome, _nota), parecidos in zip(sementes[:3], relacionados):
        for parecido in parecidos[:3]:
            tarefas.append(limitado(_faixas_do_artista_remoto(parecido, "relacionado", nome)))
    for nome_genero, _nota in generos[:2]:
        tarefas.append(limitado(_faixas_do_genero(nome_genero, 20)))
    for nome, _nota in sementes[:2]:
        tarefas.append(limitado(_faixas_do_album_de(nome, 8)))
    if ctx.get("ultima"):
        linha = db.execute("SELECT artista FROM faixas WHERE id=?", (ctx["ultima"],)).fetchone()
        if linha and linha["artista"]:
            tarefas.append(limitado(_faixas_do_artista_remoto(linha["artista"], "artista",
                                                             linha["artista"])))

    listas = await asyncio.gather(*tarefas)
    candidatos, vistos = [], set()
    for lista in listas:
        for c in lista:
            chave = recomendador._chave(c.get("titulo"), c.get("artista"))
            if not chave[1] or chave in vistos:
                continue
            vistos.add(chave)
            candidatos.append(c)
            if len(candidatos) >= 120:      # teto: a Início precisa responder rápido
                break
        if len(candidatos) >= 120:
            break
    if generico:
        for c in candidatos:
            c["origem"] = "popular"

    # Gênero dos artistas-semente alimenta o motor (só as duas primeiras: são 2 chamadas cada).
    for nome, _nota in sementes[:2]:
        await _enriquecer_meta(nome)

    ranqueadas = await asyncio.to_thread(recomendador.descobertas, db, s.uid,
                                         candidatos, limite * 3, None, modo)
    if not ranqueadas:
        return []
    return await _resolver_descobertas(s, ranqueadas, limite)


@app.get("/api/descobertas")
async def api_descobertas(req: Request, limite: int = 8, forcar: int = 0, modo: str = ""):
    """Músicas que ainda não estão na biblioteca, escolhidas pelo seu gosto."""
    s = auth(req)
    if SO_BIBLIOTECA or s.offline_mode:
        # Sem download/streaming a descoberta não teria como tocar: não vale buscar.
        return []
    prefs = await asyncio.to_thread(recomendador.preferencias, db, s.uid)
    if prefs.get("incluir_descobertas") == "0":
        return []
    limite = _limite_pedido(limite, 8, 12)
    agora = time.time()
    guardado = _descobertas_cache.get(s.uid)
    if guardado and not forcar and agora - guardado[0] < DESCOBERTAS_TTL:
        bloqueados = {x.get("id") for x in s.fila}
        if s.atual:
            bloqueados.add(s.atual.get("id"))
        return [i for i in guardado[1] if i["id"] not in bloqueados][:limite]
    itens = await _montar_descobertas(s, limite, modo or None)
    if itens:
        _descobertas_cache[s.uid] = (agora, itens)
        await asyncio.to_thread(recomendador.registrar_impressao, db, s.uid,
                                [i["id"] for i in itens], "descobertas")
    return itens


@app.get("/api/radio")
async def api_radio(req: Request, artista: str = "", vid: str = "", limite: int = 12,
                    modo: str = ""):
    """Fila contínua em volta de um artista: o que é seu, o que combina e o que é do gênero."""
    s = auth(req)
    nome = str(artista or "").strip()[:120]
    if not nome and vid:
        linha = db.execute("SELECT artista FROM faixas WHERE id=?", (str(vid),)).fetchone()
        nome = str((linha["artista"] if linha else "") or "").strip()[:120]
    if not nome:
        return erro("Escolha um artista para tocar a rádio.")
    limite = _limite_pedido(limite, 12, 30)
    excluir = {str(x.get("id")) for x in s.fila[:10]}
    if s.atual:
        excluir.add(str(s.atual.get("id")))
    itens, vistos = [], set(excluir)
    for linha in db.execute(
            "SELECT f.id,f.titulo,f.artista,f.duracao FROM faixas f "
            "LEFT JOIN biblioteca b ON b.vid=f.id AND b.uid=? "
            "WHERE LOWER(TRIM(f.artista))=LOWER(?) "
            "ORDER BY COALESCE(b.tocadas,0) DESC, f.titulo LIMIT ?",
            (s.uid, nome, limite)).fetchall():
        if linha["id"] in vistos:
            continue
        vistos.add(linha["id"])
        itens.append({k: linha[k] for k in ("id", "titulo", "artista", "duracao")})

    # Fora da biblioteca: top tracks do artista, artistas parecidos e o chart do gênero.
    if len(itens) < limite and not (SO_BIBLIOTECA or s.offline_mode):
        candidatos = list(await _faixas_do_artista_remoto(nome, "artista", nome, 10))
        for parecido in (await _relacionados_de(nome))[:3]:
            candidatos += await _faixas_do_artista_remoto(parecido, "relacionado", nome, 6)
        generos = await asyncio.to_thread(recomendador.perfil_generos, db, s.uid, 1)
        for nome_genero, _nota in generos[:1]:
            candidatos += await _faixas_do_genero(nome_genero, 12)
        if candidatos:
            ranqueadas = await asyncio.to_thread(
                recomendador.descobertas, db, s.uid, candidatos,
                (limite - len(itens)) * 2, None, modo or None)
            for item in await _resolver_descobertas(s, ranqueadas, limite - len(itens)):
                if item["id"] in vistos:
                    continue
                vistos.add(item["id"])
                itens.append({k: item.get(k) for k in ("id", "titulo", "artista", "duracao")})
                if len(itens) >= limite:
                    break

    if len(itens) < limite:
        ranking = await asyncio.to_thread(recomendador.recomendar, db, s.uid,
                                          limite * 3, tuple(vistos), None, True, True,
                                          modo or None)
        do_artista = [x for x in ranking
                      if str(x.get("artista") or "").strip().lower() == nome.lower()]
        for item in do_artista + [x for x in ranking if x not in do_artista]:
            if len(itens) >= limite:
                break
            if item["id"] in vistos:
                continue
            vistos.add(item["id"])
            itens.append({k: item.get(k) for k in ("id", "titulo", "artista", "duracao")})
    return {"ok": True, "artista": nome, "faixas": itens}


def _dono_download(vid: str) -> str:
    """Conta que pediu o arquivo; vazio em downloads antigos (sem marca) e no PC.

    Serve só para a limpeza de dados de uma conta: a listagem e a reprodução são do aparelho.
    """
    try:
        return (APP_DOWNLOADS_DIR / f"{vid}.uid").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


@app.get("/api/downloads")
async def api_downloads_list(req: Request):
    auth(req)
    items = []
    for vid, d, audio in downloads_do_aparelho():
        items.append({"id": str(d.get("id") or vid), "titulo": d.get("titulo", vid),
                      "artista": d.get("artista", ""),
                      "nome_arquivo": audio.name.removesuffix(cofre.EXTENSAO),
                      "bytes": audio.stat().st_size, "provedor": d.get("provedor", ""),
                      "licenca_url": d.get("licenca_url", ""), "fonte_url": d.get("fonte_url", ""),
                      "licenca_nome": d.get("licenca_nome", ""),
                      "atribuicao": d.get("atribuicao", "")})
    items.sort(key=lambda x: x.get("titulo", "").lower())
    return items


@app.delete("/api/downloads")
async def api_downloads_delete_all(req: Request):
    auth(req)
    apagados = 0
    for vid, _d, audio in downloads_do_aparelho():
        try:
            audio.unlink()
            (APP_DOWNLOADS_DIR / f"{vid}.json").unlink(missing_ok=True)
            (APP_DOWNLOADS_DIR / f"{vid}.uid").unlink(missing_ok=True)
            apagados += 1
        except OSError:
            continue
    vids_baixados(recarregar=True)
    return {"ok": True, "apagados": apagados}


@app.delete("/api/downloads/{vid}")
async def api_downloads_delete(vid: str, req: Request):
    auth(req)
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,20}", vid):
        return erro("identificador inválido", 400)
    item = download_local(vid)
    if not item:
        return erro("Download não encontrado", 404)
    try:
        item[0].unlink()
        (APP_DOWNLOADS_DIR / f"{vid}.json").unlink(missing_ok=True)
        (APP_DOWNLOADS_DIR / f"{vid}.uid").unlink(missing_ok=True)
        vids_baixados(recarregar=True)
        return {"ok": True}
    except OSError:
        return erro("não foi possível apagar o download", 500)


@app.get("/api/stats/semana")
async def api_stats_semana(req: Request):
    """Tempo de escuta dos últimos sete dias, em baldes por dia."""
    s = auth(req)
    return escuta_por_dia(s.uid)


@app.get("/api/stats/resumo")
async def api_stats_resumo(req: Request, dias: int = 30):
    """Top artistas e top faixas na janela (padrão 30 dias), para a tela de estatísticas."""
    s = auth(req)
    try:
        dias = max(1, min(int(dias), 365))
    except (TypeError, ValueError):
        dias = 30
    desde = time.time() - dias * 86400
    artistas = [dict(r) for r in db.execute(
        "SELECT f.artista AS artista, COUNT(*) AS faixas, COALESCE(SUM(e.segundos),0) AS segundos "
        "FROM escuta e JOIN faixas f ON f.id=e.vid "
        "WHERE e.uid=? AND e.quando>=? AND TRIM(COALESCE(f.artista,''))<>'' "
        "GROUP BY f.artista ORDER BY segundos DESC, faixas DESC LIMIT 5", (s.uid, desde)).fetchall()]
    faixas = [dict(r) for r in db.execute(
        "SELECT f.id AS id, f.titulo AS titulo, f.artista AS artista, COUNT(*) AS vezes, "
        "COALESCE(SUM(e.segundos),0) AS segundos "
        "FROM escuta e JOIN faixas f ON f.id=e.vid WHERE e.uid=? AND e.quando>=? "
        "GROUP BY f.id ORDER BY vezes DESC, segundos DESC LIMIT 5", (s.uid, desde)).fetchall()]
    total = db.execute("SELECT COALESCE(SUM(segundos),0) s, COUNT(*) n FROM escuta "
                       "WHERE uid=? AND quando>=?", (s.uid, desde)).fetchone()
    return {"ok": True, "dias": dias, "total_segundos": int(total["s"] or 0),
            "total_faixas": int(total["n"] or 0), "artistas": artistas, "faixas": faixas}


@app.post("/api/backup")
async def api_backup_criar(req: Request):
    """Cria um snapshot da coleção dentro do armazenamento privado do app."""
    s = auth(req)
    return {"ok": True, **await asyncio.to_thread(gravar_backup, s.uid)}


@app.get("/api/backups")
async def api_backups(req: Request):
    s = auth(req)
    return {"ok": True, "itens": await asyncio.to_thread(listar_backups, s.uid)}


@app.get("/api/conta/dados")
async def api_conta_dados(req: Request):
    """Exporta tudo o que é da conta (LGPD): coleção, ajustes, escuta e downloads."""
    s = auth(req)
    dados = {
        "gerado_em": utc_iso(),
        "aplicativo": "VYBE",
        "versao": os.getenv("VYBE_APP_VERSION", ""),
        "conta": {"nome": s.nome, "tiktok": s.tiktok,
                  "vinculada_supabase": bool(s.supabase_uid)},
        "configuracoes": dict(s.cfg),
        "colecao": await asyncio.to_thread(montar_backup, s.uid),
        "tempo_de_escuta": escuta_por_dia(s.uid, 30),
        "recomendacoes": {
            "preferencias": await asyncio.to_thread(recomendador.preferencias, db, s.uid),
            "artistas_banidos": sorted(await asyncio.to_thread(
                recomendador.artistas_banidos, db, s.uid)),
            "impressoes": db.execute("SELECT COUNT(*) c FROM impressoes_reco WHERE uid=?",
                                     (s.uid,)).fetchone()["c"],
        },
        "downloads": await asyncio.to_thread(resumo_espaco),
    }
    return JSONResponse(dados, headers={
        "Content-Disposition": 'attachment; filename="vybe-meus-dados.json"'})


@app.post("/api/conta/exclusao/pedir")
async def api_conta_exclusao_pedir(req: Request):
    """Primeiro toque: devolve um código de 6 dígitos, válido por 10 minutos."""
    s = auth(req)
    codigo = f"{secrets.randbelow(1000000):06d}"
    EXCLUSOES[s.uid] = (codigo, time.time() + 600)
    return {"ok": True, "codigo": codigo, "expira_em": 600,
            "aviso": "Digite o código para confirmar. Ele expira em 10 minutos."}


def _apagar_dados_conta(uid):
    """Apaga a conta local inteira: coleção, sinais, escuta, downloads e sessões."""
    for tabela in ("biblioteca", "playlists_local", "playlist_tracks_local", "favorite_changes",
                   "playlist_deletions", "playlist_track_deletions", "eventos", "escuta", "sessoes",
                   "preferencias_reco", "artistas_banidos", "impressoes_reco"):
        try:
            db.execute(f"DELETE FROM {tabela} WHERE uid=?", (uid,))
        except sqlite3.Error:
            continue
    db.execute("DELETE FROM usuarios WHERE id=?", (uid,))
    db.commit()
    SESSOES.pop(uid, None)
    pasta = pasta_backups(uid)
    if pasta.is_dir():
        for arquivo in sorted(pasta.rglob("*"), reverse=True):
            try:
                arquivo.unlink() if arquivo.is_file() else arquivo.rmdir()
            except OSError:
                pass
        try:
            pasta.rmdir()
        except OSError:
            pass
    alvo = str(uid)
    for meta in APP_DOWNLOADS_DIR.glob("*.json"):
        vid = meta.stem
        if _dono_download(vid) != alvo:
            continue
        for sufixo in (".json", ".uid"):
            try:
                (APP_DOWNLOADS_DIR / f"{vid}{sufixo}").unlink()
            except OSError:
                pass
        try:
            arquivo = download_local(vid)
            if arquivo:
                Path(arquivo).unlink(missing_ok=True)
        except Exception:
            pass


async def _apagar_conta_remota(s):
    """Pede a exclusão da conta Supabase à Edge Function; devolve o estado da tentativa."""
    if not (s.supabase_uid and s.supabase_token):
        return "não vinculada"
    url = f"{SUPABASE_URL}/functions/v1/delete-account"
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resposta = await client.post(url, headers={
                "apikey": SUPABASE_KEY, "Authorization": "Bearer " + s.supabase_token},
                json={"confirmar": True})
    except httpx.HTTPError:
        return "pendente"
    return "apagada" if resposta.status_code in (200, 202, 204) else "pendente"


@app.delete("/api/conta/exclusao")
async def api_conta_exclusao(req: Request):
    """Segundo toque: confere o código e apaga a conta (local e, se possível, na nuvem)."""
    s = auth(req)
    d = await _corpo(req)
    pedido = EXCLUSOES.get(s.uid)
    if not pedido or pedido[1] < time.time():
        EXCLUSOES.pop(s.uid, None)
        return erro("Nenhum pedido de exclusão válido. Comece de novo.", 409)
    if str(d.get("codigo") or "").strip() != pedido[0]:
        return erro("Código de confirmação incorreto.")
    EXCLUSOES.pop(s.uid, None)
    uid = s.uid
    remoto = await _apagar_conta_remota(s)
    await asyncio.to_thread(_apagar_dados_conta, uid)
    return {"ok": True, "remoto": remoto,
            "aviso": ("Conta apagada." if remoto in ("apagada", "não vinculada")
                      else "Dados locais apagados; a conta na nuvem ainda não foi removida.")}


@app.get("/api/backup/arquivo/{nome}")
async def api_backup_arquivo(nome: str, req: Request):
    s = auth(req)
    if not BACKUP_NOME_RE.fullmatch(nome):
        raise HTTPException(400, "Backup inválido.")
    destino = pasta_backups(s.uid) / nome
    if not destino.is_file():
        raise HTTPException(404, "Backup não encontrado.")
    return FileResponse(destino, media_type="application/json", filename=nome)


@app.post("/api/backup/restaurar")
async def api_backup_restaurar(req: Request):
    """Restaura de um snapshot do aparelho ou do JSON enviado pela tela."""
    s = auth(req)
    try:
        d = await req.json()
    except Exception:
        return erro("Backup inválido.")
    if not isinstance(d, dict):
        return erro("Backup inválido.")
    dados = d.get("dados")
    nome = str(d.get("arquivo") or "")
    if dados is None and nome:
        if not BACKUP_NOME_RE.fullmatch(nome):
            return erro("Backup inválido.")
        caminho = pasta_backups(s.uid) / nome
        if not caminho.is_file():
            return erro("Backup não encontrado.", 404)
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return erro("Não foi possível ler o backup.")
    if dados is None:
        return erro("Envie o conteúdo do backup.")
    try:
        resumo = await asyncio.to_thread(restaurar_backup, s.uid, dados)
    except ValueError as exc:
        return erro(str(exc))
    return {"ok": True, **resumo}


@app.get("/api/downloads/espaco")
async def api_downloads_espaco(req: Request):
    """Separa o espaço usado por provedor e por artista, com os maiores arquivos."""
    s = auth(req)
    return await asyncio.to_thread(resumo_espaco)


@app.get("/api/downloads/integridade")
async def api_downloads_integridade(req: Request):
    """Confere a pasta de downloads: sobras de transferência interrompida e arquivos vazios."""
    auth(req)
    integros, problemas = await asyncio.to_thread(varre_downloads)
    return {"ok": True, "integros": len(integros), "problemas": problemas,
            "total": sum(len(v) for v in problemas.values())}


@app.post("/api/downloads/limpar")
async def api_downloads_limpar(req: Request):
    """Apaga só o lixo da varredura; nenhum download íntegro é tocado."""
    auth(req)
    integros, problemas = await asyncio.to_thread(varre_downloads)
    liberados = removidos = 0
    for vid in problemas["sem_audio"]:
        for sufixo in (".json", ".uid"):
            alvo = APP_DOWNLOADS_DIR / f"{vid}{sufixo}"
            try:
                liberados += alvo.stat().st_size
                alvo.unlink(missing_ok=True)
                removidos += 1
            except OSError:
                pass
    for vid in problemas["uid_orfao"]:
        try:
            (APP_DOWNLOADS_DIR / f"{vid}.uid").unlink(missing_ok=True)
            removidos += 1
        except OSError:
            pass
    for nome in problemas["sem_metadado"] + problemas["parcial"]:
        alvo = APP_DOWNLOADS_DIR / nome
        try:
            liberados += alvo.stat().st_size
            alvo.unlink(missing_ok=True)
            removidos += 1
        except OSError:
            pass
    vids_baixados(recarregar=True)
    return {"ok": True, "removidos": removidos, "bytes": liberados,
            "integros": len(integros)}


@app.get("/api/biblioteca")
async def api_biblioteca(req: Request, filtro: str = "historico", q: str = ""):
    s = auth(req)
    sql = ("SELECT f.id,f.titulo,f.artista,f.duracao,b.tocadas,b.favorita,b.ultima FROM biblioteca b "
           "JOIN faixas f ON f.id=b.vid WHERE b.uid=?")
    args = [s.uid]
    ordem = " ORDER BY f.titulo"
    if filtro == "historico":
        sql += " AND b.tocadas>0"
        ordem = " ORDER BY b.ultima DESC"
    elif filtro == "favoritas":
        sql += " AND b.favorita=1"
    elif filtro == "mais_tocadas":
        sql += " AND b.tocadas>0"
        ordem = " ORDER BY b.tocadas DESC, b.ultima DESC"
    elif filtro == "esquecidas":
        # Tocadas alguma vez, mas há mais tempo: bom lugar para reencontrar o que ficou parado.
        sql += " AND b.tocadas>0"
        ordem = " ORDER BY b.ultima ASC"
    elif filtro == "nunca_tocadas":
        sql += " AND b.tocadas=0"
    if q:
        sql += " AND (f.titulo LIKE ? OR f.artista LIKE ?)"
        args += [f"%{q}%", f"%{q}%"]
    limite = 2000 if filtro == "baixadas" else 300
    linhas = [dict(r) for r in db.execute(sql + ordem + " LIMIT ?", args + [limite]).fetchall()]
    baixados = vids_baixados()
    if filtro == "baixadas":
        linhas = [r for r in linhas if r["id"] in baixados]
    for linha in linhas:
        linha["baixada"] = linha["id"] in baixados
    return linhas[:300]


@app.post("/api/usar")
async def api_usar(req: Request):
    s = auth(req)
    r = db.execute("SELECT * FROM faixas WHERE id=?", ((await req.json())["id"],)).fetchone()
    if not r:
        return {"ok": False}
    ok, msg = await s.enfileirar({"id": r["id"], "titulo": r["titulo"],
                                  "artista": r["artista"], "duracao": r["duracao"]})
    return {"ok": ok, "msg": msg}


@app.post("/api/fav")
async def api_fav(req: Request):
    s = auth(req)
    vid=str((await req.json())["id"])
    db.execute("UPDATE biblioteca SET favorita = 1 - favorita WHERE uid=? AND vid=?", (s.uid, vid))
    state=db.execute("SELECT favorita FROM biblioteca WHERE uid=? AND vid=?",(s.uid,vid)).fetchone()
    if state:
        db.execute("INSERT INTO favorite_changes(uid,vid,is_favorite) VALUES(?,?,?) ON CONFLICT(uid,vid) DO UPDATE SET is_favorite=excluded.is_favorite",(s.uid,vid,int(state["favorita"])))
    if state:
        recomendador.registrar(db, s.uid, vid,
                               "favor" if state["favorita"] else "desfavor")
    db.commit()
    if s.supabase_token:
        try: await api_supabase_sync(req)
        except Exception: pass
    return {"ok": True}


@app.post("/api/importar")
async def api_importar(req: Request):
    s = auth(req)
    d = await req.json()
    if SO_BIBLIOTECA:
        return {"ok": False, "msg": "downloads desativados neste servidor (modo só biblioteca)"}
    if s.imp["rodando"]:
        return {"ok": False, "msg": "já existe uma importação em andamento"}
    try:
        qs = s.parse_importacao(d.get("texto", ""))
    except Exception:
        return {"ok": False, "msg": "não consegui ler o arquivo"}
    if not qs:
        return {"ok": False, "msg": "lista vazia"}
    qs = qs[:500]
    playlist_nome=str(d.get("playlist_nome") or "").strip()[:80]
    playlist_id=None
    if playlist_nome:
        playlist_id=str(uuid.uuid4())
        db.execute("INSERT INTO playlists_local(id,uid,nome,descricao,cover_url,is_public,updated_at) VALUES(?,?,?,?,?,?,?)",
            (playlist_id,s.uid,playlist_nome,"Importada pelo VYBE","",0,utc_iso()))
        db.commit()
    bg(s.importar(qs, playlist_id))
    return {"ok": True, "msg": f"importando {len(qs)} músicas" + (f" para {playlist_nome}" if playlist_nome else ""), "playlist_id":playlist_id}


_android_lock = threading.RLock()
_android_thread = None
_android_server = None
_android_stop_requested = False
_android_stopped = threading.Event()
_android_stopped.set()


async def main():
    global _android_server
    with _android_lock:
        if _android_stop_requested:
            return

    MUSIC_DIR.mkdir(exist_ok=True)
    GER_DL.limpar_tudo()   # sobras de downloads interrompidos nunca ficam no armazenamento
    # Downloads salvos por versões anteriores ficam em claro: cifra agora, com a chave
    # do Keystore, para que nenhum áudio continue acessível fora do app.
    protegidos = cofre.migrar(APP_DOWNLOADS_DIR)
    if protegidos:
        print(f"Cofre: {protegidos} download(s) antigo(s) protegido(s).")
    for r in db.execute("SELECT * FROM usuarios").fetchall():
        criar_sessao(r)
    if STREAMING:
        print("Modo streaming: nenhum arquivo de áudio será salvo.")
    if SO_BIBLIOTECA:
        print("Modo só biblioteca: nenhum download novo será feito.")
    if CONVITE == "troque-este-codigo":
        print("⚠️  Defina BOT_CONVITE com um código seu antes de abrir o bot para outras pessoas.")
    print(f"Painel: http://localhost:{PORT}   ({len(SESSOES)} usuário(s) carregado(s))")

    servidor = uvicorn.Server(uvicorn.Config(app, host=HOST, port=PORT, log_level="warning"))
    with _android_lock:
        # A parada pode chegar enquanto o backend ainda está preparando o banco.
        if _android_stop_requested:
            servidor.should_exit = True
        _android_server = servidor
    try:
        await servidor.serve()
    finally:
        with _android_lock:
            if _android_server is servidor:
                _android_server = None


def android_start():
    """Inicia o backend local e evita servidores duplicados após parar/reiniciar."""
    global _android_thread, _android_stop_requested

    with _android_lock:
        thread_atual = _android_thread
        em_execucao = bool(thread_atual and thread_atual.is_alive())
        aguardando_parada = em_execucao and _android_stop_requested
        if em_execucao and not aguardando_parada:
            return

    # Não tenta abrir a mesma porta enquanto o Uvicorn anterior ainda está encerrando.
    if aguardando_parada:
        if not _android_stopped.wait(timeout=15):
            print("[Android] O backend anterior ainda está encerrando; nova inicialização cancelada.")
            return
        # O Event é sinalizado no finally da thread; join garante que ela realmente saiu.
        if thread_atual and thread_atual is not threading.current_thread():
            thread_atual.join(timeout=2)

    with _android_lock:
        if _android_thread and _android_thread.is_alive():
            return
        # APK de atualização de uma sessão anterior já foi instalado (ou descartado).
        atualizacoes.limpar_antigos(BASE)
        _android_stop_requested = False
        _android_stopped.clear()

        def runner():
            try:
                asyncio.run(main())
            except Exception as exc:
                print(f"[Android] Falha ao iniciar backend: {exc}")
            finally:
                _android_stopped.set()

        _android_thread = threading.Thread(target=runner, name="BotMusicaLocal", daemon=True)
        _android_thread.start()


def android_stop():
    """Solicita parada idempotente do Uvicorn, inclusive durante a inicialização."""
    global _android_stop_requested
    with _android_lock:
        _android_stop_requested = True
        servidor = _android_server
        em_execucao = bool(_android_thread and _android_thread.is_alive())
        if servidor is not None:
            servidor.should_exit = True
        if not em_execucao:
            _android_stopped.set()
        return em_execucao

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass


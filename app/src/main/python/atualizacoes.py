"""Canal de atualização do VYBE.

O app consulta `versoes.json`, publicado junto dos APKs, para saber qual é a versão
mais nova. O download acontece aqui (com verificação de SHA-256) e a instalação é
feita pelo Android, que é quem pode abrir o instalador de pacotes.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx


VERSAO_RE = re.compile(r"^[0-9]{1,3}(\.[0-9]{1,3}){1,3}$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
CONTROLE_RE = re.compile(r"[\x00-\x1f\x7f]+")
MAX_APK = 400 * 1024 * 1024
MAX_MENSAGEM = 300
CACHE_SEGUNDOS = 600
# Assets de release saem de github.com e são servidos por
# release-assets.githubusercontent.com (os dois nomes antigos seguem aceitos).
HOSTS_APK = {"github.com", "objects.githubusercontent.com",
             "release-assets.githubusercontent.com", "raw.githubusercontent.com"}

REPO_RELEASES = "CASS10H/Vybe-project"
MANIFESTO_PADRAO = (f"https://github.com/{REPO_RELEASES}"
                    "/releases/latest/download/versoes.json")


class AtualizacaoError(RuntimeError):
    pass


class _Estado:
    """Progresso do download em andamento (um por processo)."""

    def __init__(self):
        self.trava = threading.Lock()
        self.versao = ""
        self.baixado = 0
        self.total = 0
        self.estado = "parado"   # parado | baixando | pronto | erro
        self.erro = ""
        self.caminho = ""
        self.cancelar = False


ESTADO = _Estado()
_cache = {"quando": 0.0, "dados": None}


def versao_instalada(base: Path) -> dict:
    """Versão do app instalado, gravada pelo Android em <dados>/versao.json."""
    for caminho in (base / "versao.json", base.parent / "versao.json",
                    base / "bot-musica" / "versao.json"):
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(dados, dict) and dados.get("versao"):
            return {"versao": str(dados["versao"])[:20],
                    "code": int(dados.get("code") or 0),
                    "plataforma": str(dados.get("plataforma") or "android")[:20]}
    return {"versao": os.getenv("VYBE_APP_VERSION", "desconhecida")[:20],
            "code": int(os.getenv("VYBE_APP_CODE", "0") or 0),
            # O PC também roda em Linux/macOS; quem manda é o modo de execução.
            "plataforma": "android" if os.getenv("BOT_LOCAL_ANDROID") == "1" else "pc"}


def url_manifesto() -> str:
    valor = os.getenv("VYBE_UPDATE_URL", "").strip()
    if valor:
        return valor
    return MANIFESTO_PADRAO


def _limpar_versao(item):
    if not isinstance(item, dict):
        return None
    versao = str(item.get("versao") or "").strip()
    url = str(item.get("url") or "").strip()
    if not VERSAO_RE.fullmatch(versao):
        return None
    partes = urlparse(url)
    if partes.scheme != "https" or partes.hostname not in HOSTS_APK:
        return None
    try:
        code = int(item.get("code") or 0)
        tamanho = int(item.get("bytes") or 0)
    except (TypeError, ValueError):
        return None
    sha = str(item.get("sha256") or "").strip().lower()
    if not SHA_RE.fullmatch(sha):
        return None
    notas = item.get("notas")
    if isinstance(notas, list):
        notas = [str(x)[:200] for x in notas][:8]
    else:
        notas = [str(notas)[:200]] if notas else []
    return {"versao": versao, "code": code, "url": url, "bytes": tamanho,
            "sha256": sha, "notas": notas, "data": str(item.get("data") or "")[:20]}


def _limpar_minima(valor) -> int:
    """Menor `code` aceito; zero (ou lixo) significa "sem versão mínima"."""
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        return 0
    return numero if 0 < numero <= 10_000_000 else 0


def _limpar_mensagem(valor) -> str:
    """Texto puro, uma linha só: quem exibe usa textContent, nunca HTML."""
    texto = CONTROLE_RE.sub(" ", str(valor or ""))
    return " ".join(texto.split())[:MAX_MENSAGEM]


def manifesto(forcar=False) -> dict:
    agora = time.time()
    if not forcar and _cache["dados"] and agora - _cache["quando"] < CACHE_SEGUNDOS:
        return _cache["dados"]
    try:
        with httpx.Client(timeout=httpx.Timeout(12, connect=8), follow_redirects=True,
                          headers={"User-Agent": "VYBE-update-check"}) as cliente:
            resposta = cliente.get(url_manifesto())
            resposta.raise_for_status()
            dados = resposta.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise AtualizacaoError("Não foi possível consultar o servidor de atualizações.") from exc
    versoes = [v for v in (_limpar_versao(x) for x in (dados.get("versoes") or [])) if v]
    if not versoes:
        raise AtualizacaoError("O servidor de atualizações não informou nenhuma versão válida.")
    versoes.sort(key=lambda v: (v["code"], v["versao"]), reverse=True)
    resultado = {"versoes": versoes, "consultado": int(agora),
                 "minima": _limpar_minima(dados.get("minima")),
                 "mensagem": _limpar_mensagem(dados.get("mensagem"))}
    _cache.update(quando=agora, dados=resultado)
    return resultado


def _maior(versoes, code_atual):
    for item in versoes:
        if item["code"] > code_atual:
            return item
    return None


def estado(base: Path, forcar: bool = False) -> dict:
    atual = versao_instalada(base)
    try:
        dados = manifesto(forcar=forcar)
    except AtualizacaoError as exc:
        # Sem manifesto o app nunca bloqueia: um servidor fora do ar não pode
        # deixar o usuário sem o aplicativo.
        return {"ok": False, "atual": atual, "nova": None, "versoes": [],
                "erro": str(exc), "plataforma": atual["plataforma"],
                "obrigatoria": False, "minima": 0, "mensagem": ""}
    nova = _maior(dados["versoes"], atual["code"])
    minima = int(dados.get("minima") or 0)
    # Só obriga quando existe uma versão que realmente atende ao mínimo; senão
    # o usuário ficaria preso numa tela sem saída.
    obrigatoria = bool(minima and atual["code"] < minima
                       and nova and nova["code"] >= minima)
    return {"ok": True, "atual": atual, "nova": nova,
            "versoes": dados["versoes"][:40], "erro": "",
            "plataforma": atual["plataforma"], "obrigatoria": obrigatoria,
            "minima": minima, "mensagem": str(dados.get("mensagem") or "")}


def destino_apk(base: Path, versao: str) -> Path:
    pasta = base / "atualizacoes"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta / f"VYBE-{versao}.apk"


def progresso() -> dict:
    with ESTADO.trava:
        return {"versao": ESTADO.versao, "baixado": ESTADO.baixado,
                "total": ESTADO.total, "estado": ESTADO.estado,
                "erro": ESTADO.erro, "caminho": ESTADO.caminho}


def cancelar():
    with ESTADO.trava:
        if ESTADO.estado == "baixando":
            ESTADO.cancelar = True


def baixar(base: Path, item: dict) -> dict:
    """Baixa o APK em segundo plano; devolve o estado inicial do progresso."""
    with ESTADO.trava:
        if ESTADO.estado == "baixando":
            return progresso()
        ESTADO.versao = item["versao"]
        ESTADO.baixado = 0
        ESTADO.total = item["bytes"]
        ESTADO.estado = "baixando"
        ESTADO.erro = ""
        ESTADO.caminho = ""
        ESTADO.cancelar = False
    limpar_antigos(base, item["versao"])
    threading.Thread(target=_baixar, args=(base, item), daemon=True).start()
    return progresso()


def _baixar(base: Path, item: dict):
    destino = destino_apk(base, item["versao"])
    parcial = destino.with_suffix(".part")
    resumo = hashlib.sha256()
    total = 0
    try:
        with httpx.Client(timeout=httpx.Timeout(60, connect=20), follow_redirects=True,
                          headers={"User-Agent": "VYBE-update-download"}) as cliente:
            with cliente.stream("GET", item["url"]) as resposta:
                resposta.raise_for_status()
                final = urlparse(str(resposta.url))
                if final.scheme != "https" or final.hostname not in HOSTS_APK:
                    raise AtualizacaoError("O APK veio de um endereço não autorizado.")
                esperado = int(resposta.headers.get("content-length") or 0)
                if esperado > MAX_APK:
                    raise AtualizacaoError("O APK é maior que o limite permitido.")
                with open(parcial, "wb") as saida:
                    for bloco in resposta.iter_bytes(64 * 1024):
                        with ESTADO.trava:
                            if ESTADO.cancelar:
                                raise InterruptedError("Download cancelado.")
                        total += len(bloco)
                        if total > MAX_APK:
                            raise AtualizacaoError("O APK passou do limite de tamanho.")
                        resumo.update(bloco)
                        saida.write(bloco)
                        with ESTADO.trava:
                            ESTADO.baixado = total
                            if esperado and ESTADO.total != esperado:
                                ESTADO.total = esperado
        if total <= 1024:
            raise AtualizacaoError("O servidor entregou um arquivo vazio.")
        if resumo.hexdigest() != item["sha256"]:
            raise AtualizacaoError("A verificação do APK falhou. Baixe de novo.")
        os.replace(parcial, destino)
        with ESTADO.trava:
            ESTADO.estado = "pronto"
            ESTADO.baixado = total
            ESTADO.total = total
            ESTADO.caminho = str(destino)
    except InterruptedError:
        _limpar(parcial)
        with ESTADO.trava:
            ESTADO.estado = "parado"
            ESTADO.erro = "Download cancelado."
    except Exception as exc:  # rede, disco, sha...
        _limpar(parcial)
        with ESTADO.trava:
            ESTADO.estado = "erro"
            ESTADO.erro = str(exc) or "Falha ao baixar a atualização."


def _limpar(caminho: Path):
    try:
        caminho.unlink()
    except OSError:
        pass


def limpar_antigos(base: Path, manter: str = ""):
    """Apaga APKs baixados de versões que não são a atual (economiza espaço)."""
    pasta = base / "atualizacoes"
    if not pasta.is_dir():
        return
    for arquivo in pasta.glob("VYBE-*.apk*"):
        if manter and arquivo.name == f"VYBE-{manter}.apk":
            continue
        _limpar(arquivo)

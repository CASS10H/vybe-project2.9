"""Recomendação híbrida v2 das músicas do VYBE.

O motor trabalha em quatro passos, todos locais e baratos:

1. **Recuperação** — de onde vêm os candidatos: biblioteca (faixas suas), coocorrência
   ("quem ouve X também ouve Y" entre contas e playlists), transições de sessão
   ("depois desta você costuma ouvir aquela") e, nas descobertas, o catálogo público.
2. **Perfil e contexto** — afinidade por faixa, artista e gênero (com meia-vida de 21
   dias), sessão recente, período do dia, histórico de pulos, artistas banidos e o modo
   escolhido (familiar / equilibrado / explorar).
3. **Ranking** — cada sinal é normalizado para 0..1 e somado com os pesos do modo; o que
   você pulou, o que foi mostrado e ignorado e o que tocou agora entram como castigo.
4. **Diversificação MMR** — escolhe por relevância penalizando repetir artista, gênero e
   álbum, e devolve o motivo de cada sugestão para o painel explicar.

Tudo puro sobre SQLite (testável em memória). Rede, YouTube e Deezer ficam no `bot.py`.
"""
from __future__ import annotations

import math
import re
import sqlite3
import time
from collections import defaultdict

# Meia-vida dos sinais: a cada 21 dias um evento vale metade.
MEIA_VIDA_DIAS = 21.0
# Eventos mais antigos que isso não entram na conta (o banco também é podado).
JANELA_EVENTOS_DIAS = 180
# Faixa tocada nesse intervalo não é recomendada de novo (a não ser que a biblioteca seja mínima).
REPETICAO_HORAS = 1.5
# No máximo duas faixas do mesmo artista na lista.
COTA_ARTISTA = 2
# No máximo duas do mesmo gênero/álbum (evita a lista virar um bloco só).
COTA_GENERO = 2
COTA_ALBUM = 2
# Quantas músicas recentes servem de âncora para a similaridade.
ANCORAS = 6
# O mesmo resultado é reaproveitado por 60 s (o painel atualiza com frequência).
CACHE_SEG = 60.0
# Coocorrência entre contas custa uma varredura: guarda por 10 min.
COOCORRENCIA_SEG = 600.0
# Janela para considerar "mostrado e ignorado".
IMPRESSAO_DIAS = 14

# Peso de cada tipo de sinal. "fim" e "pulou" ainda são multiplicados pela conclusão.
PESOS = {
    "play": 1.0,
    "fim": 1.6,
    "pulou": -1.3,
    "favor": 3.0,
    "desfavor": -2.0,
    "pediu": 0.8,
    "baixou": 1.5,
    "replay": 1.2,        # mesma faixa de novo no mesmo dia
    "add_playlist": 1.4,  # guardar na playlist é intenção explícita
}

MODOS = ("automatico", "familiar", "equilibrado", "explorar")
DIVERSIDADES = ("baixa", "media", "alta")
MODO_PADRAO = "automatico"
DIVERSIDADE_PADRAO = "media"

# Pesos por modo. Em todos eles a popularidade pesa mais que a novidade para que a
# biblioteca fria (sem sinal nenhum) caia no "Popular no VYBE", como antes.
PESOS_MODO = {
    "familiar": {
        "afinidade": 0.42, "artista": 0.16, "genero": 0.04, "similaridade": 0.10,
        "transicao": 0.04, "coocorrencia": 0.04, "popularidade": 0.08, "novidade": 0.02,
        "frescor": 0.06,
    },
    "equilibrado": {
        "afinidade": 0.30, "artista": 0.12, "genero": 0.10, "similaridade": 0.12,
        "transicao": 0.08, "coocorrencia": 0.08, "popularidade": 0.09, "novidade": 0.06,
        "frescor": 0.05,
    },
    "explorar": {
        "afinidade": 0.16, "artista": 0.08, "genero": 0.16, "similaridade": 0.10,
        "transicao": 0.06, "coocorrencia": 0.12, "popularidade": 0.06, "novidade": 0.16,
        "frescor": 0.06,
    },
}

# Lambda do MMR e cotas de diversidade para cada nível pedido.
_DIVERSIDADE = {
    "baixa": {"lambda": 0.88, "artista": 3, "genero": 3, "album": 3},
    "media": {"lambda": 0.72, "artista": COTA_ARTISTA, "genero": COTA_GENERO, "album": COTA_ALBUM},
    "alta": {"lambda": 0.52, "artista": 1, "genero": 1, "album": 1},
}

PESOS_RANKING = PESOS_MODO["equilibrado"]

_PARADAS = {
    "the", "a", "o", "e", "de", "da", "do", "das", "dos", "feat", "ft", "official",
    "video", "audio", "lyrics", "lyric", "remastered", "version", "edit", "radio",
    "with", "and", "in", "of", "ao", "vivo", "live", "hd", "hq", "mv", "clip",
}

PREFERENCIAS_PADRAO = {
    "modo": MODO_PADRAO,
    "diversidade": DIVERSIDADE_PADRAO,
    "incluir_descobertas": "1",
    "sementes": "",   # JSON com os artistas/gêneros escolhidos no cold start
}

_cache: dict[int, tuple[float, dict]] = {}
_cache_coocorrencia: dict[int, tuple[float, dict[str, dict[str, float]]]] = {}
_tabelas_cache: dict[int, set[str]] = {}
_ultima_poda = 0.0


# ---------------------------------------------------------------- banco

def _tabelas(conn: sqlite3.Connection) -> set[str]:
    """Quais tabelas existem. Os testes montam bancos parciais; o motor não pode quebrar."""
    chave = id(conn)
    guardado = _tabelas_cache.get(chave)
    if guardado is not None:
        return guardado
    try:
        nomes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    except sqlite3.Error:
        nomes = set()
    _tabelas_cache[chave] = nomes
    return nomes


def _tem(conn: sqlite3.Connection, tabela: str) -> bool:
    return tabela in _tabelas(conn)


def garantir_schema(conn: sqlite3.Connection) -> None:
    """Cria a tabela de eventos (idempotente) e poda o que já envelheceu."""
    conn.executescript(
        """
CREATE TABLE IF NOT EXISTS eventos(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  uid INTEGER NOT NULL, vid TEXT NOT NULL, tipo TEXT NOT NULL,
  valor REAL DEFAULT 1.0, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS ix_eventos_uid ON eventos(uid, ts);
CREATE INDEX IF NOT EXISTS ix_eventos_vid ON eventos(vid, ts);
"""
    )
    conn.commit()
    _tabelas_cache.pop(id(conn), None)
    podar(conn)


def podar(conn: sqlite3.Connection, agora: float | None = None) -> int:
    """Remove eventos fora da janela. Roda no máximo uma vez por hora."""
    global _ultima_poda
    agora = time.time() if agora is None else agora
    if agora - _ultima_poda < 3600:
        return 0
    corte = agora - JANELA_EVENTOS_DIAS * 86400
    cur = conn.execute("DELETE FROM eventos WHERE ts < ?", (corte,))
    conn.commit()
    _ultima_poda = agora
    return cur.rowcount or 0


def registrar(conn: sqlite3.Connection, uid: int, vid: str, tipo: str,
              valor: float = 1.0, ts: float | None = None) -> None:
    """Anota um sinal de uso. Ignora tipo desconhecido e faixa sem id válido."""
    if tipo not in PESOS or not vid:
        return
    agora = time.time() if ts is None else ts
    try:
        conn.execute(
            "INSERT INTO eventos(uid, vid, tipo, valor, ts) VALUES(?,?,?,?,?)",
            (int(uid), str(vid), tipo, float(valor), agora),
        )
        conn.commit()
    except sqlite3.Error:
        return
    invalida_cache(int(uid))
    podar(conn, agora)


# ---------------------------------------------------------------- utilidades

def _decaimento(ts: float | None, agora: float) -> float:
    if not ts:
        return 0.0
    dias = max(0.0, agora - ts) / 86400.0
    return 0.5 ** (dias / MEIA_VIDA_DIAS)


def _tokens(titulo: str) -> set[str]:
    limpo = "".join(c if c.isalnum() else " " for c in (titulo or "").lower())
    return {p for p in limpo.split() if len(p) > 2 and p not in _PARADAS}


def _artista_base(artista: str) -> str:
    """'Daft Punk feat. Pharrell' → 'daft punk': o artista principal é quem manda."""
    a = (artista or "").lower()
    for corte in (" feat", " ft.", " ft ", " featuring ", " & ", " x ", ",", ";"):
        a = a.split(corte)[0]
    return " ".join(a.split())


def _normalizar(valores: dict[str, float]) -> dict[str, float]:
    """Leva cada componente para 0..1 (sem isso um sinal dominaria o outro)."""
    if not valores:
        return {}
    maior = max(valores.values())
    if maior <= 0:
        return {k: 0.0 for k in valores}
    return {k: max(0.0, v) / maior for k, v in valores.items()}


def _titulo_base(titulo) -> str:
    """"Get Lucky (feat. …)" e "Get Lucky - Radio Edit" contam como a mesma música."""
    t = re.sub(r"[\(\[\{].*?[\)\]\}]", " ", str(titulo or ""))
    t = re.split(r"\s[-–—]\s", t)[0]
    return t


def _chave(titulo, artista) -> tuple[str, str]:
    """(artista, título) sem acento, caixa, versão ou pontuação — para não repetir."""
    def limpa(t):
        t = "".join(c for c in str(t or "").lower() if c.isalnum() or c.isspace())
        return " ".join(t.split())
    return (_artista_base(limpa(artista)).replace(" ", ""),
            limpa(_titulo_base(titulo)).replace(" ", ""))


def _periodo_do_dia(hora: int) -> str:
    if 5 <= hora < 12:
        return "manhã"
    if 12 <= hora < 18:
        return "tarde"
    if 18 <= hora < 23:
        return "noite"
    return "madrugada"


# ---------------------------------------------------------------- preferências

def preferencias(conn: sqlite3.Connection, uid: int) -> dict[str, str]:
    """Modo, diversidade e descobertas ligadas — com os padrões quando não há nada salvo."""
    prefs = dict(PREFERENCIAS_PADRAO)
    if not _tem(conn, "preferencias_reco"):
        return prefs
    try:
        for linha in conn.execute("SELECT chave, valor FROM preferencias_reco WHERE uid=?",
                                  (int(uid),)):
            if linha["chave"] in prefs:
                prefs[linha["chave"]] = str(linha["valor"] if linha["valor"] is not None else "")
    except sqlite3.Error:
        return prefs
    if prefs.get("modo") not in MODOS:
        prefs["modo"] = MODO_PADRAO
    if prefs.get("diversidade") not in DIVERSIDADES:
        prefs["diversidade"] = DIVERSIDADE_PADRAO
    return prefs


def salvar_preferencias(conn: sqlite3.Connection, uid: int, dados: dict,
                        agora: float | None = None) -> dict[str, str]:
    """Grava só as chaves conhecidas e devolve o estado final (para o painel refletir)."""
    agora = time.time() if agora is None else agora
    if not _tem(conn, "preferencias_reco"):
        return preferencias(conn, uid)
    for chave, valor in (dados or {}).items():
        if chave not in PREFERENCIAS_PADRAO:
            continue
        if chave == "modo" and valor not in MODOS:
            raise ValueError("Modo inválido.")
        if chave == "diversidade" and valor not in DIVERSIDADES:
            raise ValueError("Diversidade inválida.")
        if chave == "incluir_descobertas":
            valor = "1" if str(valor) in ("1", "true", "True", "sim") else "0"
        conn.execute("INSERT OR REPLACE INTO preferencias_reco(uid,chave,valor,ts) VALUES(?,?,?,?)",
                     (int(uid), chave, str(valor), agora))
    conn.commit()
    invalida_cache(int(uid))
    return preferencias(conn, uid)


# ---------------------------------------------------------------- artistas banidos

def artistas_banidos(conn: sqlite3.Connection, uid: int) -> set[str]:
    if not _tem(conn, "artistas_banidos"):
        return set()
    try:
        return {r["artista_norm"] for r in conn.execute(
            "SELECT artista_norm FROM artistas_banidos WHERE uid=?", (int(uid),))}
    except sqlite3.Error:
        return set()


def banir_artista(conn: sqlite3.Connection, uid: int, artista: str,
                  agora: float | None = None) -> bool:
    norm = _artista_base(artista)
    if not norm or not _tem(conn, "artistas_banidos"):
        return False
    conn.execute("INSERT OR REPLACE INTO artistas_banidos(uid,artista_norm,ts) VALUES(?,?,?)",
                 (int(uid), norm, time.time() if agora is None else agora))
    conn.commit()
    invalida_cache(int(uid))
    return True


def desbanir_artista(conn: sqlite3.Connection, uid: int, artista: str) -> bool:
    norm = _artista_base(artista)
    if not norm or not _tem(conn, "artistas_banidos"):
        return False
    cur = conn.execute("DELETE FROM artistas_banidos WHERE uid=? AND artista_norm=?",
                       (int(uid), norm))
    conn.commit()
    invalida_cache(int(uid))
    return bool(cur.rowcount)


# ---------------------------------------------------------------- impressões

def registrar_impressao(conn: sqlite3.Connection, uid: int, vids, superficie: str = "",
                        agora: float | None = None) -> int:
    """Marca o que foi mostrado ao usuário (serve para punir o que ele ignora)."""
    if not _tem(conn, "impressoes_reco"):
        return 0
    agora = time.time() if agora is None else agora
    linhas = [(int(uid), str(vid), str(superficie or "")[:40], agora)
              for vid in (vids or []) if vid]
    if not linhas:
        return 0
    try:
        conn.executemany("INSERT INTO impressoes_reco(uid,vid,superficie,ts,clique) "
                         "VALUES(?,?,?,?,0)", linhas)
        conn.commit()
    except sqlite3.Error:
        return 0
    return len(linhas)


def registrar_clique(conn: sqlite3.Connection, uid: int, vid: str,
                     agora: float | None = None) -> bool:
    """O usuário agiu sobre uma sugestão: a última impressão daquela faixa vira clique."""
    if not _tem(conn, "impressoes_reco") or not vid:
        return False
    try:
        linha = conn.execute(
            "SELECT id FROM impressoes_reco WHERE uid=? AND vid=? ORDER BY ts DESC LIMIT 1",
            (int(uid), str(vid))).fetchone()
        if not linha:
            return False
        conn.execute("UPDATE impressoes_reco SET clique=1, ts=? WHERE id=?",
                     (time.time() if agora is None else agora, linha["id"]))
        conn.commit()
    except sqlite3.Error:
        return False
    invalida_cache(int(uid))
    return True


def _ignorados(conn: sqlite3.Connection, uid: int, agora: float) -> dict[str, float]:
    """0..1 por faixa: quanto do que foi mostrado nesses dias o usuário simplesmente ignorou."""
    if not _tem(conn, "impressoes_reco"):
        return {}
    corte = agora - IMPRESSAO_DIAS * 86400
    total: dict[str, int] = defaultdict(int)
    cliques: dict[str, int] = defaultdict(int)
    try:
        for r in conn.execute(
                "SELECT vid, COUNT(*) AS n, SUM(clique) AS c FROM impressoes_reco "
                "WHERE uid=? AND ts>=? GROUP BY vid", (int(uid), corte)):
            total[r["vid"]] = int(r["n"] or 0)
            cliques[r["vid"]] = int(r["c"] or 0)
    except sqlite3.Error:
        return {}
    # Uma impressão só não diz nada: a partir de duas sem clique a faixa começa a cair.
    return {vid: max(0.0, 1.0 - cliques[vid] / n) * min(1.0, (n - 1) / 3.0)
            for vid, n in total.items() if n >= 2}


# ---------------------------------------------------------------- sinais

def afinidades(conn: sqlite3.Connection, uid: int, agora: float | None = None) -> dict[str, float]:
    """Nota por faixa: histórico do banco (suave) + eventos dos últimos meses (fino)."""
    agora = time.time() if agora is None else agora
    notas: dict[str, float] = defaultdict(float)

    for r in conn.execute(
        "SELECT vid, tocadas, favorita, ultima FROM biblioteca WHERE uid=?", (int(uid),)
    ):
        tocadas = int(r["tocadas"] or 0)
        base = math.log1p(tocadas)
        if r["favorita"]:
            base += 1.8
        if tocadas:
            base *= 0.4 + 0.6 * _decaimento(r["ultima"], agora)
        notas[r["vid"]] += base

    corte = agora - JANELA_EVENTOS_DIAS * 86400
    for r in conn.execute(
        "SELECT vid, tipo, valor, ts FROM eventos WHERE uid=? AND ts>=?", (int(uid), corte)
    ):
        peso = PESOS.get(r["tipo"], 0.0)
        if not peso:
            continue
        notas[r["vid"]] += peso * float(r["valor"] or 1.0) * _decaimento(r["ts"], agora)
    return dict(notas)


def _playlists(conn: sqlite3.Connection, uid: int) -> dict[str, set[str]]:
    mapa: dict[str, set[str]] = defaultdict(set)
    for r in conn.execute(
        "SELECT playlist_id, vid FROM playlist_tracks_local WHERE uid=?", (int(uid),)
    ):
        mapa[r["vid"]].add(r["playlist_id"])
    return mapa


def _sessoes(conn: sqlite3.Connection, uid: int, agora: float, janela_min: float = 40.0):
    """Faixas tocadas na mesma sessão (sequência de plays com menos de 40 min entre elas)."""
    pares: dict[str, set[str]] = defaultdict(set)
    corte = agora - 7 * 86400
    historico = [(r["vid"], r["ts"]) for r in conn.execute(
        "SELECT vid, ts FROM eventos WHERE uid=? AND tipo='play' AND ts>=? ORDER BY ts, id",
        (int(uid), corte),
    )]
    if len(historico) < 2:
        return pares
    sessao: list[str] = []
    anterior = None
    for vid, t in historico:
        if anterior is not None and t - anterior > janela_min * 60:
            for a in sessao:
                for b in sessao:
                    if a != b:
                        pares[a].add(b)
            sessao = []
        sessao.append(vid)
        anterior = t
    for a in sessao:
        for b in sessao:
            if a != b:
                pares[a].add(b)
    return pares


def similaridade(a: dict, b: dict, playlist_a: set[str], playlist_b: set[str],
                 mesma_sessao: bool) -> float:
    """0..1. Artista manda, título ajuda, playlist e sessão confirmam."""
    va, vb = _artista_base(a.get("artista")), _artista_base(b.get("artista"))
    s = 0.0
    if va and va == vb:
        s += 1.0
    elif va and vb and set(va.split()) & set(vb.split()):
        s += 0.35
    ta, tb = _tokens(a.get("titulo")), _tokens(b.get("titulo"))
    if ta and tb:
        s += 0.25 * len(ta & tb) / len(ta | tb)
    if playlist_a and playlist_b and (playlist_a & playlist_b):
        s += 0.5
    if mesma_sessao:
        s += 0.45
    return min(1.0, s)


# ---------------------------------------------------------------- metadados

def genero_da_faixa(conn: sqlite3.Connection, vid: str, artista: str | None = None) -> str:
    """Gênero conhecido da faixa/artista — vazio quando não há metadado. Nunca bloqueia."""
    if _tem(conn, "artistas_meta") and artista:
        try:
            linha = conn.execute("SELECT genero FROM artistas_meta WHERE artista_norm=?",
                                 (_artista_base(artista),)).fetchone()
            if linha and linha["genero"]:
                return str(linha["genero"])
        except sqlite3.Error:
            pass
    return ""


def album_da_faixa(conn: sqlite3.Connection, vid: str) -> str:
    if not _tem(conn, "faixas_meta"):
        return ""
    try:
        linha = conn.execute("SELECT album FROM faixas_meta WHERE vid=?", (str(vid),)).fetchone()
        return str(linha["album"] or "") if linha else ""
    except sqlite3.Error:
        return ""


def gravar_meta_faixa(conn: sqlite3.Connection, vid: str, album: str = "", ano: int = 0,
                      popularidade: int = 0, agora: float | None = None) -> None:
    if not _tem(conn, "faixas_meta") or not vid:
        return
    try:
        conn.execute("INSERT OR REPLACE INTO faixas_meta(vid,album,ano,popularidade,atualizado) "
                     "VALUES(?,?,?,?,?)",
                     (str(vid), str(album or "")[:200], int(ano or 0), int(popularidade or 0),
                      time.time() if agora is None else agora))
        conn.commit()
    except sqlite3.Error:
        return


def gravar_meta_artista(conn: sqlite3.Connection, artista: str, artista_id: str = "",
                        genero: str = "", genero_id: str = "",
                        agora: float | None = None) -> None:
    norm = _artista_base(artista)
    if not _tem(conn, "artistas_meta") or not norm:
        return
    try:
        conn.execute("INSERT OR REPLACE INTO artistas_meta"
                     "(artista_norm,artista_id,genero,genero_id,atualizado) VALUES(?,?,?,?,?)",
                     (norm, str(artista_id or ""), str(genero or "")[:80], str(genero_id or ""),
                      time.time() if agora is None else agora))
        conn.commit()
    except sqlite3.Error:
        return


# ---------------------------------------------------------------- perfil e contexto

def contexto(conn: sqlite3.Connection, uid: int, agora: float | None = None) -> dict:
    """Onde o usuário está agora: últimas faixas, hora do dia e gênero dominante."""
    agora = time.time() if agora is None else agora
    recentes = [r["vid"] for r in conn.execute(
        "SELECT vid, ts FROM eventos WHERE uid=? AND tipo='play' AND ts>=? "
        "ORDER BY ts DESC, id DESC LIMIT 10", (int(uid), agora - 7 * 86400))]
    unicos = []
    for vid in recentes:
        if vid not in unicos:
            unicos.append(vid)
    hora = time.localtime(agora).tm_hour
    generos: dict[str, float] = defaultdict(float)
    for pos, vid in enumerate(unicos):
        linha = conn.execute("SELECT artista FROM faixas WHERE id=?", (vid,)).fetchone()
        genero = genero_da_faixa(conn, vid, linha["artista"] if linha else "")
        if genero:
            generos[genero] += 1.0 / (1 + pos)
    dominante = max(generos, key=generos.get) if generos else ""
    return {"recentes": unicos, "ultima": unicos[0] if unicos else "",
            "hora": hora, "periodo": _periodo_do_dia(hora),
            "generos": dict(generos), "genero_dominante": dominante}


def escolher_modo_automatico(conn: sqlite3.Connection, uid: int,
                             agora: float | None = None) -> str:
    """Adapta familiaridade/descoberta aos hábitos recentes sem exigir ajustes manuais.

    Usa apenas eventos locais da conta. Com pouco histórico mantém o equilíbrio;
    pulos rápidos puxam para familiaridade; escuta distribuída entre artistas abre
    espaço para novidades; escuta muito concentrada volta a privilegiar afinidade.
    """
    agora = time.time() if agora is None else agora
    if not _tem(conn, "eventos"):
        return "equilibrado"
    corte = agora - 21 * 86400
    try:
        linhas = list(conn.execute(
            "SELECT e.tipo, e.valor, f.artista FROM eventos e "
            "LEFT JOIN faixas f ON f.id=e.vid "
            "WHERE e.uid=? AND e.ts>=? AND e.tipo IN ('play','fim','pulou','favor') "
            "ORDER BY e.ts DESC LIMIT 500", (int(uid), corte)))
    except sqlite3.Error:
        return "equilibrado"

    plays = [r for r in linhas if r["tipo"] == "play"]
    if len(plays) < 6:
        return "equilibrado"

    artistas = {_artista_base(r["artista"] or "") for r in plays}
    artistas.discard("")
    diversidade = len(artistas) / max(1, len(plays))
    pulos_rapidos = sum(1 for r in linhas
                        if r["tipo"] == "pulou" and float(r["valor"] or 0) >= 0.4)
    conclusoes = sum(1 for r in linhas if r["tipo"] == "fim")
    favoritos = sum(1 for r in linhas if r["tipo"] == "favor")
    taxa_pulo = pulos_rapidos / max(1, len(plays) + pulos_rapidos)
    taxa_conclusao = conclusoes / max(1, len(plays))

    # A seleção é deliberadamente conservadora: só muda quando há sinais claros.
    if taxa_pulo >= 0.32:
        return "familiar"
    if len(plays) >= 12 and diversidade >= 0.68 and taxa_pulo <= 0.18:
        return "explorar"
    if diversidade <= 0.32 or favoritos >= max(3, int(len(plays) * 0.25)):
        return "familiar"
    if len(plays) >= 16 and taxa_conclusao >= 0.70 and diversidade >= 0.48:
        return "explorar"
    return "equilibrado"


def transicoes(conn: sqlite3.Connection, uid: int, agora: float | None = None,
               janela_min: float = 40.0) -> dict[tuple[str, str], float]:
    """Depois desta, aquela: pares consecutivos na mesma sessão, com decaimento."""
    agora = time.time() if agora is None else agora
    corte = agora - 90 * 86400
    historico = [(r["vid"], r["ts"]) for r in conn.execute(
        "SELECT vid, ts FROM eventos WHERE uid=? AND tipo='play' AND ts>=? ORDER BY ts, id",
        (int(uid), corte))]
    pares: dict[tuple[str, str], float] = defaultdict(float)
    anterior = None
    for vid, ts in historico:
        if anterior and anterior != vid and ts - anterior[1] <= janela_min * 60:
            pares[(anterior[0], vid)] += _decaimento(ts, agora)
        anterior = (vid, ts)
    return dict(pares)


def coocorrencia(conn: sqlite3.Connection, uid: int,
                 agora: float | None = None) -> dict[str, dict[str, float]]:
    """Item-item: "quem ouve X também ouve Y" nas outras contas e nas playlists."""
    agora = time.time() if agora is None else agora
    guardado = _cache_coocorrencia.get(int(uid))
    if guardado and agora - guardado[0] < COOCORRENCIA_SEG:
        return guardado[1]

    por_usuario: dict[int, set[str]] = defaultdict(set)
    for r in conn.execute("SELECT uid, vid FROM biblioteca WHERE uid<>?", (int(uid),)):
        por_usuario[int(r["uid"])].add(str(r["vid"]))
    for r in conn.execute("SELECT uid, vid FROM playlist_tracks_local WHERE uid<>?", (int(uid),)):
        por_usuario[int(r["uid"])].add(str(r["vid"]))
    for r in conn.execute("SELECT DISTINCT uid, vid FROM eventos WHERE uid<>? AND tipo='play'",
                          (int(uid),)):
        por_usuario[int(r["uid"])].add(str(r["vid"]))

    mapa: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for itens in por_usuario.values():
        lista = sorted(itens)[:60]
        peso = 1.0 / math.sqrt(len(lista)) if lista else 0.0
        for i, a in enumerate(lista):
            for b in lista[i + 1:]:
                mapa[a][b] += peso
                mapa[b][a] += peso
    # Normaliza por faixa para o sinal ficar em 0..1.
    final: dict[str, dict[str, float]] = {}
    for vid, vizinhos in mapa.items():
        maior = max(vizinhos.values()) or 1.0
        final[vid] = {k: v / maior for k, v in vizinhos.items()}
    _cache_coocorrencia[int(uid)] = (agora, final)
    return final


def perfil_gosto(conn: sqlite3.Connection, uid: int, agora: float | None = None) -> dict:
    """Afinidade normalizada por faixa, artista e gênero + o que evitar."""
    agora = time.time() if agora is None else agora
    faixa = afinidades(conn, uid, agora)
    artista: dict[str, float] = defaultdict(float)
    genero: dict[str, float] = defaultdict(float)
    favoritas: set[str] = set()
    titulos: dict[str, dict] = {}
    for r in conn.execute(
            "SELECT f.id AS vid, f.titulo, f.artista, b.favorita FROM biblioteca b "
            "JOIN faixas f ON f.id=b.vid WHERE b.uid=?", (int(uid),)):
        nota = faixa.get(r["vid"], 0.0)
        titulos[r["vid"]] = {"titulo": r["titulo"], "artista": r["artista"]}
        if r["favorita"]:
            favoritas.add(r["vid"])
        if nota <= 0:
            continue
        base = _artista_base(r["artista"])
        if base:
            artista[base] += nota
        g = genero_da_faixa(conn, r["vid"], r["artista"])
        if g:
            genero[g] += nota
    return {
        "faixa": faixa,
        "artista": dict(artista),
        "genero": dict(genero),
        "favoritas": favoritas,
        "banidos": artistas_banidos(conn, uid),
        "titulos": titulos,
        "contexto": contexto(conn, uid, agora),
    }


# ---------------------------------------------------------------- explicação

def _motivo(item: dict, componentes: dict[str, float], vizinho: str | None,
            genero: str = "", pesos: dict[str, float] | None = None) -> str:
    """Explica a sugestão pelo componente que mais pesou (é o que o usuário entende)."""
    pesos = pesos or PESOS_MODO["equilibrado"]
    if item.get("favorita") and componentes.get("afinidade", 0.0) >= 0.5:
        return "Favorita sua"
    if componentes.get("afinidade", 0.0) >= 0.75 and int(item.get("tocadas") or 0) >= 3:
        return "Você ouve sempre"
    # A ordem importa: em empate a popularidade vem antes da novidade (cold start).
    ordem = ("similaridade", "artista", "afinidade", "popularidade", "novidade",
             "transicao", "coocorrencia", "genero", "frescor")
    contribuicoes = {nome: componentes.get(nome, 0.0) * pesos.get(nome, 0.0) for nome in ordem}
    maior = max(contribuicoes, key=contribuicoes.get)
    if contribuicoes[maior] <= 0.02:
        return "Sugestão do VYBE"
    if maior == "similaridade" and vizinho:
        curto = vizinho if len(vizinho) <= 28 else vizinho[:27].rstrip() + "…"
        return f"Parecido com {curto}"
    if maior == "artista":
        return f"Mais de {item.get('artista') or 'um artista que você ouve'}"
    if maior == "afinidade":
        return "Você ouve bastante"
    if maior == "popularidade":
        return "Popular no VYBE"
    if maior == "transicao" and vizinho:
        curto = vizinho if len(vizinho) <= 24 else vizinho[:23].rstrip() + "…"
        return f"Costuma vir depois de {curto}"
    if maior == "coocorrencia":
        return "Combina com o que você ouve"
    if maior == "genero" and genero:
        return f"Do gênero {genero}"
    if maior == "frescor":
        return "Redescubra"
    return "Nova para você"


# ---------------------------------------------------------------- diversidade

def _sim_candidatos(a: dict, b: dict) -> float:
    """Quão parecidos dois candidatos são, para o MMR não repetir o mesmo perfil."""
    if a.get("base_artista") and a.get("base_artista") == b.get("base_artista"):
        return 1.0
    s = 0.0
    if a.get("album") and a.get("album") == b.get("album"):
        s = 0.7
    if a.get("genero") and a.get("genero") == b.get("genero"):
        s = max(s, 0.55)
    ta, tb = a.get("tokens") or set(), b.get("tokens") or set()
    if ta and tb:
        s = max(s, 0.3 * len(ta & tb) / len(ta | tb))
    return s


def diversificar_mmr(candidatos: list[dict], limite: int, lam: float = 0.72,
                     cota_artista: int = COTA_ARTISTA, cota_genero: int = COTA_GENERO,
                     cota_album: int = COTA_ALBUM) -> list[dict]:
    """Escolha gulosa com penalidade de similaridade (MMR) e cotas por artista/gênero/álbum."""
    if not candidatos or limite <= 0:
        return []
    maior = max((c["score"] for c in candidatos), default=0.0) or 1.0
    for c in candidatos:
        c["score_norm"] = max(0.0, c["score"]) / maior

    restantes = list(candidatos)
    escolhidos: list[dict] = []
    contagem = {"artista": defaultdict(int), "genero": defaultdict(int), "album": defaultdict(int)}

    def cabe(c: dict, com_cota: bool) -> bool:
        if not com_cota:
            return True
        if cota_artista and contagem["artista"][c.get("base_artista") or ""] >= cota_artista:
            return False
        if cota_genero and c.get("genero") and contagem["genero"][c["genero"]] >= cota_genero:
            return False
        if cota_album and c.get("album") and contagem["album"][c["album"]] >= cota_album:
            return False
        return True

    def escolher(com_cota: bool) -> bool:
        melhor, melhor_valor = None, -1e9
        for c in restantes:
            if not cabe(c, com_cota):
                continue
            sim = max((_sim_candidatos(c, e) for e in escolhidos), default=0.0)
            valor = lam * c["score_norm"] - (1.0 - lam) * sim
            if valor > melhor_valor:
                melhor, melhor_valor = c, valor
        if melhor is None:
            return False
        escolhidos.append(melhor)
        restantes.remove(melhor)
        contagem["artista"][melhor.get("base_artista") or ""] += 1
        if melhor.get("genero"):
            contagem["genero"][melhor["genero"]] += 1
        if melhor.get("album"):
            contagem["album"][melhor["album"]] += 1
        return True

    while restantes and len(escolhidos) < limite:
        if not escolher(True):
            break
    while restantes and len(escolhidos) < limite:   # biblioteca pequena: cede as cotas
        if not escolher(False):
            break
    return escolhidos[:limite]


# ---------------------------------------------------------------- ranking

def recomendar(conn: sqlite3.Connection, uid: int, limite: int = 16,
               excluir: set[str] | tuple[str, ...] = (), agora: float | None = None,
               diversificar: bool = True, usar_cache: bool = True,
               modo: str | None = None, diversidade: str | None = None) -> list[dict]:
    """Lista de faixas recomendadas, da maior nota para a menor.

    Cada item traz id/titulo/artista/duracao (formato antigo, o painel já usa) mais
    `motivo`, `score` e os componentes, para depurar.
    """
    agora = time.time() if agora is None else agora
    prefs = preferencias(conn, uid)
    modo_pedido = modo if modo in MODOS else prefs["modo"]
    modo_efetivo = (escolher_modo_automatico(conn, uid, agora)
                    if modo_pedido == "automatico" else modo_pedido)
    diversidade = diversidade if diversidade in DIVERSIDADES else prefs["diversidade"]
    pesos = PESOS_MODO[modo_efetivo]

    excluidos = {str(x) for x in excluir}
    ctx = contexto(conn, uid, agora)
    chave_cache = (int(uid), int(limite), tuple(sorted(excluidos)), bool(diversificar),
                   modo_pedido, modo_efetivo, diversidade, tuple(ctx["recentes"][:3]))
    if usar_cache:
        guardado = _cache.get(int(uid))
        if guardado and agora - guardado[0] < CACHE_SEG and guardado[1].get("chave") == chave_cache:
            return guardado[1]["itens"]

    catalogo = [
        dict(r) for r in conn.execute(
            "SELECT f.id,f.titulo,f.artista,f.duracao,b.tocadas,b.favorita,b.ultima "
            "FROM biblioteca b JOIN faixas f ON f.id=b.vid WHERE b.uid=?", (int(uid),)
        )
    ]
    if not catalogo:
        return []

    por_id = {f["id"]: f for f in catalogo}
    perfil = perfil_gosto(conn, uid, agora)
    afin = perfil["faixa"]
    banidos = perfil["banidos"]
    listas = _playlists(conn, uid)
    sessoes = _sessoes(conn, uid, agora)
    trans = transicoes(conn, uid, agora)
    cooc = coocorrencia(conn, uid, agora)
    ignorados = _ignorados(conn, uid, agora)
    genero_usuario = _normalizar(perfil["genero"])

    popularidade_bruta = {
        r["vid"]: math.log1p(r["tot"] or 0) * (0.5 + 0.5 * _decaimento(r["ultima"], agora))
        for r in conn.execute(
            "SELECT vid, SUM(tocadas) AS tot, MAX(ultima) AS ultima FROM biblioteca GROUP BY vid"
        )
    }

    # Afinidade por artista: quem você ouve muito puxa o resto do repertório.
    artista_nota: dict[str, float] = defaultdict(float)
    for vid, nota in afin.items():
        if vid in por_id and nota > 0:
            artista_nota[_artista_base(por_id[vid].get("artista"))] += nota

    # Âncoras: o que tocou por último serve de referência de "parecido com".
    recentes = sorted(
        (f for f in catalogo if (f.get("ultima") or 0) > 0),
        key=lambda f: f.get("ultima") or 0, reverse=True,
    )[:ANCORAS]
    ultima = ctx["ultima"]
    nome_ultima = (por_id.get(ultima) or {}).get("titulo") if ultima else None

    tocadas_usuario = sum(int(f.get("tocadas") or 0) for f in catalogo)
    recentes_bloqueados = {
        f["id"] for f in catalogo
        if (f.get("ultima") or 0) and (agora - f["ultima"]) < REPETICAO_HORAS * 3600
    }

    candidatos = []
    for f in catalogo:
        vid = f["id"]
        if vid in excluidos:
            continue
        base_artista = _artista_base(f.get("artista"))
        if base_artista and base_artista in banidos:
            continue
        bloqueado = vid in recentes_bloqueados
        if bloqueado and len(catalogo) > 8:
            continue

        vizinho, melhor_sim = None, 0.0
        for ancora in recentes:
            if ancora["id"] == vid:
                continue
            s = similaridade(f, ancora, listas.get(vid, set()), listas.get(ancora["id"], set()),
                             vid in sessoes.get(ancora["id"], set()))
            if s > melhor_sim:
                melhor_sim, vizinho = s, ancora.get("titulo")
                if melhor_sim >= 1.0:
                    break

        genero = genero_da_faixa(conn, vid, f.get("artista"))
        componente_transicao = trans.get((ultima, vid), 0.0) if ultima else 0.0
        componente_cooc = max((cooc.get(vid, {}) or {}).values(), default=0.0)
        ultima_ts = f.get("ultima") or 0
        # Frescor: faixa conhecida mas parada há semanas volta como "redescubra".
        if ultima_ts and int(f.get("tocadas") or 0) >= 2:
            dias = (agora - ultima_ts) / 86400.0
            frescor = min(1.0, dias / 30.0) if dias <= 120 else 0.0
        else:
            frescor = 0.0

        componentes = {
            "afinidade": afin.get(vid, 0.0),
            "similaridade": melhor_sim,
            "artista": artista_nota.get(base_artista, 0.0),
            "genero": genero_usuario.get(genero, 0.0) if genero else 0.0,
            "transicao": componente_transicao,
            "coocorrencia": componente_cooc,
            "popularidade": popularidade_bruta.get(vid, 0.0),
            "novidade": math.sqrt(2 * math.log(tocadas_usuario + 2) / (int(f.get("tocadas") or 0) + 1)),
            "frescor": frescor,
        }
        candidatos.append({
            "faixa": f, "componentes": componentes, "vizinho": vizinho,
            "base_artista": base_artista, "genero": genero,
            "album": album_da_faixa(conn, vid), "tokens": _tokens(f.get("titulo")),
            "ignorado": ignorados.get(vid, 0.0),
        })

    if not candidatos:
        return []

    # Normaliza cada componente para 0..1 antes de somar (escalas muito diferentes).
    for nome in pesos:
        normal = _normalizar({c["faixa"]["id"]: c["componentes"].get(nome, 0.0)
                              for c in candidatos})
        for c in candidatos:
            c["componentes"][nome] = normal.get(c["faixa"]["id"], 0.0)

    for c in candidatos:
        f = c["faixa"]
        nota = sum(pesos[nome] * c["componentes"].get(nome, 0.0) for nome in pesos)
        nota -= 0.10 * c["ignorado"]          # mostrado várias vezes e ignorado
        ultima_ts = f.get("ultima") or 0
        if ultima_ts:
            horas = (agora - ultima_ts) / 3600.0
            if horas < 6:
                nota *= 0.55 + 0.075 * max(0.0, horas)  # castigo por repetição recente
        c["score"] = nota
        c["motivo"] = _motivo(f, c["componentes"], c["vizinho"], c["genero"], pesos)

    candidatos.sort(key=lambda c: c["score"], reverse=True)

    if diversificar:
        regra = _DIVERSIDADE[diversidade]
        escolhidos = diversificar_mmr(candidatos, limite, regra["lambda"],
                                      regra["artista"], regra["genero"], regra["album"])
    else:
        escolhidos = candidatos[:limite]

    itens = [{
        "id": c["faixa"]["id"],
        "titulo": c["faixa"].get("titulo"),
        "artista": c["faixa"].get("artista") or "",
        "duracao": c["faixa"].get("duracao") or 0,
        "tocadas": int(c["faixa"].get("tocadas") or 0),
        "favorita": int(c["faixa"].get("favorita") or 0),
        "genero": c["genero"] or "",
        "motivo": c["motivo"],
        "score": round(c["score"], 5),
        "sinais": {k: round(v, 4) for k, v in c["componentes"].items()},
        "modo": modo_efetivo,
        "modo_automatico": modo_pedido == "automatico",
    } for c in escolhidos]

    if usar_cache:
        _cache[int(uid)] = (agora, {"chave": chave_cache, "itens": itens})
    return itens


# ------------------------------------------------- descobertas fora da biblioteca

def perfil_artistas(conn: sqlite3.Connection, uid: int, limite: int = 3,
                    agora: float | None = None) -> list[tuple[str, float]]:
    """Artistas que mais pesam na sua escuta, do maior para o menor (nome + nota)."""
    agora = time.time() if agora is None else agora
    notas = afinidades(conn, uid, agora)
    acumulado: dict[str, float] = defaultdict(float)
    nome_bonito: dict[str, str] = {}
    for r in conn.execute(
        "SELECT f.id AS vid, f.artista FROM biblioteca b JOIN faixas f ON f.id=b.vid WHERE b.uid=?",
        (int(uid),),
    ):
        base = _artista_base(r["artista"])
        if not base:
            continue
        nota = notas.get(r["vid"], 0.0)
        if nota <= 0:
            continue
        acumulado[base] += nota
        nome_bonito.setdefault(base, str(r["artista"] or "").strip())
    ordenado = sorted(acumulado.items(), key=lambda kv: kv[1], reverse=True)[:max(1, limite)]
    return [(nome_bonito.get(base) or base, round(nota, 4)) for base, nota in ordenado]


def perfil_generos(conn: sqlite3.Connection, uid: int, limite: int = 2,
                   agora: float | None = None) -> list[tuple[str, float]]:
    """Gêneros que mais pesam no seu histórico (só existe com metadados do catálogo)."""
    perfil = perfil_gosto(conn, uid, agora)
    generos = sorted(perfil["genero"].items(), key=lambda kv: kv[1], reverse=True)
    return [(nome, round(nota, 4)) for nome, nota in generos[:max(1, limite)]]


def artistas_da_biblioteca(conn: sqlite3.Connection, uid: int) -> dict[str, int]:
    """Quantas faixas de cada artista você já tem (para medir saturação)."""
    contagem: dict[str, int] = defaultdict(int)
    for r in conn.execute(
        "SELECT f.artista FROM biblioteca b JOIN faixas f ON f.id=b.vid WHERE b.uid=?", (int(uid),)
    ):
        base = _artista_base(r["artista"])
        if base:
            contagem[base] += 1
    return dict(contagem)


def _pulados(conn: sqlite3.Connection, uid: int, agora: float, dias: int = 45) -> set[tuple[str, str]]:
    """Faixas que você descartou cedo de propósito — não voltam como descoberta."""
    corte = agora - dias * 86400
    chaves = set()
    for r in conn.execute(
        "SELECT f.titulo, f.artista FROM eventos e JOIN faixas f ON f.id=e.vid "
        "WHERE e.uid=? AND e.tipo='pulou' AND e.valor>=0.4 AND e.ts>=?", (int(uid), corte)
    ):
        chaves.add(_chave(r["titulo"], r["artista"]))
    return chaves


def descobertas(conn: sqlite3.Connection, uid: int, candidatos: list[dict],
                limite: int = 8, agora: float | None = None,
                modo: str | None = None) -> list[dict]:
    """Ranqueia faixas de fora da biblioteca.

    Cada candidato vem do catálogo com `titulo`, `artista`, `duracao`, `popularidade`
    (rank do Deezer), `origem` ("artista", "relacionado", "genero", "album" ou "popular")
    e `via` (o artista/gênero/álbum que puxou a sugestão). Devolve os escolhidos com
    `motivo` e `score`.
    """
    agora = time.time() if agora is None else agora
    if not candidatos:
        return []
    modo_pedido = modo if modo in MODOS else preferencias(conn, uid)["modo"]
    modo = (escolher_modo_automatico(conn, uid, agora)
            if modo_pedido == "automatico" else modo_pedido)

    perfil = perfil_artistas(conn, uid, 12, agora)
    topo = max((nota for _, nota in perfil), default=0.0) or 1.0
    afinidade = {_artista_base(nome): nota / topo for nome, nota in perfil}
    generos = perfil_generos(conn, uid, 8, agora)
    topo_genero = max((nota for _, nota in generos), default=0.0) or 1.0
    generos_usuario = {nome: nota / topo_genero for nome, nota in generos}
    conhecidos = artistas_da_biblioteca(conn, uid)
    banidos = artistas_banidos(conn, uid)
    na_biblioteca = {_chave(r["titulo"], r["artista"]) for r in conn.execute(
        "SELECT f.titulo, f.artista FROM biblioteca b JOIN faixas f ON f.id=b.vid WHERE b.uid=?",
        (int(uid),))}
    pulados = _pulados(conn, uid, agora)
    ignorados = _ignorados(conn, uid, agora)

    vistos: set[tuple[str, str]] = set()
    notas = []
    for c in candidatos:
        chave = _chave(c.get("titulo"), c.get("artista"))
        if not chave[1] or chave in na_biblioteca or chave in pulados or chave in vistos:
            continue
        vistos.add(chave)

        base = _artista_base(c.get("artista"))
        if base and base in banidos:
            continue
        via = _artista_base(c.get("via"))
        origem = c.get("origem") or "relacionado"
        conhecido = conhecidos.get(base, 0)

        afin = afinidade.get(base, 0.0)
        if origem == "artista":
            relacao = 1.0
        elif origem == "popular":
            relacao = 0.5
        elif origem == "genero":
            relacao = 0.55 + 0.45 * generos_usuario.get(str(c.get("via") or ""), 0.0)
        elif origem == "album":
            relacao = 0.7
        else:
            relacao = 0.45 + 0.55 * afinidade.get(via, 0.0)
        novidade = 1.0 if not conhecido else max(0.0, 0.45 - 0.07 * conhecido)
        # Artista que já ocupa a biblioteca rende menos descoberta: a curva sobe rápido.
        saturacao = min(1.0, (conhecido / 4.0) ** 1.5)
        popularidade = min(1.0, math.log1p(max(0, int(c.get("popularidade") or 0))) / 12.0)

        nota = (0.35 * afin + 0.25 * relacao + 0.20 * novidade
                + 0.15 * popularidade - 0.30 * saturacao)
        nota -= 0.12 * ignorados.get(_chave(c.get("titulo"), c.get("artista"))[1], 0.0)
        if modo == "explorar":
            nota += 0.12 * novidade - 0.06 * afin
        elif modo == "familiar":
            nota += 0.12 * afin - 0.05 * novidade
        if origem == "artista":
            motivo = f"Mais de {c.get('artista')}" if conhecido else f"Novo: {c.get('artista')}"
        elif origem == "popular":
            motivo = "Popular no VYBE"
        elif origem == "genero":
            motivo = f"Do gênero {c.get('via')}"
        elif origem == "album":
            motivo = f"Do álbum {c.get('via')}"
        else:
            motivo = f"Porque você ouve {c.get('via')}"
        notas.append({"candidato": c, "score": nota, "motivo": motivo, "base": base})

    notas.sort(key=lambda x: x["score"], reverse=True)

    escolhidos, por_artista = [], defaultdict(int)
    for item in notas:
        if por_artista[item["base"]] >= COTA_ARTISTA:
            continue
        por_artista[item["base"]] += 1
        escolhidos.append(item)
        if len(escolhidos) >= limite:
            break
    if len(escolhidos) < limite:      # poucos artistas: completa o que sobrou
        ja = {id(x) for x in escolhidos}
        for item in notas:
            if id(item) in ja:
                continue
            escolhidos.append(item)
            if len(escolhidos) >= limite:
                break

    return [{**item["candidato"], "motivo": item["motivo"], "score": round(item["score"], 5)}
            for item in escolhidos]


def escolher_autoplay(conn: sqlite3.Connection, uid: int,
                      excluir: set[str] | tuple[str, ...] = (),
                      modo: str | None = None) -> dict | None:
    """Melhor próxima faixa para o autoplay (mesmo ranking, só o topo)."""
    itens = recomendar(conn, uid, limite=1, excluir=excluir, modo=modo)
    return itens[0] if itens else None


def recomecar_gosto(conn: sqlite3.Connection, uid: int) -> dict:
    """Zera o que o motor aprendeu (sinais, bans, impressões e preferências) sem tocar na coleção."""
    apagados = {}
    for tabela in ("eventos", "impressoes_reco", "artistas_banidos", "preferencias_reco"):
        if not _tem(conn, tabela):
            continue
        try:
            cur = conn.execute(f"DELETE FROM {tabela} WHERE uid=?", (int(uid),))
            apagados[tabela] = cur.rowcount or 0
        except sqlite3.Error:
            continue
    conn.commit()
    invalida_cache(int(uid))
    return apagados


def invalida_cache(uid: int | None = None) -> None:
    if uid is None:
        _cache.clear()
        _cache_coocorrencia.clear()
    else:
        _cache.pop(int(uid), None)
        _cache_coocorrencia.pop(int(uid), None)

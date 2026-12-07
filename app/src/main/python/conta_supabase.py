"""Conta VYBE (Supabase) no PC.

O painel chama a ponte `TikMusicAuth` do Android; no PC as mesmas operações viram
rotas locais (`/api/conta/*`) atendidas por este módulo. A sessão fica num arquivo
0600 na pasta de dados — no Android ela mora cifrada no Android Keystore.
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import secrets
import time
from pathlib import Path

from urllib.parse import parse_qs, unquote, urlparse

import httpx

SUPABASE_URL = "https://fpqzxqkgkpkbykfceihb.supabase.co"
SUPABASE_KEY = "sb_publishable_3B2nNM9mJqpXXYy5xQxVJw_tmkxaZhx"
EDGE_CADASTRO = "/functions/v1/register-with-invite"
ALFABETO_CONVITE = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODIGO_RE = re.compile(r"^[A-Z0-9-]{6,20}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NOME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,20}$")
VALIDADE_TOKEN = 90  # segundos de folga antes de renovar
CODIGO_RECUPERACAO_RE = re.compile(r"[0-9]{6}")
TOKEN_RECUPERACAO_RE = re.compile(r"[A-Za-z0-9_.\-]{20,200}")


class ContaError(RuntimeError):
    def __init__(self, mensagem: str, status: int = 400):
        super().__init__(mensagem)
        self.status = status


def normalizar_convite(valor) -> str:
    return re.sub(r"\s+", "", str(valor or "")).upper()


def novo_codigo_convite() -> str:
    sorteio = secrets.SystemRandom()
    letras = "".join(sorteio.choice(ALFABETO_CONVITE) for _ in range(8))
    return f"{letras[:4]}-{letras[4:]}"


def jwt_payload(token: str) -> dict:
    try:
        parte = str(token or "").split(".")[1]
        parte += "=" * (-len(parte) % 4)
        dados = json.loads(base64.urlsafe_b64decode(parte.encode()).decode("utf-8"))
    except (IndexError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def eh_admin(token: str) -> bool:
    papel = (jwt_payload(token).get("app_metadata") or {}).get("role")
    return str(papel or "").lower() == "admin"


def extrair_token_recuperacao(entrada) -> str:
    """Aceita o link inteiro do e-mail, o token colado ou o código de 6 dígitos."""
    texto = str(entrada or "").strip()
    if not texto:
        return ""
    if CODIGO_RECUPERACAO_RE.fullmatch(texto):
        return texto
    if texto.lower().startswith(("http://", "https://")):
        consulta = parse_qs(urlparse(texto).query)
        for chave in ("token", "token_hash"):
            valor = (consulta.get(chave) or [""])[0].strip()
            if valor:
                return valor
        return ""
    return texto if TOKEN_RECUPERACAO_RE.fullmatch(texto) else ""


def sessao_do_link(entrada) -> dict:
    """Sessão embutida no link de recuperação (fragmento do redirecionamento).

    Quando a Site URL da Supabase é `http://localhost:3000` (padrão do projeto), o
    botão do e-mail leva para lá com `#access_token=…&type=recovery` em vez do
    `/auth/v1/verify`. Nesse formato não existe token para verificar: o próprio
    `access_token` já autoriza a troca de senha.
    """
    texto = str(entrada or "").strip()
    if not texto.lower().startswith(("http://", "https://")):
        return {}
    partes = urlparse(texto)
    valores = {}
    for bruto in (partes.fragment or partes.query or "").split("&"):
        if "=" not in bruto:
            continue
        chave, valor = bruto.split("=", 1)
        valores[unquote(chave)] = unquote(valor)
    acesso = str(valores.get("access_token") or "").strip()
    if not acesso or str(valores.get("type") or "recovery").lower() != "recovery":
        return {}
    return {"access_token": acesso, "refresh_token": str(valores.get("refresh_token") or "")}


def sessao_da_resposta(resposta: httpx.Response) -> dict | None:
    """A Supabase devolve a sessão no corpo JSON ou no fragmento do redirecionamento."""
    try:
        dados = resposta.json()
    except ValueError:
        dados = None
    if isinstance(dados, dict) and dados.get("access_token"):
        return dados
    local = resposta.headers.get("location") or ""
    if not local:
        return None
    partes = urlparse(local)
    valores = {}
    for par in (partes.fragment or partes.query).split("&"):
        if "=" in par:
            chave, valor = par.split("=", 1)
            valores[unquote(chave)] = unquote(valor)
    if valores.get("access_token"):
        return {"access_token": valores["access_token"],
                "refresh_token": valores.get("refresh_token", "")}
    return None


class Conta:
    def __init__(self, arquivo: Path, timeout: float = 20.0):
        self.arquivo = Path(arquivo)
        self.timeout = timeout
        self._trava = asyncio.Lock()
        self._dados = self._ler()

    # ---------- sessão em disco ----------
    def _ler(self) -> dict:
        try:
            dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return dados if isinstance(dados, dict) else {}

    def _gravar(self, dados: dict) -> None:
        self._dados = dados
        if not dados:
            try:
                self.arquivo.unlink()
            except OSError:
                pass
            return
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        temporario = self.arquivo.with_name(self.arquivo.name + ".tmp")
        temporario.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        try:
            os.chmod(temporario, 0o600)
        except OSError:
            pass
        os.replace(temporario, self.arquivo)

    def limpar(self) -> None:
        self._gravar({})

    @property
    def email(self) -> str:
        return str(self._dados.get("email") or "")

    @property
    def user_id(self) -> str:
        return str(self._dados.get("user_id") or "")

    def resumo(self) -> dict:
        token = str(self._dados.get("access_token") or "")
        return {"ok": True, "email": self.email, "userId": self.user_id,
                "token": token, "admin": eh_admin(token) if token else False}

    # ---------- HTTP ----------
    def _cabecalhos(self, token: str | None = None) -> dict:
        return {"apikey": SUPABASE_KEY, "Content-Type": "application/json",
                "Authorization": "Bearer " + (token or SUPABASE_KEY)}

    async def _pedido(self, metodo: str, caminho: str, *, corpo=None, token=None,
                      params=None, prefer=None) -> httpx.Response:
        url = caminho if caminho.startswith("http") else SUPABASE_URL + caminho
        cabecalhos = self._cabecalhos(token)
        if prefer:
            cabecalhos["Prefer"] = prefer
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as cliente:
                return await cliente.request(metodo, url, json=corpo, params=params,
                                             headers=cabecalhos)
        except httpx.HTTPError as exc:
            raise ContaError("Sem conexão com a conta VYBE. Verifique a internet.", 503) from exc

    @staticmethod
    def _mensagem(resposta: httpx.Response, padrao: str) -> str:
        try:
            dados = resposta.json()
        except ValueError:
            return padrao
        if isinstance(dados, dict):
            for chave in ("msg", "message", "error_description", "error"):
                valor = dados.get(chave)
                if isinstance(valor, str) and valor.strip():
                    return valor.strip()
        return padrao

    def _guardar_sessao(self, dados: dict) -> dict:
        token = str(dados.get("access_token") or "")
        if not token:
            raise ContaError("A Supabase não devolveu um token de acesso.", 502)
        usuario = dados.get("user") if isinstance(dados.get("user"), dict) else {}
        self._gravar({
            "access_token": token,
            "refresh_token": str(dados.get("refresh_token") or ""),
            "expira_em": int(jwt_payload(token).get("exp") or 0),
            "email": str(usuario.get("email") or self.email),
            "user_id": str(usuario.get("id") or self.user_id),
        })
        return self.resumo()

    # ---------- login ----------
    async def entrar(self, email, senha) -> dict:
        email = str(email or "").strip().lower()
        senha = str(senha or "")
        if not EMAIL_RE.fullmatch(email):
            raise ContaError("Informe um e-mail válido.")
        if not senha:
            raise ContaError("Informe a senha.")
        resposta = await self._pedido(
            "POST", "/auth/v1/token", params={"grant_type": "password"},
            corpo={"email": email, "password": senha})
        if resposta.status_code != 200:
            if resposta.status_code in (400, 401, 403):
                raise ContaError("E-mail ou senha incorretos.", 401)
            raise ContaError(self._mensagem(resposta, "Não foi possível entrar na conta VYBE."),
                             resposta.status_code)
        return self._guardar_sessao(resposta.json())

    async def registrar(self, nome, email, senha, convite) -> dict:
        nome = str(nome or "").strip()
        email = str(email or "").strip().lower()
        senha = str(senha or "")
        codigo = normalizar_convite(convite)
        if not NOME_RE.fullmatch(nome):
            raise ContaError("Use um nome de usuário com 3 a 20 letras, números, ponto, hífen ou sublinhado.")
        if not EMAIL_RE.fullmatch(email):
            raise ContaError("E-mail inválido.")
        if len(senha) < 8:
            raise ContaError("A senha precisa ter pelo menos 8 caracteres.")
        # Quem decide se o código vale é o servidor (Edge Function), nunca o cliente.
        if not CODIGO_RE.fullmatch(codigo):
            raise ContaError("Informe o código de convite que você recebeu.")
        resposta = await self._pedido(
            "POST", EDGE_CADASTRO,
            corpo={"name": nome, "email": email, "password": senha, "inviteCode": codigo})
        if resposta.status_code not in (200, 201):
            raise ContaError(self._mensagem(resposta, "Não foi possível criar a conta."),
                             resposta.status_code if resposta.status_code in (400, 401, 403, 409) else 502)
        return await self.entrar(email, senha)

    # ---------- recuperação de senha ----------
    async def recuperar(self, email) -> dict:
        """Pede o e-mail de redefinição.

        A resposta é a mesma exista ou não a conta: nem a Supabase nem o app devem
        revelar quais e-mails estão cadastrados.
        """
        email = str(email or "").strip().lower()
        if not EMAIL_RE.fullmatch(email):
            raise ContaError("Informe um e-mail válido.")
        resposta = await self._pedido("POST", "/auth/v1/recover", corpo={"email": email})
        if resposta.status_code == 429:
            raise ContaError("Muitos pedidos de recuperação. Tente de novo em alguns minutos.", 429)
        if resposta.status_code not in (200, 201, 202, 204):
            raise ContaError(self._mensagem(resposta, "Não foi possível enviar o e-mail de recuperação."),
                             resposta.status_code if resposta.status_code in (400, 401, 403) else 502)
        return {"ok": True, "email": email}

    async def redefinir(self, entrada, senha) -> dict:
        """Troca a senha com o link (ou código) que chegou por e-mail.

        A sessão devolvida pela verificação serve só para autorizar a troca: não é
        gravada, então quem redefiniu continua precisando entrar com a senha nova.
        """
        senha = str(senha or "")
        if len(senha) < 8:
            raise ContaError("A senha precisa ter pelo menos 8 caracteres.")
        sessao = sessao_do_link(entrada)
        if not sessao:
            token = extrair_token_recuperacao(entrada)
            if not token:
                raise ContaError("Cole o link do e-mail ou o código de 6 dígitos.")
            sessao = await self._verificar_recuperacao(token)
            if not sessao:
                raise ContaError("O link de recuperação expirou ou já foi usado. Peça outro.", 401)
        troca = await self._pedido("PUT", "/auth/v1/user", corpo={"password": senha},
                                  token=str(sessao.get("access_token") or ""))
        if troca.status_code in (401, 403):
            raise ContaError("O link de recuperação expirou ou já foi usado. Peça outro.", 401)
        if troca.status_code not in (200, 204):
            raise ContaError(self._mensagem(troca, "Não foi possível definir a nova senha."), 502)
        usuario = sessao.get("user") if isinstance(sessao.get("user"), dict) else {}
        return {"ok": True, "email": str(usuario.get("email") or self.email)}

    async def _verificar_recuperacao(self, token: str) -> dict:
        """Verifica o token do e-mail tentando os dois nomes de campo da Supabase.

        O template "Reset Password" usa `{{ .ConfirmationURL }}` (manda `token`) ou
        `{{ .TokenHash }}` (manda `token_hash`), e o app não tem como saber qual dos
        dois gerou o link. O código de 6 dígitos só existe como `token`.
        """
        campos = ("token",) if CODIGO_RECUPERACAO_RE.fullmatch(token) else ("token", "token_hash")
        for campo in campos:
            resposta = await self._pedido("POST", "/auth/v1/verify",
                                          corpo={"type": "recovery", campo: token})
            sessao = sessao_da_resposta(resposta)
            if sessao:
                return sessao
        return {}

    async def sair(self) -> dict:
        token = str(self._dados.get("access_token") or "")
        if token:
            try:
                await self._pedido("POST", "/auth/v1/logout", corpo={}, token=token)
            except ContaError:
                pass
        self.limpar()
        return {"ok": True}

    # ---------- token ----------
    async def token(self) -> str:
        async with self._trava:
            atual = str(self._dados.get("access_token") or "")
            guardado = self._dados.get("expira_em")
            expira = int(guardado) if guardado is not None else int(jwt_payload(atual).get("exp") or 0)
            if atual and expira > time.time() + VALIDADE_TOKEN:
                return atual
            renovacao = str(self._dados.get("refresh_token") or "")
            if not renovacao:
                self.limpar()
                raise ContaError("Entre na sua conta VYBE.", 401)
            resposta = await self._pedido(
                "POST", "/auth/v1/token", params={"grant_type": "refresh_token"},
                corpo={"refresh_token": renovacao})
            if resposta.status_code != 200:
                self.limpar()
                raise ContaError("Sua sessão expirou. Entre novamente.", 401)
            return str(self._guardar_sessao(resposta.json()).get("token") or "")

    # ---------- convites ----------
    @staticmethod
    def _falha_convite(resposta: httpx.Response) -> ContaError:
        if resposta.status_code == 404:
            return ContaError("A tabela de convites ainda não existe no Supabase. Rode supabase/convites.sql.", 404)
        if resposta.status_code in (401, 403):
            return ContaError("Esta conta não é administradora.", 403)
        if resposta.status_code == 409:
            return ContaError("Já existe um convite com esse código; gere outro.", 409)
        return ContaError(f"O Supabase recusou a operação (HTTP {resposta.status_code}).",
                          resposta.status_code)

    @staticmethod
    def _linhas(resposta: httpx.Response) -> int:
        try:
            dados = resposta.json()
        except ValueError:
            return 0
        return len(dados) if isinstance(dados, list) else 0

    async def listar_convites(self) -> dict:
        token = await self.token()
        resposta = await self._pedido(
            "GET", "/rest/v1/convites", token=token,
            params={"select": "codigo,criado_em,usado_em,expira_em",
                    "order": "criado_em.desc", "limit": "200"})
        if resposta.status_code != 200:
            raise self._falha_convite(resposta)
        return {"ok": True, "convites": resposta.json()}

    async def gerar_convites(self, quantidade, dias) -> dict:
        token = await self.token()
        uid = self.user_id
        if not uid:
            raise ContaError("A sessão não tem identificador de conta. Entre novamente.", 401)
        try:
            qtd = max(1, min(int(quantidade), 20))
            validade = max(0, min(int(dias), 365))
        except (TypeError, ValueError):
            raise ContaError("Quantidade ou validade inválida.")
        expira = None if validade == 0 else time.strftime(
            "%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(time.time() + validade * 86400))
        for _ in range(2):
            lote = []
            for _ in range(qtd):
                item = {"codigo": novo_codigo_convite(), "criado_por": uid}
                if expira:
                    item["expira_em"] = expira
                lote.append(item)
            resposta = await self._pedido("POST", "/rest/v1/convites", corpo=lote,
                                          token=token, prefer="return=representation")
            if resposta.status_code != 409:
                break
        if resposta.status_code not in (200, 201):
            raise self._falha_convite(resposta)
        return {"ok": True, "convites": resposta.json()}

    async def apagar_convite(self, codigo) -> dict:
        token = await self.token()
        alvo = normalizar_convite(codigo)
        if not CODIGO_RE.fullmatch(alvo):
            raise ContaError("Código de convite inválido.")
        resposta = await self._pedido("DELETE", "/rest/v1/convites", token=token,
                                      params={"codigo": f"eq.{alvo}"},
                                      prefer="return=representation")
        if resposta.status_code not in (200, 204):
            raise self._falha_convite(resposta)
        if self._linhas(resposta) == 0:
            raise ContaError(SEM_EXCLUSAO, 409)
        return {"ok": True}

    async def apagar_usados(self) -> dict:
        token = await self.token()
        resposta = await self._pedido("DELETE", "/rest/v1/convites", token=token,
                                      params={"usado_em": "not.is.null"},
                                      prefer="return=representation")
        if resposta.status_code not in (200, 204):
            raise self._falha_convite(resposta)
        return {"ok": True, "apagados": self._linhas(resposta)}


SEM_EXCLUSAO = (
    "O Supabase não apagou o convite. Rode o supabase/convites.sql atualizado no SQL Editor "
    "(a política de exclusão ainda bloqueia convites já usados)."
)

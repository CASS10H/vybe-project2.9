"""Publica uma versão do VYBE no GitHub Releases e regrava o `versoes.json`.

Uso:
    GITHUB_TOKEN=... python ferramentas/publicar.py --versao 1.7.8 \
        --code 41 --notas "primeira nota" --notas "segunda nota"

O manifesto é gerado a partir dos APKs presentes em `--pasta` (padrão
`/workspace/public/APKs`) e aponta para os assets de cada tag `v<versao>`.
Sem `--enviar` apenas reescreve o `versoes.json` local (útil para conferir).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

import httpx

# Releases vão para o repo que o app consulta (atualizacoes.py: REPO_RELEASES);
# publicar no repo de código deixava a atualização invisível para quem já tem o app.
REPO = "CASS10H/Vybe-project"
VERSAO_JSON = Path(__file__).resolve().parent.parent / "version.json"
API = "https://api.github.com"
CABECALHOS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
NOME_APK = re.compile(r"^VYBE-([0-9]+\.[0-9]+(?:\.[0-9]+)?)\.apk$")


def versao_do_projeto() -> dict:
    """`version.json` é a fonte única; o Gradle e o PC leem o mesmo arquivo."""
    try:
        dados = json.loads(VERSAO_JSON.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"versao": "", "code": 0}
    return {"versao": str(dados.get("versao") or ""),
            "code": int(dados.get("code") or 0)}


def sha256(caminho: Path) -> str:
    resumo = hashlib.sha256()
    with caminho.open("rb") as fh:
        for bloco in iter(lambda: fh.read(1024 * 1024), b""):
            resumo.update(bloco)
    return resumo.hexdigest()


def url_asset(versao: str, arquivo: str) -> str:
    return f"https://github.com/{REPO}/releases/download/v{versao}/{arquivo}"


def arquivos_da_release(pasta: Path, versao: str, manifesto: Path, com_pc: bool) -> list[Path]:
    """APK, checksum e manifesto. Builds de PC só entram com `com_pc` e no nome da versão."""
    arquivos = [pasta / f"VYBE-{versao}.apk", pasta / f"VYBE-{versao}.apk.sha256"]
    if com_pc:
        arquivos += [pasta / f"VYBE-{versao}-PC.zip", pasta / f"VYBE-{versao}-PC-exe.zip"]
    arquivos.append(manifesto)
    return [arquivo for arquivo in arquivos if arquivo.exists()]


def montar_manifesto(pasta: Path, versao_atual: str, codes: dict, notas: dict,
                     minima: int = 0, mensagem: str = "") -> dict:
    versoes = []
    for apk in sorted(pasta.glob("VYBE-*.apk")):
        casado = NOME_APK.fullmatch(apk.name)
        if not casado:
            continue
        versao = casado.group(1)
        versoes.append({
            "versao": versao,
            "code": int(codes.get(versao, 0)),
            "bytes": apk.stat().st_size,
            "sha256": sha256(apk),
            "url": url_asset(versao, apk.name),
            "notas": list(notas.get(versao, [])),
        })
    versoes.sort(key=lambda item: item["code"])
    if not versoes or versoes[-1]["versao"] != versao_atual:
        raise SystemExit(f"O APK {versao_atual} não está em {pasta}.")
    return {"atual": versao_atual, "minima": int(minima or 0),
            "mensagem": str(mensagem or ""), "versoes": versoes}


def _cliente(token: str) -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(600, connect=30),
                        headers={**CABECALHOS, "Authorization": f"Bearer {token}"})


def garantir_release(cliente: httpx.Client, versao: str, notas: list[str]) -> dict:
    tag = f"v{versao}"
    corpo_notas = "\n".join(f"- {linha}" for linha in notas)
    resposta = cliente.get(f"{API}/repos/{REPO}/releases/tags/{tag}")
    if resposta.status_code == 200:
        release = resposta.json()
        if corpo_notas and release.get("body", "").strip() != corpo_notas:
            cliente.patch(f"{API}/repos/{REPO}/releases/{release['id']}",
                          json={"body": corpo_notas})
        return release
    corpo = {"tag_name": tag, "name": f"VYBE {versao}",
             "body": corpo_notas or f"VYBE {versao}",
             "draft": False, "prerelease": False}
    resposta = cliente.post(f"{API}/repos/{REPO}/releases", json=corpo)
    if resposta.status_code >= 400:
        raise SystemExit(f"Criar release {tag} falhou ({resposta.status_code}): {resposta.text[:300]}")
    return resposta.json()


def subir(cliente: httpx.Client, release: dict, caminho: Path) -> None:
    existentes = {a["name"]: a["id"] for a in release.get("assets", [])}
    if caminho.name in existentes:
        cliente.delete(f"{API}/repos/{REPO}/releases/assets/{existentes[caminho.name]}")
    url = (f"https://uploads.github.com/repos/{REPO}/releases/{release['id']}"
           f"/assets?name={caminho.name}")
    with caminho.open("rb") as fh:
        dados = fh.read()
    resposta = cliente.post(url, headers={"Content-Type": "application/octet-stream"},
                            content=dados)
    if resposta.status_code >= 400:
        raise SystemExit(f"Enviar {caminho.name} falhou ({resposta.status_code}): "
                         f"{resposta.text[:300]}")
    print(f"  enviado: {caminho.name} ({len(dados) / 1048576:.1f} MB)")


def main() -> int:
    global REPO
    parser = argparse.ArgumentParser()
    parser.add_argument("--versao", help="padrão: version.json")
    parser.add_argument("--code", type=int, help="padrão: version.json")
    parser.add_argument("--pasta", default="/workspace/public/APKs")
    parser.add_argument("--repo", default=REPO,
                        help="dono/repositório das releases (padrão: o do canal)")
    parser.add_argument("--notas", action="append", default=[])
    parser.add_argument("--codes", default="", help="extras no formato 1.7.3=36,1.7.5=38")
    parser.add_argument("--minima-code", type=int, default=None,
                        help="menor versionCode aceito; abaixo disso o app bloqueia "
                             "(padrão: mantém o valor do manifesto anterior)")
    parser.add_argument("--mensagem-obrigatoria", default=None,
                        help="texto puro mostrado na tela de atualização obrigatória "
                             "(padrão: mantém o valor do manifesto anterior)")
    parser.add_argument("--enviar", action="store_true")
    parser.add_argument("--com-pc", action="store_true",
                        help="anexa também os builds de PC (pausados desde a 1.8.5)")
    args = parser.parse_args()
    REPO = args.repo.strip()
    projeto = versao_do_projeto()
    args.versao = (args.versao or projeto["versao"]).strip()
    args.code = args.code if args.code is not None else projeto["code"]
    if not args.versao or not args.code:
        raise SystemExit("Defina --versao/--code ou preencha version.json.")

    pasta = Path(args.pasta)
    manifesto = pasta / "versoes.json"
    antigo = {}
    if manifesto.exists():
        antigo = json.loads(manifesto.read_text(encoding="utf-8"))

    codes = {item["versao"]: item.get("code", 0) for item in antigo.get("versoes", [])}
    for par in filter(None, args.codes.split(",")):
        versao, _, code = par.partition("=")
        codes[versao.strip()] = int(code)
    codes[args.versao] = args.code
    notas = {item["versao"]: item.get("notas", []) for item in antigo.get("versoes", [])}
    notas[args.versao] = args.notas

    minima = antigo.get("minima", 0) if args.minima_code is None else args.minima_code
    mensagem = antigo.get("mensagem", "") if args.mensagem_obrigatoria is None else args.mensagem_obrigatoria
    if minima and args.code and minima > args.code:
        raise SystemExit(f"minima ({minima}) não pode ser maior que o code publicado ({args.code}).")

    dados = montar_manifesto(pasta, args.versao, codes, notas,
                             minima=minima, mensagem=mensagem)
    manifesto.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"manifesto: {manifesto} (atual {dados['atual']}, "
          f"{len(dados['versoes'])} versões, minima {dados['minima']})")

    anexos = arquivos_da_release(pasta, args.versao, manifesto, args.com_pc)
    print("anexos: " + ", ".join(arquivo.name for arquivo in anexos))
    if not args.enviar:
        print("modo local: use --enviar para publicar no GitHub")
        return 0

    token = os.getenv("GITHUB_TOKEN", "").strip()
    if not token:
        raise SystemExit("Defina GITHUB_TOKEN com permissão de Contents: write.")
    with _cliente(token) as cliente:
        release = garantir_release(cliente, args.versao, args.notas)
        print(f"release v{args.versao} (id {release['id']})")
        for arquivo in anexos:
            subir(cliente, release, arquivo)
    print("publicado")
    return 0


if __name__ == "__main__":
    sys.exit(main())

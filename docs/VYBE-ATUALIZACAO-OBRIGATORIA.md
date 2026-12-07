# Atualização obrigatória (1.0.8)

O VYBE consulta o `versoes.json` publicado nas releases. Além da versão mais nova,
o manifesto agora pode declarar um **`code` mínimo aceito**: quem estiver abaixo
disso vê uma tela de bloqueio com a mensagem do servidor e o botão de atualizar.
Fora do bloqueio, o fluxo antigo (aviso na aba Sistema) continua igual.

## O manifesto

```json
{
 "atual": "1.0.8",
 "minima": 89,
 "mensagem": "Esta versão não é mais compatível. Atualize para continuar usando o VYBE.",
 "versoes": [ { "versao": "1.0.8", "code": 89, "...": "..." } ]
}
```

| Campo | Regra |
|---|---|
| `minima` | inteiro > 0 = menor `code` aceito. Ausente, 0 ou inválido = sem bloqueio. |
| `mensagem` | texto puro, uma linha, até 300 caracteres. Vazio = texto padrão do app. |

Manifestos antigos (sem os campos) continuam válidos: `minima` vira 0 e nada bloqueia.

## Regra de decisão

`code` é a autoridade, não a string da versão.

| Situação | Bloqueia? |
|---|---|
| `atual.code < minima` e existe versão com `code >= minima` | **sim** |
| `atual.code < minima`, mas a única versão nova ainda está abaixo de `minima` | não |
| `atual.code >= minima` (mesmo com versão nova disponível) | não |
| `minima` ausente/inválido | não |
| Manifesto fora do ar, sem rede, JSON inválido | **não** (nunca deixar o app inutilizável) |

O bloqueio só termina quando a versão instalada atinge o `minima` — o app reinicia
depois de instalar e a nova verificação esconde a tela.

## Como publicar

1. Suba o APK novo em `/workspace/public/APKs` e compile com o `version.json` atualizado.
2. Publique a release (sem bloquear ninguém):

```bash
GITHUB_TOKEN="$(cat ~/.vybe-gh-token)" python3 ferramentas/publicar.py \
  --repo CASS10H/Vybe-project --versao 1.0.8 --code 89 --enviar --notas "..."
```

3. Quando quiser **forçar** a atualização, rode de novo com o mínimo:

```bash
GITHUB_TOKEN="$(cat ~/.vybe-gh-token)" python3 ferramentas/publicar.py \
  --repo CASS10H/Vybe-project --versao 1.0.8 --code 89 --enviar \
  --minima-code 89 \
  --mensagem-obrigatoria "Esta versão não é mais compatível. Atualize para continuar usando o VYBE."
```

`--minima-code` e `--mensagem-obrigatoria` são gravados no `versoes.json` (que também
é anexado à release, então `releases/latest/download/versoes.json` já sai atualizado).
Sem as flags, o script **mantém** o que já estava no manifesto anterior; para voltar
atrás, use `--minima-code 0`.

O script recusa `minima` maior que o `code` publicado — bloquear todo mundo sem uma
versão que atenda ao mínimo deixaria o app sem saída.

## No aplicativo

- `atualizacoes.estado()` devolve `obrigatoria`, `minima` e `mensagem` junto do que já
  existia (`ok`, `atual`, `nova`, `versoes`, `erro`, `plataforma`).
- `GET /api/atualizacao` (e `?forcar=1`, que ignora o cache de 600 s) é a única fonte.
- A tela `#update-obrigatoria` fica fora do `#app`, cobre login e app, e não tem botão
  de fechar: `Esc` e o botão voltar não a fecham (ela não entra no histórico).
- Verificação: no boot (depois de `iniciar()`/login), ao voltar para o app
  (`visibilitychange`, no máximo a cada 10 min) e a cada 6 h com o app aberto.
  Uma flag evita chamadas simultâneas.
- Android: baixa pelo `/api/atualizacao/baixar`, acompanha `/api/atualizacao/progresso`,
  confere SHA-256 e chama `VybeApp.instalar(caminho)`.
- PC/navegador (sem `VybeApp`): o botão vira “Abrir link do APK” e abre a URL da release.
- Erro de download mostra a mensagem e “Tentar de novo”; o bloqueio continua.
- “Cancelar download” para o download e mantém a tela.

## Segurança e acessibilidade

- A mensagem é escrita com `textContent`; nunca `innerHTML`. O servidor também limpa
  caracteres de controle e corta em 300 caracteres.
- O manifesto continua exigindo HTTPS, host conhecido, SHA-256 e tamanho — o `minima`
  só é aceito de um manifesto que passa nessas validações.
- `role="alertdialog"`, `aria-modal="true"`, `aria-labelledby`/`aria-describedby`,
  progresso com `aria-live="polite"`, foco preso dentro do cartão, foco inicial no
  botão principal e devolução do foco ao fechar. `#app`/`#login` recebem `inert` e
  `aria-hidden="true"` enquanto o bloqueio está ativo. Alvos ≥ 44 px.

## Riscos conhecidos

- Bloquear exige uma versão publicada que atenda ao `minima`; o script e o servidor
  verificam isso, mas um manifesto editado à mão pode ignorar a regra (o servidor
  também não bloqueia nesse caso).
- Quem está sem rede nunca é bloqueado: a atualização obrigatória é aplicada na
  primeira verificação que conseguir falar com o GitHub.

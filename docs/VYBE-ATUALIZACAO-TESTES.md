# Atualização obrigatória — testes

## Automatizados

```bash
cd app/src/main/python && python3 -m unittest discover -s tests -p "test_*.py"
```

| Arquivo | Cobre |
|---|---|
| `tests/test_atualizacoes.py` (`ObrigatoriaTests`) | `minima` acima/igual/abaixo do `code` instalado, ausente, inválida, versão nova abaixo do mínimo, manifesto fora do ar, mensagem longa/HTML/controle, contrato antigo do JSON |
| `tests/test_publicar_manifesto.py` | `montar_manifesto()` grava `minima`/`mensagem`, `--minima-code`/`--mensagem-obrigatoria` chegam ao `versoes.json`, manifesto anterior é preservado, `minima` > `code` é recusado |
| `tests/test_atualizacao_obrigatoria_js.py` | roda o bloco do `painel.js` no Node com DOM falso: mensagem por `textContent`, `#app` inerte, foco inicial, `Esc` não fecha, PC sem ponte nativa, baixar/progresso/instalar, erro com “Tentar de novo”, guarda de verificação simultânea, ciclo de 6 h e `visibilitychange`; e confere no HTML/CSS que o overlay existe fora do `#app`, é `alertdialog` e não tem botão de fechar |

Casos do harness JS (`test_atualizacao_obrigatoria_js.py`):

1. mensagem do servidor aparece e não passa por `innerHTML`;
2. `#app` recebe `inert`/`aria-hidden` e o foco vai para o botão principal;
3. versões e notas são preenchidas;
4. mensagem vazia cai no texto padrão;
5. `Esc` não fecha o diálogo;
6. fechar devolve o foco e libera o fundo;
7. PC sem ponte nativa mostra “Abrir link do APK”;
8. Android mostra “Atualizar agora”;
9. `obrigatoria=true` mostra o bloqueio;
10. erro de rede não bloqueia;
11. resposta 401 não bloqueia;
12. `obrigatoria=false` não bloqueia;
13. duas verificações simultâneas viram uma chamada;
14. progresso de 50% e liberação do botão “Instalar atualização”;
15. instalar chama `VybeApp.instalar` com o caminho baixado;
16. erro no download mantém o bloqueio e oferece “Tentar de novo”;
17. o ciclo de 6 h e o `visibilitychange` estão ligados.

## Manual (aparelho e PC)

Para simular sem mexer na release, use `VYBE_UPDATE_URL` apontando para um arquivo local:

```bash
python3 -m http.server 8099 --directory /tmp/manifesto &
VYBE_UPDATE_URL=http://127.0.0.1:8099/versoes.json python3 app/src/main/python/bot.py
```

| # | Cenário | Esperado |
|---|---|---|
| 1 | `minima` > `code` instalado e versão nova disponível | app abre bloqueado, mensagem visível, sem “continuar” |
| 2 | Download em andamento | barra e texto com `aria-live`; “Cancelar download” mantém o bloqueio |
| 3 | Instalar e reabrir | tela some (o `code` novo já atende ao `minima`) |
| 4 | `minima` ≤ `code` instalado | app abre normal, cartão de atualizações continua |
| 5 | Sem rede / manifesto inválido | app abre normal (não trava) |
| 6 | PC/navegador | botão “Abrir link do APK”; a tela continua até recarregar com a versão nova |
| 7 | Acessibilidade | foco preso no cartão, leitor de tela anuncia título/mensagem/progresso, alvos ≥ 44 px |
| 8 | 320/360/390/412/480 px | cartão legível, sem rolagem horizontal |
| 9 | Regressão | login, player, downloads, Social e configurações seguem funcionando depois de fechar a tela |

## Conferido nesta entrega

- Suíte completa: 728 testes, todos passando (2 pinos de versão atualizados para 1.0.8).
- `node --check js/painel.js` sem erro.
- Visual conferido no navegador (PC sem ponte nativa e Android com `VybeApp` simulado):
  cartão centralizado, fundo opaco com brilho verde, botão verde de 50 px, notas
  expansíveis, linha “Versão instalada 1.0.7 (88) · versão necessária 1.0.8 (89)”.

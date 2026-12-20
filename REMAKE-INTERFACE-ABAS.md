# VYBE — Remake da Home, telas e abas

## Objetivo

Atualização visual do painel WebView do VYBE, mantendo a arquitetura Android/Kotlin, o player nativo Media3/ExoPlayer, o backend, as rotas existentes e os dados do usuário.

## Mudanças principais

### Home
- Removida a apresentação de recomendações automáticas.
- Removidos os disparos automáticos do mecanismo de recomendação ao iniciar o painel, entrar na Home ou trocar de faixa.
- Nova apresentação fixa da marca VYBE.
- Atalhos diretos para Busca, Biblioteca, Downloads e Comunidade.
- Seções de histórico recente e playlists existentes, sem gerar seleções automáticas.
- Mantidos os acessos às funções e aos dados já existentes.

### Navegação e telas
- Novo dock de navegação inferior e revisão da hierarquia visual.
- Busca com campo principal, filtros e estados de resultado mais claros.
- Biblioteca com abas segmentadas e apresentação em listas/coleções.
- Downloads com resumo, controles offline e linhas de arquivo redesenhadas.
- Comunidade com cabeçalho, navegação local e publicações reorganizadas.
- Área Mais e configurações com atalhos e seções mais consistentes.
- Ajustes responsivos para telas estreitas e preferência por movimento reduzido.

### Player
- Revisão visual do mini-player e do player em tela cheia.
- Melhor hierarquia para capa, metadados, progresso, controles e ações secundárias.
- Mantidos os IDs e os pontos de integração dos controles existentes.
- Nenhuma substituição do mecanismo nativo de reprodução.

## Comportamento preservado

- A ação manual de rádio por faixa continua disponível.
- A ação manual “Não gostei” da Biblioteca foi preservada; ela não dispara recomendações automaticamente.
- A criação de playlists por estilo permanece explícita e depende de ação do usuário.
- Biblioteca, favoritos, playlists, downloads, conta, sincronização e serviços nativos não tiveram seus esquemas ou dados migrados nesta alteração.
- A camada CSS `vybe-ui-remake.css` é carregada depois das folhas visuais anteriores para garantir que o novo desenho tenha precedência.

## Arquivos principais

- `app/src/main/assets/bot-musica/painel.html`
- `app/src/main/assets/bot-musica/js/painel.js`
- `app/src/main/assets/bot-musica/css/vybe-ui-remake.css` (novo)
- `app/src/main/assets/bot-musica/css/painel.css`
- `app/src/main/python/tests/test_home_player_2026.py`
- `app/src/main/python/tests/test_reco_ui.py`

## Validação

- Testes de interface, navegação, player, biblioteca, downloads e social executados separadamente.
- Sintaxe JavaScript verificada com `node --check`.
- IDs HTML e arquivos CSS referenciados verificados.
- A compilação APK e a validação visual em aparelho/emulador ainda precisam ser executadas em um ambiente Android SDK.

## Versão

O identificador comercial e o `versionCode` foram mantidos; esta alteração é uma atualização visual do código-fonte, não uma publicação de versão Android.

# VYBE — Redesign da Home inteligente e do player

## Escopo

Esta atualização melhora a tela inicial e a experiência visual do player sem substituir o motor de reprodução, os endpoints ou a persistência existentes.

## Home inteligente

- Destaque dinâmico com a primeira faixa recomendada pelo endpoint `/api/recomendacoes`.
- Fallback para a última faixa retornada pelo histórico (`/api/biblioteca?filtro=historico`) quando não houver recomendação.
- Ação “Ouvir agora” usa o fluxo já existente `tocarAgora`, preservando o player nativo.
- Ação “Ver sugestões” leva à prateleira de recomendações; sem sugestões, abre a busca.
- Modos Familiar, Equilibrado e Explorar alteram a preferência existente por meio de `/api/recomendacoes/preferencias`, com estado acessível por `aria-pressed`.
- Preservadas as prateleiras de descobertas, histórico e playlists, assim como os atalhos já existentes.
- Data local e texto contextual são apresentados no topo.

## Player

- Indicador de estado dinâmico: aguardando música, tocando agora, pausado ou pronto para tocar.
- Botão do topo identificado como ajustes do player, mantendo a abertura do painel de soneca, velocidade e equalizador.
- Refinamento da capa, do progresso, dos controles, do mini-player e das superfícies de ação.
- Regras responsivas para telas estreitas e aparelhos com pouca altura disponível.
- Mantidos os IDs e eventos dos controles nativos: play/pause, anterior, próxima, aleatório, repetir, favoritos, downloads e fila.

## Arquivos alterados

- `app/src/main/assets/bot-musica/painel.html`
- `app/src/main/assets/bot-musica/js/painel.js`
- `app/src/main/assets/bot-musica/css/vybe-home-player.css` (novo)
- `app/src/main/python/tests/test_home_player_2026.py` (novo)

## Validação

- `node --check app/src/main/assets/bot-musica/js/painel.js`
- Suíte Python executada em blocos: 785 testes aprovados.
- Após o ajuste final de acessibilidade, 41 testes focados de Home, recomendação e fluxo de reprodução aprovados.
- Verificação estática: 74 arquivos Python, 11 XML, JavaScript sem erro de sintaxe, 569 IDs HTML sem duplicação e CSS sem erros de parsing.
- Compilação APK e validação visual em dispositivo Android ainda precisam ser realizadas no ambiente Android/Gradle.

## Compatibilidade e preservação

- Não foi alterada a versão comercial nem o `versionCode`.
- Não foram alterados endpoints, esquema SQLite, Supabase, filas ou implementação Kotlin/Media3.
- O player continua utilizando a ponte nativa quando disponível e o fallback HTML Audio fora do Android.

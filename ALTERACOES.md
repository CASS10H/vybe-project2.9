# Atualização de interface — personalização modular (código 92 preservado)

- Aparência agora é formada por opções independentes e combináveis: tema, cor, fonte, ícones, animações, escala, superfícies, cantos, densidade, capas, botões, barra e player.
- Oito combinações prontas podem ser aplicadas como base e editadas livremente.
- Cor personalizada com escolha automática de cor de texto para contraste.
- Até oito combinações pessoais podem ser salvas, reaplicadas e excluídas neste aparelho.
- Temas claros e escuros adicionais receberam regras CSS na folha ativa.
- Preferências antigas `vybe_*` e `tm_palette` continuam compatíveis; nenhum dado musical é alterado.
- Detalhes: `PERSONALIZACAO-COMBINAVEL.md`.

# Alterações da versão 1.6.0

## Cofre dos áudios baixados
- Download interno gravado cifrado (AES-256/CTR, chave no Android Keystore, alias `vybe_cofre_v1`),
  arquivo `…mp3.enc` na pasta privada do app. A chave nunca sai do Keystore: copiar o arquivo
  para fora entrega ruído.
- Cifragem durante a transferência (sem arquivo em claro no disco), decifragem no
  `/audio/{id}` com `Range`/`206` e `HEAD`; IV = nonce(8) + contador(8) para seek sem
  decifrar o arquivo inteiro.
- Downloads antigos em claro são migrados ao abrir o app (`cofre.migrar`).
- Se o Keystore falhar no aparelho, o download fica em claro (como antes) em vez de virar
  arquivo ilegível; Configurações → Armazenamento mostra o estado (`/api/cofre`).
- No servidor de PC (sem Keystore) áudio cifrado responde 409.

## Convites de uso único
- Constante `HENRI` removida do aplicativo. Cadastro agora exige um código da tabela
  `public.convites` do Supabase, com RLS para administradores.
- Tela Configurações → Convites de acesso (só para `app_metadata.role = "admin"`):
  gerar 1 ou 5 códigos (`ABCD-EFGH`), validade de 7/30 dias ou sem expiração, copiar,
  apagar e ver quem já usou (código riscado com data/hora).
- Edge Function `register-with-invite` reescrita: consome o código com
  `resgatar_convite` (UPDATE atômico), cria o usuário e devolve o código
  (`liberar_convite`) se a criação falhar.
- Instalação: `supabase/convites.sql` + deploy da função (`supabase/LEIA-ME.md`).

# Alterações da versão 1.1.0 (TIKMUSIC)

Base: `bot-musica-android-github-1.zip` (original preservado, não modificado).
`applicationId` mantido (`br.com.botmusica.app`): instala por cima da versão anterior
(se o Android recusar por assinatura diferente, desinstale a antiga antes).

## Marca
- Nome do app: **TIKMUSIC** (`strings.xml`, manifest, notificação, título e login do painel).
- Ícone do app (normal, redondo e adaptativo) gerado a partir da foto enviada.
- A mesma foto aparece como capa na tela de login do painel.
- APK gerado com nome `TIKMUSIC-*.apk`.

## Melhorias no app
- Android 15: o painel não fica mais por baixo da barra de status/navegação.
- Notificação com ícone próprio, toque para abrir o app e botão **Parar** (encerra o bot).
- Mantém o processador acordado (WakeLock, no máximo 12 h) para a live não cair com a tela apagada.
- Serviço reinicia sozinho se o Android o encerrar (START_STICKY).
- Links externos abrem no navegador; tentativas de reconexão ao servidor local limitadas e sem repetir o aviso.
- Cache de músicas limitado a 2 GB no celular (antes 10 GB); ajustável via `BOT_MAX_GB`.

## Correções de build
- `requirements.txt`: `uvicorn[standard]` → `uvicorn`. O extra `[standard]` instala uvloop/httptools/watchfiles,
  que não têm versão para Android no Chaquopy e quebrariam o build (o APK anterior usava `uvicorn` simples).
- `gradlew` incluído: baixa e usa o Gradle 8.11.1 fixo (o Gradle do runner pode ser incompatível com o AGP 8.7.3).
- Release assinado com a chave de debug, para o `assembleRelease` do Compilador Universal gerar APK instalável.
- Workflow: cache do Gradle, artefato `TIKMUSIC-debug`, sem `|| true` escondendo erro.

## Não alterado
- `bot.py` (lógica do bot, TikTokLive, yt-dlp, banco de dados) e demais HTMLs.


## Integração inicial Supabase (versão 1.2.0)
- `TikMusicAuth.kt` implementa cadastro pela Edge Function `register-with-invite` e login pelo Supabase Auth.
- A Publishable Key e a Project URL são usadas no cliente; nenhuma `service_role` foi adicionada.
- Access/refresh tokens são armazenados criptografados com AES-GCM e chave Android Keystore.
- `MainActivity.kt` expõe a ponte JavaScript nativa `TikMusicAuth`.
- `painel.html` agora solicita nome, e-mail, senha e convite no cadastro; o login online usa e-mail e senha.
- Após autenticar online, o painel abre/cria uma sessão SQLite local para manter o bot existente funcionando.
- O limite de contas locais Android foi ampliado para 20 perfis por aparelho.

Limitação desta etapa: os tokens já ficam protegidos no Android, mas a sincronização de playlists/favoritos/histórico e a validação JWT nas rotas Python ainda não foram implementadas. Isso será feito na próxima etapa, antes de declarar os dados sincronizados entre dispositivos. A sessão local SQLite é independente da sessão Supabase.

## Integração Supabase completa — sincronização (versão 1.3.0)
- Login Supabase passa a validar o access token no endpoint Auth `/auth/v1/user` antes de criar a sessão SQLite local.
- A conta SQLite é vinculada ao UUID `auth.users.id` em `usuarios.supabase_uid`; a migração de conta SQLite antiga só ocorre quando a senha local antiga também é comprovada.
- Access token e refresh token continuam criptografados pelo Android Keystore; foi mantido o alias da chave anterior para preservar sessões já armazenadas. O app renova o access token automaticamente.
- As rotas de sincronização usam o JWT do usuário e a Publishable Key; nenhuma `service_role`/Secret Key está no APK.
- Sincronização com RLS para `profiles`, `user_settings`, `favorites`, `play_history`, `playlists`, `playlist_tracks` e `devices`.
- Favoritos usam fila local de alterações para propagar inclusão/remoção após reconexão.
- Playlists podem ser criadas, visualizadas, excluídas e receber músicas pela Biblioteca; listas e faixas são sincronizadas entre dispositivos.
- Histórico recente é enviado com identificador local idempotente e o histórico remoto é mesclado à biblioteca/overlay local.
- Configurações usam `updated_at` para decidir qual versão é mais recente; a configuração remota é carregada em uma instalação nova.
- A sincronização automática ocorre ao abrir o painel, após alterações de favoritos/configurações/playlists e em intervalo de 60 segundos.
- Em indisponibilidade de rede, o SQLite permanece utilizável e alterações de favoritos/playlists ficam pendentes para nova tentativa.
- Importação Spotify CSV/TXT agora aceita nome opcional de playlist; quando preenchido, cria a playlist e adiciona as faixas resolvidas para sincronização com a Supabase.

## Versão 1.4.0 — streaming padrão, download manual, seletor de arquivos, layout

> Correção de build (1.4.0): `MainActivity.kt` tinha um comentário KDoc com `audio/*`. Em Kotlin, comentários de bloco aninham, então o `/*` engolia código e o `:app:compileReleaseKotlin` falhava. Comentário reescrito.


### Streaming como padrão
- `app.py` define `BOT_STREAMING=1` ao iniciar o bot no Android; no `bot.py` o padrão agora é streaming (só `BOT_STREAMING=0` volta ao cache antigo). Antes a variável não era definida e o app baixava e guardava cada música pedida.
- `/audio/<id>` corrigido: o cliente HTTP não vaza mais se a conexão com a origem falhar; o cache de links resolvidos deixa de crescer sem limite.

### Download manual (novo `python/downloads.py`)
- Nada baixa sozinho. O botão **Baixar** (cartões de busca, fila, biblioteca, playlist e player) inicia o download no servidor local com progresso; ao terminar, o Android abre o seletor de arquivos (criar documento) para o usuário escolher pasta e nome, e o app copia o arquivo mostrando o progresso.
- O arquivo fica em `tmp_downloads/` só até a entrega; erro, cancelamento ou sobra de execução anterior são apagados (ao iniciar o bot e após 1 h).
- Novas rotas: `POST /api/download/iniciar`, `GET /api/download/status/<token>`, `POST /api/download/cancelar/<token>`, `GET /dl/<token>` e `POST /dl/<token>/fim` (usadas pelo código nativo; token secreto, só em 127.0.0.1).

### Seletor de arquivos do Android
- Causa do defeito: o WebView usava `WebChromeClient()` puro, sem `onShowFileChooser`, então `<input type="file">` não abria nada. `MainActivity.kt` agora implementa o seletor com `ACTION_OPEN_DOCUMENT` (sem permissão de armazenamento, vale para Android 8+), converte o `accept` do input em tipos MIME e trata cancelamento.
- Nova ponte `TikMusicFiles` (`salvarDownload`, `exportarTexto`) com `ACTION_CREATE_DOCUMENT`.
- Importação aceita CSV, TXT, M3U e M3U8. Nova exportação da biblioteca e da playlist aberta em CSV (formato que a própria importação lê).

### Cache e armazenamento
- Aba Configurações → **Armazenamento**: mostra o cache antigo e o botão **Limpar cache antigo** (apaga só arquivos de áudio; biblioteca, histórico, favoritos e playlists ficam intactos).

### Interface
- Títulos com até 2 linhas e quebra de palavras longas; artista em 1 linha; chips sem estourar; sem rolagem horizontal; telas até 420 px com botões empilhados e capas menores.

## Revisao de navegacao e layout responsivo (23/11/2026)
- Barra inferior reorganizada em cinco destinos: Inicio, Buscar, Biblioteca, Downloads e Mais.
- Importar, Chat, Overlay e Configuracoes foram agrupados em Mais, reduzindo excesso de tabs e largura.
- Pesquisa movida para painel proprio, acessivel pela tab Buscar.
- Navegacao de subpaginas mantém Mais como tab principal selecionada.
- Player principal teve capa reduzida (maximo 200px) e espaçamento compacto, evitando ocupar quase toda a tela.
- Resumo/estatisticas e atividade removidos da pagina Inicio para liberar espaço para fila e descoberta.
- Controles e botões receberam padronizacao de forma, tamanho, estados e contraste; sem simbolos emoji como controles.
- Navegacao usa grid de cinco itens, largura fluida, labels e areas de toque consistentes para celulares estreitos; desktop segue adaptacao.
- Validacao: JavaScript parseado via Node, IDs HTML unicos e destinos data-tab verificados; APK nao compilado.


## Continuação — Player compartilhado (23/11/2026)
- Mini-player fixo acima da navegação inferior nas telas do app.
- Player expandido em tela cheia com capa, progresso e controles anterior/play-pause/próxima.
- Mini-player e player expandido sincronizam título, artista, capa e estado de reprodução.
- Atalhos para fila e download/favoritos no player expandido.
- Player antigo na Home foi ocultado para evitar duplicidade.

## Continuação — tela da playlist e controles (1.5.9, 24/11/2026)
- Playlist aberta em tela própria (`#tab-pl`, `#pl` no hash) em vez de bandeja dentro da Biblioteca: capa grande, nome, contagem e duração total.
- Controles redesenhados no padrão Spotify: play/pausa verde grande, aleatório, repetir em ciclo (desligado → playlist → música), baixar playlist e menu `⋮`.
- Lista de faixas com capa, título, artista, duração e remover; faixa atual destacada em verde.
- Menu da playlist: adicionar músicas, alterar capa, renomear, exportar CSV e excluir.
- Renomear usa formulário na própria tela (`#pl_rename_form`) porque `prompt()` não existe no WebView do app.
- `/api/supabase/sync` passou a ser silencioso (`api(..., {silencioso:true})` via `sincronizar()`), então token de nuvem expirado não joga o usuário na tela de login ao remover/adicionar faixas.
- Modo "Adicionar músicas" navega para a Biblioteca e o "Voltar" retorna para a playlist; cabeçalho do modo de adição fica visível abaixo do topo fixo.
- Versão 1.5.9 (versionCode 23).
- Validado no painel com servidor local: abrir playlist, tocar, alternar repetição/aleatório, remover faixa, renomear, adicionar músicas e voltar.


## 1.6.1 — ícone/capa minimalista

- Novo ícone: "V" geométrico chapado (#34D399) sobre #0C1210, sem glow/anel/equalizador.
- Ícone adaptativo completo: foreground na zona segura, variante redonda e camada
  `monochrome` (ícones temáticos do Android 13+).
- `assets/vybe-cover.png` regerada (1254×1254) com a mesma marca; arquivo caiu de ~1,5 MB
  para ~56 KB.
- `tikmusic_bg` alinhado ao novo fundo (#0C1210) — era `#12081C`.
- Gerador versionado em `tools/gerar-icone.py`.
- versionName 1.6.1, versionCode 25.

## 1.6.2 — cor da capa no player

- Tela de reprodução passou a tingir o fundo com a cor dominante da capa da música
  (extração em canvas 26×26, matiz vencedora com luminosidade fixa para manter contraste).
- Fallback determinístico por hash do id quando a imagem não pode ser lida.
- Cache de paletas por faixa (máx. 80) e transição em fade entre músicas.
- Removida a seção "Sua atividade" da aba Mais (HTML, `loadStats()` e CSS órfão).
- versionName 1.6.2, versionCode 26.

## 1.6.3 — catálogo: álbuns, playlists, artistas e gêneros

- Novo módulo `catalogo.py`: cliente da API pública do Deezer (busca e detalhe),
  com normalização dos campos e validação de ids.
- Endpoints novos: `/api/catalogo/buscar`, `/api/catalogo/detalhe`,
  `/api/catalogo/tocar`, `/api/catalogo/enfileirar` e `/api/catalogo/faixa`.
- Resolução das faixas no YouTube em paralelo (semáforo de 4) antes de enfileirar.
- Aba Buscar: filtros Álbuns/Playlists/Artistas/Gêneros ligados ao catálogo, grade de
  capas, ficha com lista de faixas e botões Tocar tudo / Adicionar à fila, título e
  placeholder que mudam conforme o filtro.
- Ficha fecha pelo botão, pelo X e pelo botão físico do Android (history state).
- versionName 1.6.3, versionCode 27.

## 1.6.4 — bandeja da fila
- `#ftray`: bandeja inferior (bottom sheet) com cabeçalho, contagem, Embaralhar, lista
  compacta e rodapé "Ver tudo na tela inicial".
- `abrirFilaTray` / `fecharFilaTray` / `renderFilaTray`: renderização a partir de `S.fila`,
  com assinatura para evitar redesenho a cada polling.
- Linha da bandeja: priorizar (`/api/fila/proxima`) e remover (`/api/remover`).
- `#vfp-queue` e `#vmp-queue` abrem a bandeja em vez de navegar para a aba; botão físico
  do Android fecha a bandeja.
- versionName 1.6.4, versionCode 28.

## 1.6.5 — troca de faixa sem depender do WebView

- `Tocador` (Player.kt): carregamento de faixa no ExoPlayer saiu da ponte JS e virou código
  compartilhado; guarda `idCarregado`/`seqCarregado` no `PlayerHub` para não carregar a mesma
  faixa duas vezes.
- `Backend.sincronizar()` / `seguirFila()`: depois de pular, voltar ou terminar a faixa, o
  serviço consulta `/api/estado` e carrega a faixa nova (com novas tentativas, porque o
  servidor ainda prepara o arquivo).
- `PlaybackService`: vigia de 3 s que assume o carregamento quando o painel está sem ping
  (tela apagada/app em segundo plano).
- Ponte: `tocar()` agora recebe o `seq` e existe `seqCarregado()`; o painel passa o `seq` e
  não recarrega a faixa que o serviço já carregou (evitava reiniciar a música ao voltar).
- versionName 1.6.5, versionCode 29.

## 1.6.6 — fila da tela inicial na bandeja
- `FILA_PREVIA = 3` + `botaoBandejaFila()`: a tela inicial renderiza só os próximos 3 itens
  (índices preservados nos `data-rm`/`data-next`) e um botão `.fila-band`.
- `[data-filaabrir]` abre `abrirFilaTray()`; com a aba inicial ativa o rodapé `#ftray-all`
  é escondido (`currentTab === 'fila'`), senão vira "Ir para a fila na tela inicial".
- versionName 1.6.6, versionCode 30.

## 1.6.7 — recomendador híbrido
- Novo `app/src/main/python/recomendador.py`: tabela `eventos`, afinidade por faixa com
  decaimento (meia-vida 21 dias), similaridade item-item (artista, tokens do título,
  playlist em comum, mesma sessão), popularidade global, bônus UCB1 de novidade,
  castigo de repetição, cota de 2 por artista e motivo por sugestão.
- Ganchos em `bot.py`: `play` no `loop_player`, `pulou` (fração descartada) no `pular()`,
  `fim` no `/api/terminou`, `favor`/`desfavor` no `/api/fav`, `pediu` no `enfileirar`.
- `/api/recomendacoes` roda o ranking em `asyncio.to_thread`, exclui atual + fila e cai na
  popularidade global só quando a biblioteca está vazia.
- Autoplay passou a usar `escolher_autoplay` (respeitando modo offline / só biblioteca).
- `painel.html`: linha `.mc-why` com o motivo em cada cartão de recomendação.
- Testes: `tests/test_recomendador.py` (22 casos).
- versionName 1.6.7, versionCode 31.

## 1.6.9 — descobertas fora da biblioteca
- `catalogo.py`: `_faixa_track()`, `faixas_do_artista()` (search/track com filtro
  `artist:"x"`) e `artistas_relacionados()` (`/artist/{id}/related`), tudo no Deezer.
- `recomendador.py`: `perfil_artistas()`, `artistas_da_biblioteca()`, `_pulados()` e
  `descobertas()` — ranking com afinidade, vínculo, novidade, popularidade e saturação,
  cota de 2 por artista, motivos e exclusão do que já está na biblioteca.
- `bot.py`: `/api/descobertas` (sementes = top artistas → parecidos → resolve no YouTube
  com `buscar_auto`, cache de 2 h, `forcar=1`), guarda para modo offline/só biblioteca.
- `painel.html`: seção "Descobertas" na tela inicial, `descobertaCard()`,
  `loadDescobertas()`, botão "Outras" e `data-descadd` (usa `/api/add`, não `/api/tocar`).
- Testes: `tests/test_descobertas.py` (18 casos).
- versionName 1.6.9, versionCode 33.
- Correção antes de publicar: a busca por `artist:"nome"` do Deezer devolve lixo (0 faixas
  para "Daft Punk"), então a coleta passou a usar `/search/artist` -> `/artist/{id}/top`
  (id do artista com cache), e a duração exibida virou a do vídeo resolvido.

## 1.7.1 — capa nova (arte do usuário)
- `tools/icone-vybe.png`: arte enviada (1254x1254, sha256 `0861666245a7…`) versionada
  como fonte da identidade visual.
- `tools/gerar-icone.py`: reescrito para derivar os ícones dessa arte — cartão recortado e
  arredondado (legado), glifo recortado sobre círculo (redondo), glifo em 62% do canvas
  108dp (adaptativo) e silhueta branca (temático). O recorte usa `G - R` como alfa, o que
  mantém opacas as sombras do laço; modo `preview` só escreve em /tmp.
- `res/values/colors.xml`: `ic_launcher_background` de `#0C1210` para `#000000`.
- `assets/vybe-cover.png`: a arte original, sem alteração (451 KB).
- versionName 1.7.1, versionCode 35.

## 2.1.0 — biblioteca organizável e bot mais completo
- `bot.py`: `PATCH /api/faixas/{vid}` (título/artista em `faixas` + `playlist_tracks_local`
  da conta) e `POST /api/playlists/{id}/duplicados/remover` (chave sem acento/caixa,
  mantém a primeira, registra `playlist_track_deletions`).
- `painel.html`/`painel.js`: lápis em cada faixa da playlist com formulário de edição,
  "Exportar playlist (M3U)" (`exportarM3U`, `#EXTM3U`/`#EXTINF`, origem `source_url` ou
  `vybe:<id>`) e "Remover duplicados".
- `bot.py` (live): `!help`/`!ajuda`, `!pular` (alias de `!skip`), `!favorita`,
  `cooldown_pedido` (10 s por pessoa, moderador isento), `!banir`/`!liberar` com a lista
  `banidos` e `prioridade_presente` (presente leva o pedido do fã para o topo da fila).
- CI: o job `testes` roda `pip install -r src/main/python/requirements.txt` com
  `working-directory: app`, onde `vendor/protobuf3-to-dict` é resolvido (antes falhava).
- `pc/VYBE.spec`: `version.json` entra em `datas`, então o onefile lê a versão do app.
- Testes: `tests/test_biblioteca_21.py` (17 casos: edição, duplicados, M3U no Node e
  comandos do bot).
- versionName 2.1.0, versionCode 52.

## 2.2.0 — conta sob controle, gostos explícitos e rádio
- `bot.py`: `GET /api/conta/dados` (JSON da conta: ajustes, coleção, escuta, espaço),
  `POST /api/conta/exclusao/pedir` (código de 6 dígitos por 10 min em `EXCLUSOES`) e
  `DELETE /api/conta/exclusao` (confere o código, chama a Edge Function `delete-account`
  quando há sessão Supabase e apaga as linhas locais em `_apagar_dados_conta`).
- `bot.py`: `POST /api/faixas/{vid}/feedback` (`{gostei}` → `favor`/`desfavor` no
  `recomendador`), `GET /api/radio` (biblioteca do artista + ranking híbrido, sem repetir
  a fila) e `GET /api/stats/resumo` (top 5 artistas, top 5 faixas e total da janela).
- `painel.html`/`painel.js`/`painel.css`: cartão "Meus dados" com baixar/excluir em dois
  toques, botões `data-radio` e `data-naogostei` no cartão da biblioteca,
  `iniciarRadio`, `loadStatsResumo` e tops em `.stats-tops`.
- `supabase/functions/delete-account/index.ts`: exclusão da conta no Auth a partir do JWT
  do usuário; `supabase/LEIA-ME.md` ganhou a seção 3 (deploy + cascata).
- Testes: `tests/test_conta_22.py` (13 casos) e `tests/test_painel_22.py` (10 casos).
- versionName 2.2.0, versionCode 53.

## 2.3.0 — a mesma conta em dois aparelhos
- `bot.py`: `Sessao.fila_para_sync()`/`aplicar_fila_sync()` e o envio da fila dentro de
  `user_settings.settings[FILA_CHAVE]` no `/api/supabase/sync` (LWW por `atualizado`;
  faixa que não está mais na biblioteca é descartada).
- `bot.py`: `POST /api/remoto` (comandos play/pause/pular/anterior/volume, gravados em
  `settings[REMOTO_CHAVE]` com o id do aparelho de origem) e `GET /api/remoto` (executa
  uma vez e marca `executado`). `_device_id()` saiu do corpo do sync para virar helper;
  `/api/anterior` e o comando remoto compartilham `_voltar_anterior()`.
- `bot.py`: `GET /api/admin/usuarios` (403 sem `app_metadata.role = admin`) com playlists,
  escutas e aparelhos por conta e aviso quando o RLS devolve só a própria conta.
- `painel.html`/`painel.js`: cartões `#remoto-card` e `#admin-card`, `enviarRemoto`,
  `consultarRemoto` (polling de 5 s, pausado com a aba em segundo plano),
  `ligarRecebimentoRemoto` (preferência em localStorage) e `carregarAdminUsuarios`.
- `supabase/LEIA-ME.md`: seção 4 com as políticas de leitura para o admin (opcionais).
- Testes: `tests/test_aparelhos_23.py` (17) e `tests/test_painel_23.py` (7).
- versionName 2.3.0, versionCode 54.

## 2.4.0 — sem internet continua funcionando
- `bot.py`: `_buscar_local()` (só a biblioteca do usuário, sem rede) usado por
  `POST /api/buscar` quando `buscar_auto` levanta exceção ou quando vem `local: 1`.
- `bot.py`: `GET /api/offline/status` conta `favorite_changes`, `playlist_deletions` e
  `playlist_track_deletions`, mais downloads do dono, conta vinculada e modo offline.
- `painel.html`/`painel.js`: `#offline-card` (pendências + Sincronizar agora),
  `#conexao-aviso` fixo com `aria-live`, `vigiarConexao()` (eventos online/offline e
  reenvio automático 1,5 s depois da reconexão) e `atualizarOffline()`.
- Acessibilidade: `aria-labelledby`/`aria-label` em `#q`, `#qlib`, `#pl_name`,
  `#playlist-cover-picker` e `#backup-arquivo`.
- Testes: `tests/test_offline_24.py` (8), `tests/test_acessibilidade.py` (5) e dois casos
  novos em `tests/test_migracoes.py` (fila preservada na 2.0, versão futura não rebaixada).
- versionName 2.4.0, versionCode 55.

## 2026-12-19 — Home inteligente e player

- Home com faixa em destaque baseada em recomendações/histórico e modos de escuta (Familiar, Equilibrado e Explorar), com estado acessível.
- Player com indicador de estado dinâmico e refinamento visual responsivo.
- Mantidos os fluxos existentes de reprodução nativa, fila, favoritos, downloads e ajustes.
- Detalhes: `docs/MELHORIA-HOME-PLAYER-2026.md`.

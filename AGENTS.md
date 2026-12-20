
## Recomendador (motor v2, 1.0.2)
- Lógica isolada em `app/src/main/python/recomendador.py`, sem FastAPI: `recomendar()`,
  `descobertas()`, `perfil_gosto()`, `contexto()`, `transicoes()`, `coocorrencia()`,
  `preferencias()`/`salvar_preferencias()`, `banir_artista()`/`desbanir_artista()`,
  `registrar_impressao()`/`registrar_clique()`, `recomecar_gosto()`.
- Sinais na tabela `eventos` (garantir_schema), meia-vida 21 dias, poda em 180 dias.
  Tipos: `play`, `fim`, `pulou`, `favor`, `desfavor`, `pediu`, `baixou`, `replay`,
  `add_playlist`.
- Pesos por modo em `PESOS_MODO` (familiar/equilibrado/explorar) e cotas do MMR em
  `_DIVERSIDADE` (baixa/media/alta). Não mexer nos pesos sem rodar
  `ferramentas/avaliar_recomendador.py` antes e depois.
- Cada item devolve `motivo` + `sinais`; o painel mostra o motivo no card.
- Ganchos em `bot.py`: `play` (`loop_player`), `pulou` (`Sessao.pular`), `fim`
  (`/api/terminou`), `favor`/`desfavor` (`/api/fav`), `pediu` (enfileirar),
  `add_playlist` (playlist add), clique (`/api/tocar` e feedback).
- Testes: `tests.test_recomendador`, `tests.test_recomendador_v2`, `tests.test_reco_api`,
  `tests.test_reco_ui` e `tests.test_avaliar_recomendador` (todos sem rede).

## Descobertas fora da biblioteca (motor v2, 1.0.2)
- `catalogo.py` (Deezer público, sem chave): `faixas_do_artista`, `artistas_relacionados`,
  `faixas_por_genero`, `albuns_do_artista`, `faixas_do_album`, `generos_do_artista`,
  `generos`. Cache em memória por processo (`limpar_cache()` nos testes).
- `bot._montar_descobertas()` junta 5 fontes (top tracks, relacionados, chart de gênero,
  faixas de álbum, artista da última tocada), teto de 120 candidatos; o ranking é
  `recomendador.descobertas()` (puro, sqlite).
- `bot._resolver_descobertas()` resolve para vídeo do YouTube e guarda em
  `resolucoes_catalogo` (7 dias ok / 1 dia falha). Descarta vídeo fora de 30 s–15 min,
  duração fora de ±8 s ou ±5%, e cover/karaoke quando a faixa é original.
- `POST /api/tocar` exige a faixa em `faixas`; para id novo (descoberta) use
  `POST /api/add`, que resolve o vídeo e cria a linha em `biblioteca`.
- `/api/descobertas` devolve `[]` quando `SO_BIBLIOTECA`, modo offline ou
  `incluir_descobertas=0`.

## Atualização 1.7.2
- Ícone comum agora é a arte inteira reduzida (glifo 62,5%, antes 81,8%); redondo 60%, adaptativo 55%.
- `perfil.py` + `POST /api/perfil/nome`: renomear o próprio perfil (409 se repetido); campo em Configurações → Conta.
- `pyee==11.1.0` fixado (pyee 12+ quebra o import do TikTokLive).
- `pc/requirements-pc.txt` para instalar as dependências no PC.
- 1.7.3: glifo adaptativo/temático em 40% do canvas (o launcher recorta para 72/108dp); redondo 55%.
- PWA (iPhone): painel.html tem manifest/apple-touch-icon; bot.py serve /manifest.webmanifest e /icons/*.png a partir da pasta do painel; `pc/vybe_pc.py --rede` escuta 0.0.0.0 e imprime o IP local. Ícones PWA gerados por tools/gerar-icone.py em assets/bot-musica/icons/.
- Exe Windows: compilado no Linux via Wine 10 + Python 3.11.9 embeddable em ~/.wine-vybe + PyInstaller (pc/VYBE.spec). O ambiente reseta e leva Wine junto: `sudo apt-get update && sudo apt-get install -y --no-install-recommends wine64` antes de recompilar.

## Build 1.7.5+ (ambiente reseta, refazer o setup)
- JDK: `sudo apt-get install -y openjdk-21-jdk-headless unzip` (Gradle 8.11.1 roda no Java 21).
- Python de build do Chaquopy: `uv python install 3.11` e exportar
  `VYBE_BUILD_PYTHON=$(uv python find 3.11)`; sem isso o build falha em
  `installReleasePythonRequirements`.
- `./gradlew assembleRelease` (release assinado com a chave de debug; instalável).
- Publicação: copiar para `/workspace/public/APKs/` e subir o servidor estático
  `cd /workspace/public && python3 -m http.server 12001 --bind 0.0.0.0`
  (URL https://work-2-.../APKs/<arquivo>).
- Exe Windows: wine64 (symlink `/usr/lib/wine/wine64` -> `wine`), prefixo `~/.wine-vybe`,
  Python 3.11.9 embeddable em `drive_c/py311` (`import site` no `python311._pth`),
  `get-pip.py`, `pip install -r pc/requirements-pc.txt pyinstaller`, depois
  `wine python.exe -m PyInstaller --noconfirm --clean VYBE.spec` em `pc/`.
  Teste rápido: `VYBE.exe --porta 8901 --sem-navegador` e `curl 127.0.0.1:8901/`.
- Não empacotar lixo Python: manter `app/src/main/python` sem `__pycache__`,
  `.pytest_cache`, `dados.db`, `downloads/` e `tmp_downloads/` antes de compilar.

## Playlists 1.7.5
- Importar playlist do Spotify por link: `POST /api/spotify/playlist` (limite 60 faixas,
  `spotify_lookup.playlist`), formulário `pl_spotify_form` no painel.
- Exportar playlist: `exportarLinksSpotify()` gera `Título - Artista<TAB>https://open.spotify.com/search/<...>`.
- Adicionar faixa externa: `POST /api/playlists/{id}/tracks/externo` (idempotente, `ja_existe`).
- SpotDL segue no backend, mas o card de UI (`#spotdl-identify-card`) e o toggle
  `#spotdl-auto` ficam `hidden`.

## Onde ficam as importações do Spotify (1.7.6)
- `Mais > Importar músicas` tem o card **"Importar do Spotify (link)"**
  (`#imp_spotify_link`, `#imp_spotify_nome`, `#bimp_spotify`): cria playlist nova
  (`POST /api/playlists`) e preenche via `/api/buscar` + `/tracks/externo`.
- Dentro de uma playlist, `⋮ > Adicionar músicas do Spotify (link)` adiciona à
  playlist aberta (`#pl_spotify_form`).
- Helpers compartilhados: `lerPlaylistSpotify`, `adicionarFaixasDoSpotify`,
  `resumoImportacao` — use-os em vez de duplicar o laço.
- Teste local do painel: `BOT_DATA_DIR=/tmp/vdadosX BOT_LOCAL_ANDROID=1 python bot.py`
  (a porta vem de `VYBE_PORT`, `--porta` é ignorado; padrão 8000) e copie
  `app/src/main/assets/bot-musica/*` para `BOT_DATA_DIR` depois de editar o HTML.

## Aparência 1.8.0 (painel.html)
- Card `#aparencia-card` em Configurações: `#ap_tema`, `#ap_fonte`, `#ap_icones`, `#ap_anim`,
  `#ap_player`, `#ap_nav` (ordem da barra) e `#ap_reset`. Tudo em localStorage
  (`vybe_tema|fonte|icones|anim|player|nav`) e aplicado por `aplicarAparencia()` /
  `aplicarNav()` no init (linha ~3209). Não duplicar listeners: o laço em
  `Object.keys(APARENCIA)` já salva em `change`.
- `aplicarAparencia()` põe `data-tema/fonte/icones/anim` no `<html>` e a classe
  `estilo-<player>` no `#vybe-fullplayer` (capa/compacto/vinil/minimal).
- Fila de reprodução vive só no player (`#vfp-fila-box` > `#fila`); a Início não tem
  mais fila. `#vfp-queue` só faz `scrollIntoView`. `.vfp-fila .fila-band` fica oculta.
- Chat e Overlays são recursos de live: `[data-live]` no menu Mais + guarda em
  `navigateTab()` (`if (!liveMode && (tab === 'chat' || tab === 'ov')) tab = 'fila'`).

## Wikimedia Commons sem verificação de origem (1.8.0)
- `audio_providers._normalize` aceita qualquer host/URL devolvida pela API; restam
  MIME de áudio, extensão, tamanho e licença CC0/CC BY/CC BY-SA + atribuição.
- `download()` não foi alterado (`follow_redirects=False`): sem a checagem de host, um 302
  volta sem corpo e falha como "arquivo inválido".
- Testes: `tests/test_authorized_downloads.py` (`test_rejects_non_audio_but_accepts_any_download_host`);
  rodar com `python -m unittest tests.test_authorized_downloads` num venv com `httpx`.

## Publicação de release (1.8.0)
- `ferramentas/publicar.py --versao X --code N --enviar --notas ...` gera o
  `versoes.json` a partir de `/workspace/public/APKs` e cria/atualiza o release
  `vX` no GitHub, anexando APK, `.sha256` e o manifesto (que é o que o app lê em
  `releases/latest/download/versoes.json`).
- O `GITHUB_TOKEN` da sessão é token de GitHub App sem *Releases: write*
  (`403 Resource not accessible by integration`). Precisa de PAT fine-grained com
  *Contents: Read and write* neste repo.
- O script anexa `VYBE.exe` se ele existir na pasta: tirar o exe antigo antes de
  publicar uma versão nova, senão ele vai junto com a tag errada.
- Rodar com um Python que tenha `httpx` (ex.: venv em `/tmp/vybe-venv`).

## 1.9.0 — fundação (versionCode 48)
- `version.json` na raiz é a **fonte única** de versão: `app/build.gradle` lê com
  `JsonSlurper`, `pc/vybe_pc.py` (`_versao_local()`) e `ferramentas/publicar.py`
  (`versao_do_projeto()`, `--versao/--code` agora são opcionais) usam o mesmo
  arquivo. Ao subir de versão, edite só ele.
- CI tem o job `testes` (roda a suíte inteira com `unittest`) e o build só começa
  com `needs: testes`; `node --check` cobre `assets/bot-musica/js/*.js`.
- Banco: `migracoes.py` com `PRAGMA user_version` e passos numerados
  (`PASSOS`); `bot.py` chama `migracoes.aplicar(db, extra=recomendador.garantir_schema)`.
  Novo esquema = novo passo no fim da tupla (nunca editar passo já publicado).
- Painel modular: `assets/bot-musica/css/painel.css` e `js/painel.js`, servidos
  por `/css/{nome}` e `/js/{nome}` (o `bot.py` responde com `no-store`). O
  `<script id="TikMusicFilesFallback">` continua inline porque precisa rodar
  depois do `painel.js`. Teste JS lê o `.js`, não o HTML.
- Diagnóstico: `GET /api/diagnostico` e `/api/diagnostico/log` (texto p/ suporte);
  UI em Mais › Diagnóstico (`#bdiag`/`#diag`). `bot.py` mantém `ERROS` (deque) via
  `registrar_erro()` e um `@app.exception_handler(Exception)` que devolve 500 em JSON.
- `atualizacoes.versao_instalada()` decide a plataforma por `BOT_LOCAL_ANDROID`,
  não por `os.name` (PC roda em Linux/macOS também).

## 1.9.2 — falhas da fila visíveis e pasta de downloads conferida (versionCode 50)
- Faixa que não toca não some mais em silêncio: `Sessao.registrar_falha(item, motivo)`
  guarda em `nao_tocadas` (máx. 20, sem duplicar o mesmo id) e publica em
  `/api/estado` (`nao_tocadas`). A bandeja mostra o aviso `#ftray-falhas` com
  "Tentar de novo" (`POST /api/fila/retentar {"id"?}`, devolve ao topo da fila sem
  duplicar o que já está lá) e "Descartar" (`POST /api/fila/descartar`).
  No modo offline o motivo é "modo offline", não "não foi possível baixar".
- `Sessao.disponibilidade()` usa `vids_baixados()` (cache de 5 s sobre
  `APP_DOWNLOADS_DIR/*.json`) e publica `disponivel_offline`, `fila_offline` e
  `fila_baixada`; a bandeja marca com o selo "offline" o que toca sem internet.
- `GET /api/downloads/integridade` → `varre_downloads()`: separa íntegros de
  `sem_audio` (json sem áudio), `sem_metadado` (áudio sem `<id>.json`),
  `parcial` (`.part`) e `uid_orfao`. `POST /api/downloads/limpar` apaga só esses
  restos e devolve bytes liberados — download íntegro nunca é tocado.
  A aba Downloads ganhou "Verificar" e o botão "Limpar restos".
- O cache de `vids_baixados()` é invalidado ao apagar download(s) e ao limpar restos;
  sem isso o painel seguiria marcando como baixada o que já saiu do disco.
- Testes: `tests/test_fila_resiliente.py` (falhas, retentar/descartar, varredura e
  limpeza) e `tests/test_falhas_js.py` (texto do aviso e selo "offline" no Node).

## 1.9.1 — player e fila persistentes (versionCode 49)
- Fila e faixa atual vivem em `estado_player` (passo 2 de `migracoes.py`), uma linha
  por usuário: `atual`/`fila` em JSON, `pos`, `tocando`, `pausado`, `velocidade`.
  `Sessao._carregar_player()` recoloca a faixa no topo da fila e guarda
  `_retomar_pos`/`_retomar_id`; `loop_player` reinicia nessa posição e publica
  `pos_seq` no `/api/estado` — o painel busca o segundo com `au.currentTime`
  (ou `VybePlayer.buscar` no player nativo). `Sessao.salvar_player()` grava nas
  trocas de fila (forçado) e no `/api/posicao` (no máximo a cada 5 s).
- Reordenar: `POST /api/fila/mover {"de","para"}` (`/api/fila/reordenar` é alias).
  Na bandeja, arrastar usa Pointer Events (`pointerdown/move/up` + `setPointerCapture`)
  e `linhaSobPonto()` decide o alvo; o toque simples continua priorizando a faixa.
- Soneca: `POST /api/soneca {"min"}` — `0` desliga, `<0` pausa no fim da faixa,
  `>0` agenda `_dormir()` (tarefa asyncio). `pausa()` com o player parado e fila
  cheia volta a andar a fila (o botão de play não fica morto).
- Velocidade: `POST /api/velocidade {"v"}` (0,5×–2×), salva em `cfg["velocidade"]`;
  painel aplica em `au.playbackRate` e em `VybePlayer.velocidade()` (ExoPlayer),
  que reaplica `PlayerHub.velocidade` a cada faixa.
- Equalizador: `Equalizador` (Player.kt) abre `android.media.audiofx.Equalizer` na
  `audioSessionId` do ExoPlayer e expõe os presets do aparelho por
  `VybePlayer.equalizadores()`/`equalizador(nome)`; a escolha fica em
  `localStorage.vybe_eq` (é do aparelho, não da conta). No PC a seção não aparece.
- Metadados para Android Auto/Wear: `setMediaType(MUSIC)`, `setAlbumArtist`,
  `setIsPlayable(true)`, `setIsBrowsable(false)`. A fila nativa (browse) segue fora
  de escopo: a timeline do ExoPlayer tem uma faixa só e quem manda é o Python.
- Testes: `tests/test_player_persistente.py` (restauração, mover, velocidade,
  soneca, estado) e `tests/test_fila_arrastar_js.py` (geometria do arrasto e
  contagem da soneca no Node).

## PC em pausa (1.8.5+)
- Foco é só o app Android. Nada de build de PC (wine/PyInstaller) nem de
  `VYBE.exe`/`VYBE-*-PC*.zip` nas releases; `pc/vybe_pc.py` continua no repo
  apenas como harness de QA da UI (`python pc/vybe_pc.py --porta 8123`).
- `ferramentas/publicar.py` anexa só APK + `.sha256` + `versoes.json`; os
  artefatos de PC só entram com `--com-pc`.
- O exe antigo que ficava em `/workspace/public/APKs/VYBE.exe` foi movido para
  `/workspace/pc-pausado/` para não ir junto numa release por engano.

## Versão instalada (canal de atualização)
- O Kotlin grava `versao.json` em `filesDir/bot-musica` (o `BOT_DATA_DIR` do Python),
  via `Atualizador.gravarVersao()` chamado em `MainActivity.onCreate`.
- `atualizacoes.versao_instalada()` procura em `BASE`, `BASE.parent` e
  `BASE/bot-musica`; se nada existir cai em `VYBE_APP_VERSION`/`VYBE_APP_CODE`
  (usados só na versão PC).
- `GET /api/atualizacao?forcar=1` ignora o cache de 600 s do manifesto — é o que o
  botão "Verificar de novo" usa.
- Testes: `python -m unittest tests.test_atualizacoes` (em `app/src/main/python`).

## Design system (1.8.1)
- Padrão (tema `escuro`, sem atributo): base preta/cinza `--bg:#000`, `--base:#121212`,
  superfícies `--s1/#181818`, `--s2/#1f1f1f`, `--s3/#242424`, texto `--mu:#b3b3b3`,
  raio `--r:8px`, `--r-sm:4px`. Acento padrão **Verde Spotify** `#1ed760`.
- Tema **Roxo profundo** (`html[data-tema="roxo"]`) e acento **Coral VYBE** (`#ff2e4d`,
  `PALETTES.coral`) são opções em Configurações → Aparência, nunca o padrão.
- Cada paleta define `ac/ac2/ok/onac/acglow`; `onac` é a cor do texto sobre o acento e
  `acglow` o brilho. O logo `.mark` usa `linear-gradient(var(--ac2),var(--ac))` + `onac`.
- `R.color.tikmusic_bg` (`#000000`) é o fundo do WebView — mantenha igual ao `--bg` padrão.
- Aba **Sistema** (`#tab-sis`, rota `#sis`, item do hub "Mais"): Atualizações,
  Armazenamento, Convites de acesso e Sobre. Configurações (`#cfg`) ficou com Conta,
  Aparência, Preferências, Live/Pedidos/Moderação.
- Convites: `TikMusicAuth.listarConvites()`, `apagarConvite(codigo)` (apaga livre,
  expirado ou usado) e `apagarConvitesUsados()` (DELETE `usado_em=not.is.null`, devolve
  `apagados`). A lixeira aparece em todos os itens e "Apagar usados (N)" confirma em
  dois toques (6 s para o segundo toque).
- Testar JS do painel sem aparelho: extraia o trecho de `painel.html` entre
  `async function baixarManual(` e `async function baixarAutomatico(` para um arquivo
  e rode com `node` + `vm.createContext` stubbando `api`, `toast`, `dlInfo`,
  `window.TikMusicFiles` e `window.tmArquivoEvento`. Foi assim que apareceu o bug do
  download de playlist (`baixarManual(null, ...)` -> `null.closest`). Lembre que no
  navegador `window` é o global; no contexto do `vm` é preciso expor `TikMusicFiles`
  também como global.
- Publicar release: o `GITHUB_TOKEN` da sessao e token de integracao e da
  `403 Resource not accessible by integration` em `POST /releases`; `GH_PAT`/
  `GH_ADMIN` nao existem mais no container. Peça ao usuario um PAT com
  *Contents: read and write* e use `GH_TOKEN=<pat> gh release create ...`.
- Assinatura do APK: o container e recriado a cada sessao e NAO tem java,
  unzip nem Python 3.11. Provisione antes de buildar:
  `curl -sL -o /tmp/jdk.tgz https://api.adoptium.net/v3/binary/latest/21/ga/linux/x64/jdk/hotspot/normal/eclipse`
  + `tar -xzf` em /workspace/tools, Python 3.11 portatil do
  astral-sh/python-build-standalone (`cpython-3.11*x86_64-unknown-linux-gnu-install_only.tar.gz`),
  Gradle 8.11.1 em ~/.cache/tikmusic-gradle/gradle-8.11.1 (extraia o zip com
  `python3 -c "import zipfile; zipfile.ZipFile(...).extractall(...)"` + `chmod +x bin/gradle`),
  e rode com `JAVA_HOME=... ANDROID_HOME=/workspace/android-sdk
  VYBE_BUILD_PYTHON=/workspace/tools/py311/bin/python3.11 ./gradlew assembleRelease`.
  Depois confira: `apksigner verify --print-certs` deve mostrar o SHA-256
  68:AE:52:98:2B:E0:CD:07:B7:6D:28:6D:45:34:02:FB:D7:A5:2E:62:77:21:65:8A:83:3C:7D:38:10:E5:67:6C
  (chave fixa em `.chaves/`, CN=VYBE — a mesma da 1.0.1 em diante; o
  `73:8F:F8:…` que aparecia aqui era da chave da fase 2.x). Cada build ate a 1.8.3
  saiu com uma chave de depuracao diferente e por isso o Android recusava instalar
  por cima. Conferencia melhor que o fingerprint fixo: baixar o APK da release
  anterior e comparar os dois com `apksigner verify --print-certs`.
- `uv python find 3.11` devolve o Python do venv ativo (`/workspace/.venv/bin/python`,
  3.13), nao o 3.11 instalado. Use o caminho direto:
  `VYBE_BUILD_PYTHON=$HOME/.local/share/uv/python/cpython-3.11.18-linux-x86_64-gnu/bin/python3.11`
  (tem `pip` embutido, que o `installReleasePythonRequirements` exige).
- Build do VYBE.exe (Linux + Wine): `WINEPREFIX=/home/openhands/.wine-vybe
  WINEDEBUG=-all /usr/lib/wine/wine64 'C:\py311\python.exe' -m PyInstaller
  --noconfirm --clean VYBE.spec` rodando dentro de `pc/` (o `/usr/local/bin/wine`
  do container esta quebrado; use o loader `/usr/lib/wine/wine64`). O prefixo ja
  tem Python 3.11.9 + dependencias + PyInstaller. Saida: `pc/dist/VYBE.exe`
  (PE32+ x86-64, ~26 MB, onefile). Teste: `VYBE_DATA_DIR='Z:\tmp\x' VYBE_PORT=8220
  wine64 pc/dist/VYBE.exe --sem-navegador` e confira `/api/conta/sessao`.
- Conta no PC: `conta_supabase.py` faz o papel do `TikMusicAuth` (Supabase Auth +
  tabela `convites`). O `pc/vybe_pc.py` injeta a ponte JS `window.TikMusicAuth`
  na copia do painel (`injetar_conta_pc`, XHR sincrono, marcador
  `<!-- vybe-conta-pc -->`), e as rotas `/api/conta/*` do `bot.py` atendem essas
  chamadas. Sessao em `BASE/conta.json` (0600); rotas recusam quem nao vem de
  127.0.0.1/::1 porque o token e desta maquina. Cadastro sempre passa pela Edge
  Function `register-with-invite`: o codigo de convite e validado no servidor.
- RLS manda no DELETE: linha barrada pela política volta como `200 []`, não como erro.
  Por isso `apagarConvite` confere `linhas(resposta)` e o JS trata `apagados == 0` como
  falha. A política `convites_admin_delete` **não** pode ter `and usado_em is null`. 

## 1.8.5 — recuperação de senha, logout na aba "Mais" e robustez
- Recuperação de senha: `POST /api/conta/recuperar` e `POST /api/conta/redefinir`
  (`conta_supabase.Conta.recuperar/redefinir`, token via `/auth/v1/verify` +
  `PUT /auth/v1/user`). Ponte nativa: `TikMusicAuth.recuperarSenha/redefinirSenha`
  (Android) e shim do PC. UI: cartão `#recuperar` aberto por `#rec_abrir`.
  Nenhuma sessão é gravada ao redefinir — a pessoa faz login depois.
- Resposta de erro do backend é `{"erro": "..."}` (sem `ok`), então no painel use
  `contaFalhou(r)`; checar só `r.ok === false` fazia a UI seguir como sucesso.
- Logout saiu do cabeçalho e virou item de `.more-grid` na aba "Mais" (id `bsair`
  mantido; o handler delegado cai em `b.id === 'bsair'` porque o botão não tem `data-tab`).
- Porta do backend é dinâmica (`ServidorLocal`): `MainActivity`, `BotService` e
  `PlaybackService` chamam `ServidorLocal.carregar(context)` antes de montar URLs.
- SQLite: uma conexão única serializada por `_ConexaoTravada` (rotas, threads de
  sessão e atualizador compartilham a mesma conexão).
- `/dl/{token}` marca o dono do arquivo; a lista de downloads só mostra os do usuário.
- Build neste ambiente: não há `gradle/wrapper`, então baixar a distribuição
  (`curl -sSLo /tmp/gradle.zip https://services.gradle.org/distributions/gradle-8.11.1-bin.zip`,
  extrair com `python3 -m zipfile`) e rodar
  `JAVA_HOME=/workspace/tools/jdk-21.0.13.1+2 ANDROID_HOME=/workspace/android-sdk VYBE_BUILD_PYTHON=/workspace/tools/py311/bin/python /tmp/gradle-8.11.1/bin/gradle assembleRelease --no-daemon`
  (rodar em background, o build passa de 10 min na primeira vez).
- QA da UI sem aparelho: `python pc/vybe_pc.py --porta 8123` e abrir no navegador.
- Testes: `python -m unittest tests.test_*` a partir de `app/src/main/python`;
  `tests/test_painel_js.py` extrai `baixarManual`/`baixarPlaylistInteira` do painel e
  roda no Node (pula se não houver `node`).

## 2.0.0 — coleção (versionCode 51)
- **Espaço usado**: `resumo_espaco(uid)` em `bot.py` soma `downloads` + `faixas.tamanho`
  (só o que `_pode_ver_download` libera para a conta), agrupa por provedor
  (`PROVEDORES_ROTULO`), por artista e lista os maiores arquivos.
  Endpoint `GET /api/downloads/espaco`; card `#downloads-espaco-card` na aba Downloads
  (barras por provedor, "Mais espaço", `<details>` com os maiores e botão apagar).
- **Rótulo de provedor**: `_rotulo_provedor(chave)` (SpotDL, Wikimedia Commons,
  provedor licenciado, Outros) aparece nos cards de download e em `/api/biblioteca`.
- **Filtros inteligentes** (`/api/biblioteca?filtro=`): `todas`, `historico`, `favoritas`,
  `mais_tocadas`, `esquecidas`, `nunca_tocadas`, `baixadas`; cada linha traz `baixada`.
  UI: `.smart-chips` na Biblioteca + título `#library-tracks-title` (mapa `LIB_TITULOS`).
- **Backup da coleção**: `montar_backup`/`gravar_backup`/`listar_backups`/
  `restaurar_backup`; snapshots em `pasta_backups(uid)` (uma pasta por conta) e
  `BACKUP_VERSAO=1`. Restaurar **só completa** o que falta (playlist existente não é
  recriada, `tocadas` nunca diminui) e playlist de outra conta vira cópia nova.
  Endpoints `GET /api/backups`, `POST /api/backup`, `POST /api/backup/restaurar`
  (`{dados: {...}}` ou `{arquivo: "nome.json"}`).
- **Tempo de escuta**: tabela `escuta(id, uid, vid, quando, segundos)` criada no
  passo 3 de `migracoes.PASSOS` (VERSAO 3). `registrar_escuta(uid, vid, segundos)` no
  fim da faixa; `escuta_por_dia(uid)` devolve 7 dias com rótulos `hoje`/`ontem`/data.
  Endpoint `GET /api/stats/semana`; card "Tempo de escuta" na aba Sistema.
- **Login local**: `POST /api/entrar` agora cria a sessão em memória
  (`criar_sessao`) antes de responder — sem isso o cookie não valia nada.
- **Aba Sistema**: "Backup da coleção" (`#backup-criar`, `#backup-escolher`,
  `#backup-lista`) e o resumo "Downloads privados do app" (`#downloads-cache-summary`)
  preenchido por `loadEspaco()`.
- JS novo em `painel.js`: `loadEspaco`, `loadBackups`, `criarBackup`, `restaurarBackup`,
  `loadEscuta`; CSS em `.smart-chips`, `.espaco-*`, `.escuta-*`, `.backup-item`.
- Testes: `tests/test_colecao_20.py` (espaço, filtros, backup, escuta) e
  `tests/test_espaco_js.py` (render de `loadEspaco`/`loadBackups`/`loadEscuta` no Node).
- QA no PC: o harness injeta `TikMusicAuth`, então o login do painel exige Supabase.
  Para ver as telas offline, tirar o bloco `<!-- vybe-conta-pc -->` da cópia do
  `painel.html` em `$VYBE_DATA_DIR` e entrar com `POST /api/entrar` + cookie `sessao`.

## 2.1.0 — biblioteca organizável e bot mais completo (versionCode 52)
- **Editar faixa**: `PATCH /api/faixas/{vid}` (`{titulo, artista}`) grava em `faixas` e em
  `playlist_tracks_local` da conta; título vazio → 400, faixa fora da biblioteca → 404.
  UI: lápis (`data-pltedit`) em cada linha da playlist abre `#track_edit_form`.
- **Duplicados**: `POST /api/playlists/{id}/duplicados/remover` mantém a primeira ocorrência
  de cada (título, artista) e registra as removidas em `playlist_track_deletions` (o sync
  do Supabase enxerga a remoção). A chave (`_chave_duplicado`) tira acento, caixa e
  pontuação — sem isso "Café com Leite" e "cafe com leite" passariam como músicas
  diferentes.
- **M3U**: `exportarM3U(nome, itens)` no `painel.js` monta `#EXTM3U`, uma linha
  `#EXTINF:<segundos>,<artista> - <título>` por faixa e a origem (`source_url` ou
  `vybe:<vid>`); salva via `TikMusicFiles`.
  Importação de M3U segue igual (`m3uParaTexto`). Menu: `#bpl_menu_export_m3u`,
  `#bpl_menu_dup`.
- **Bot**: `!help`/`!ajuda`/`!comandos`, `!pular` (alias de `!skip`), `!favorita`,
  `!banir @usuário` / `!liberar @usuário` (cfg `banidos`, `_lista_tids` normaliza),
  `cooldown_pedido` (10 s por pessoa, moderador isento) e `prioridade_presente`
  (`Sessao.priorizar_por_presente`, chamado no `on_gift`).
- **CI**: o job `testes` instala `src/main/python/requirements.txt` com
  `working-directory: app`; é ali que `vendor/protobuf3-to-dict` existe (o Chaquopy também
  roda o pip a partir de `app/`).
- **PC**: `pc/VYBE.spec` inclui `version.json` em `datas` para o onefile não cair em
  "desconhecida" (build de PC continua pausado).
- Testes: `tests/test_biblioteca_21.py` (edição, duplicados, M3U no Node, comandos do bot).

## 2.2.0 — conta sob controle, gostos explícitos e rádio (versionCode 53)
- **LGPD**: `GET /api/conta/dados` devolve JSON da conta (ajustes, `montar_backup`,
  `escuta_por_dia(30)`, `resumo_espaco`). `POST /api/conta/exclusao/pedir` guarda um código
  de 6 dígitos em `EXCLUSOES[uid] = (codigo, expira)` (10 min) e `DELETE /api/conta/exclusao`
  confere o código, tenta `_apagar_conta_remota` (Edge Function `delete-account`) e chama
  `_apagar_dados_conta` (biblioteca, playlists, deleções de sync, eventos, escuta, sessões,
  backups e downloads com `.uid` da conta). Sem pedido válido → 409; código errado → 400.
- **Sinais explícitos**: `POST /api/faixas/{vid}/feedback` `{gostei: bool}` grava
  `favor`/`desfavor` em `eventos` via `recomendador.registrar`; 400 sem `gostei`, 404 para
  faixa fora da biblioteca.
- **Rádio**: `GET /api/radio?artista=|vid=&limite=` pega a biblioteca do artista
  (`biblioteca.tocadas DESC`) e completa com `recomendador.recomendar`, sem repetir
  `s.fila[:10]` nem a faixa atual.
- **Estatísticas**: `GET /api/stats/resumo?dias=30` devolve `artistas` e `faixas` (top 5) e
  o total da janela; o painel mostra em `.stats-tops` dentro do cartão de escuta.
- **UI**: cartão `#privacidade-card` (baixar/excluir em dois toques, `#dados-codigo`),
  botões `data-radio` e `data-naogostei` no `cardLib`, funções `iniciarRadio`,
  `loadStatsResumo`, `baixarTexto`, `baixarMeusDados`, `pedirExclusaoConta`,
  `confirmarExclusaoConta`.
- **Nuvem**: `supabase/functions/delete-account/index.ts` apaga só o usuário do JWT
  (`auth.getUser` + `admin.deleteUser`); exige `on delete cascade` nas FKs para `auth.users`.
- Testes: `tests/test_conta_22.py` (13) e `tests/test_painel_22.py` (10).

## 2.3.0 — a mesma conta em dois aparelhos (versionCode 54)
- **Fila**: `FILA_CHAVE = "fila_dispositivos"` dentro de `user_settings.settings` (sem tabela
  nova). No `/api/supabase/sync`, a fila local é lida **antes** do merge de ajustes
  (`fila_local_antes`), porque o merge pode substituir `s.cfg` inteiro e esconder qual dos
  aparelhos tem a fila mais nova. Vence o `atualizado` maior; empate reenvia a local.
- **Remoto**: `REMOTO_CHAVE = "comando_remoto"` no mesmo JSON. `POST /api/remoto` faz
  read-modify-write para não apagar ajustes/fila; `GET /api/remoto` executa uma vez e grava
  `executado`. O aparelho de origem é identificado por `_device_id(uid)` (UUID em
  `sync_meta`), então quem manda nunca obedece.
- **Admin**: `GET /api/admin/usuarios` exige `eh_admin(token)`; contagens vêm de
  `playlists`, `play_history` e `devices` (cada leitura em try/except: RLS negada não
  derruba a tela). `len(usuarios) <= 1` → `aviso` explicando a política da seção 4.
- **UI**: `#remoto-card` e `#admin-card` na aba Sistema; polling só com a caixa marcada e
  com a aba visível (`document.hidden`).
- Testes: `tests/test_aparelhos_23.py` (dublê de `sb_request` em memória) e
  `tests/test_painel_23.py` (executa `enviarRemoto` no Node).

## 2.4.0 — sem internet continua funcionando (versionCode 55)
- **Busca**: `_buscar_local()` roda em SQLite (`faixas JOIN biblioteca`) e é o fallback de
  `POST /api/buscar`. Atenção: o decorator da rota é `@app.post` — `_buscar_local` não pode
  ficar embaixo de um `@app.<verbo>` (um `@app.post` órfão registra a função auxiliar e a
  rota real devolve 422 pedindo query `s`/`termo`).
- **Status**: `GET /api/offline/status` (`pendentes`, `total_pendente`, `baixadas`, `conta`,
  `modo_offline`). As tabelas de pendência são as mesmas do sync (`favorite_changes`,
  `playlist_deletions`, `playlist_track_deletions`).
- **UI**: `#offline-card` na aba Sistema, `#conexao-aviso` (fora das abas, `position:fixed`)
  e `vigiarConexao()` no boot. `online` → `mostrarConexao(true)` + sync com atraso de 1,5 s.
- **Testes**: `tests/test_offline_24.py`, `tests/test_acessibilidade.py` (auditoria de
  rótulos/nomes acessíveis no HTML; se um campo novo não tiver rótulo, o teste falha) e
  `tests/test_migracoes.py` com 2.0 → atual e versão futura.

## Menu Mais enxuto: Sistema e Arquivos separados
- A aba `#tab-sis` (Sistema) ficou só com **Atualizações** (`#update-card`), **Meus dados**
  (`#privacidade-card`) e dois grupos recolhíveis: `#sis-aparelhos` (`#offline-card`,
  `#remoto-card`) e `#sis-sobre` (`#vybe-about`). `#sis-admin` (`#admin-card`,
  `#convites-card`) existe mas nasce oculto.
- Arquivos e backup ganharam aba própria (`#tab-arq`, item `data-tab="arq"` no menu Mais):
  Armazenamento, `#backup-card` e `#escuta-card`. Ao abrir, o `navigateTab` chama
  `loadCache(); loadEspaco(); loadBackups(); loadEscuta(); loadStatsResumo();` — não deixe
  essas chamadas em `tab === 'sis'`, senão os cartões abrem com texto "verificando…".
- `TAB_IDS` e `PRIMARY_TAB` (painel.js) precisam listar `arq`, senão a aba cai em `fila` e o
  botão "Mais" perde o destaque.
- `#sis-admin` nasce com `display:none`; `atualizarBlocoAdmin()` (painel.js) mostra o bloco
  quando algum dos dois cartões está visível. Sem isso o grupo aparece vazio para quem não
  é admin.
- O item "Diagnóstico" saiu do menu Mais. A tela `#diag` abre com cinco toques na versão
  instalada (`#up_resumo`) dentro de 3 s por toque. Cuidado ao "limpar" essa área: o teste
  `tests/test_sistema_enxuto.py` roda o bloco de toques no Node e falha se o gesto quebrar.

## 2.5.2 — página pública de nova senha (versionCode 59)
- `site_url` da Supabase agora é `https://cass10h.github.io/bot-musica-android/redefinir.html`
  (era `http://localhost:3000`). `uri_allow_list`: essa página, `https://cass10h.github.io/bot-musica-android/**`,
  `http://localhost:3000` e `http://127.0.0.1:8000`. Sem isso o botão do e-mail de
  recuperação abre uma página local inexistente — o app até aceita o link colado, mas o
  botão em si não levava a lugar nenhum.
- A página vive no branch `gh-pages` do repositório (só `index.html` e `redefinir.html`,
  sem build). GitHub publica branch `gh-pages` automaticamente em repo público — não
  precisa da API de Pages (o PAT atual não tem escopo `pages`). Editar = commit nesse
  branch.
- `redefinir.html` lê `#access_token=…&type=recovery` do fragmento e faz `PUT
  /auth/v1/user` direto na Supabase (só a publishable key, que já é pública). Estados:
  formulário, "senha alterada", "link inválido" (traduz `otp_expired`/`access_denied`).
- **Template de e-mail está travado no plano free**: `PATCH /config/auth` devolve 400
  `entitlement_required` ("Email template modification is not available for free tier
  projects using the default email provider"). Ou seja: nada de `{{ .Token }}` (código de
  6 dígitos) e nada de assunto em português enquanto não houver SMTP próprio ou plano pago.
  O caminho do código de 6 dígitos continua no app, pronto para quando o template permitir.
- Detalhe da Management API: o `GET /config/auth` logo após um `PATCH` pode devolver o
  valor antigo; confirme com uma segunda leitura antes de achar que falhou.
- Config aplicada com o Access Token `sbp_…` (escopo de conta) — depois de usar, revogar em
  supabase.com/dashboard/account/tokens.
- Fluxo final: e-mail → botão → página do VYBE → senha nova. Quem preferir, cola o link no
  app (Android e PC já leem o fragmento desde a 2.5.1).
- Build: APK 47.671.818 bytes, sha256 `2b1947d8…a49a`, release `v2.5.2` publicada.

### Base de design para handoff
- `VYBE-design-2.5.2.zip` (265 KB, 13 arquivos) em `/workspace/public/APKs/`: painel.html,
  css/painel.css, js/painel.js, chat/overlays, icons + `README-DESIGN.md` com tokens,
  contrato de ids, regras de acessibilidade e o que não pode mudar. Copiar o `README` como
  contexto inicial quando outra IA/designer for mexer na interface.
- `painel.html` abre sozinho (só tela de login vazia) — bom para iterar em cor/tipografia
  sem backend.

## 2.5.1 — recuperação de senha fora do localhost (versionCode 58)
- Sintoma: o botão "Redefinir senha" do e-mail abria `http://localhost:3000` e dava erro.
  Causa: a Supabase monta o link com a **Site URL** do projeto (Authentication → URL
  Configuration), que está no padrão `http://localhost:3000`, e manda a sessão no
  fragmento (`#access_token=…&type=recovery`), não num `?token=…` do `/auth/v1/verify`.
- O app só sabia ler `token`/`token_hash` da *query*, então o link colado devolvia
  "Cole o link do e-mail ou o código". Agora `conta_supabase.sessao_do_link()` (PC) e
  `TikMusicAuth.sessaoDoLink()` (Android) leem o fragmento **e** a query, e quando há
  `access_token` com `type=recovery` a troca vai direto no `PUT /auth/v1/user` com esse
  Bearer — sem passar pelo `/auth/v1/verify`. Os dois lados precisam mudar juntos: o
  painel usa a ponte nativa no Android e a rota `/api/conta/redefinir` no PC.
- 401/403 no `PUT` agora viram "O link de recuperação expirou ou já foi usado" (antes caía
  no erro genérico 502).
- Texto do cartão `#rec_passo2` explica que o botão pode cair numa página local e que o
  código de 6 dígitos (quando o template do e-mail o inclui) resolve sem copiar link.
- Conserto definitivo do botão é no painel da Supabase: Site URL real + `{{ .Token }}` no
  template "Reset Password". Precisa do Access Token `sbp_…` (Management API); sem ele o
  dashboard é o caminho.
- `tests/test_recuperacao_senha.py` cobre link `http://localhost:3000/#access_token=…`,
  token de sessão vencido, `type` diferente de `recovery` e ausência de `/verify`.
- Build: APK 47.671.808 bytes, sha256 `76f6ef37…ace5`, release `v2.5.1` publicada.

## 2.5.0 — redesign do painel (versionCode 57)
- A folha de estilo ganhou um bloco final `2.5 — redesign` em `css/painel.css` que
  **sobrescreve** os blocos anteriores (mesma cascata de antes: base, 2.0, 2.1, agora 2.5).
  Ao mexer em aparência, edite o bloco 2.5; mudanças no topo do arquivo podem ser anuladas.
- Tokens novos: `--edge` (borda hairline), `--acgrad` (gradiente do acento), `--sh1/--sh2`,
  `--kick` (cor dos rótulos pequenos; no tema claro vira verde escuro `#0f7a3a` porque o
  acento puro sobre branco não passa contraste), `--r-lg`, `--nav`/`--mini` (62px).
- `body.tem-player` é ligado em `renderPlayer()`: sem ele o rodapé reservava o espaço do
  mini player mesmo sem música. `main` e `#toasts` usam `body:not(.tem-player)` para
  fechar o espaço quando não há player. Se criar outra área fixa no rodapé, siga o padrão.
- Menu inferior: indicador de 3px no topo do item ativo e `aria-current="page"` aplicado
  em `navigateTab()` (antes só existia a classe `.on`).
- `#search-hint` voltou ao HTML (três cartões de dica) e o `buscar()` já o esconde no
  primeiro resultado — sem a marcação, o `?.` do JS não fazia nada.
- Estados vazios dentro de prateleira (`.rail .empty`, `.grid .empty`) viraram cartão
  compacto com ícone à esquerda; o `.empty` de tela inteira continua centralizado.
- `.link-btn` e `button.danger` agora são pílulas com borda: todos os "Atualizar/Verificar/
  Mostrar tudo" do app têm o mesmo formato.
- Tema claro: chip ativo (`.search-filter.on`, `.seg button.on`…) precisava de `!important`
  porque o bloco do tema claro força `background:rgba(0,0,0,.07)!important` nos inativos.
  `color-scheme:light` foi declarado para os controles nativos (select, scrollbar).
- `tests/test_design_25.py` cobre: tokens presentes, rodapé condicionado ao player,
  `aria-current`, `#search-hint` presente, toda referência `$('#id')` do JS com id no HTML.
- Build local: APK 47.671.815 bytes, sha256 `e39e0f43…5a42`, versionCode 57. Publicado em
  `/workspace/public/APKs` (`VYBE-2.5.0.apk`, `.sha256` e `versoes.json` com 21 versões) e
  servido em `https://work-2-…/APKs/VYBE-2.5.0.apk` (servidor `python3 -m http.server 12001`
  em `/workspace/public`).
- Publicada como `v2.5.0` (release id 461797704) com PAT fine-grained do usuário; asset
  `VYBE-2.5.0.apk` 47.671.815 bytes, sha256 `e39e0f43…5a42` (conferido contra o asset
  publicado). `releases/latest/download/versoes.json` responde `2.5.0` com 21 versões.
- Setup de build deste ambiente: `apt-get update` + `apt-get install -y unzip
  openjdk-21-jdk-headless` (sem `unzip`, o `gradlew` morre em `./gradlew: 16: unzip: not
  found`).

## 2.4.1 — Sistema e Arquivos separados (versionCode 56)
- Menu Mais: **Arquivos e backup** (`#tab-arq`) separou Armazenamento, `#backup-card` e
  `#escuta-card`; Sistema (`#tab-sis`) ficou com Atualizações, Meus dados, `#sis-aparelhos`
  e `#sis-sobre`.
- A lista de contas (`#admin-card`, endpoint `GET /api/admin/usuarios`) saiu do app: sobrou
  só `#convites-card` na Administração. O endpoint continua no `bot.py` e é coberto por
  `tests/test_aparelhos_23.py`; se um dia remove-lo, tire esses testes junto.
- Diagnóstico abre com cinco toques na versão instalada (3 s entre toques).
- Publicada como `v2.4.1` em 28/11/2026 com PAT fine-grained do usuário (o `GITHUB_TOKEN`
  do ambiente não cria releases). Asset `VYBE-2.4.1.apk` 47.655.423 bytes, sha256
  `ed7bff37…e07d`; o canal `releases/latest/download/versoes.json` já responde `2.4.1`.

## Publicação no GitHub Releases
- Repositório: `CASS10H/bot-musica-android`; tag `v<versao>`, assets `VYBE-<versao>.apk`,
  `.apk.sha256` (só o hash + quebra de linha) e `versoes.json` na release mais nova.
- O token precisa da permissão **fine-grained `Contents: Read and write`**. Sem ela a API
  responde `403 Resource not accessible by personal access token`, mesmo o usuário sendo
  admin do repositório (a permissão do token é independente do papel na organização).
- Em 28/11/2026 o `GITHUB_TOKEN` do ambiente é um token de GitHub App (`ghu_…`): lê o
  repositório e aparece como admin, mas `POST /releases` e `gh release create` respondem
  `403 Resource not accessible by integration`. O `OH_GIT_CREDENTIAL_ACCESS_TOKEN_GITHUB`
  (JWT `eyJ…`) não autentica na API (`401 Bad credentials`). Sem PAT fine-grained com
  Contents: Read and write a release não sobe — o APK e o `versoes.json` ficam prontos em
  `/workspace/public/APKs` e a publicação para no upload.
- `ferramentas/publicar.py` exige que a versão publicada seja a **mais nova** da pasta
  (`montar_manifesto` aborta caso contrário). Para publicar versões antigas, crie a release e
  envie APK + sha256 direto na API (`POST /repos/:repo/releases` e
  `POST https://uploads.github.com/repos/:repo/releases/:id/assets?name=...`) e deixe o
  `--enviar` do script só para a versão final, que grava o manifesto completo.
- Depois de publicar, confira o `assets[].digest` (`sha256:...`) contra o `sha256` do
  manifesto e baixe `https://github.com/CASS10H/bot-musica-android/releases/latest/download/versoes.json`
  — é essa URL que `atualizacoes.py` consulta.

## Supabase: seções 3 e 4 automatizadas
- `ferramentas/supabase_admin.py` (Access Token `sbp_…` em `SUPABASE_ACCESS_TOKEN`):
  `verificar` (funções publicadas + `supabase/verificacoes.sql`), `aplicar`
  (`supabase/admin_politicas.sql` via `POST /v1/projects/{ref}/database/query`),
  `admin --email` (role admin em `raw_app_meta_data`), `deploy --funcao` (npx supabase) e
  `tudo --email` (os quatro em ordem). Não grava token em disco.
- A publishable key do app **não** serve para isso: a raiz da REST responde
  `Secret API key required` e a Management API responde 401. Só o Access Token da conta
  executa DDL e deploy.
- Tabelas confirmadas no projeto (probe anônimo em `/rest/v1/<tabela>?limit=1`): `profiles`,
  `playlists`, `playlist_tracks`, `favorites`, `play_history`, `devices`, `user_settings`,
  `convites`. Não existem `historico`, `history`, `plays` nem `tracks`.

## Estado do Supabase verificado em 28/11
- Tabelas reais (OpenAPI com secret key): `profiles`, `playlists`, `playlist_tracks`,
  `favorites`, `play_history`, `devices`, `user_settings`, `convites`. RPCs:
  `eh_admin`, `resgatar_convite`, `liberar_convite`, `rls_auto_enable`.
- RLS ligada em todas: com a publishable key e sem JWT de usuário, todas devolvem 0 linhas
  (mesmo havendo 11 perfis, 8 playlists, 296 faixas, 530 escutas, 21 aparelhos).
- `delete-account` **não publicada**: `POST /functions/v1/delete-account` → 404 `NOT_FOUND`.
- A **secret key** (`sb_secret_…`) não serve para DDL nem deploy: `api.supabase.com` com ela
  responde 401. Só o Access Token (`sbp_…`) abre Management API/CLI.

## Design 2.6 implementado (2.6.0, code 60)
- O pacote `VYBE-design-2.6-etapas-01-a-09.zip` muda **só** `css/painel.css` (978 → 1491
  linhas, variáveis `--v26-*`, `--v26-content:1080px`). `painel.html`, `js/painel.js`,
  `chat.html`, `overlay*.html` e `manifest.webmanifest` do pacote são idênticos aos do app.
- Ajustes de implementação no fim do CSS (bloco `/* 2.6.1 … */`): atalhos da Início com
  nome em 2 linhas, capa 44px e sem botão de play em telas ≤520px (antes o título aparecia
  como "Lo…"); `#tab-bib .playlist-heading` alinhado ao topo para o "+" não flutuar sobre a
  descrição.
- Conferência visual: `/tmp/preview.html` + `?tab=`, `?pos=fim|N`, `?tema=claro`, `?w=`, `?h=`,
  `?live=1`, `?diag=1`, `?diag=full`, `?sel=seletor1,seletor2` (roda dentro do iframe 390x844).
  Servidor demo: `/tmp/demo_server.py` com `BOT_DATA_DIR=/tmp/vybe-demo` e `Cache-Control: no-store`.
- Build: `sudo apt-get install -y openjdk-21-jdk-headless unzip`, `uv python install 3.11`,
  `VYBE_BUILD_PYTHON=$(uv python find 3.11) ./gradlew assembleRelease`; APK em
  `app/build/outputs/apk/release/VYBE-release.apk`.
- `audio_providers.py` já está sem verificação de origem (docstring, `_normalize` e `download`).

## Correções de interface 2.6.2 (code 62)
- Armadilha de especificidade: `.tabs` fica **dentro de `<main>`**, então
  `main button:not([class])` (0,2,1) vence `.tabs button` (0,1,1) e injeta padding/raio de
  chip nos itens da barra — os rótulos só cabiam porque `min-width:auto` impedia o
  encolhimento; ao liberar `min-width:0` eles passaram a truncar. Correção definitiva:
  `#app main .tabs>button{…}` no fim do `css/painel.css`.
- Recursos `:not()` somam especificidade: ao estilizar botões dentro de `main`, prefira
  `#app …` em vez de `.classe …` quando o alvo também casar com `main button:not([class])`.
- `.auth` virou contêiner de rolagem (`height:100dvh; overflow-y:auto`) com
  `.auth .card{margin:auto 0}`: centraliza quando cabe e rola sem cortar o topo quando o
  teclado abre (`justify-content:center` cortaria).
- Verificação: `/tmp/preview.html` ganhou `?modo=`, `?fill=`, `?erro=1`, `?mini=1`, `?ov=id`,
  `?player=1`. Ao copiar mudanças para `/tmp/vybe-demo`, use `cp js/painel.js /tmp/vybe-demo/js/`
  — copiar sem o subdiretório deixava o preview rodando JS antigo.

## Canal de atualização (lição da 2.6.2)
- O app lê `https://github.com/CASS10H/bot-musica-android/releases/latest/download/versoes.json`.
  Esse atalho resolve pela **release mais recente**: se ela não tiver o asset
  `versoes.json`, todas as versões antigas recebem 404 e mostram "Não foi possível
  consultar o servidor de atualizações".
- Portanto toda release precisa dos três assets: `VYBE-<versao>.apk`,
  `VYBE-<versao>.apk.sha256` (só o hash + quebra de linha, formato do `sha256sum -c`)
  e `versoes.json` atualizado.
- Fluxo correto (não montar release na mão):
  `GITHUB_TOKEN=… /workspace/tools/py311/bin/python ferramentas/publicar.py --notas "…" --enviar`
  — ele regenera o manifesto a partir dos APKs em `/workspace/public/APKs` e envia os anexos.
- Verificação rápida: `curl -sIL …/releases/latest/download/versoes.json` (200) e
  `atualizacoes.estado()` com um `versao.json` falso apontando a versão anterior.

## Aparência: temas e esquema claro (2.6.3)
- `html[data-tema]` define só as **cores de superfície** de cada combinação; tudo que é
  ajuste de modo claro (inputs, botões sem classe, barra de abas, `.mc:hover`) usa
  `html[data-claro="1"]`. Antes eram 78 regras presas a `data-tema="claro"`.
- Quem liga o esquema claro é `TEMAS_CLAROS` em `js/painel.js` → `aplicarAparencia()`
  grava `data-claro="1"`/`"0"`. **Tema claro novo exige entrada nos três lugares**:
  lista `APARENCIA.tema`, `TEMAS_CLAROS` e o `<optgroup>` do `#ap_tema` em `painel.html`.
- Cores de destaque ficam em `PALETTES` (js) + opções do `#palette-select` (html).

## Social 2.8.0: área social reformulada (code 67)
- **Três painéis novos/reescritos**: `#tab-social` (cabeçalho + `.soc-nav` com
  `data-social="feed|pessoas|alta|minhas"` e as seções `#social-feed`,
  `#social-pessoas`, `#social-alta`, `#social-minhas`), `#tab-perfil` (herói com
  stats e ações + Publicações/Playlists públicas/Atividade musical) e `#tab-perfiledit`
  (Informações pessoais, Privacidade, Compartilhamento musical).
- **Navegação**: `perfiledit` está em `TAB_IDS` e em `PRIMARY_TAB` (volta para o
  Social). `navigateTab('social')` chama `socAbrirSocial()` — é o único ponto de
  entrada, então histórico/hash e toque na barra se comportam igual.
- **Configurações** não edita mais o perfil social; só um cartão-atalho
  (`#cfg-abrir-perfil`) com avatar/nome/@ que abre o perfil.
- **Estado do formulário** de privacidade/compartilhamento fica em `SOC.form`
  (`js/social.js`), não em checkbox escondido — a regra de acessibilidade do repo
  (`test_todo_campo_tem_rotulo`) recusa campo sem rótulo.
- **CSS**: bloco `4.0 — Social 2.8` no fim de `css/painel.css`; o bloco 2.7.0 foi
  removido inteiro. Acento `--soc-ac:#2fe3c4` escopado nos painéis sociais (variante
  `html[data-claro="1"]`) e herdado por `#tab-plsocial` via `--ac`.
- **Cuidado com nomes de classe**: `.top` já é o cabeçalho fixo do app. Usar `.top`
  num elemento do painel herda altura e borda dele (aconteceu no ranking; virou
  `.soc-rank-num.alto`).
- **Harness/CDP**: `painel-foto.html` = cópia de `audit/painel.html` com
  `<script src="stubs.js">` injetado antes do `<meta name="viewport">`; `stubs.js`
  devolve as formas reais de `/api/social/*` (inclusive POSTs e `POST /api/social/eu`,
  que guarda o corpo em `window.__HARNESS.eu` para o fluxo de salvar funcionar).
  Auditoria de layout: `/workspace/tools/py311/bin/python .agent_tmp/social_audit.py`
  (7 telas × 7 resoluções; falha se houver rolagem horizontal, elemento fora da tela,
  conteúdo atrás do mini player/barra ou rótulo cortado no menu).

## Onde editar o design (cascata CSS) — importante
- O design efetivo é o **editorial**, definido nos blocos `12.0`–`14.0` de `css/painel.css`
  (Início em lista com o 1º atalho grande, abas em sublinhado, mixes em lista, player em
  folha, configurações com fio). É esse design que `test_redesign_213` cobra.
- As camadas de **grade `vybe-3.css`, `3-2` … `3-6` foram aposentadas** (sobrescreviam o
  editorial com `!important`). Não volte a carregá-las — há teste que impede. Os arquivos
  continuam no repositório apenas por histórico.
- Ordem de carregamento hoje: `painel.css` → `vybe-3-7.css` (autenticação) →
  `vybe-3-8.css` (movimento/foco) → `vybe-4.css` (ajustes finais) → `vybe-3-compat.css`
  (rede de segurança para WebView antiga).
- A **última regra com a mesma especificidade vence**. **Para mudar a aparência, escreva no
  fim de `css/vybe-4.css`**; use seletor com especificidade igual ou maior (ex.:
  `#tab-fila .home-tile`, não `.home-tile`); `!important` só se não houver seletor melhor.
- `vybe-3-compat.css` fica por último de propósito: só age em WebView antiga
  (`@supports not (background: color-mix(...))`) e não interfere nos aparelhos atuais.
- As melhorias recentes ficam em `vybe-4.css`: `4.1` atalho da Início com o play na
  mesma linha e estados vazios em cartão horizontal; `4.2` **Downloads em seções planas
  com fio** (sem cartão); `4.3` **identidade** — `--acgrad` vira gradiente real (antes era
  chapado, `ac2 == ac`), tipografia com `text-wrap:balance`/números tabulares e mais
  respiro entre os blocos; `4.4` **fonte Inter empacotada**; `4.5` **Player em coluna
  centrada** em telas largas.
- **Fonte de identidade**: Inter variável em `assets/bot-musica/fonts/inter-variable.woff2`
  (licença OFL em `fonts/LICENSE.txt`), aplicada por `@font-face` e `--f` no bloco `4.4`.
  O painel é servido por HTTP, então o backend expõe `GET /fonts/{nome}` (só minúsculas);
  ao adicionar outra fonte, registre a rota e o `@font-face`.
- **Camada VYBE 4.0 PULSO**: `css/vybe-4-0.css` é carregada por último (depois de
  `vybe-3-compat.css`) e marca `data-vybe="4"` no `<html>`. É uma camada de
  sobreposição: enquanto não cobrir todas as telas, o que falta continua com as
  folhas antigas (migração não destrutiva). Tokens: jade `--ac:#2BD98A`, `--acgrad`,
  escala `--sp-*`, `--dur-*`/`--ease`, `--r-*`. Corrige a colisão `.g`: no painel é
  "crescer" (`flex:1`), mas `vybe-3-7.css` (chat) define `.g` como "presente" (fundo
  verde) — a camada restaura o utilitário.
- **Versão**: `version.json` na raiz é a fonte única (Gradle e PC leem o mesmo arquivo);
  está em `4.0.0` / `code 78`.
- No **celular**, os assets são copiados do APK para `filesDir/bot-musica` no
  `BotService.onCreate` (`copyAssets`). Editar o fonte **não** muda o app instalado:
  é preciso **recompilar o APK e reinstalar** (o serviço recopia os assets ao iniciar).
- No **PC/servidor local**, o backend serve a cópia em `BOT_DATA_DIR/bot-musica`, não o
  fonte em `app/src/main/assets`. Depois de editar o CSS/HTML, copie para a pasta de dados
  (ex.: `cp -r app/src/main/assets/bot-musica/* /tmp/vybe-demo/`) e recarregue.

## Design 1.8.4 + camada de adaptação (4.1.0+)
- `painel.html` carrega `css/design-1-8-4.css` (visual oficial) e, logo depois,
  `css/vybe-1-8-4-adapt.css` (telas/funções que o 1.8.4 não tinha: Social, Perfil,
  Arquivos, Sistema, Downloads, Playlist, Importar).
- As camadas antigas (`painel.css`, `vybe-3*`, `vybe-4*`) ficam no disco para
  rollback, mas fora do HTML. Os testes `tests/test_design_40.py` e
  `tests/test_redesign_213.py` travam a ordem base → adaptação e a ausência das antigas.
- A adaptação é gerada a partir de `painel.css` mantendo só seletores com classe nova
  (classes que o 1.8.4 não conhece), com media queries preservadas — regra de tela
  estreita fora de `@media` vaza para o desktop (foi o caso do rótulo "Publicar").
- `:root` da adaptação mapeia tokens antigos (`--txt`, `--dim`, `--acc`, `--ease`).
- O 1.8.4 não usa `color-mix`, então `vybe-3-compat.css` não é mais necessário.
- Testes: `pip install -r app/src/main/python/requirements.txt` e
  `cd app/src/main/python && python3 -m unittest discover -s tests`.

## Perfil na nuvem: `profiles.handle` e o erro 23502 (4.2.0)
- `profiles.handle` é NOT NULL **sem valor padrão**; os outros NOT NULL têm default.
  Qualquer INSERT/upsert que mande só `id` + `display_name` morre em 23502.
- Único caminho de criação: `social.garantir_perfil(token, uid, nome)`. Chamado no
  login (`/api/auth/supabase`), no sync (`/api/supabase/sync`), em `GET /api/social/eu`
  e no início de `social.atualizar_perfil`. Nunca recalcula o @ de quem já tem perfil.
- O @ vem de `social.handle_base` (nome normalizado ou `user` + 6 do UUID) e
  `social.handle_livre` (base, base_2, base_3…); é determinístico, nunca sorteado.
- No banco, `supabase/social/06-perfil-obrigatorio.sql` fecha o buraco: trigger
  `perfil_handle_ausente` (BEFORE INSERT preenche o @), `handle_new_user()` criando o
  perfil completo no cadastro e backfill de contas sem perfil.
- Não volte a usar `POST profiles?on_conflict=id` com payload parcial: era a origem
  do 23502 que derrubava o sync.

## 2.16 — tela de acesso: entrar e criar conta separados (4.3.0)
- O cartão de login tinha os dois formulários empilhados. Agora `#login .card` carrega
  `data-authmode="entrar|criar"` e cada bloco é marcado com `only-entrar`/`only-criar`;
  o CSS da camada de adaptação esconde o bloco do outro modo. Botões também: `#bentrar`
  é `only-entrar`, `#bcriar` e `#rec_abrir` idem/`only-criar`. Para um campo novo, marque
  a classe — não escreva `display:none` inline.
- Login aceita **nome de usuário ou e-mail** num só campo (`#l_nome`). `ehEmail()` decide:
  com `@` vai ao `grant_type=password` do Auth; sem `@` vai ao
  `POST /functions/v1/login-with-handle`, que resolve `profiles.handle` → e-mail e deixa
  o Auth validar a senha (a função nunca compara senha nem devolve e-mail).
- Contrato da função: `{"handle": "...", "password": "..."}` (não `senha`). O corpo
  devolvido em 200 é o da rota `token?grant_type=password` do Auth (access/refresh/user).
- Deploy da função: `npx supabase functions deploy login-with-handle --no-verify-jwt
  --project-ref fpqzxqkgkpkbykfceihb --yes` (com `SUPABASE_ACCESS_TOKEN`). Sem Docker
  o CLI sobe o `index.ts` direto, sem bundling.
- **Normalização do @**: "Cássio Teste" é `cassio_teste`. A mesma regra
  (`public.normalizar_handle`) existe em `social.normalizar_handle` (Python),
  `TikMusicAuth.normalizarHandle` (Kotlin) e nas duas funções Deno. Cadastro aceita
  acento/espaço e o servidor normaliza; login normaliza o que foi digitado, então
  "CÁSSIO TESTE", "Cássio Teste" e "cassio_teste" chegam à mesma conta.
- `bot.py`: `/api/registrar` e `/api/entrar` também normalizam (PC/servidor local).
- Senhas: `#l_senha2` (confirmar) só no cadastro e o olho (`data-olho`) troca
  `type` entre `password`/`text`. Enter em `#l_senha`/`#l_senha2` envia o botão do modo
  visível. "Esqueci minha senha" pré-preenche com o que estiver em `#l_nome` quando for
  e-mail.
- Testes: `tests/test_acesso_216.py` (marcação do HTML, JS, Kotlin, função Deno e login
  local sem acento).
- Ao testar convite pela API de management: `convites.criado_por` é NOT NULL (use o id
  de um perfil real) e o código precisa de 6 a 20 caracteres `[A-Z0-9-]`. Apague a conta
  de teste com `delete from auth.users where email='...'` (o perfil cai em cascata).
- Ajustes de layout da mesma leva: capa do cartão do trilho em `width:100%` +
  `aspect-ratio:1` (`.rail .mc .cv`, `.grid .mc .cv`) para o botão de play não sair do
  quadrado, e `.search-hint .sh-item` em grade `20px 1fr` com fio entre os itens.

## 1.0 — numeração reiniciada (code 81)
- `version.json` passou a `{"versao":"1.0","code":81}`: a versão comercial é 1.0, mas o
  `code` continua a série antiga (80 → 81) porque é ele que o atualizador compara
  (`atualizacoes._maior`). Nunca reaproveite um `code` já publicado.
- `ferramentas/publicar.py` aceita versão de dois números (`VYBE-1.0.apk`).
- Os releases e tags antigos (v1.7.6, v1.8.4-design, v2.14.0, v2.15.0, v2.16.0) foram
  apagados; o único release é `v1.0`, com `VYBE-1.0.apk`, `.sha256`, `versoes.json` e
  `VYBE-1.0-fonte.zip` (`git archive` do HEAD).
- O `main` do GitHub estava com um histórico antigo e desconectado ("Primeiro upload do
  bot de música"). Foi substituído pelo histórico local com
  `git push --force-with-lease=main:<sha> origin master:main`; nada existia só lá
  (o `gh-pages` é independente e só tem a página de redefinir senha).
- CI (`.github/workflows/build-apk.yml`): `android-actions/setup-android@v3` quebra nas
  imagens novas (`sdkmanager: Failed to find package 'tools'`). O passo agora usa o SDK
  do runner (`ANDROID_SDK_ROOT`) e instala só `platforms;android-35` +
  `build-tools;35.0.0`. Como `.chaves/` não vai para o repositório, o build do CI roda
  com `VYBE_ALLOW_DEBUG_SIGN=1` (o APK de release publicado é assinado localmente).

## 1.0.1 — barra inferior adaptativa (versionCode 82)
- Sintoma: em parte dos aparelhos (típico de navegação por 3 botões) a barra
  inferior ficava com um vão grande acima da barra nativa do Android.
- Causa: espaço da área segura contado duas vezes. O `MainActivity` já reserva
  status bar/barra de navegação/recorte com `setDecorFitsSystemWindows(false)` +
  `setPadding` no container do WebView, mas o CSS somava
  `env(safe-area-inset-bottom)` por cima (`.tabs`, `main`, mini player, toasts).
  O WebView informa esse recorte mesmo quando a view já está deslocada — daí só
  alguns aparelhos (WebView/fabricante que reporta a área) e só com 3 botões
  (inset de 48dp; gestos fica em ~24dp e passa quase despercebido).
- Regra única: `--inset-t/-b/-l/-r` são a única fonte. Valem 0 no APK (o nativo
  desconta) e viram `env()` só no navegador, via `ajustarInsets()` do painel.js
  (que zera as variáveis quando `TikMusicAuth`/`VybeApp`/`VybePlayer` existem).
  Nenhuma folha carregada pode usar `env(safe-area-inset-*)` direto —
  `tests/test_insets_nav.py` falha se alguém reintroduzir.
- `.tabs` usa `height:calc(var(--nav) + var(--inset-b))` + `padding-bottom:var(--inset-b)`
  (border-box): o inset entra uma vez, como respiro interno que só existe fora do APK.
- Nativo: a união de insets inclui `tappableElement()` além de `systemBars()`,
  `displayCutout()` e `ime()` — cobre fabricante que só informa a barra de 3 botões nesse tipo.
- Medido com Chromium + `Emulation.setSafeAreaInsetsOverride` (inset 24/48/72px,
  320→800px de largura): antes a barra ficava 58+inset com inset de espaço morto;
  depois 58 de barra e 0 de espaço morto, botões sempre dentro.
- Assinatura: `.chaves/` foi perdida no reset do ambiente e o release 1.0 saiu
  assinado com a chave de **debug** efêmera do sandbox (CN=Android Debug). Foi
  gerada uma chave fixa do projeto (`.chaves/vybe-release.jks`, CN=VYBE,
  sha256 68ae52…) e ela precisa de backup fora do repositório. Consequência: a
  1.0.1 não instala por cima da 1.0 — uma desinstalação é necessária; daqui em
  diante as versões instalam por cima umas das outras.

### Publicação 1.0.1 (30/11/2026)
- Commit `f6a9318` no `main`; release `v1.0.1` com tag no mesmo commit.
- Assets: `VYBE-1.0.1.apk` (48.229.613 B, sha256 `b1602409…1f30fb`),
  `VYBE-1.0.1.apk.sha256`, `versoes.json` (1.0/81 + 1.0.1/82) e `VYBE-1.0.1-fonte.zip`.
- Manifesto conferido pela URL real: instalado 81 recebe 1.0.1; instalado 82 não recebe nada.

### Pacote de fontes: fora dos releases (30/11/2026)
- Decisão do dono do projeto: os releases levam **só** `VYBE-<versao>.apk`,
  `VYBE-<versao>.apk.sha256` e `versoes.json`. Nada de código-fonte anexado.
- Os três `VYBE-*-fonte.zip` (1.0, 1.0.1 e 1.0.2) foram apagados dos assets; as URLs
  antigas respondem 404.
- `ferramentas/empacotar_fonte.py` continua no repositório para entrega pontual
  (backup, auditoria, handoff), mas o zip não vai para o GitHub Releases.
- Isso não esconde o código: o repositório é **público** e qualquer um clona. Proteção
  de verdade exige repositório privado — e aí o canal de atualização quebra, porque
  `releases/latest/download/versoes.json` de repositório privado responde 404 sem
  token, e o app baixa sem autenticação. O caminho seria um repositório público só
  com os assets de release e `REPO_RELEASES` em `atualizacoes.py` apontando para ele
  (mudança que exige versão nova do app).
- `ferramentas/empacotar_fonte.py --versao X --ref <tag|HEAD> --saida ...` **descarta os `*.md`**
  (README, ALTERACOES, ETAPA-*, AGENTS, docs/, supabase/LEIA-ME.md).
- As anotações continuam no repositório; se um dia virarem ruído lá também, mover
  para `docs/` antes de apagar, porque `bot.py` cita `supabase/LEIA-ME.md` numa mensagem.
- Os pacotes de v1.0 e v1.0.1 já foram regravados sem as anotações (170/171 arquivos).

## Release 1.0.2 — motor de recomendações v2
- Objetivo: sugestões menos repetidas e mais amplas, sem API paga, mantendo o modo
  offline. Documento com pesos, endpoints e números: `docs/recomendador-1.0.2.md`.
- Migração 4 (`migracoes._passo_4`, `VERSAO = 4`): `faixas_meta`, `artistas_meta`,
  `preferencias_reco`, `artistas_banidos`, `impressoes_reco`, `resolucoes_catalogo`.
  Metadados de catálogo não têm `uid`; o resto é por conta e entra em LGPD/backup.
- API nova: `GET/PUT /api/recomendacoes/preferencias`, `POST /api/recomendacoes/feedback`,
  `GET /api/radio` reescrito (local → top tracks → relacionados → gênero → ranking),
  `/api/recomendacoes` e `/api/descobertas` aceitam `modo`.
- Autoplay automático (sem escolha do usuário): `AUTOPLAY_FOLGA = 3`; `Sessao._encher_autoplay()`
  mantém a fila com folga e mistura ranking da biblioteca + uma descoberta a cada três
  faixas quando dá para tocar de fora. Sem rede/streaming, só biblioteca — nunca silêncio.
- Painel: card `#reco-card` em Configurações (modo, diversidade, descobertas, banidos,
  recomeçar), cold start (`#reco-cold`) e botões
  "mais como isto"/"não mostrar" nos cards. CSS novo em `css/vybe-1-8-4-adapt.css`
  (`.reco-chip`, `.reco-chips`, `.reco-check`, `.reco-banidos`).
- Avaliador: `ferramentas/avaliar_recomendador.py` (holdout + backtest + relatório
  Markdown). Rode antes/depois de mexer em pesos; `tests.test_avaliar_recomendador`
  garante que o arnês continua funcionando.
- Dependência de teste: usar `uv venv /workspace/.venv --python 3.11` +
  `uv pip install -r app/src/main/python/requirements.txt` (o sandbox perde o
  `pip install` global entre mensagens, mas `/workspace` persiste).

### Publicação 1.0.2 (30/11/2026)
- Commit `eb4eedd` no `main` (fast-forward de `436f60e`); release `v1.0.2`
  (id 465859035) com a tag apontando para `eb4eedd`.
- Assets finais: `VYBE-1.0.2.apk` (48.314.466 B, sha256 `3beba46f…5514be`),
  `VYBE-1.0.2.apk.sha256` e `versoes.json` (1.0/81 + 1.0.1/82 + 1.0.2/83). O
  `VYBE-1.0.2-fonte.zip` chegou a ser anexado e foi removido no mesmo dia (ver
  "Pacote de fontes: fora dos releases").
- Assinatura conferida contra o APK publicado da 1.0.1 (mesmo certificado,
  `68ae52…e5676c`), então a 1.0.2 instala por cima da 1.0.1.
- Canal conferido com o código do app (`atualizacoes.estado()` + `versao.json`
  falso): instalado 1.0.1/82 recebe 1.0.2; instalado 1.0.2/83 não recebe nada.
- `GITHUB_TOKEN` da sessão não escreve nada (`x-oauth-scopes` vazio): 403 tanto no
  `git push` quanto em `POST /releases`. Um PAT *fine-grained* resolve, mas precisa
  de **Contents: Read and write** no repositório — só leitura dá
  `403 Resource not accessible by personal access token`.

## 1.0.3 — rádio automática e canal novo (versionCode 84)
- Pedido do dono: "tira esses botões, eu queria que acontecesse automático, não manual".
  A seção "Rádio rápida" do Início saiu inteira (`#reco-radio-shelf`, `#reco-chips`),
  junto com `renderRecoChips()`, `tocarRadioDe()` e o ramo `data-recoradio`. A rádio
  agora só acontece pelo autoplay: toca uma faixa e `_encher_autoplay` mantém a fila.
  `tests/test_reco_ui.py::test_radio_e_automatica_sem_botoes` falha se os botões voltarem.
- Os chips de cold start e de artistas banidos continuam (usam a classe `.reco-chip`).
- Canal de atualização mudou de repositório: `atualizacoes.REPO_RELEASES =
  "CASS10H/Vybe-project"` (público, só assets de release). Motivo: separar código de
  distribuição — assim o repositório do código pode virar privado sem derrubar o app.
- `ferramentas/privar_repos.py`: `PROTEGIDOS = {"Vybe-project"}` (era o repo antigo).
- `ferramentas/publicar.py` ganhou `--repo` e agora corrige o corpo da release quando
  ela já existe (antes só gravava as notas na criação).
- Ponte para as instalações antigas: a 1.0.3 também foi publicada em
  `CASS10H/bot-musica-android` (v1.0.3). Quem está na 1.0/1.0.1/1.0.2 lê o manifesto
  antigo, vê a 1.0.3 e migra; daí em diante consulta o repositório novo.
- Os APKs 1.0, 1.0.1 e 1.0.2 foram copiados para `Vybe-project` para o manifesto novo
  ser autossuficiente (todas as URLs apontam para lá).
- Conferido com o código do app: instalada 1.0.2 → nova 1.0.3 (Vybe-project);
  instalada 1.0.3 → nada; canal antigo: 1.0.1 e 1.0.2 → 1.0.3.
- Build: 48.314.478 B, sha256 `a4979202…dadd490b`, assinatura `68ae52…e5676c`
  (mesma das anteriores, instala por cima).

## 1.0.3 — publicação (03/12/2026)
- Releases `v1.0.3` nos dois repositórios; no novo, também `v1.0`, `v1.0.1`, `v1.0.2`.
- `versoes.json` do canal novo lista 1.0/81, 1.0.1/82, 1.0.2/83 e 1.0.3/84.

## 1.0.4 — fluxo de adicionar música (03/12/2026)
- **Causa do bug "adicionar à playlist tocava a música"**: o sprite não tinha
  `#i-list-plus`; `ic('list-plus')` saía vazio, então o botão de adicionar à playlist
  era invisível e o usuário acabava tocando a linha do card. O símbolo foi criado em
  `painel.html` (ao lado de `#i-list`). Não usar `ic()` com nome inexistente: confira
  o sprite.
- Modo "adicionar à playlist" (`openPlaylistAddMode`): `plAddMode = true` e
  `plAddVids` guarda os vids que já estão na playlist (`GET /api/playlists/{id}/tracks`).
  `cardLib` troca para `cardLibPlaylist`: só o botão `data-pladd` (sem fila, rádio ou
  "não gostei") e o card inteiro adiciona (`role="button"`, Enter/Espaço). Quem já está
  aparece com `.naplaylist`, chip "na playlist" e botão desligado.
- `adicionarNaPlaylist(faixa, botao)` é a única porta de entrada (linha do card, botão
  `data-pladd` e busca na internet); avisa "já está na playlist" quando o backend
  devolve `ja_existe`.
- **Enfileirar nunca interrompe**: o "+" das recomendações (`data-recadd`) chamava
  `/api/tocar`, que insere no topo da fila e corta a música atual. Agora usa `/api/add`.
  Regra: `api('/api/tocar')` só em intenção explícita de tocar agora (clique no card,
  faixa baixada, faixa da playlist).
- Botão fixo `#bpl_add_musicas` ("Adicionar músicas") no cabeçalho da playlist: antes o
  atalho só existia no menu ⋮ e no estado vazio, então quem já tinha músicas não achava
  como acrescentar mais. Sai da aba por `resetPlaylistAddMode()` (chamado no `navigateTab`).
- `tests/test_fluxo_adicionar.py` cobre esses contratos (sem rede) e conta as chamadas
  de `/api/tocar` para impedir regressão.

### 1.0.4 — estado da publicação (03/12/2026)
- Suíte: 652 testes OK. APK release `VYBE-release.apk` (48.312.966 B) com
  `versionCode 85` / `versionName 1.0.4`, cópia em `/workspace/public/APKs/VYBE-1.0.4.apk`
  (sha256 `af2b5164…7af371`) e `versoes.json` já com 1.0.4/85.
- **Publicada em 03/12/2026**: release `v1.0.4` (id 467518882) em `CASS10H/Vybe-project`
  com `VYBE-1.0.4.apk` (48.312.966 B, sha256 `af2b5164…7af371`), `.sha256` e
  `versoes.json` (1.0 a 1.0.4); tag `v1.0.4` também em `CASS10H/bot-musica-android`
  (commit `2bff48f`). Conferido: `releases/latest/download/versoes.json` devolve 1.0.4/85
  e a URL do APK responde 200 com 48.312.966 B.
- **PAT guardado na máquina** (pedido do usuário, 07/12/2026): fine-grained, dono
  `CASS10H`, com *Contents: read and write* em `CASS10H/Vybe-project` e
  `CASS10H/vybe-project2.9` (o antigo `bot-musica-android` foi renomeado; a URL antiga
  redireciona). Fica em `~/.vybe-gh-token` (modo 600, fora do repositório e fora de
  `/workspace/public`), nunca em `version.json`, `.git/config`, `/tmp/download` nem em
  qualquer pasta servida. Uso:
  `PAT=$(cat ~/.vybe-gh-token) GITHUB_TOKEN="$PAT" python3 ferramentas/publicar.py …` e,
  para o push, `git -c http.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$PAT" | base64 -w0)" push origin main`.
  Se o arquivo não existir (ambiente novo), pedir o PAT de novo; não versionar.
- O `GITHUB_TOKEN` da sessão não tem escrita (403 em `POST /releases` e em `git push`);
  publicar exige PAT fine-grained com *Contents: read and write*:
  `GITHUB_TOKEN=<pat> python3 ferramentas/publicar.py --repo CASS10H/Vybe-project --versao 1.0.4 --code 85 --enviar --notas ...`
  e `git -c http.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$PAT" | base64 -w0)" push origin main v1.0.4`
  (assim o token não fica no `.git/config`).
- O `/workspace/.venv` fica com o interpretador base quebrado entre sessões
  (`uv` apagado); nesse caso `python3 -m pip install httpx` no Python do sistema resolve
  para rodar `publicar.py`.
- Canal antigo `CASS10H/bot-musica-android` não recebe a 1.0.4: a ponte da 1.0.3 já migra
  quem estava em 1.0/1.0.1/1.0.2 para o canal novo.

## 1.0.6 — próxima faixa pré-carregada (07/12/2026)

Pedido: "não tem como deixar a próxima música pré-carregada para não ter delay na hora de
pular?". São duas camadas independentes; a soma é o pulo sem espera.

### Camada A — servidor aquece a próxima
- `Sessao.aquecer_proxima()`: no início de cada faixa (`loop_player`), resolve a URL da
  faixa que está em `fila[0]` em segundo plano (`bg(garantir_arquivo(vid))`), então o
  `/audio/` dela não roda yt-dlp quando chegar a vez. Pula quando: modo offline, sem
  streaming, fila vazia, faixa já resolvida (`mime_resolvido`), faixa baixada
  (`arquivo_baixado_app`) ou já em aquecimento (`_AQUECENDO`, set global).
- `Sessao.proximo_resumo(baixados)`: `{id, titulo, artista, duracao, mime, baixada}`,
  publicado como `proximo` no `/api/estado`. `vids_baixados()` passou a ser calculado uma
  vez por `estado()` e repassado para `disponibilidade(baixados)`.
- `enfileirar()` já aquecia na entrada da fila (1.0.5); o aquecimento no início da faixa
  cobre o autoplay (fila vazia → faixa resolvida na hora).

### Camada B — player pré-carrega na timeline
- `FaixaProxima` (`Player.kt`) + `PlayerHub.proxima` / `PlayerHub.idPreCarregado`.
  A ponte JS ganhou `VybePlayer.proxima(json)`; `painel.js` manda `S.proximo` a cada
  `sincronizarAudio()` (só quando muda). `Backend.sincronizarAgora()` também atualiza
  `PlayerHub.proxima` a partir do estado (caso da tela apagada).
- `Tocador.anexarProxima()`: `addMediaItem` da próxima (índice 1) quando a atual passa de
  60% (`PlaybackService.preCarregar`), limpando o que já tocou e a próxima antiga no mesmo
  bloco. Não pré-carrega faixa baixada (local já começa na hora) nem sem `mime` conhecido
  (o tipo escolhe o MediaSource).
- `Tocador.tocar()` ganhou dois atalhos: (a) `id == idPreCarregado` → `seekToNextMediaItem()`
  sem abrir stream (pulo instantâneo); (b) `id == idCarregado && seqCarregado < 0` →
  o ExoPlayer já avançou sozinho, só registra o `seq` novo (sem recarregar, senão o buffer
  pronto ia embora).
- `PlaybackService.onMediaItemTransition` (reason `AUTO`): o player andou sozinho para a
  pré-carregada → `idCarregado`/`seqCarregado = -1` e `Backend.terminou(anterior)`, senão o
  servidor só descobriria o fim pelo prazo de `_aguardar_fim`. Com playlist, `STATE_ENDED`
  não dispara.
- `VybePlayer.seekToNext/Previous*`: respeitam `comandoDoPainel` (sem isso, um pulo pedido
  pelo servidor voltava para o painel e pedia outro pulo).
- `Tocador.carregar()` usa `setMediaItems(listOf(item))` e zera `idPreCarregado`.

### Custo e limites
- ~1 `resolver()` extra por faixa (camada A) e um stream a mais só nos últimos 40% da faixa
  (camada B). Faixa baixada fica fora das duas.
- Se a fila mudar no meio (adicionar no topo, aleatório), o item pré-carregado é trocado no
  próximo `anexarProxima`; se o servidor apontar outra faixa, o caminho normal recarrega.

### Verificação
- Suíte: **678 testes OK**; novos em `tests/test_precarga_102.py` (aquecimento, `proximo`
  no estado, contratos do Kotlin/painel). `test_design_40`/`test_redesign_213` → 1.0.6/87.
- `version.json` → 1.0.6 / 87. APK: 48.348.074 B, sha256
  `3c521407f7d4bf1b19ce182f86e37e1cac82502c5565846dfb10e96fe3b9d239`, cópia em
  `/workspace/public/APKs/VYBE-1.0.6.apk` + `.sha256`.
- Teste em aparelho pendente: o ganho real (pulo e troca no fim) só se confirma com o app
  rodando; a suíte cobre contratos, não o ExoPlayer.

### Publicação (07/12/2026)
- Releases em `CASS10H/Vybe-project`: `v1.0.6` (id 471708399) e, junto, a `v1.0.5`
  (id 471708291) que só existia no link temporário — sem ela o `versoes.json` apontaria
  para uma URL morta. Cada uma com `VYBE-<versao>.apk`, `.sha256` e `versoes.json`.
- `versoes.json` publicado: `atual` 1.0.6, 7 versões (1.0 a 1.0.6), codes 81→87.
  Conferido: `releases/latest/download/versoes.json` devolve 1.0.6/87 e
  `releases/download/v1.0.6/VYBE-1.0.6.apk` responde 200 com 48.348.074 B e sha256
  `3c521407…b9d239`.
- Código: `main` (804b1d8) e as tags `v1.0.5` (676b7f4) e `v1.0.6` (c3328f4) enviadas para
  o repo de código, que hoje se chama `CASS10H/vybe-project2.9` (a URL antiga
  `bot-musica-android` redireciona; `git push` avisa "This repository moved").
- Ordem que funcionou para publicar duas versões: tirar o APK mais novo da pasta
  (`publicar.py` exige que a versão enviada seja a última da pasta), publicar a anterior,
  devolver o APK e publicar a atual.

## 1.0.5 — atraso ao tocar, fila travada e tela de carregamento (07/12/2026)

Sintoma relatado: a música demorava a começar e, quando o player era interrompido
(queda de rede, tela apagada, stream recusado), o app ficava mudo até trocar de faixa.

### Atraso ao tocar (3 causas somadas)
1. **Refresh de 3 s**: `POST /api/tocar` só põe a faixa no topo da fila; quem descobre a
   troca é o `refresh()` periódico do painel. Agora existe `tocarAgora(id)` em
   `js/painel.js`, que espera `S.seq` mudar (até 4 s, em passos de 250 ms) e é usado nos
   três pontos de "tocar agora" (card, download e faixa da playlist).
2. **Sonda de tipo bloqueante**: `Tocador.mimeDoStream()` fazia `GET /audio/{id}` com
   `Range: bytes=0-0` antes de cada música; o servidor resolvia a faixa de novo no
   yt-dlp (1–3 s). Agora `Sessao.estado()` devolve `atual.mime` (de `_urls[vid][3]`,
   preenchido por `_resolver_sync`/`_mime_do_info`), o painel manda no `tocar(...)` e o
   Kotlin carrega direto. A sonda continua como reserva, com cache por id em `mimes`.
3. **Retentativas espaçadas**: `recuperar()` esperava `2500 ms × tentativa`; agora
   `1200 ms × tentativa`.

### Fila travada até trocar de faixa
`loop_player()` esperava `evt_fim` sem prazo. Se o player morresse, ninguém avisava e
`tocando` ficava `true` para sempre — o `seq` não mudava e o painel não recarregava nada.
- `Sessao._aguardar_fim()` (fatias de 10 s) desiste quando: a posição passou do fim
  (terminou sem aviso), o player nunca abriu o stream (45 s), o player tocou e parou de
  mandar posição (90 s) ou o prazo `duração × 1.6 + 90 s` estourou. Pausa não conta.
  Nesses casos a faixa volta para o topo uma vez (`_retry`) e, se repetir, vai para
  `nao_tocadas` com motivo — a fila nunca fica parada.
- `POST /api/falhou {seq, motivo}`: o player nativo avisa quando desiste da faixa
  (6 tentativas) e o servidor segue a fila na hora.
- `PlaybackService`: `vigiarTravamento()` (BUFFERING > 15 s, posição congelada > 20 s com
  `isPlaying`), `pulsar()` (posição a cada 5 s em `/api/posicao`, para o servidor saber
  que a fila anda mesmo com a tela apagada), `erroPendente` (erro durante pausa é
  retomado no play) e `acompanharFaixa()` (zera contadores quando o `seq` muda).
- `VybePlayer.retomar()`: em `STATE_IDLE`/`STATE_ENDED` (estado depois de erro) faz
  `prepare()` + `Backend.sincronizar()`, senão `play()` não fazia nada.
- `/audio/{vid}`: stream cortado no meio agora remove o link de `_urls`, então a próxima
  tentativa resolve de novo em vez de repetir o CDN que falhou.

### Tela de carregamento
`MainActivity` monta `montarSplash()` (logo, "VYBE", barra indeterminada, "Carregando…")
e `iniciarServidorEEntrar()` só chama `web.loadUrl()` quando `/health` responde (sonda de
300 ms, até 60 s). `onReceivedError` da moldura principal mantém a tela de carregamento e
tenta de novo (`MAX_TENTATIVAS`); depois disso aparece "Tentar de novo". O Toast
"Iniciando o VYBE…" saiu. `values/styles.xml` + `values-v31/styles.xml` (`TemaVybe`):
fundo preto desde o primeiro frame e, no Android 12+, splash do sistema com o ícone do app
(`windowSplashScreenAnimatedIcon`), sem piscar preto na abertura.

### Verificação
- Suíte: **664 testes OK** (`cd app/src/main/python && python -m unittest tests.test_*`).
  Novos: `tests/test_reproducao_101.py` (espera com prazo, mime no estado, `/api/falhou`,
  contratos de `painel.js` e do Kotlin). `test_fluxo_adicionar.py` passou a contar
  `tocarAgora(` em vez de `api('/api/tocar'`.
- `version.json` → 1.0.5 / 86. Build:
  `JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64 ANDROID_HOME=/workspace/android-sdk VYBE_BUILD_PYTHON=$(uv python find 3.11) /workspace/tools/gradle-8.11.1/bin/gradle assembleRelease --no-daemon`
  → `app/build/outputs/apk/release/VYBE-release.apk` (48.348.069 B,
  sha256 `d868067a…722aed`, `versionCode 86`), cópia em
  `/workspace/public/APKs/VYBE-1.0.5.apk` + `.sha256`.
- Ambiente novo (sem JDK): `sudo apt-get install -y openjdk-21-jdk-headless unzip` e
  `uv python install 3.11`; o `.venv` de `/workspace` continua apontando para o Python do
  `uv` (3.11.18) e serve de `VYBE_BUILD_PYTHON`. Testes rodam no Python do sistema com
  `pip install fastapi uvicorn httpx yt-dlp==2026.10.26 TikTokLive==6.6.5 pyee==11.1.0 app/vendor/protobuf3-to-dict`.

## Redesenho da tela de reprodução e da Home (1.0.7)

Camada visual nova, isolada: `assets/bot-musica/css/vybe-redesign.css` (entra **depois** de
`design-1-8-4.css` e `vybe-1-8-4-adapt.css`). Nada do CSS base foi reescrito; o novo arquivo
só veste as classes que já existiam (`vfp-*`, `home-*`, `rail/mc`, `.tabs`, `.top`,
`.vybe-mini-player`). Para mexer no visual, edite só esse arquivo.

- Tokens próprios: `--vy-bg:#050706`, `--vy-glow`, `--vy-cover-r`. Tema claro tem bloco
  `html[data-claro="1"]`; `data-anim="desligada"` e `prefers-reduced-motion` desligam animação.
- Player: fundo em degradê verde (o `--c1/--c2` da capa saiu do fundo — deixava o topo
  marrom), capa quadrada `min(100%, 42vh, 380px)` com raio 22 e halo verde atrás
  (`.vfp-stage:before`), título `clamp(19px,5.6vw,26px)` com coração à direita, barra fina
  de 6 px, 5 controles (aleatório/anterior/play/próxima/repetir) e as ações em pílula
  (`Baixar | Fila de reprodução`, separadas por `.vfp-sep`).
- Home: cabeçalho `.top` com avatar de marca, nome, `#con` e engrenagem; `#tab-fila:before`
  é o brilho verde do topo; atalhos em `.home-grid` 2 colunas (`52px` de capa, play 22 px);
  prateleiras com barra verde antes do `h2` (`#tab-fila .rec-head h2:before`).
- Mini player ganhou barra de progresso (`#vmp-bar`, largura copiada de `#pbar` em
  `progresso()`); o toque continua abrindo o player completo.

### Aleatório e repetir (servidor)
- `POST /api/modos {shuffle?, repeat_track?, repeat_playlist?}`: o painel manda só o campo
  tocado; a resposta devolve os três modos. Fora de playlist não existe sequência para
  repetir, então o modo fica em `Sessao.repeat_playlist` + `_ciclo`.
- `Sessao._ciclo`: cada faixa que começa é anotada; no fim da fila, `Sessao.repor_fila(item)`
  (extraído de `loop_player` para poder testar) decide o que volta:
  `repeat_track` → a mesma faixa na frente; playlist aberta → a cópia de
  `playlist_repeat_tracks`; senão, `repeat_playlist` → recomeça a rodada de `_ciclo`.
- `pintarModosPlayer(s)` pinta os dois botões a partir do estado (não do clique), então o
  que vale é sempre o que o servidor confirmou.

### Conferir o visual sem aparelho
O painel é mobile-first; no navegador do desktop ele abre em 2 colunas. Para ver como fica
no celular, sirva um HTML de teste **na mesma origem** do painel (iframe só é acessível
por JS se a origem for a mesma) com dois iframes (412×915 e 360×640), proxe `/api/*` para a
porta do servidor e clique no `#vybe-mini-player` por script para abrir o player. Foi assim
que o player e a Home foram validados nesta versão (medidas de `getBoundingClientRect` no
`figcaption` ajudam a achar o que estoura).

### Verificação
- Suíte: **699 testes OK** (`cd app/src/main/python && python3 -m unittest discover -s tests -p "test_*.py"`).
  Novo: `tests/test_redesign_107.py` (ordem do CSS, markup do player/cabeçalho, ligação dos
  botões com `/api/modos`, `repor_fila` e o endpoint com `Sessao` de verdade).
- `version.json` → 1.0.7 / 88. Build:
  `VYBE_BUILD_PYTHON=/workspace/.venv/bin/python ./gradlew assembleRelease --no-daemon`
  → `app/build/outputs/apk/release/VYBE-release.apk` (48.361.944 B,
  sha256 `1d88075b…5f278c`, `versionCode 88`), cópia em `/workspace/public/APKs/VYBE-1.0.7.apk`
  (+ `.sha256`). Os pins de versão em `tests/test_design_40.py` e `tests/test_redesign_213.py`
  acompanham o `version.json`.

### Publicação da 1.0.7 (07/12/2026)
- Release `v1.0.7` em `CASS10H/Vybe-project` com `VYBE-1.0.7.apk`, `.sha256` e `versoes.json`
  (`ferramentas/publicar.py --repo CASS10H/Vybe-project --versao 1.0.7 --code 88 --enviar`,
  PAT de `~/.vybe-gh-token`). Conferido: `releases/latest/download/versoes.json` devolve
  `atual: 1.0.7` e o APK responde 200 com 48.361.944 B.
- Código na `main` do repositório de código (commit `ac09994`) e tag `v1.0.7` também lá.
- A versão chegou a ser numerada 1.1.0 no meio do caminho; o usuário pediu **1.0.7**, então
  nome de teste, comentário do CSS e pins voltaram para 1.0.7 (code 88 continua).
- `/workspace/public/index.html` foi reescrito para a 1.0.7 (link da release + espelho +
  sha256 + notas). Atenção: o servidor da porta 12001 que responde hoje é de um container
  antigo (serve um `VYBE-1.0.6.apk` próprio e não vê `/workspace/public`), então a página
  pública continua na 1.0.6 até alguém liberar a porta e subir
  `cd /workspace/public && python3 -m http.server 12001 --bind 0.0.0.0`.

## Atualização obrigatória (1.0.8, code 89)
Implementa o plano de `.agents_tmp/PLAN.md`: o manifesto pode exigir um `code` mínimo e
o app bloqueia até a versão instalada atender. Docs: `docs/VYBE-ATUALIZACAO-OBRIGATORIA.md`
(regras e publicação) e `docs/VYBE-ATUALIZACAO-TESTES.md` (matriz de testes).

- **Manifesto** (`versoes.json`): campos de topo `minima` (int > 0, menor `code` aceito) e
  `mensagem` (texto puro ≤ 300 caracteres). Manifesto antigo continua válido (`minima=0`).
  `ferramentas/publicar.py` ganhou `--minima-code` e `--mensagem-obrigatoria`; sem as flags
  ele **mantém** o que já estava no manifesto anterior (`--minima-code 0` desliga o bloqueio).
  O script recusa `minima` maior que o `code` publicado.
- **Servidor** (`atualizacoes.py`): `_limpar_minima()`/`_limpar_mensagem()` sanitizam;
  `estado()` devolve `obrigatoria`, `minima` e `mensagem` além do contrato antigo.
  `obrigatoria = minima > 0 and atual.code < minima and nova and nova.code >= minima`.
  Manifesto fora do ar → `ok: false, obrigatoria: false` (nunca trava offline).
- **UI**: `#update-obrigatoria` fora do `#app` (cobre login e app), `role="alertdialog"`,
  sem botão de fechar; `Esc` e o voltar não fecham. `#app`/`#login` recebem `inert` +
  `aria-hidden`, foco preso e devolvido. Mensagem sempre por `textContent`. CSS no
  `css/vybe-redesign.css` (seção "atualização obrigatória"); `painel.css` não é carregado.
- **JS** (`js/painel.js`): `mostrarAtualizacaoObrigatoria`, `esconderAtualizacaoObrigatoria`,
  `verificarAtualizacaoObrigatoria` (flag `uoVerificando`), `uoBaixar`/`uoAcompanhar`/
  `uoInstalar`/`uoAbrirLink`/`uoCancelar`/`uoErro`. Verificação no boot (fim de `iniciar()`),
  em `visibilitychange` (máx. a cada 10 min) e a cada 6 h. Android instala pela ponte
  (`window.VybeApp.instalar`); PC mostra "Abrir link do APK".
- **Testes**: `tests/test_atualizacoes.py` (+12 casos de `ObrigatoriaTests`),
  `tests/test_publicar_manifesto.py` (novo, 7), `tests/test_atualizacao_obrigatoria_js.py`
  (novo, roda o bloco do `painel.js` no Node com DOM falso + checagens de HTML/CSS).
  Suíte: **728 testes OK**.
- `version.json` → 1.0.8 / 89. Build:
  `VYBE_BUILD_PYTHON=/workspace/.venv/bin/python ./gradlew assembleRelease --no-daemon`
  → 48.378.324 B, sha256 `1acfcf92…ced8500b`, cópia em `/workspace/public/APKs/VYBE-1.0.8.apk`
  (+ `.sha256`). Pins de versão em `tests/test_design_40.py` e `tests/test_redesign_213.py`
  acompanham o `version.json`.
- **Publicação**: a release 1.0.8 sai **sem** bloquear ninguém (`minima` ausente/0). Para
  forçar, rodar de novo o `publicar.py` com `--minima-code 89 --mensagem-obrigatoria "..."`;
  isso regrava e reenvia o `versoes.json` do canal.
  Publicada em 07/12/2026 (release id `471754386`, commit `cbce0d6` na `main`, tag `v1.0.8`).
  Conferido: `releases/latest/download/versoes.json` devolve `atual: 1.0.8`, `minima: 0` e o
  APK responde 200 com 48.378.324 B. `/workspace/public/index.html` atualizado para a 1.0.8.

## Tags de perfil: gestão pelo admin (1.0.9, code 90)
O admin reclamou que só existia a tag "membro" e que não tinha controle nenhum.
Agora o catálogo `public.member_tags` é editável pelo app. Doc:
`docs/VYBE-TAGS-ADMIN.md`.

- **Sem migração nova**: `supabase/social/02-relacoes.sql` já cria `member_tags`
  `(codigo, rotulo, descricao, ordem, concedivel)` com as 6 tags de fábrica e
  `03-politicas.sql` já dá `select` para conta autenticada e `all` para `eh_admin()`.
  `user_tags.tag` tem FK com `on delete cascade` — por isso apagar tag em uso é recusado
  no servidor (409), senão o vínculo de todo mundo sumiria calado.
- **`social.py`**: `TAGS_CONHECIDAS` deixou de ser a lista de tags e virou só o *estilo*
  das tags de fábrica (símbolo/classe); o catálogo real vem de `catalogo_tags(token)`
  (cache de 2 min, invalidado a cada escrita, cai para as de fábrica se a nuvem falhar).
  Novos: `cor_da_tag` (cor estável por hash do código), `_tag(codigo, catalogo)`,
  `salvar_tag`, `apagar_tag`, `uso_das_tags`, `usuarios_com_tags`. `_tags_por_usuario`
  agora devolve **dicts** prontos (codigo/rotulo/simbolo/classe/cor/ordem) ordenados por
  `(ordem, codigo)`; `_perfil` só repassa. Formato externo do perfil não mudou.
- **Rotas** (`bot.py`): `_somente_admin(req, acao)` centraliza o 403; `GET /api/admin/tags`
  (catálogo + `usuarios` por tag), `PUT/DELETE /api/admin/tags/{codigo}`,
  `GET /api/admin/tags/usuarios?busca=`, `POST /api/admin/tags` (conceder, agora valida
  contra o catálogo e respeita `concedivel`), `DELETE /api/admin/tags/{tag}/{handle}`.
  `GET /api/social/tags` devolve o catálogo da nuvem quando há token.
- **UI**: novo `<details id="sis-tags">` na aba Sistema (aparece só para admin, controlado
  por `carregarTagsAdmin()`; `ligarTagsAdmin()` roda uma vez, com guarda `tagsLigadas`).
  Lista com pílula + `codigo · N pessoas` + descrição, lápis/lixeira (apagar em dois
  toques), formulário com código travado na edição e busca de pessoas com pílulas
  `aria-pressed` que concedem/retiram.
- **CSS**: `.tg` nunca teve estilo no painel (`painel.css` não é carregado!) — as pílulas
  saíam como texto solto. Agora `.tg` (e `.t-membro/.t-beta/.t-fundador/.t-verificado/
  .t-staff/.t-custom/.t-outra`) estão no `css/vybe-redesign.css`, junto de `.tag-item`,
  `.tags-form`, `.tag-toggle`. Tag criada usa `style="--tg-cor:…"` (ver `socTag` em
  `js/social.js`).
- **Testes**: `tests/test_tags_admin.py` (26, Supabase falso com RLS) e
  `tests/test_tags_js.py` (8, bloco do `painel.js` no Node + HTML/CSS/rotas). Suíte:
  **762 testes OK**. `tests/test_sistema_enxuto.py` passou a esperar `sis-tags` na ordem
  dos grupos e a checar que ele começa oculto; `#tags-busca` usa `aria-label`.
- `version.json` → 1.0.9 / 90 (pins em `test_design_40.py` e `test_redesign_213.py`).
- **Publicação 1.0.9**: release id `471774239`, commit `82a033f` na `main`, tag `v1.0.9`.
  APK 48.412.200 B, sha256 `56c7ac48…157532bc`, espelho em `/workspace/public/APKs/VYBE-1.0.9.apk`.
  Manifesto publicado com `minima: 89` (quem está abaixo de 89 continua bloqueado; quem está
  na 89 vê o aviso normal). Conferido: `releases/latest/download/versoes.json` devolve
  `atual: 1.0.9` e o APK responde 200. `/workspace/public/index.html` atualizado.
  **Push**: o `origin` aponta para o nome antigo `CASS10H/bot-musica-android`, que recusa
  push (403). O caminho que funciona é
  `git push "https://$(cat ~/.vybe-gh-token)@github.com/CASS10H/vybe-project2.9.git" main --tags`.
  Os tokens `$GITHUB_TOKEN`/`$OH_GIT_CREDENTIAL_ACCESS_TOKEN_GITHUB` desta sessão voltaram
  "Bad credentials"; o `~/.vybe-gh-token` tem admin no repo e é o que publica.

## 1.0.10 — link de recuperação de senha em `token_hash` (code 91)
- Sintoma: quem colava no app o link do e-mail (`…/auth/v1/verify?token=…&type=recovery`)
  recebia "O link de recuperação expirou ou já foi usado" mesmo com o link novo.
- Causa: `redefinir` escolhia o campo pelo **formato** do token
  (`6 dígitos → token`, qualquer outra coisa → `token_hash`) e mandava o token do link
  em `token_hash`. A Supabase compara `token_hash` com o SHA-256 do token, então recusava.
  O teste antigo não pegava porque a Supabase falsa aceitava `token_hash or token`.
- Correção: `_verificar_recuperacao` (PC) e `verificarRecuperacao` (Kotlin) tentam
  `token` e, se não vier sessão, `token_hash`; o código de 6 dígitos continua só em
  `token`. `SupabaseFalsa` ficou **estrita** (campo errado = 401) e ganhou
  `test_redefinir_manda_o_token_do_link_no_campo_token` (regressão) e
  `test_redefinir_com_link_que_usa_token_hash`. Suíte: **764 testes OK**.
- O botão do e-mail continua caindo em `http://localhost:3000` (Site URL do projeto):
  o conserto definitivo segue sendo no painel da Supabase — Site URL real, Redirect URLs
  e `{{ .Token }}` no template "Reset Password". O app aceita link, `token_hash` e código.
- **Publicação 1.0.10**: release id `471787598`, commit `3de3e1f`, tag `v1.0.10`,
  APK 48.412.202 B, sha256 `a9dfd88b…7af78b1c`, `minima: 89` mantido.

## 1.1.0 — link do e-mail abre o app na tela de nova senha (code 92)
- Causa do "a página do esqueci a senha não funciona": a **Site URL** da Supabase aponta
  para `https://cass10h.github.io` e não existia site nenhum ali — o botão do e-mail dava
  o 404 do GitHub Pages.
- Página publicada no branch **`gh-pages`** de `CASS10H/Vybe-project` (arquivos
  `index.html`, `.well-known/assetlinks.json`, `README.md`): lê `#access_token`/`token`/
  `error`, mostra "Abrir no VYBE" (`vybe://recuperacao?link=…`) e o link para copiar.
  Falta o dono ligar em **Settings → Pages → Deploy from a branch → gh-pages / (root)**
  (o token do robô não tem `pages: write` nem `workflow`; a API devolve 403).
  URL final: `https://cass10h.github.io/Vybe-project/` — é ela que vai na Site URL e nas
  Redirect URLs da Supabase.
- App: `AndroidManifest` ganhou intent-filter `https://cass10h.github.io/Vybe-project/`
  (sem `autoVerify`, então o Android mostra a escolha) e `vybe://recuperacao`;
  `MainActivity.linkRecuperacao` + `runPendingRecuperacaoLink` entregam o link ao painel;
  `window.vybeRecuperacao(link)` (painel.js) abre o passo 2 já preenchido.
  Teste novo: `tests/test_link_recuperacao_app.py` (7 casos). Suíte: **771 testes OK**.
- `cass10h.github.io` (repo do site raiz) foi criado e ficou vazio: o token não tem
  permissão de conteúdo nele (403) nem de apagar o repositório.
- **Publicação 1.1.0**: release id `471796027`, APK 48.412.478 B,
  sha256 `eb7f46f7…c03d48a6`, `minima: 89`.

## Build 1.1.1
- `app/build.gradle`: `python.exclude 'tests/**'` e `'**/__pycache__/**'` — a suíte ia dentro
  do `assets/chaquopy/app.imy` (670 KB → 309 KB, APK ~360 KB menor).
- Testes que fixavam a versão (`test_design_40`, `test_redesign_213`) agora checam o formato
  de `version.json`, não o número: cada publicação quebrava a suíte.
- `test_tags_admin.py` usava aspas iguais dentro de f-string (só vale no 3.12+); o app roda
  3.11. Conferir sintaxe com o Python de build, não com o 3.13 do sistema.
- `ferramentas/publicar.py`: `REPO` padrão agora é `CASS10H/Vybe-project` (o repo que o app
  consulta); antes o padrão era o repo de código e a release ficava invisível.

## 1.1.1 publicado (release no ar)
- `origin` agora é `CASS10H/vybe-project2.9` (o antigo `bot-musica-android` não existe mais para o token).
- `git push` com PAT: o helper do sistema sobrescreve a credencial; usar
  `git -c credential.helper= -c credential.helper='!f() { echo username=x-access-token; echo "password=$TOKEN"; }; f' push origin main`.
- Release v1.1.1 em `CASS10H/Vybe-project` com APK + `.sha256` + `versoes.json`; manifesto
  `releases/latest/download/versoes.json` confirma atual 1.1.1 / code 93.

# VYBE — Player Refresh 1.0

## Objetivo

Aplicar ao player móvel do VYBE uma hierarquia visual inspirada em players de streaming atuais, mantendo a identidade própria do produto e preservando o motor de reprodução.

## Alterações visuais

- Mini player flutuante com capa quadrada, título/artista legíveis, progresso e acessos diretos a play/pause e fila.
- Player expandido com fundo atmosférico baseado nas cores da capa, arte em proporção 1:1, metadados maiores, favorito e controles em ordem de uso.
- Botão principal circular e claramente destacado; estados de shuffle e repetição ganham indicação visual.
- Barra inferior agrupa download e fila sem competir com os controles centrais.
- Bandeja da fila ganha melhor hierarquia, espaçamento e alvos de toque.
- Ajustes responsivos para aparelhos baixos/estreitos, desktop e preferência por movimento reduzido.

## Compatibilidade

Não foram alterados IDs, endpoints, estado de reprodução, eventos, sincronização, mídia nativa, favoritos, download, fila ou configurações do player. A camada é CSS e é carregada por último no `painel.html`.

## Recursos adicionados na atualização 1.1.1

- Paleta dinâmica: reutiliza a extração de cor da capa já existente, com fallback determinístico quando a imagem não permite leitura.
- Equalizador: reutiliza a ponte nativa `VybePlayer.equalizador` e os presets disponibilizados pelo Android; não cria um equalizador paralelo.
- Temas: preserva os temas, paletas e presets já configuráveis em Aparência.
- Letras: consulta LRCLIB por título, artista e duração; prioriza `syncedLyrics` e usa `plainLyrics` quando não há sincronização. A tela informa ausência de correspondência ou falha de rede e oferece nova tentativa.
- Visualizador: adiciona barras animadas que acompanham os estados tocar/pausar e respeitam a preferência por movimento reduzido. Nesta versão, é um visualizador animado de interface, não uma leitura FFT do sinal de áudio.
- Gestos: deslizar para a esquerda/direita sobre a capa avança/volta faixa; deslizar para baixo minimiza o player. Os botões tradicionais permanecem disponíveis.

## Compatibilidade e limites

Não foram alterados endpoints de reprodução, estado da fila, sincronização, mídia nativa, favoritos, downloads ou comandos de shuffle/repetição. Letras dependem de conexão com a internet e de uma correspondência no LRCLIB. O equalizador depende dos efeitos de áudio que o aparelho Android disponibiliza.

## Validação

- `node --check` no JavaScript principal.
- 47 testes direcionados passaram (incluindo 26 subtestes).
- A suíte mais ampla encontrou uma falha preexistente em `test_downloads_config_211.py::GanchosTests::test_chevron_verdadeiro_na_lista` (espera pelo menos 7 chevrons; HTML atual contém 6), além de exceder o limite de execução numa execução completa.
- Compilação APK e inspeção visual em aparelho ainda precisam ser executadas no ambiente Android.

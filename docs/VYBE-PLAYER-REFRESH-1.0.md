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

A interface de letras sincronizadas não foi incluída nesta etapa: o projeto não possui atualmente um provedor de letras nem dados de letras por faixa. Evita-se exibir um controle de letras sem funcionalidade real.

## Validação

- Testes estruturais do HTML/CSS do player.
- `node --check` no JavaScript principal.
- Suíte de testes Python do projeto.
- Compilação APK e inspeção visual no Android precisam ser executadas no ambiente de build/dispositivo.

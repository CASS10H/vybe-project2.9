# VYBE — acabamento visual sutil

## Objetivo

Refinar as telas existentes com referências gerais de aplicativos modernos de música: foco nas capas e nos conteúdos, fundo escuro discreto, superfícies cinza, verde reservado às ações principais e navegação inferior simples. Não reproduz logos, ícones exclusivos ou a interface exata de outro serviço.

## Alterações

- Cabeçalhos das páginas Search, Biblioteca, Offline, Social e Mais ficam mais compactos e sem grandes cartões decorativos.
- Home recebe destaque mais baixo e simples; a capa real da seleção aparece em tamanho controlado quando existe faixa escolhida.
- O estado sem recomendação não deixa uma coluna vazia no destaque. `renderHomeInteligente()` alterna a classe `has-featured-cover` conforme a presença de faixa.
- Modos da recomendação viram chips compactos; mecanismo e callbacks não mudam.
- Filtros de Busca ficam em chips, com descrições secundárias recolhidas para reduzir ruído visual.
- Biblioteca usa um seletor horizontal simples.
- Downloads e Social usam superfícies discretas e controles mais compactos.
- Mais usa uma lista com divisórias em vez de blocos grandes.
- Mini-player e player expandido perdem brilhos e sombras excessivas.
- Barra inferior fica plana e ocupa a largura disponível.
- Respeita as variáveis de tema existentes e inclui adaptação para telas estreitas e `prefers-reduced-motion`.

## Arquivos modificados

- `app/src/main/assets/bot-musica/css/vybe-refined.css` (novo)
- `app/src/main/assets/bot-musica/painel.html` (carregamento da nova folha ao final da cascata)
- `app/src/main/assets/bot-musica/js/painel.js` (classe de apresentação do destaque com/sem capa)
- `app/src/main/python/tests/test_home_player_2026.py` (regressões de apresentação)

## Preservação funcional

Nenhum endpoint, identificador de botão, rota, estado do player, fila, recomendador, autoplay, persistência ou integração Supabase foi alterado. A nova classe de Home serve apenas para ajustar a disposição visual quando existe uma capa real.

## Validação executada

- 92 testes direcionados: OK.
- `node --check` nos scripts `painel.js` e `social.js`: OK.
- CSS novo analisado com TinyCSS2: sem erros de sintaxe.
- 8 folhas CSS referenciadas pelo HTML: todas presentes.
- Build APK não executado nesta etapa.

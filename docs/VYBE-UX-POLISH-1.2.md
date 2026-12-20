# VYBE — Polimento visual e organização da Coleção

## Objetivo

Melhorar a legibilidade e reduzir a quantidade de elementos simultâneos nas telas, sem alterar o backend, os dados da conta, o player nativo ou as rotas existentes.

## Alterações

- Tipografia e controles aumentados, com ênfase em textos auxiliares, ações e navegação em telas móveis.
- Enquadramento centralizado e consistente para capas, miniaturas, avatares e fotografias.
- Coleção com cabeçalho compacto, ações de busca/criação/importação e navegação principal mais clara.
- Filtros menos usados recolhidos em “Filtros adicionais”.
- Mixes por estilo removidos da visualização permanente: aparecem somente depois de abrir a criação de playlist e tocar em “Ou criar automaticamente por estilo”.
- Atalho de Configurações mantido no canto superior direito; a entrada duplicada foi removida de “Mais”, que agora usa um ícone de reticências.
- Pesquisa na coleção usa o filtro existente da biblioteca e o endpoint já disponível.

## Compatibilidade preservada

IDs, endpoints, dados das playlists, filtros, ações de criação, importação, navegação, integrações sociais e player nativo foram preservados. Os estilos automáticos continuam sendo criados apenas após uma ação explícita do usuário.

## Validação

`node --check` foi executado no `painel.js`. Os testes estruturais de telas, redesign, recomendador e personalização foram executados; a compilação APK e a inspeção visual em aparelho físico/emulador ainda precisam ser feitas no ambiente Android.

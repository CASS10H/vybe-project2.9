# VYBE — Novas telas profissionais

## Objetivo

Criar telas com estrutura e função próprias para as áreas principais do aplicativo, em vez de apenas trocar cores, bordas ou tipografia. A atualização usa os componentes, rotas, IDs e chamadas já existentes sempre que possível.

## Telas

### Início
- Mantém a Home inteligente já implementada.
- Preserva seleção personalizada, recomendações, descobertas, rádio automática, histórico e playlists.
- Preserva os acessos rápidos para Buscar, Coleção, Offline e Social.

### Buscar
- Cabeçalho próprio de exploração.
- Campo de busca universal com ação explícita.
- Categorias Tudo, Músicas, Artistas, Álbuns, Playlists e Gêneros.
- Mantém `q`, `bq`, `search-title`, `search-filter-note`, `search-hint` e `res`, além dos atributos `data-search-filter` usados pelo JavaScript existente.

### Coleção
- Cabeçalho com ações diretas para criar playlist e importar conteúdo.
- Resumo dinâmico de faixas, playlists, favoritas e reproduções.
- Áreas separadas para Playlists, Favoritas e Recentes.
- Filtros para Mais tocadas, Esquecidas, Nunca tocadas e Baixadas.
- Estatísticas carregadas pelo endpoint existente `/api/stats`.

### Offline
- Cabeçalho e resumo dos arquivos salvos no aparelho.
- Controle destacado do modo offline.
- Ações de atualizar, verificar integridade e apagar downloads agrupadas.
- Área própria para espaço ocupado e lista de arquivos.
- Mantém os IDs usados pelo gerenciador de downloads.

### Social
- Cabeçalho editorial com acesso ao perfil.
- Navegação visual em Feed, Pessoas, Em alta e Playlists.
- Mantém o compositor de publicação, pesquisa de pessoas, listas e carregamento do feed.

### Mais
- Central de ferramentas separada por finalidade: Aplicativo, Ferramentas de Live e Dados e Sistema.
- Configurações, importação, chat, overlays, arquivos/backup e sistema continuam usando as rotas originais.

### Configurações, Sistema e Importação
- Cada destino ganhou cabeçalho e descrição próprios para contextualizar a tarefa.
- Os formulários, ações e integrações existentes foram preservados.

## Implementação

- Novo arquivo: `app/src/main/assets/bot-musica/css/vybe-pro-screens.css`.
- A folha nova é carregada após as folhas anteriores, funcionando como camada de layout das telas.
- Ajustes pontuais em `painel.html` para hierarquia e organização dos componentes.
- `js/painel.js` atualiza os contadores da Coleção a partir dos dados reais do backend e mantém o estado acessível das abas.
- Novo teste estrutural: `app/src/main/python/tests/test_telas_profissionais.py`.
- Nenhum endpoint novo foi criado.
- A lógica da Home inteligente, recomendador, autoplay e player nativo foi mantida.

## Validação executada

- 213 testes relacionados a Home, player, recomendador, autoplay, busca, biblioteca, downloads, Social e acessibilidade: aprovados.
- `node --check` em `painel.js` e `social.js`: aprovado.
- Script inline de `painel.html`: sintaxe aprovada.
- Folha CSS nova: parser validou 132 regras de topo.
- HTML: 574 IDs únicos, sem duplicações.

## Limitações desta entrega

Esta entrega contém o código-fonte. A compilação do APK e a inspeção visual em aparelho Android/emulador não foram executadas nesta etapa; portanto, o resultado ainda precisa ser confirmado em um dispositivo real antes de distribuição.

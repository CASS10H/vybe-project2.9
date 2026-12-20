# VYBE Interface 5 — Remake de telas e abas

## Objetivo

Reorganizar visualmente as telas principais e retirar a camada de recomendações automáticas do painel. A mudança é incremental: mantém a arquitetura, serviços, banco de dados, integrações e ações existentes.

## O que mudou

- Home estática e manual: atalhos, histórico e playlists do próprio usuário.
- Removidas as prateleiras e controles de recomendações automáticas da interface cliente.
- Removidas funções JavaScript do painel que carregavam recomendações, descobertas e preferências automáticas.
- Mantidas ações iniciadas pelo usuário, como rádio manual de artista e criação explícita de playlist por estilo.
- Redesign visual das áreas Início, Buscar, Coleção, Offline, Social, Mais, configurações, sistema, importação, playlists, perfis e player.
- Navegação principal mantém os mesmos identificadores e rotas internas; os rótulos visíveis ficam mais claros: Início, Buscar, Coleção, Offline, Social e Mais.
- Preservadas as funções do player nativo, mini-player, reprodução em segundo plano, downloads, importação, conta, sincronização e recursos sociais.

## Compatibilidade

O backend e os dados antigos de recomendação não são apagados. Os endpoints e tabelas são mantidos para compatibilidade com versões anteriores, mas o painel não os consulta nem exibe recomendações.

## Validação

Executar `node --check` no painel e a suíte Python em `app/src/main/python/tests`. A compilação APK e testes visuais em dispositivo Android precisam de SDK/emulador ou aparelho físico.

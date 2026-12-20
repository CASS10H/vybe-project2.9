# VYBE — Recomendações automáticas e Home inteligente

## Objetivo

Restabelecer a integração da Home com o motor de recomendação existente e tornar o modo **Automático** o padrão para novas preferências. A atualização mantém as escolhas manuais disponíveis.

## Como o modo Automático se adapta

O motor observa eventos locais da conta numa janela móvel de 21 dias: início de reprodução, conclusão, pulo e favorito.

- Com pouco histórico, usa o equilíbrio como ponto de partida.
- Quando há muitos pulos rápidos, aumenta o peso de artistas e faixas familiares.
- Quando a escuta é variada e há poucos pulos rápidos, abre espaço para exploração.
- Quando a escuta fica concentrada em poucos artistas, volta a privilegiar afinidade.

A decisão é recalculada no pedido de recomendação. O ranking continua usando afinidade, artista, gênero, similaridade, transições, coocorrência, popularidade, novidade e diversidade MMR.

## Home

- Seleção personalizada com explicação do motivo da sugestão.
- A Home atualiza o ranking quando a faixa muda, sem aguardar o cache visual de 45 segundos.
- Modo Automático, Familiar, Equilibrado e Explorar.
- Prateleira de recomendações da biblioteca.
- Prateleira separada de descobertas fora da biblioteca, sujeita às configurações, conexão e disponibilidade do catálogo.
- Ações para adicionar à fila, pedir mais músicas parecidas e reduzir a prioridade de uma faixa.
- Configuração de diversidade, controle de descobertas e lista de artistas ocultados.
- Cold start: escolher até três artistas quando ainda não há dados pessoais suficientes. As faixas populares globais são identificadas como conteúdo genérico e não ocultam essa configuração inicial.

## Reprodução automática

O preenchimento contínuo da fila já existia no backend e foi mantido. Ele usa o modo salvo do usuário (Automático por padrão em novas preferências), mantém três faixas à frente quando possível, evita repetições e artistas ocultados, tenta intercalar descobertas quando disponíveis e recorre à biblioteca quando o catálogo externo falha ou o usuário está offline. Quando a faixa muda, a Home atualiza o ranking para refletir o novo sinal de escuta.

## Compatibilidade e privacidade

- Não houve alteração no formato de playlists, favoritos, biblioteca ou IDs de reprodução.
- Não há chamadas de IA generativa nem serviço novo obrigatório. O modo automático usa sinais de reprodução já registrados no banco local do VYBE.
- Preferências manuais já salvas são respeitadas; o novo padrão Automático se aplica a perfis sem modo definido. O usuário pode trocar o modo nas configurações.
- O botão para recomeçar o aprendizado apaga sinais de recomendação e preserva a coleção.

## Verificações

Testes direcionados para motor, API, autoplay e interface: `python -m unittest tests.test_recomendador_v2 tests.test_reco_api tests.test_autoplay_continuo tests.test_reco_ui`.

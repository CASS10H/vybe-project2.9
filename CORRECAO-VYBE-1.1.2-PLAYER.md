# VYBE 1.1.2 — correção do player

## O que mudou

- Removido por completo o visualizador decorativo do player, incluindo animação, botão, estado de expansão e regras CSS.
- A área inferior do player agora tem três ações: Baixar, Letras e Fila.
- Corrigido o fundo verde fixo herdado do redesign anterior. O player passa a usar as variáveis `--c1` e `--c2` calculadas a partir da capa.
- A extração de cor usa a mesma miniatura do YouTube que é exibida na capa do player, evitando calcular a paleta a partir de uma imagem diferente.
- A imagem da capa também é usada como fundo atmosférico desfocado quando a leitura de pixels da imagem não estiver disponível por restrições de CORS.
- A cor dominante também atualiza os controles principais, progresso, favorito, indicador de reprodução e mini player.
- Letras sincronizadas, equalizador, fila, downloads, favoritos, shuffle, repetição e gestos existentes foram preservados.
- Atualizados os parâmetros de cache das folhas CSS do player.

## Validação

- `test_player_visual_refresh.py` e `test_home_player_2026.py`: 22 testes aprovados.
- `node --check app/src/main/assets/bot-musica/js/painel.js`: aprovado.
- IDs do HTML: 602 IDs únicos; nenhum elemento de visualizador.
- APK não compilado nesta etapa.

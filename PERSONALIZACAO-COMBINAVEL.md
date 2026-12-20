# Personalização modular e combinável — VYBE

## Objetivo

Ampliar a personalização sem transformar cada combinação em um tema fechado. O usuário pode escolher separadamente o fundo, a cor de destaque e o comportamento visual dos componentes. Essas escolhas são aplicadas em conjunto e podem ser alteradas a qualquer momento.

## Novas opções

- **Combinações prontas:** VYBE clássico, Oceano, Floresta, Lavanda, Areia, OLED, Vinho e Café. São pontos de partida, não temas bloqueados.
- **Tema de fundo:** 18 opções escuras e claras. As opções que já existiam no seletor e não tinham regras na folha de estilos ativa agora possuem definições próprias.
- **Cor de destaque:** 14 paletas e seletor de cor personalizada. A cor personalizada calcula automaticamente uma cor de texto de melhor contraste para botões e elementos de destaque.
- **Interface:** fonte, espessura dos ícones, animações e escala de texto.
- **Componentes:** superfícies planas/equilibradas/elevadas, cantos, densidade, formato das capas, estilo dos botões e apresentação da barra inferior.
- **Player:** mantém os estilos de capa grande, compacto, vinil e minimalista.
- **Navegação:** a ordem das seis abas continua podendo ser reorganizada.

## Combinações pessoais

O usuário pode salvar até oito combinações com nome, aplicar novamente ou excluir. Cada combinação guarda as opções visuais, a paleta, a cor personalizada e a ordem das abas. Os nomes são apresentados como texto, sem inserir HTML fornecido pelo usuário.

## Persistência e compatibilidade

- Preferências são salvas no `localStorage` deste aparelho, preservando as chaves `vybe_*` já usadas pelo aplicativo.
- A paleta continua compatível com a chave legada `tm_palette`.
- O botão **Restaurar aparência padrão** apaga as escolhas atuais e restaura o padrão, mas não apaga as combinações pessoais salvas.
- Nenhum dado de conta, biblioteca, playlist, histórico, recomendação ou reprodução é alterado.
- A personalização visual não é sincronizada entre aparelhos nesta etapa; cada aparelho pode manter seu próprio estilo.

## Arquivos alterados

- `app/src/main/assets/bot-musica/painel.html`
- `app/src/main/assets/bot-musica/js/painel.js`
- `app/src/main/assets/bot-musica/css/vybe-personalizacao.css` (novo)
- `app/src/main/python/tests/test_personalizacao_combinavel.py` (novo)

## Verificações realizadas

- 100 testes direcionados de personalização, design, configurações, navegação e acessibilidade aprovados.
- `node --check` aprovado no `painel.js`.
- Folha CSS analisada com `tinycss2`: 106 regras de topo e zero erros de parsing.
- 595 IDs no HTML, sem IDs duplicados.
- A suíte completa foi iniciada, mas excedeu o limite de execução deste ambiente; não é considerada totalmente concluída.
- APK e teste visual em aparelho Android não foram executados nesta etapa.

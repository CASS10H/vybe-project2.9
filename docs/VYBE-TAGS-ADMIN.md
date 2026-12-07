# Tags de perfil: catálogo e gestão pelo admin (1.0.9)

Antes o admin só conseguia conceder as cinco tags de fábrica e a pessoa via "membro"
no perfil. Agora o catálogo de tags é editável: o admin cria, renomeia, ordena,
define quem pode ser marcado e concede/retira tag de qualquer conta — tudo dentro da
aba **Sistema → Tags de perfil**.

## Onde fica

| Camada | Arquivo | O que faz |
|---|---|---|
| Banco | `supabase/social/02-relacoes.sql`, `03-politicas.sql` | `public.member_tags` (catálogo) e `public.user_tags` (quem tem o quê). Já existiam: leitura livre para conta autenticada, escrita só para `eh_admin()`. |
| Servidor | `app/src/main/python/social.py` | `catalogo_tags`, `salvar_tag`, `apagar_tag`, `uso_das_tags`, `usuarios_com_tags`, `_tags_por_usuario`. |
| Rotas | `app/src/main/python/bot.py` | `GET/PUT/DELETE /api/admin/tags…`, `GET /api/admin/tags/usuarios`, `POST /api/admin/tags` (conceder), `DELETE /api/admin/tags/{tag}/{handle}` (retirar). |
| Tela | `painel.html` (`#sis-tags`), `js/painel.js` (bloco "tags de perfil (administração)") | Lista do catálogo, formulário de criação/edição e busca de pessoas com botões de conceder/retirar. |
| Estilo | `css/vybe-redesign.css` | Pílula `.tg` (que nunca tinha estilo no painel) e a tela nova. |

## Regras que o servidor garante

| Regra | Onde |
|---|---|
| Só admin lê o catálogo administrativo e escreve | `_somente_admin` (403 "Apenas o administrador … tags.") |
| `codigo`: 2 a 20 caracteres, começa por letra, só `a-z 0-9 _` | `_limpar_codigo_tag` (400) |
| `rotulo`: 2 a 24 caracteres; `descricao` até 120 | `_limpar_rotulo_tag` (400) |
| `membro` não pode ser apagada | `apagar_tag` (400) |
| Tag em uso não pode ser apagada (o FK apagaria os vínculos) | `apagar_tag` (409, com o número de pessoas) |
| Tag com `concedivel = false` aparece no catálogo mas não é concedida | `POST /api/admin/tags` (400) |
| Tag fora do catálogo não é concedida | `POST /api/admin/tags` (400) |
| Nuvem fora do ar não quebra o perfil | `catalogo_tags` cai para as tags de fábrica |

O catálogo é lido uma vez a cada 2 minutos (`CATALOGO_SEGUNDOS`) e o cache é
descartado a cada escrita, então uma tag criada aparece no próximo carregamento.

## Como a tag aparece

- Tag de fábrica (`membro`, `beta`, `fundador`, `verificado`, `staff`): símbolo e cor
  vêm de `TAGS_CONHECIDAS`.
- Tag criada pelo admin: símbolo genérico e cor derivada do código (`cor_da_tag`), a
  mesma em qualquer aparelho. O rótulo escrito sempre acompanha a cor — nada depende
  só da cor.

## Fluxo do admin

1. **Sistema → Tags de perfil** (o bloco só aparece para admin).
2. **Nova tag**: informe código (ex.: `dj`), nome exibido (`DJ`), descrição e ordem.
3. **Lápis** edita nome/descrição/ordem e se a tag é concedível; o código não muda
   (é a chave usada em `user_tags`).
4. **Lixeira** apaga em dois toques; se alguém ainda usa, o servidor recusa e diz
   quantas pessoas faltam.
5. **Quem tem cada tag**: busque pelo `@` e toque nas pílulas para conceder/retirar.
   Verde = tem a tag.

## Banco já pronto

Nada de migração nova: `02-relacoes.sql` cria `member_tags` com
`(codigo, rotulo, descricao, ordem, concedivel)` e semeia as seis tags de fábrica;
`03-politicas.sql` já libera `select` para conta autenticada e `all` para `eh_admin()`.
Para conferir no projeto:

```sql
select * from public.member_tags order by ordem;
select tag, count(*) from public.user_tags where revoked_at is null group by tag;
```

## Testes

| Arquivo | Cobre |
|---|---|
| `tests/test_tags_admin.py` (26) | catálogo, validações, uso, busca, rotas e 403 sem admin, contra um Supabase falso que aplica a RLS |
| `tests/test_tags_js.py` (8) | tela no Node com DOM falso: lista, formulário travado no código, `aria-pressed`, apagar em dois toques, PUT/POST/DELETE enviados, HTML/CSS/rotas |
| `tests/test_social_27.py`, `test_social_28.py`, `test_social_29_redesign.py`, `test_social_foto_fundo.py` | perfil continua devolvendo `tags` no mesmo formato |

Suíte completa: **762 testes OK**.

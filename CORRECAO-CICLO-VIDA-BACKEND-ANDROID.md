# Correção — ciclo de vida do backend Android

## Problema

A ação **Parar** no serviço em primeiro plano liberava o WakeLock e encerrava o `BotService`, mas não sinalizava o servidor Uvicorn criado numa thread Python. A thread podia continuar viva e bloquear uma nova inicialização.

## O que mudou

- `bot.py`: guarda a instância do `uvicorn.Server` em `_android_server`.
- `bot.py`: adiciona `android_stop()` idempotente, que define `server.should_exit = True` e cobre também a parada que ocorre durante a inicialização.
- `bot.py`: coordena a thread com `threading.Event`; uma nova inicialização aguarda a thread anterior terminar e faz `join()` antes de reutilizar a porta.
- `app.py`: adiciona `stop()`, que delega ao módulo `bot` somente se ele já estiver carregado, evitando importar o backend antes de configurar o ambiente Android.
- `BotService.kt`: envia a solicitação de parada ao backend ao receber a ação **Parar** e no `onDestroy`; a espera por `/health` também é cancelada quando a parada é solicitada.
- `tests/test_android_server_lifecycle.py`: adiciona cinco testes de iniciar, parar, reiniciar, evitar duplicidade e verificar a ponte do bootstrap.

## Validação

- 776 testes Python aprovados.
- 73 arquivos Python passaram na análise de sintaxe.
- 11 arquivos XML Android válidos.
- 2 arquivos JavaScript externos e 5 scripts inline passaram em `node --check`.
- O compilador Kotlin não identificou erros de sintaxe no `BotService.kt`; os tipos Android/Chaquopy não puderam ser resolvidos porque este ambiente não tem o classpath Android.
- A compilação APK e o teste em aparelho ainda não foram executados: o Android SDK não está configurado e o Gradle Wrapper não conseguiu baixar a distribuição devido a falha de DNS.

## Teste obrigatório antes de publicar

1. Iniciar o VYBE e confirmar que `/health` responde.
2. Tocar **Parar** na notificação.
3. Confirmar que `/health` deixa de responder.
4. Iniciar o VYBE novamente e confirmar que o backend volta a responder.
5. Repetir o ciclo com o app em segundo plano e com a tela bloqueada.

Esta correção não altera `applicationId`, `versionName`, `versionCode`, banco de dados, arquivos do usuário ou formato dos downloads.

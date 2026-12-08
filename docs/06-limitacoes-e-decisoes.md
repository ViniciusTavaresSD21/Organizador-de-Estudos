# 6. Decisões e limitações (declaradas sem omissão)

## Verificação realizada
- 170 testes de lógica/banco/backup passam; testes de interface (16) passam em modo offscreen no **Linux**; todas as 14 telas foram instanciadas e capturadas em ambos os temas.
- **Não foi possível, neste ambiente, compilar nem executar o .exe, o instalador ou testar no Windows real** (notificações do Windows, bandeja, instalador, versão portátil). Os arquivos de empacotamento (`organizador.spec`, `instalador.iss`, `build.bat`) foram escritos mas **não foram executados**. Faça o primeiro build e teste no Windows antes de distribuir.

## Decisões
- Gráficos próprios (QPainter) por não usar QtCharts.
- Tema não é lembrado entre execuções (requisito); fonte/escala são configurações persistentes.
- Avaliação de meses passados é fechada automaticamente ao abrir o programa.
- Início do acompanhamento (`tracking_start`) = primeiro uso; dias anteriores não penalizam regularidade.
- Backups não são criptografados (apenas protegidos como somente leitura e verificados por hash). Ficam na mesma máquina por padrão.
- Instalador oferece, opcionalmente, iniciar com o Windows (não pedido na especificação; desmarcado por padrão).

## Limitações
- Notificações (internas e do Windows) só funcionam com o programa aberto, inclusive minimizado/na bandeja. Com o programa totalmente fechado **não há** notificação; o backup pendente roda na próxima abertura.
- Sem exportação/importação do banco, sem sincronização, sem atualização online, sem versão para outros sistemas.
- Se o computador estiver desligado/suspenso, o tempo nesse intervalo não é contado (pausa automática).

# 5. Operação

## Ambiente de desenvolvimento
Python 3.13 (Windows ou Linux para testes). `pip install -r requirements-dev.txt`.

## Executar
`python run.py`. Pasta de dados: variável `ORGANIZADOR_DATA_DIR` > (se existir `portable.flag` ao lado do .exe) `dados_portateis\` > `%LOCALAPPDATA%\OrganizadorDeEstudos`. Subpastas: `organizador.db`, `backups\` (com `backups\seguranca\`), `logs\`.

## Testes
`python -m pytest` (interface em modo offscreen: `QT_QPA_PLATFORM=offscreen`). Capturas de tela: `python tools/ui_smoke.py <saida> [verde|azul] [dados]`.

## Compilar e instalar (no Windows)
1. Instale Python 3.13 e, opcionalmente, Inno Setup 6.
2. `packaging\build.bat`: instala dependências, roda os testes, gera `dist\OrganizadorDeEstudos\` (PyInstaller), a versão portátil (`dist-portatil\...zip`, com `portable.flag`) e, se `iscc` existir, `dist-instalador\Instalador-OrganizadorDeEstudos-1.0.0.exe`.
3. A desinstalação **não apaga** os dados do usuário.

## Backup automático
Diário, na abertura e a cada verificação periódica: cópia consistente pela API de backup do SQLite → arquivo temporário → `integrity_check` → renomeação atômica → manifesto SHA-256 → somente leitura. Mantém os **30** mais recentes (a limpeza só ocorre após novo backup válido). Backup pendente roda na próxima abertura. Falhas são registradas em log e mostradas em Configurações (último backup, status, quantidade, tamanho, local, histórico de falhas); nova tentativa após 30 min. Não há botão de backup manual.

## Restauração
Configurações → lista de backups → **Verificar** / **Restaurar**. Antes de restaurar, o estado atual é salvo em `backups\seguranca\` (últimos 10). O backup é verificado antes e depois.

## Manutenção
Limpar dados de teste exige digitar `LIMPAR` e cria cópia de segurança antes. "Restaurar padrões" afeta somente configurações. Logs em `logs\`.

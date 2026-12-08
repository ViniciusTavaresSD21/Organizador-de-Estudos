# 1. Visão geral, tecnologias e arquitetura

## Visão geral
Aplicativo desktop **somente para Windows**, **offline**, **sem login/senha**, que começa **vazio** (sem dados de demonstração) e não verifica atualizações online.
Funções: cronômetro de estudo, histórico, categorias, projetos (pastas, requisitos, comentários), calendário, metas diárias e mensais, planejamento semanal, avaliação mensal (0–100), índice anual, cursos/disciplinas/boletins, relatórios (PDF e Excel), gráficos, notificações, backup diário automático e configurações.

## Tecnologias
| Item | Escolha | Motivo |
|---|---|---|
| Linguagem | Python 3.13 | Produtividade e bibliotecas maduras |
| Interface | PySide6 (Qt 6.12), apenas *Essentials* | Interface nativa, temas por QSS, animações; sem QtCharts → gráficos próprios com QPainter |
| Banco | SQLite (WAL, `foreign_keys=ON`) | Arquivo único, local, transacional; regras críticas reforçadas por *triggers* |
| PDF / Excel | reportlab / openpyxl | Exportação local sem dependências externas |
| Testes | pytest (+ Qt offscreen) | Lógica, banco, backup e telas |
| Empacotamento | PyInstaller + Inno Setup | Executável, instalador e versão portátil |

## Arquitetura em camadas e justificativa
```
presentation  →  application  →  domain
                     ↓
              persistence  →  infrastructure (db, schema, backup, exportação, log)
```
- **domain**: regras puras (sem Qt, sem SQL): cronômetro, metas, planejamento, avaliação, mensagens. Fácil de testar e de auditar.
- **persistence**: repositórios; único lugar com SQL.
- **application**: serviços (casos de uso), barramento de eventos (`EventBus`) e `AppContext` (raiz de composição). Garante que toda atualização de dados notifique as telas automaticamente.
- **infrastructure**: conexão/migrações (`PRAGMA user_version`), backup, exportadores, logs.
- **presentation**: tema, widgets, telas e janela principal. Não contém regra de negócio.

Relógio injetável (`Clock`) permite testar viradas de dia/mês sem esperar.

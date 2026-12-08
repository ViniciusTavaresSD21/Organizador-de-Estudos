# 2. Estrutura de pastas, módulos e classes principais

```
run.py                      ponto de entrada
app/
  main.py                   inicialização (banco corrompido → oferece último backup válido)
  config.py                 Paths, versão, retenção; resolve pasta de dados
  domain/                   clock, dates, errors, models, timer, goals, planning, evaluation, messages
  persistence/              settings_repo, study_repo, project_repo, goal_repo, plan_repo,
                            evaluation_repo, academic_repo, notification_repo
  application/              events, context, settings/study/project/goal/planning/evaluation/academic/
                            calendar/dashboard/notification/report/maintenance services
  infrastructure/           database, schema, backup, exporters, logging_setup
  presentation/             theme, main_window, widgets/ (charts, common), pages/ (14 telas + registry)
tests/                      pytest (170 de lógica/banco + testes de interface)
tools/ui_smoke.py           gera capturas de todas as telas (offscreen)
packaging/                  organizador.spec, instalador.iss, build.bat
docs/                       esta documentação
```

## Responsabilidades
- `domain/timer.py`: estados do cronômetro (acumulado + `running_since`), pausa não contada, recuperação após falha até o último batimento.
- `domain/goals.py`: meta aplicável (exceção > recorrente), status diário, progresso mensal (independente das diárias).
- `domain/planning.py`: pesos, desfecho de objetivos (no prazo/atrasado/não realizado/pendente), bloqueio do modo obrigatório.
- `domain/evaluation.py`: fórmula da avaliação, classificação, índice anual.
- `infrastructure/database.py`: `Database` (transações, savepoints, erros de corrupção/versão futura).
- `infrastructure/backup.py`: `BackupManager`.
- `application/context.py`: `AppContext` (`startup()`, `periodic_tick()`, `shutdown()`).
- `presentation/main_window.py`: `MainWindow` (menu fixo, cronômetro mini, bandeja, atualização automática por eventos, troca de tema com transição).

## Principais classes
`Database`, `BackupManager`, `AppContext`, `EventBus`, `StudyService`, `GoalService`, `PlanningService`, `EvaluationService`, `ProjectService`, `AcademicService`, `ReportService`, `MaintenanceService`, `SettingsService`, `MainWindow`, `Page` (base das telas), `BarChart/HBarChart/RingGauge/LineChart`.

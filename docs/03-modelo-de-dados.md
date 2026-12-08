# 3. Modelo de dados

Banco: `organizador.db` (SQLite). Migração 1 cria todo o esquema; versão em `PRAGMA user_version`. Antes de migrar, é feita cópia de segurança.

## Diagrama ER
```mermaid
erDiagram
    categories ||--o{ study_entries : classifica
    projects ||--o{ study_entries : "opcional (SET NULL)"
    disciplines ||--o{ study_entries : "opcional (SET NULL)"
    projects ||--o{ folders : contem
    folders ||--o{ folders : subpastas
    projects ||--o{ requirements : possui
    folders ||--o{ requirements : agrupa
    requirement_categories ||--o{ requirements : classifica
    requirements ||--o{ requirement_comments : comentarios
    courses ||--o{ disciplines : tem
    teachers ||--o{ disciplines : leciona
    disciplines ||--o{ class_schedules : horarios
    disciplines ||--o{ grades : notas
    courses ||--o{ grades : ""
    grading_periods ||--o{ grades : periodo
    weekly_plans ||--o{ objectives : objetivos
    active_session }o--|| categories : "sessão única (id=1)"
    daily_goals
    monthly_goals
    monthly_evaluations
    settings
    notification_log
    maintenance_flag
```
Tabelas: settings, maintenance_flag, categories, requirement_categories, courses, teachers, disciplines, class_schedules, grading_periods, grades, projects, folders, requirements, requirement_comments, study_entries, active_session, daily_goals, monthly_goals, weekly_plans, objectives, monthly_evaluations, notification_log.

## Regras garantidas no próprio banco
- `active_session` com `id = 1`: no máximo uma sessão.
- *Triggers* impedem: alterar tempo/duração de estudos; excluir estudos; alterar metas diárias/mensais; alterar/excluir avaliações encerradas; alterar o modo de um planejamento.
- Índice único parcial: apenas um planejamento ativo; uma exceção por data; uma meta recorrente ativa por dia da semana.
- `monthly_evaluations` com `UNIQUE(year, month)`.
- `maintenance_flag`: usada somente pela limpeza de dados de teste, dentro de uma única transação, para suspender os *triggers*.
- Chaves estrangeiras com `ON DELETE` explícito (CASCADE/SET NULL/RESTRICT); `CHECK` em intervalos.

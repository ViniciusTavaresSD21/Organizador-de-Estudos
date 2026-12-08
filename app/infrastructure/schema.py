"""Esquema do banco (migrações versionadas por PRAGMA user_version).

Para evoluir o banco: acrescente uma nova função/script em ``MIGRATIONS`` com
número maior. Nunca edite uma migração já publicada.
"""
from __future__ import annotations

from typing import Callable, Union

DEFAULT_CATEGORIES = ["Programação", "Matemática", "Idiomas", "Leitura", "Revisão",
                      "Faculdade / Curso", "Outros"]
DEFAULT_REQUIREMENT_CATEGORIES = ["Funcionalidade", "Correção de erro", "Melhoria",
                                  "Documentação", "Teste", "Infraestrutura", "Outros"]

_SCHEMA_V1 = """
-- ------------------------------------------------------------ configurações
CREATE TABLE settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Interruptor de manutenção: só a rotina "limpar dados de teste" o liga, na
-- mesma transação, para poder apagar registros normalmente imutáveis.
CREATE TABLE maintenance_flag (
    id     INTEGER PRIMARY KEY CHECK (id = 1),
    active INTEGER NOT NULL DEFAULT 0 CHECK (active IN (0, 1))
);
INSERT INTO maintenance_flag (id, active) VALUES (1, 0);

-- ------------------------------------------------------------- categorias
CREATE TABLE categories (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL COLLATE NOCASE UNIQUE,
    color      TEXT,
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE requirement_categories (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL COLLATE NOCASE UNIQUE,
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- -------------------------------------------------------- registros acadêmicos
CREATE TABLE courses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    institution TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    period      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE teachers (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL COLLATE NOCASE UNIQUE,
    email      TEXT NOT NULL DEFAULT '',
    notes      TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE disciplines (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id      INTEGER REFERENCES courses(id) ON DELETE SET NULL,
    name           TEXT NOT NULL,
    description    TEXT NOT NULL DEFAULT '',
    workload_hours REAL CHECK (workload_hours IS NULL OR workload_hours >= 0),
    teacher_id     INTEGER REFERENCES teachers(id) ON DELETE SET NULL,
    created_at     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX idx_disciplines_course ON disciplines(course_id);

CREATE TABLE class_schedules (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    discipline_id INTEGER NOT NULL REFERENCES disciplines(id) ON DELETE CASCADE,
    weekday       INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    start_time    TEXT NOT NULL,
    end_time      TEXT NOT NULL,
    room          TEXT NOT NULL DEFAULT '',
    CHECK (end_time > start_time)
);
CREATE INDEX idx_schedules_discipline ON class_schedules(discipline_id);

CREATE TABLE grading_periods (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('bimestre','trimestre','semestre','modulo','outro'))
);

-- Notas: apenas registro. Sem pesos, médias ou situação.
CREATE TABLE grades (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    value         REAL NOT NULL CHECK (value >= 0),
    discipline_id INTEGER NOT NULL REFERENCES disciplines(id) ON DELETE CASCADE,
    course_id     INTEGER REFERENCES courses(id) ON DELETE SET NULL,
    period_id     INTEGER REFERENCES grading_periods(id) ON DELETE SET NULL,
    grade_date    TEXT NOT NULL,
    notes         TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX idx_grades_discipline ON grades(discipline_id);
CREATE INDEX idx_grades_period ON grades(period_id);

-- ---------------------------------------------------------------- projetos
CREATE TABLE projects (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    start_date  TEXT NOT NULL,
    due_date    TEXT,
    status      TEXT NOT NULL DEFAULT 'nao_iniciado'
                CHECK (status IN ('nao_iniciado','em_andamento','pausado','concluido','cancelado')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK (due_date IS NULL OR due_date >= start_date)
);
CREATE INDEX idx_projects_status ON projects(status);
CREATE INDEX idx_projects_due ON projects(due_date);

CREATE TABLE folders (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    parent_id  INTEGER REFERENCES folders(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX idx_folders_project ON folders(project_id);
CREATE INDEX idx_folders_parent ON folders(parent_id);

CREATE TABLE requirements (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    folder_id    INTEGER REFERENCES folders(id) ON DELETE CASCADE,
    title        TEXT NOT NULL,
    description  TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'pendente'
                 CHECK (status IN ('pendente','em_andamento','concluido')),
    due_date     TEXT,
    category_id  INTEGER REFERENCES requirement_categories(id) ON DELETE SET NULL,
    completed_at TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    CHECK ((status = 'concluido') = (completed_at IS NOT NULL))
);
CREATE INDEX idx_requirements_project ON requirements(project_id);
CREATE INDEX idx_requirements_folder ON requirements(folder_id);
CREATE INDEX idx_requirements_due ON requirements(due_date);

CREATE TABLE requirement_comments (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    requirement_id INTEGER NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
    body           TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE INDEX idx_comments_requirement ON requirement_comments(requirement_id);

-- ----------------------------------------------------------------- estudos
CREATE TABLE study_entries (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    title            TEXT NOT NULL,
    description      TEXT NOT NULL DEFAULT '',
    content          TEXT NOT NULL DEFAULT '',
    category_id      INTEGER NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    project_id       INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    discipline_id    INTEGER REFERENCES disciplines(id) ON DELETE SET NULL,
    started_at       TEXT NOT NULL,
    ended_at         TEXT NOT NULL,
    study_date       TEXT NOT NULL,
    duration_seconds INTEGER NOT NULL CHECK (duration_seconds >= 1),
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE INDEX idx_study_date ON study_entries(study_date);
CREATE INDEX idx_study_category ON study_entries(category_id);
CREATE INDEX idx_study_project ON study_entries(project_id);
CREATE INDEX idx_study_discipline ON study_entries(discipline_id);

-- Registros de estudo: horário e duração são imutáveis; registros não são excluídos.
CREATE TRIGGER trg_study_time_immutable
BEFORE UPDATE OF started_at, ended_at, study_date, duration_seconds ON study_entries
WHEN (SELECT active FROM maintenance_flag WHERE id = 1) = 0
BEGIN
    SELECT RAISE(ABORT, 'Horário e duração de um estudo não podem ser alterados.');
END;

CREATE TRIGGER trg_study_no_delete
BEFORE DELETE ON study_entries
WHEN (SELECT active FROM maintenance_flag WHERE id = 1) = 0
BEGIN
    SELECT RAISE(ABORT, 'Registros de estudo não podem ser excluídos.');
END;

-- Sessão do cronômetro em andamento (no máximo UMA, garantido por id = 1).
CREATE TABLE active_session (
    id                  INTEGER PRIMARY KEY CHECK (id = 1),
    state               TEXT NOT NULL CHECK (state IN ('running','paused','finishing')),
    started_at          TEXT NOT NULL,
    accumulated_seconds REAL NOT NULL DEFAULT 0 CHECK (accumulated_seconds >= 0),
    running_since       TEXT,
    heartbeat_at        TEXT NOT NULL,
    CHECK (state <> 'running' OR running_since IS NOT NULL)
);

-- ------------------------------------------------------------------- metas
CREATE TABLE daily_goals (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    kind           TEXT NOT NULL CHECK (kind IN ('recorrente','excepcional')),
    weekday        INTEGER CHECK (weekday BETWEEN 0 AND 6),
    goal_date      TEXT,
    start_date     TEXT,
    end_date       TEXT,
    target_minutes INTEGER NOT NULL CHECK (target_minutes > 0 AND target_minutes <= 1440),
    status         TEXT NOT NULL DEFAULT 'ativa' CHECK (status IN ('ativa','concluida')),
    created_at     TEXT NOT NULL,
    completed_at   TEXT,
    CHECK (
        (kind = 'recorrente' AND weekday IS NOT NULL AND goal_date IS NULL AND start_date IS NOT NULL)
        OR
        (kind = 'excepcional' AND goal_date IS NOT NULL AND weekday IS NULL AND start_date IS NULL)
    )
);
CREATE UNIQUE INDEX uq_goal_exception_date ON daily_goals(goal_date) WHERE kind = 'excepcional';
CREATE UNIQUE INDEX uq_goal_recurring_active ON daily_goals(weekday)
    WHERE kind = 'recorrente' AND status = 'ativa';

-- Metas não podem ser editadas (somente concluídas ou excluídas).
CREATE TRIGGER trg_daily_goal_immutable
BEFORE UPDATE OF kind, weekday, goal_date, start_date, target_minutes, created_at ON daily_goals
WHEN (SELECT active FROM maintenance_flag WHERE id = 1) = 0
BEGIN
    SELECT RAISE(ABORT, 'Metas não podem ser editadas: exclua e cadastre outra.');
END;

CREATE TABLE monthly_goals (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    year           INTEGER NOT NULL,
    month          INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
    target_minutes INTEGER NOT NULL CHECK (target_minutes > 0),
    status         TEXT NOT NULL DEFAULT 'ativa' CHECK (status IN ('ativa','concluida')),
    created_at     TEXT NOT NULL,
    completed_at   TEXT,
    UNIQUE (year, month)
);

CREATE TRIGGER trg_monthly_goal_immutable
BEFORE UPDATE OF year, month, target_minutes, created_at ON monthly_goals
WHEN (SELECT active FROM maintenance_flag WHERE id = 1) = 0
BEGIN
    SELECT RAISE(ABORT, 'Metas não podem ser editadas: exclua e cadastre outra.');
END;

-- ----------------------------------------------------------- planejamento
CREATE TABLE weekly_plans (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    theme        TEXT NOT NULL,
    description  TEXT NOT NULL DEFAULT '',
    start_date   TEXT NOT NULL,
    end_date     TEXT NOT NULL,
    mode         TEXT NOT NULL CHECK (mode IN ('flexivel','obrigatorio')),
    status       TEXT NOT NULL DEFAULT 'ativo' CHECK (status IN ('ativo','finalizado')),
    finalized_at TEXT,
    created_at   TEXT NOT NULL,
    CHECK (end_date >= start_date)
);
-- No máximo um planejamento ativo por vez.
CREATE UNIQUE INDEX uq_single_active_plan ON weekly_plans(status) WHERE status = 'ativo';

CREATE TRIGGER trg_plan_mode_immutable
BEFORE UPDATE OF mode ON weekly_plans
WHEN (SELECT active FROM maintenance_flag WHERE id = 1) = 0
BEGIN
    SELECT RAISE(ABORT, 'O modo de cobrança do planejamento não pode ser alterado.');
END;

CREATE TABLE objectives (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id        INTEGER NOT NULL REFERENCES weekly_plans(id) ON DELETE CASCADE,
    title          TEXT NOT NULL,
    description    TEXT NOT NULL DEFAULT '',
    weight         REAL NOT NULL CHECK (weight > 0 AND weight <= 100),
    deadline       TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente','concluido')),
    is_mandatory   INTEGER NOT NULL DEFAULT 0 CHECK (is_mandatory IN (0, 1)),
    completed_at   TEXT,
    completed_late INTEGER NOT NULL DEFAULT 0 CHECK (completed_late IN (0, 1)),
    closed_at      TEXT,
    created_at     TEXT NOT NULL,
    CHECK ((status = 'concluido') = (completed_at IS NOT NULL))
);
CREATE INDEX idx_objectives_plan ON objectives(plan_id);
CREATE INDEX idx_objectives_deadline ON objectives(deadline);

-- ------------------------------------------------------ avaliações mensais
CREATE TABLE monthly_evaluations (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    year                  INTEGER NOT NULL,
    month                 INTEGER NOT NULL CHECK (month BETWEEN 1 AND 12),
    score                 REAL NOT NULL CHECK (score >= 0 AND score <= 100),
    classification        TEXT NOT NULL,
    monthly_goal_completed INTEGER NOT NULL DEFAULT 0,
    formula_version       TEXT NOT NULL,
    criteria_json         TEXT NOT NULL,
    data_json             TEXT NOT NULL,
    closed_at             TEXT NOT NULL,
    UNIQUE (year, month)
);

-- Avaliação encerrada nunca é reaberta nem alterada.
CREATE TRIGGER trg_evaluation_no_update
BEFORE UPDATE ON monthly_evaluations
WHEN (SELECT active FROM maintenance_flag WHERE id = 1) = 0
BEGIN
    SELECT RAISE(ABORT, 'Avaliação mensal encerrada é imutável.');
END;

CREATE TRIGGER trg_evaluation_no_delete
BEFORE DELETE ON monthly_evaluations
WHEN (SELECT active FROM maintenance_flag WHERE id = 1) = 0
BEGIN
    SELECT RAISE(ABORT, 'Avaliação mensal encerrada não pode ser excluída.');
END;

-- ------------------------------------------------------------ notificações
CREATE TABLE notification_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,
    ref_date   TEXT NOT NULL,
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    read       INTEGER NOT NULL DEFAULT 0 CHECK (read IN (0, 1)),
    UNIQUE (kind, ref_date)
);
"""


def _inserts(table: str, names: list[str]) -> str:
    rows = ", ".join("('" + n.replace("'", "''") + "', 1)" for n in names)
    return f"INSERT INTO {table} (name, is_default) VALUES {rows};\n"


def _migration_1(conn) -> None:
    # Tudo na MESMA transação: esquema + categorias pré-cadastradas (configuração
    # essencial; nenhum dado de demonstração) + versão.
    script = ("BEGIN;\n" + _SCHEMA_V1
              + _inserts("categories", DEFAULT_CATEGORIES)
              + _inserts("requirement_categories", DEFAULT_REQUIREMENT_CATEGORIES)
              + "PRAGMA user_version = 1;\nCOMMIT;")
    conn.executescript(script)


Migration = Callable[[object], None]
MIGRATIONS: list[tuple[int, Migration]] = [
    (1, _migration_1),
]

LATEST_VERSION = MIGRATIONS[-1][0]

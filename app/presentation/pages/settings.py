"""Configurações: aparência, notificações, pesos da avaliação, armazenamento, backups e manutenção."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTime, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QHBoxLayout, QInputDialog,
                               QLineEdit, QSpinBox, QTimeEdit, QVBoxLayout)

from ...application.maintenance_service import CONFIRM_WORD
from ...domain.dates import fmt_datetime
from ...domain.evaluation import CRITERIA_LABELS, CRITERIA_ORDER, DEFAULT_WEIGHTS
from .. import theme
from ..widgets.common import (BaseDialog, Card, PageHeader, badge, button, confirm, guarded, info, label, repolish,
                              show_error)
from .base import Page, fill_table, make_table, selected_id


def fmt_bytes(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


class ClearDialog(BaseDialog):
    def __init__(self, parent):
        super().__init__(parent, "Limpar todos os dados", ok_text="Apagar tudo")
        self.ok_btn.setProperty("variant", "danger")
        self.body.addWidget(label("Isto apaga TODOS os dados (estudos, projetos, metas, planejamentos, avaliações, "
                                  "registros acadêmicos e configurações) e deixa o programa como novo.", wrap=True))
        self.body.addWidget(label("Antes de apagar, é criada uma cópia de segurança do estado atual que pode ser restaurada.",
                                  "muted", wrap=True))
        self.body.addWidget(label(f"Digite {CONFIRM_WORD} para confirmar:"))
        self.edit = QLineEdit()
        self.body.addWidget(self.edit)

    def validate(self) -> None:
        if self.edit.text().strip().upper() != CONFIRM_WORD:
            from ...domain.errors import ValidationError
            raise ValidationError(f"Digite {CONFIRM_WORD} para confirmar.")


class SettingsPage(Page):
    KEY, TITLE = "configuracoes", "Configurações"
    TOPICS = ("settings", "backup")

    def __init__(self, ctx, host):
        super().__init__(ctx, host)
        self.body.addWidget(PageHeader("Configurações", "Aparência, notificações, avaliação, backups e manutenção"))
        self._build_appearance()
        self._build_notifications()
        self._build_weights()
        self._build_storage()
        self._build_backups()
        self._build_maintenance()
        self.body.addStretch(1)
        self.refresh()

    # -------------------------------------------------------------- aparência
    def _build_appearance(self) -> None:
        c = Card("Aparência")
        form = QFormLayout()
        self.theme_combo = QComboBox()
        for key, pal in theme.PALETTES.items():
            self.theme_combo.addItem(f"Tema {pal.name.lower()} ({'verde-escuro com verde-claro' if key == 'verde' else 'azul-escuro com azul-claro'})", key)
        self.theme_combo.currentIndexChanged.connect(self._theme_changed)
        self.font = QSpinBox()
        self.font.setRange(8, 22)
        self.font.setSuffix(" pt")
        self.scale = QSpinBox()
        self.scale.setRange(80, 200)
        self.scale.setSingleStep(10)
        self.scale.setSuffix(" %")
        form.addRow("Tema", self.theme_combo)
        form.addRow("Tamanho da fonte", self.font)
        form.addRow("Escala da interface", self.scale)
        c.lay.addLayout(form)
        row = QHBoxLayout()
        row.addWidget(button("Aplicar fonte e escala", "primary", self.on_apply_appearance))
        row.addWidget(label("O tema não é lembrado ao fechar: o programa sempre abre no tema verde.", "muted"))
        row.addStretch(1)
        c.lay.addLayout(row)
        self.body.addWidget(c)

    def _theme_changed(self) -> None:
        key = self.theme_combo.currentData()
        if key and key != theme.current().key:
            self.host.set_theme(key)

    @guarded
    def on_apply_appearance(self) -> None:
        self.ctx.settings.set_many({"font_size": self.font.value(), "ui_scale": self.scale.value()})
        self.toast("Aparência atualizada")

    # ------------------------------------------------------------ notificações
    def _build_notifications(self) -> None:
        c = Card("Notificações")
        self.n_enabled = QCheckBox("Ativar notificações (avisos internos e do Windows)")
        self.n_msgs = QCheckBox("Mostrar mensagens de cobrança no dashboard")
        c.add(self.n_enabled)
        c.add(self.n_msgs)
        form = QFormLayout()
        self.t_goals, self.t_dead, self.t_month = QTimeEdit(), QTimeEdit(), QTimeEdit()
        for t in (self.t_goals, self.t_dead, self.t_month):
            t.setDisplayFormat("HH:mm")
        self.alert_days = QSpinBox()
        self.alert_days.setRange(0, 30)
        self.alert_days.setSuffix(" dia(s)")
        form.addRow("Meta diária não cumprida, a partir de", self.t_goals)
        form.addRow("Prazos e objetivos, a partir de", self.t_dead)
        form.addRow("Meta mensal em risco, a partir de", self.t_month)
        form.addRow("Avisar prazos com antecedência de", self.alert_days)
        c.lay.addLayout(form)
        c.add(label("As notificações funcionam com o programa aberto ou minimizado. Com o programa totalmente fechado "
                    "não há avisos: não existe serviço em segundo plano nesta versão.", "muted", wrap=True))
        row = QHBoxLayout()
        row.addWidget(button("Salvar notificações", "primary", self.on_save_notifications))
        row.addStretch(1)
        c.lay.addLayout(row)
        self.body.addWidget(c)

    @guarded
    def on_save_notifications(self) -> None:
        self.ctx.settings.set_many({
            "notifications_enabled": self.n_enabled.isChecked(), "show_messages": self.n_msgs.isChecked(),
            "notify_time_goals": self.t_goals.time().toString("HH:mm"),
            "notify_time_deadlines": self.t_dead.time().toString("HH:mm"),
            "notify_time_month": self.t_month.time().toString("HH:mm"), "deadline_alert_days": self.alert_days.value()})
        self.toast("Notificações salvas")

    # ------------------------------------------------------------------ pesos
    def _build_weights(self) -> None:
        c = Card("Pesos dos critérios da avaliação mensal")
        c.add(label("Definem quanto cada critério pesa na nota (0 a 100). Critérios sem dados no mês são ignorados e os "
                    "demais são reponderados. Meses já encerrados não são recalculados.", "muted", wrap=True))
        grid = QGridLayout()
        self.w_spins = {}
        for i, key in enumerate(CRITERIA_ORDER):
            grid.addWidget(label(CRITERIA_LABELS[key]), i, 0)
            sp = QDoubleSpinBox()
            sp.setRange(0, 100)
            sp.setDecimals(1)
            self.w_spins[key] = sp
            grid.addWidget(sp, i, 1)
        c.lay.addLayout(grid)
        row = QHBoxLayout()
        row.addWidget(button("Salvar pesos", "primary", self.on_save_weights))
        row.addWidget(button("Restaurar pesos padrão", None, self.on_default_weights))
        row.addStretch(1)
        c.lay.addLayout(row)
        self.body.addWidget(c)

    @guarded
    def on_save_weights(self) -> None:
        self.ctx.settings.set("eval_weights", {k: s.value() for k, s in self.w_spins.items()})
        self.toast("Pesos salvos")

    def on_default_weights(self) -> None:
        for k, s in self.w_spins.items():
            s.setValue(DEFAULT_WEIGHTS[k])

    # ------------------------------------------------------------ armazenamento
    def _build_storage(self) -> None:
        c = Card("Armazenamento")
        self.s_labels = {k: label("", wrap=True) for k in ("data", "db", "backups", "logs")}
        form = QFormLayout()
        form.addRow("Pasta de dados", self.s_labels["data"])
        form.addRow("Banco de dados", self.s_labels["db"])
        form.addRow("Backups", self.s_labels["backups"])
        form.addRow("Logs", self.s_labels["logs"])
        c.lay.addLayout(form)
        row = QHBoxLayout()
        row.addWidget(button("Abrir pasta de dados", None, lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.ctx.paths.data_dir)))))
        row.addStretch(1)
        c.lay.addLayout(row)
        self.body.addWidget(c)

    # ------------------------------------------------------------------ backups
    def _build_backups(self) -> None:
        c = Card("Backup automático diário")
        c.add(label("O programa cria uma cópia por dia automaticamente (na próxima abertura, se o computador estava desligado) e "
                    "mantém as 30 mais recentes. As cópias são verificadas, protegidas contra gravação e têm SHA-256. "
                    "Não há backup manual.", "muted", wrap=True))
        self.b_state = badge("", "info")
        self.b_summary = label("", wrap=True)
        row = QHBoxLayout()
        row.addWidget(self.b_state)
        row.addWidget(self.b_summary, 1)
        c.lay.addLayout(row)
        self.b_table = make_table(["Arquivo", "Criado em", "Tamanho", "Integridade"], stretch=0, min_height=200)
        c.add(self.b_table)
        brow = QHBoxLayout()
        brow.addWidget(button("Verificar integridade", None, self.on_verify))
        brow.addWidget(button("Restaurar selecionado…", "danger", self.on_restore))
        brow.addWidget(button("Histórico de falhas", None, self.on_failures))
        brow.addStretch(1)
        c.lay.addLayout(brow)
        self.body.addWidget(c)

    @guarded
    def on_verify(self) -> None:
        results = self.ctx.maintenance.verify_backups()
        bad = {f: m for f, (ok, m) in results.items() if not ok}
        if not results:
            return info(self, "Verificação", "Ainda não há cópias para verificar.")
        if bad:
            info(self, "Verificação", f"{len(results) - len(bad)} cópia(s) íntegra(s) e {len(bad)} com problema:\n\n" +
                 "\n".join(f"• {f}: {m}" for f, m in bad.items()))
        else:
            info(self, "Verificação", f"Todas as {len(results)} cópias estão íntegras.")
        self.refresh()

    @guarded
    def on_restore(self) -> None:
        name = None
        row = self.b_table.currentRow()
        if row >= 0:
            name = self.b_table.item(row, 0).text()
        if not name:
            return self.toast("Selecione uma cópia na lista", "warn")
        ok, msg = self.ctx.backup.verify(name)
        if not ok:
            return info(self, "Backup inválido", f"Esta cópia não pode ser restaurada: {msg}")
        if not confirm(self, "Restaurar backup",
                       f"Restaurar “{name}”? Os dados atuais serão substituídos pelos dessa cópia.", "Restaurar", danger=True,
                       detail="Uma cópia de segurança do estado atual é criada antes, para você poder voltar atrás."):
            return
        safety = self.ctx.maintenance.restore_backup(name)
        self.host.refresh_all()
        info(self, "Restauração concluída", "Backup restaurado com sucesso." +
             (f"\n\nEstado anterior guardado em:\n{safety}" if safety else ""))

    @guarded
    def on_failures(self) -> None:
        st = self.ctx.maintenance.backup_status()
        if not st.failures:
            return info(self, "Falhas de backup", "Nenhuma falha registrada.")
        info(self, "Falhas de backup", "\n".join(f"{f['at'].replace('T', ' ')} — {f['message']}" for f in st.failures))

    # --------------------------------------------------------------- manutenção
    def _build_maintenance(self) -> None:
        c = Card("Manutenção")
        row = QHBoxLayout()
        row.addWidget(button("Restaurar configurações iniciais", None, self.on_restore_defaults))
        row.addWidget(button("Limpar dados de teste…", "danger", self.on_clear))
        row.addStretch(1)
        c.lay.addLayout(row)
        c.add(label("“Restaurar configurações iniciais” só volta fonte, escala, notificações e pesos ao padrão; nenhum dado é apagado. "
                    "“Limpar dados” apaga tudo e exige confirmação digitada.", "muted", wrap=True))
        self.body.addWidget(c)

    @guarded
    def on_restore_defaults(self) -> None:
        if confirm(self, "Restaurar configurações", "Voltar fonte, escala, notificações e pesos para os valores iniciais? "
                   "Seus dados não serão apagados.", "Restaurar"):
            self.ctx.maintenance.restore_default_settings()
            self.toast("Configurações restauradas")

    @guarded
    def on_clear(self) -> None:
        if not confirm(self, "Limpar dados", "Isto apagará TODOS os dados do programa. Deseja continuar?", "Continuar", danger=True):
            return
        dlg = ClearDialog(self)
        if dlg.exec():
            safety = self.ctx.maintenance.clear_all_data(dlg.edit.text())
            self.host.refresh_all()
            info(self, "Dados apagados", "O programa foi limpo." + (f"\n\nCópia de segurança do estado anterior:\n{safety}" if safety else ""))

    # ------------------------------------------------------------------ dados
    def refresh(self) -> None:
        s = self.ctx.settings
        self.theme_combo.blockSignals(True)
        i = self.theme_combo.findData(theme.current().key)
        self.theme_combo.setCurrentIndex(max(0, i))
        self.theme_combo.blockSignals(False)
        self.font.setValue(int(s.get("font_size")))
        self.scale.setValue(int(s.get("ui_scale")))
        self.n_enabled.setChecked(bool(s.get("notifications_enabled")))
        self.n_msgs.setChecked(bool(s.get("show_messages")))
        for edit, key in ((self.t_goals, "notify_time_goals"), (self.t_dead, "notify_time_deadlines"),
                          (self.t_month, "notify_time_month")):
            h, m = (int(x) for x in s.get(key).split(":"))
            edit.setTime(QTime(h, m))
        self.alert_days.setValue(int(s.get("deadline_alert_days")))
        for k, v in s.eval_weights().items():
            self.w_spins[k].setValue(v)
        info_ = self.ctx.maintenance.storage_info()
        self.s_labels["data"].setText(info_.data_dir)
        self.s_labels["db"].setText(f"{info_.db_path}  ({fmt_bytes(info_.db_bytes)})")
        self.s_labels["backups"].setText(f"{info_.backup_dir}  —  {info_.backup_count} cópia(s), {fmt_bytes(info_.backup_bytes)}")
        self.s_labels["logs"].setText(info_.log_dir)
        st = self.ctx.maintenance.backup_status()
        if st.last_result == "failed":
            kind, text = "bad", "Última tentativa falhou"
        elif st.due:
            kind, text = "warn", "Backup de hoje pendente"
        else:
            kind, text = "good", "Em dia"
        self.b_state.setText(text)
        self.b_state.setProperty("badge", kind)
        repolish(self.b_state)
        self.b_summary.setText(
            f"Último backup: {fmt_datetime(st.last_success_at) if st.last_success_at else 'nenhum'} • {st.count} cópia(s) • "
            f"{fmt_bytes(st.total_bytes)} • {st.location}" + (f"\nÚltimo resultado: {st.last_message}" if st.last_message else ""))
        recs = self.ctx.maintenance.list_backups()
        fill_table(self.b_table, [[r.file, fmt_datetime(r.created_at), fmt_bytes(r.size), r.integrity] for r in recs])

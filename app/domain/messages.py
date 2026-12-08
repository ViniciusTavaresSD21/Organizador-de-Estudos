"""Mensagens automáticas de cobrança do dashboard.

Cada situação tem várias variações. O seletor evita repetir mensagens usadas
recentemente (histórico recebido de fora e persistido pelo serviço).
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Optional, Sequence

TEMPLATES: dict[str, list[str]] = {
    "daily_missed_yesterday": [
        "Ontem a meta de {yesterday_goal} não foi cumprida ({yesterday_studied}). Hoje é dia de reagir.",
        "Meta de ontem ficou para trás: {yesterday_studied} de {yesterday_goal}. Não deixe virar hábito.",
        "Ontem você estudou {yesterday_studied}, mas a meta era {yesterday_goal}. Esse dia já pesa na avaliação.",
        "A meta de ontem não foi atingida e não há compensação. Comece hoje com foco.",
        "Faltaram {yesterday_missing} para fechar a meta de ontem. O que passou não volta — o que vem ainda dá tempo.",
        "Dia perdido não se recupera estudando dobrado depois: ontem não bateu a meta. Cumpra a de hoje.",
        "Meta de ontem: não cumprida. Meta de hoje: {today_goal}. Vamos começar?",
        "O placar de ontem foi {yesterday_studied} contra {yesterday_goal}. Hoje o jogo recomeça.",
    ],
    "daily_pending_today": [
        "Faltam {today_missing} para bater a meta de hoje ({today_goal}).",
        "Meta de hoje: {today_goal}. Você já fez {today_studied}. Falta pouco para fechar o dia.",
        "O dia ainda não acabou: restam {today_missing} para cumprir a meta de hoje.",
        "Hoje você precisa de {today_goal} e tem {today_studied}. Que tal iniciar uma sessão agora?",
        "Não deixe a meta de hoje escapar — faltam apenas {today_missing}.",
        "Uma sessão de {today_missing} e o dia está salvo. Inicie o cronômetro.",
        "Meta diária em aberto: {today_studied} de {today_goal}. O cronômetro está esperando.",
        "Disciplina é fazer o combinado: {today_missing} para fechar hoje.",
    ],
    "daily_met": [
        "Meta de hoje cumprida ({today_studied})! Mantenha o ritmo amanhã.",
        "Dia fechado: {today_studied} estudados e meta batida. Bom trabalho.",
        "Você cumpriu a meta de hoje. Constância é o que constrói resultado.",
        "Meta diária concluída. Descanse bem e volte amanhã com a mesma energia.",
        "Missão do dia cumprida: {today_studied} de {today_goal}.",
        "Hoje o placar é seu: meta de {today_goal} alcançada.",
        "Mais um dia no verde. Continue assim.",
        "Meta batida! Cada dia cumprido melhora a sua avaliação mensal.",
    ],
    "month_risk": [
        "Atenção: o ritmo está abaixo do necessário para a meta mensal. Você precisa de {required_daily} por dia.",
        "A meta do mês está em risco: faltam {month_remaining} e restam {days_left} dia(s).",
        "Para fechar o mês é preciso estudar em média {required_daily} por dia a partir de hoje.",
        "Seu ritmo atual não alcança a meta mensal. Faltam {month_remaining}.",
        "Meta mensal em risco ({month_percent} concluída). Hora de acelerar.",
        "Restam {days_left} dia(s) e {month_remaining} para a meta do mês. Dá para recuperar, mas é preciso começar já.",
        "O mês está passando e a meta ainda está em {month_percent}. Ajuste o ritmo.",
        "Alerta de ritmo: {required_daily} diários é o que a meta mensal exige agora.",
    ],
    "month_ok": [
        "Meta mensal em {month_percent} — ritmo bom, continue assim.",
        "Você está dentro do ritmo para a meta do mês. Faltam {month_remaining}.",
        "Mês no caminho certo: {month_studied} de {month_goal}.",
        "Bom andamento: a meta mensal pede {required_daily} por dia e você está acompanhando.",
        "Ritmo saudável no mês. Não relaxe agora.",
        "Meta mensal em dia ({month_percent}). Mantenha a regularidade.",
        "Continue consistente: o mês está bem encaminhado.",
        "Progresso mensal sólido. Falta {month_remaining} para completar.",
    ],
    "month_done": [
        "Meta mensal concluída! {month_studied} estudados neste mês.",
        "Você atingiu a meta do mês. Agora é manter a regularidade até o fim.",
        "Meta mensal batida ({month_goal}). Excelente disciplina.",
        "Objetivo do mês cumprido. Que tal manter o ritmo para fechar com avaliação alta?",
        "Meta mensal: concluída. Falta só manter as metas diárias.",
        "Parabéns pelo mês: {month_studied} dedicados aos estudos.",
        "Meta do mês no bolso. Não deixe as metas diárias caírem.",
        "Mês cumprido em tempo. Continue firme.",
    ],
    "objectives_pending": [
        "Você tem {pending_objectives} objetivo(s) pendente(s) no planejamento. O próximo prazo é {next_objective}.",
        "Objetivos em aberto: {pending_objectives}. Cada um pesa na avaliação mensal.",
        "Planejamento em andamento com {pending_objectives} pendência(s). Que tal concluir uma hoje?",
        "Há objetivos esperando por você: {pending_objectives} pendente(s).",
        "Próximo prazo de objetivo: {next_objective}. Organize a semana para cumprir.",
        "Objetivos pendentes: {pending_objectives}. Escolha um e avance.",
        "O planejamento só rende se for executado: {pending_objectives} objetivo(s) por concluir.",
        "Lembrete: {pending_objectives} objetivo(s) ainda sem conclusão.",
    ],
    "objectives_overdue": [
        "{overdue_objectives} objetivo(s) venceram sem conclusão e já pesam na avaliação.",
        "Prazo vencido em {overdue_objectives} objetivo(s). Ainda dá para concluir, mas o atraso fica registrado.",
        "Objetivos atrasados: {overdue_objectives}. Priorize-os para reduzir o prejuízo.",
        "Há {overdue_objectives} objetivo(s) fora do prazo. Concluir agora é melhor do que deixar de lado.",
        "Atraso no planejamento: {overdue_objectives} objetivo(s) encerrado(s) sem conclusão.",
        "O prazo passou para {overdue_objectives} objetivo(s). Ajuste o planejamento da próxima vez.",
        "Cobrança honesta: {overdue_objectives} objetivo(s) vencido(s) ainda pendentes.",
        "Pendências vencidas no planejamento: {overdue_objectives}.",
    ],
    "little_time_left": [
        "Restam apenas {days_left} dia(s) no mês e faltam {month_remaining} para a meta.",
        "Reta final do mês: {days_left} dia(s) e {month_remaining} por estudar.",
        "Pouco tempo: {days_left} dia(s) para fechar a meta mensal.",
        "O mês está acabando — faltam {month_remaining}. Cada hora conta agora.",
        "Contagem regressiva: {days_left} dia(s) restantes no mês.",
        "Últimos dias do mês: {required_daily} por dia resolvem a meta.",
        "Falta pouco para o mês acabar e a meta ainda não foi fechada.",
        "Tempo curto, meta aberta: {month_remaining} em {days_left} dia(s).",
    ],
    "slow_pace": [
        "Sua média diária está em {avg_daily}, abaixo do necessário ({required_daily}).",
        "Ritmo insuficiente: você tem estudado {avg_daily} por dia, mas precisa de {required_daily}.",
        "Média atual de {avg_daily}/dia não fecha a meta. Aumente a dose.",
        "Quem estuda pouco por dia termina o mês devendo. Média atual: {avg_daily}.",
        "O ritmo precisa subir: {avg_daily} por dia hoje contra {required_daily} necessários.",
        "Para alcançar a meta é preciso mais constância do que {avg_daily} diários.",
        "Atenção ao ritmo: a média está abaixo do exigido pelo mês.",
        "Aumente o ritmo — a diferença entre {avg_daily} e {required_daily} diários é a sua meta em risco.",
    ],
    "no_goals": [
        "Defina metas diárias e mensais para o sistema acompanhar o seu desempenho.",
        "Sem metas cadastradas não há o que cobrar. Crie uma meta diária para começar.",
        "Comece pelo simples: uma meta recorrente por dia da semana.",
        "Cadastre uma meta mensal e acompanhe o seu progresso aqui.",
        "Organização começa com metas. Abra a tela de Metas e defina as suas.",
        "Quer estudar com disciplina? Defina quanto tempo por dia.",
        "Sem meta, sem avaliação mensal. Cadastre uma agora.",
        "O dashboard fica mais útil com metas: cadastre as suas.",
    ],
}

SEVERITY = {
    "daily_missed_yesterday": "warn", "daily_pending_today": "info", "daily_met": "good",
    "month_risk": "bad", "month_ok": "good", "month_done": "good",
    "objectives_pending": "info", "objectives_overdue": "bad",
    "little_time_left": "warn", "slow_pace": "warn", "no_goals": "info",
}

PRIORITY = ["objectives_overdue", "month_risk", "little_time_left", "slow_pace",
            "daily_missed_yesterday", "daily_pending_today", "objectives_pending",
            "daily_met", "month_done", "month_ok", "no_goals"]


@dataclass(frozen=True)
class DashboardMessage:
    key: str          # id da variação: "categoria:indice"
    category: str
    severity: str
    text: str


@dataclass
class MessageFacts:
    """Fatos já formatados (strings) + sinalizadores calculados pelo serviço."""
    flags: set
    values: dict


class _SafeDict(dict):
    def __missing__(self, key):
        return "—"


def pick_messages(facts: MessageFacts, recent_keys: Sequence[str] = (),
                  limit: int = 2, rng: Optional[random.Random] = None) -> list[DashboardMessage]:
    rng = rng or random.Random()
    recent = set(recent_keys)
    out: list[DashboardMessage] = []
    for category in PRIORITY:
        if category not in facts.flags:
            continue
        templates = TEMPLATES[category]
        indices = [i for i in range(len(templates)) if f"{category}:{i}" not in recent]
        if not indices:       # todas usadas recentemente: libera a categoria
            indices = list(range(len(templates)))
        idx = rng.choice(indices)
        text = templates[idx].format_map(_SafeDict(facts.values))
        out.append(DashboardMessage(f"{category}:{idx}", category, SEVERITY[category], text))
        if len(out) >= limit:
            break
    return out

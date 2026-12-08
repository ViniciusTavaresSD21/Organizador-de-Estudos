# 4. Regras de negócio

## Estudo e cronômetro
Uma sessão por vez; iniciar/pausar/retomar/cancelar/encerrar. Pausas não contam. Tempo não é editável manualmente. Fechar o programa grava a sessão como **pausada**; na próxima abertura há aviso para continuar ou excluir. Falha/queda: conta apenas até o último batimento (a cada 5 s); intervalo > 120 s (ex.: suspensão do PC) vira pausa automática. Histórico: só textos são editáveis; sem exclusão.

## Metas
- Diária: recorrente por dia da semana + exceções por data. Imutáveis (apenas concluir/excluir). Sem compensação entre dias.
- Mensal: independente das diárias; imutável.
- Calendário: verde = meta cumprida; vermelho = não cumprida (dia já encerrado); neutro = sem meta. O dia de hoje fica "em andamento".

## Projetos
Progresso = requisitos concluídos ÷ total × 100; sem requisitos → "sem progresso definido". Excluir pasta: mover conteúdo para a pasta-pai ou excluir tudo (confirmação).

## Planejamento semanal
Datas livres; um planejamento ativo; objetivos binários com peso; finalizar exige soma = 100%. Prazo vencido encerra o objetivo como está; conclusão tardia mantém a informação de atraso. Modo **flexível** ou **obrigatório**: o obrigatório bloqueia apenas a **criação** de novos objetivos enquanto houver um objetivo obrigatório ativo (pendente e no prazo; só pode haver um por vez); concluir/editar nunca é bloqueado e o bloqueio termina quando o obrigatório vence ou é concluído.

## Avaliação mensal (0–100) — fórmula `v1-media-ponderada`
Média ponderada dos critérios **aplicáveis** no mês, com pesos configuráveis (padrão):
| Critério | Peso | Mede |
|---|---|---|
| Metas diárias | 30 | % de dias com meta cumprida |
| Meta mensal | 20 | % do tempo atingido (limitado a 100) |
| Objetivos | 25 | soma dos pesos concluídos |
| Pontualidade | 10 | % (por peso) concluído no prazo |
| Regularidade | 15 | dias estudados ÷ dias do período, **excluindo** dias já penalizados por meta diária não cumprida (sem dupla penalização) e dias anteriores ao primeiro uso |

Critério não aplicável (ex.: sem meta mensal) **não vira zero**: os pesos restantes são renormalizados. Faixas: ≥90 Excelente; ≥75 Bom; ≥50 Atenção; <50 Ruim; selo adicional "Meta concluída". Ao encerrar o mês grava-se um *snapshot* imutável (critérios e dados). Meses passados sem avaliação são encerrados automaticamente na abertura do programa.

## Índice anual
Média simples das avaliações **encerradas** do ano; meses futuros ou sem avaliação não contam como zero; sem comparação entre anos.

## Acadêmico
Cursos, disciplinas, professores, horários, períodos configuráveis e notas — sem pesos, médias, aprovação ou alertas.

## Mensagens de cobrança
Geradas automaticamente a partir dos dados (11 categorias × 8 modelos), evitando repetição recente; nunca bloqueiam o uso.

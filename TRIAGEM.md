# Triagem de chamados

1. Confirme qual serviço está afetado e quando o problema começou. Registre o
   horário com fuso e descreva o impacto observado, separando fatos de hipóteses.
2. Classifique o impacto:
   - **Crítico:** serviço compartilhado indisponível, sem alternativa conhecida.
   - **Alto:** degradação relevante ou indisponibilidade com alternativa temporária.
   - **Normal:** problema localizado sem bloqueio importante.
3. Registre um responsável e a próxima ação. Se já houver um incidente para
   a mesma causa, associe o novo relato ao chamado original.
4. Registre a recuperação somente após confirmação do usuário ou verificação
   de que o serviço voltou. Anote o que foi verificado e quando.

Não copie credenciais, tokens, endereços internos completos nem dados pessoais
para issues. Use um canal autorizado para evidências que precisem de acesso
restrito.

## Reclassificação

Ao mudar a classificação, anote o impacto anterior, o novo impacto, a
evidência que motivou a mudança e o horário. Se surgir um relato de falha
de usuário durante um alerta de coleta, confirme esse fluxo separadamente
antes de atribuir os dois sinais à mesma causa.

## Passagem de turno

Se o problema voltar, vincule o novo relato ao chamado anterior. Registre
quando o serviço voltou a falhar e confirme de novo o impacto antes de repetir
a mesma ação: o sintoma pode ser igual mesmo quando a causa mudou.

Antes de repassar um chamado, registre o impacto conhecido, a última evidência
válida, as verificações já feitas, o responsável atual e a próxima ação com
prazo. Indique explicitamente o que ainda não foi confirmado. Veja um exemplo
no [exercício do coletor](CASO-01.md).

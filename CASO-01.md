# Caso 01 — Coletor sem acesso à aplicação

Exercício de mesa, sem ambiente externo. Serviços e horários fictícios.
Objetivo: decidir se há uma indisponibilidade ou perda de visibilidade.

## Chamado inicial

**09:10 (UTC−03), ambiente de teste.** O painel deixou de receber a
verificação HTTP da aplicação de chamados. A última resposta foi HTTP 200 às
09:05. Não há relato de falha de usuário. Impacto conhecido: equipe sem
visibilidade pelo coletor. Classificação inicial: **normal**, com reavaliação
imediata se os usuários também não conseguirem acessar o serviço.

| Horário | Evidência fornecida para o exercício | Interpretação |
| --- | --- | --- |
| 09:12 | O navegador de um usuário de teste abre a página e consulta um chamado fictício | O fluxo verificado funciona por esse caminho; não prova que todo o serviço está saudável |
| 09:13 | O coletor tenta acessar a rota de saúde e excede o prazo de 3 s | O coletor está **sem dados recentes**; ainda não é falha confirmada da aplicação |
| 09:15 | A mesma rota retorna HTTP 200 pela estação autorizada do suporte | O problema está restrito ao caminho de coleta observado |
| 09:19 | N2 confirma que o destino de teste ficou fora da configuração autorizada do coletor | Causa confirmada no exercício; solicitar correção ao responsável, sem contornar controles |
| 09:28 | Após a correção, duas coletas consecutivas retornam HTTP 200; a consulta de teste permanece funcional | Recuperação verificada em ambos os caminhos observados |

## Passagem de turno e fechamento

**N1 → N2:** encaminhe serviço, hora da última coleta, horários e resultados
das verificações, prazo observado e impacto conhecido. Não encaminhe chaves,
dados de usuários ou logs originais por canais públicos.

**Critério de fechamento:** registrar hora da recuperação, confirmar duas
coletas válidas e repetir a consulta do usuário de teste. Se a consulta falhar,
não encerrar só porque o painel voltou a ficar verde. Como prevenção, propor
um alerta separado para coleta atrasada.

### Exemplo de repasse às 09:15

> Aplicação de chamados, ambiente de teste (UTC−03): última coleta válida
> às 09:05. O coletor excedeu o prazo de 3 s às 09:13; a estação de suporte
> recebeu HTTP 200 às 09:15. A consulta de teste funcionou às 09:12.
> Impacto conhecido: ausência de dados recentes no painel. Próxima ação:
> N2 verificar a configuração autorizada do coletor; causa ainda não confirmada.

### Variação: o painel voltou, mas a consulta falha

Se a coleta voltar às 09:28 e a consulta do usuário falhar, mantenha o
chamado aberto. Registre a recuperação do coletor separadamente do impacto
no fluxo do usuário e reavalie a classificação com o N2.

Use [Triagem](TRIAGEM.md) e [Sinais de monitoramento](MONITORAMENTO.md) para
discutir o que mudaria se o usuário também recebesse erro ou se apenas ICMP
respondesse.

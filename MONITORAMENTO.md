# Sinais de monitoramento

| Serviço | Verificação inicial | O que o sinal não comprova |
| --- | --- | --- |
| Servidor | Resposta da rota de saúde esperada da aplicação | Uma resposta ICMP não indica que a aplicação está pronta |
| Switch | Estado da interface gerenciada e erros recentes | Interface ativa não garante tráfego ponta a ponta |
| Banco | Conexão com conta de leitura e consulta simples, como `SELECT 1` | Não indica que todas as consultas de produção respondem |

Cada verificação deve ter um prazo e registrar horário, duração e resultado
sem armazenar credenciais. Uma falha na coleta não prova indisponibilidade:
diferencie **saudável**, **falha verificada** e **sem dados recentes**. Mostre
o horário da última verificação, inclusive quando nenhum teste recente tiver
sido concluído.

Ao abrir um chamado por atraso na coleta, registre a idade da última amostra
válida e a frequência esperada da verificação. Se outra estação responder,
registre esse resultado separadamente: ele não atualiza a amostra do coletor.

Para testar uma coleta programada, simule duas execuções: uma com resposta
válida e outra sem resposta. Na segunda, o horário da última amostra válida
deve permanecer o mesmo, enquanto a tentativa malsucedida recebe seu próprio
horário e resultado.

Valide primeiro com serviços de teste e simule perda de resposta, erro de
autenticação e perda de acesso ao coletor antes de habilitar notificações.

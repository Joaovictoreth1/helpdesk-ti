# Helpdesk TI

Projeto de um painel de chamados de TI para acompanhar solicitações e
incidentes em servidores, switches e bancos de dados.

## Estado do projeto

O repositório ainda não contém uma aplicação executável, conectores de
monitoramento nem um banco de dados configurado. Não há serviço local para
subir nem dados de demonstração para importar.

## Escopo inicial

- Registrar chamados com serviço afetado, impacto e responsável.
- Acompanhar o atendimento até a resolução e preservar o histórico.
- Mostrar o estado dos serviços monitorados e a hora da última verificação;
  ausência de dados não significa que o serviço está saudável.

As verificações devem ser somente leitura. Não use credenciais administrativas
nem dados reais de usuários em demonstrações, issues ou exemplos.

### Fora do escopo inicial

O painel não corrige falhas automaticamente, não executa comandos nos
equipamentos e não substitui a validação do responsável pelo serviço.
Registre recomendações no chamado e encaminhe mudanças ao N2.


## Exemplo para entrevista de suporte N1/N2

[Incidente simulado: coletor sem acesso à aplicação](CASO-01.md).
O exercício mostra como confirmar o impacto, distinguir ausência de sinal de
falha e documentar a passagem de turno. Todos os dados são fictícios.

Para praticar, leia a tabela do caso até 09:15 e escreva uma passagem N1 → N2
antes de consultar o desfecho. Inclua o que funcionou, o que falhou, a última
verificação válida e o impacto conhecido. Confira sua resposta com o critério
de fechamento do caso.

Use o [roteiro de triagem](TRIAGEM.md) para classificar o chamado e a
[referência de monitoramento](MONITORAMENTO.md) para interpretar sinais
ausentes. O [modelo de incidente](.github/ISSUE_TEMPLATE/incidente.md) serve
para registrar o exercício sem publicar dados reais.

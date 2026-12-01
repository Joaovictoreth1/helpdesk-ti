# Helpdesk TI

Painel interno para registrar e acompanhar chamados de TI e verificar a disponibilidade de servidores, switches e bancos PostgreSQL. A demonstração usa dados fictícios; nenhuma infraestrutura do Grupo GR é acessada ou necessária.

## Demonstração local

Requisitos: Python 3.12 e acesso à internet para instalar as dependências. A interface tem estilos locais, Tailwind via CDN para desenvolvimento e Chart.js; sem o Chart.js, os dados do gráfico de volume são exibidos em texto.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 8000
```

Acesse **http://localhost:8000/**. A senha de todos os usuários fictícios é **`DemoHelpdesk2026!`**.

| Usuário demo | Grupo | Acesso |
|---|---|---|
| `demo` ou `gestor` | gestor | Toda a fila, relatórios, exportação CSV e arquivamento via API |
| `tecnico` | técnico | Toda a fila, atribuição, status e comentários internos |
| `solicitante` | solicitante | Cria e acompanha somente seus chamados, comenta publicamente e avalia o atendimento |

Contas sem grupo de operação também ficam restritas aos próprios chamados. Use essas contas somente na demo. A carga cria chamados, artigos, avaliações e quatro dispositivos fictícios, incluindo um switch indisponível.

### Docker Compose (Django + PostgreSQL)

```bash
cp .env.example .env     # pule se já tiver um .env
# Edite .env e defina POSTGRES_PASSWORD com uma senha local exclusiva
docker compose up --build -d
docker compose exec web python manage.py seed_demo
```

O Compose usa PostgreSQL independentemente de `DB_ENGINE` no `.env` e mantém os dados no volume `postgres-data` e os arquivos em `attachments`. Fora do Compose, defina `DB_ENGINE=postgresql` e os parâmetros `POSTGRES_*` para trocar o SQLite por um PostgreSQL existente. O PostgreSQL monitorado não precisa ser o mesmo usado para armazenar os chamados.

## Como funciona

- **Chamados:** lista com filtros, busca e Kanban por status. Técnicos e gestores podem arrastar cartões ou usar o seletor. A trilha de auditoria mostra as alterações de campos feitas pelo aplicativo.
- **Atendimento:** procure artigos por categoria e receba sugestões ao abrir o chamado. Anexe PDF, PNG, JPEG ou TXT (UTF-8), até 5 MB, no chamado ou no comentário. Comentários internos e seus anexos ficam restritos à equipe. O solicitante pode avaliar um chamado finalizado com nota de 1 a 5 e comentário.
- **Dashboard e relatórios:** acompanhe chamados em aberto, SLAs, tempo médio e satisfação (CSAT). Gestores filtram relatórios pela data de abertura, com SLA cumprido, MTTR, idade da fila, desempenho por responsável e CSV. SLA cumprido exige primeira resposta e resolução dentro dos prazos; o MTTR é o tempo corrido até a resolução. Horário: São Paulo.
- **Infraestrutura:** `monitorar` é responsável pelas verificações; o endpoint autenticado `/api/status/` apenas lê a última verificação de cada dispositivo habilitado. O navegador consulta esse endpoint a cada 30 segundos; mantenha o processo de monitoramento ativo para renovar os dados.

```bash
python manage.py monitorar --once
python manage.py monitorar --loop --interval 30
python manage.py escalar_sla
# No Compose, execute o monitor em um terminal separado:
docker compose exec web python manage.py monitorar --loop --interval 30
```

### SLA e notificações

| Prioridade | Primeira resposta | Resolução |
|---|---:|---:|
| Baixa | 8 h | 72 h |
| Média | 4 h | 24 h |
| Alta | 2 h | 8 h |
| Crítica | 30 min | 2 h |

Os prazos usam horas corridas desde a abertura e pausam enquanto o chamado está **Aguardando**. A primeira resposta é um comentário público da equipe ou uma alteração de status pela equipe. O painel sinaliza risco após 80% do prazo consumido. Agende `escalar_sla` no ambiente para avisar os gestores com e-mail cadastrado na primeira violação por chamado. A abertura, atribuição e alteração de status também disparam e-mails; o backend padrão escreve no console. Para SMTP, configure as variáveis `DJANGO_EMAIL_*`.

### API REST

A documentação OpenAPI interativa está em **/api/docs/**. A API em **/api/v1/tickets/** aceita `Authorization: Token <token>`. Gere tokens pelo Django Admin para contas individuais; guarde-os como credenciais e revogue tokens não usados. Comentários e status ficam em `/api/v1/tickets/<id>/comments/` e `/api/v1/tickets/<id>/status/`. As mesmas regras de acesso se aplicam; o DELETE do gestor arquiva o chamado e mantém a auditoria.

## Conectar à infraestrutura real

Use uma instância separada da demonstração. Com autorização da equipe responsável, execute em uma rede que alcance exclusivamente os equipamentos autorizados, faça backup da base e configure um segredo Django próprio. Desative `MONITOR_DEMO` e crie um administrador com `python manage.py createsuperuser`. Cadastre os dispositivos em **/admin/**:

| Tipo | Parâmetros | O que é verificado |
|---|---|---|
| Servidor | DNS/IP e porta de um serviço, como 443 | Conexão TCP e tempo necessário para estabelecer a conexão |
| Switch | DNS/IP, porta UDP (geralmente 161) e comunidade SNMP v2c somente leitura | `sysName`, `sysUpTime` e amostra de até 32 estados operacionais de interfaces |
| Switch sem SNMP | DNS/IP e porta TCP que o equipamento realmente ofereça | Somente conectividade TCP; não use 161 para esse teste a menos que o equipamento ofereça um serviço TCP nessa porta |
| Banco | DNS/IP, porta (geralmente 5432) e referência de credenciais, como `ERP` | `SELECT 1`, versão e contagem de sessões ativas visíveis ao usuário de monitoramento |

Para o switch, prefira informar a referência `CORE` e definir `MONITOR_CORE_COMMUNITY` no ambiente. A comunidade é transmitida sem criptografia pelo SNMP v2c: use apenas em uma rede de gerenciamento restrita. O campo opcional de comunidade no admin é armazenado na base e não deve conter segredos de produção se você puder usar a variável de ambiente.

Para o banco, configure `MONITOR_ERP_USER`, `MONITOR_ERP_PASSWORD` e `MONITOR_ERP_DBNAME` no ambiente. Use uma conta separada com acesso mínimo, sem permissões de escrita. O cliente usa `sslmode=verify-full` por padrão; forneça `MONITOR_ERP_SSLROOTCERT` quando necessária uma CA específica. A consulta conta as sessões ativas visíveis, incluindo a própria consulta de verificação.

Defina `MONITOR_AUTO_TICKET=1` se quiser abrir um chamado crítico na primeira falha e após cada nova queda depois de uma recuperação. Falhas consecutivas não geram novos chamados. O histórico simulado não é usado como estado real. A indicação de hora no painel permite reconhecer a última leitura; um monitor parado não equivale a um dispositivo indisponível.

**Antes de um piloto:** não exponha o servidor de desenvolvimento ou a base demo. Configure `DJANGO_DEBUG=0`, segredo próprio, hosts permitidos, HTTPS e um servidor WSGI. A configuração de produção ativa cookies seguros, redirecionamento HTTPS, HSTS e CSP. Em implantação com múltiplos processos, aplique também o limite de login no proxy: o limite local usa cache por processo. Os anexos não são públicos; use armazenamento privado, política de retenção e uma etapa antivírus antes de lidar com arquivos reais. Alinhe permissões de monitoramento, acesso aos grupos e backups com o time de TI. Não versione `.env` nem credenciais reais.

## Capturas de tela

![Visão geral com indicadores e gráficos](docs/screenshots/dashboard.png)

![Cartões de monitoramento com detalhes dos equipamentos](docs/screenshots/monitoramento.png)

![Quadro Kanban no tema escuro](docs/screenshots/kanban.png)

## Testes

```bash
DJANGO_SSL_REDIRECT=0 python manage.py test
python manage.py makemigrations --check --dry-run
```

A CI roda com SQLite. Os testes cobrem SLA e escalonamento, escopo por perfil, auditoria, Kanban, base de conhecimento, CSAT, relatórios, anexos privados, segurança do login, API com token e monitoramento com sondas simuladas.

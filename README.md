# Helpdesk TI

Painel interno para registrar e acompanhar chamados de TI e verificar a disponibilidade de servidores, switches e bancos PostgreSQL. A demonstração usa dados fictícios; nenhuma infraestrutura do Grupo GR é acessada ou necessária.

## Demonstração local

Requisitos: Python 3.12 e acesso à internet para instalar as dependências. A interface usa Tailwind via CDN e Chart.js; sem o Chart.js, os valores do gráfico de volume são exibidos em texto.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 8000
```

Acesse **http://localhost:8000/**. Entre com **demo** / **DemoHelpdesk2026!**. Use essa conta somente em uma base de demonstração. A carga cria chamados de vários setores e quatro equipamentos, incluindo um switch indisponível.

### Docker Compose (Django + PostgreSQL)

```bash
cp .env.example .env     # pule se já tiver um .env
# Edite .env e defina POSTGRES_PASSWORD com uma senha local exclusiva
docker compose up --build -d
docker compose exec web python manage.py seed_demo
```

O Compose usa PostgreSQL independentemente de `DB_ENGINE` no `.env` e mantém os dados no volume `postgres-data`. Fora do Compose, defina `DB_ENGINE=postgresql` e os parâmetros `POSTGRES_*` para trocar o SQLite por um PostgreSQL existente. O PostgreSQL monitorado não precisa ser o mesmo usado para armazenar os chamados.

## Como funciona

- **Chamados:** crie, pesquise por título, descrição ou número, filtre por status, prioridade, setor ou categoria, atribua um responsável e registre comentários. O SLA é contado em horas corridas a partir da abertura: baixa **72h**, média **24h**, alta **8h**, crítica **2h**. Resolução ou fechamento interrompem o SLA; reabrir volta a usar o prazo original.
- **Dashboard:** mostra chamados não concluídos, SLAs vencidos, resoluções de hoje e duração média dos chamados concluídos. Os gráficos mostram status, setor e abertura por dia nos últimos 14 dias. As datas usam o horário de São Paulo.
- **Infraestrutura:** `monitorar` é responsável pelas verificações; o endpoint autenticado `/api/status/` apenas lê a última verificação de cada dispositivo habilitado. O navegador consulta esse endpoint a cada 30 segundos; mantenha o processo de monitoramento ativo para renovar os dados.

```bash
python manage.py monitorar --once
python manage.py monitorar --loop --interval 30
# No Compose, execute o monitor em um terminal separado:
docker compose exec web python manage.py monitorar --loop --interval 30
```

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

**Escopo deste protótipo:** todos os usuários autenticados compartilham os chamados. Não exponha o servidor de desenvolvimento ou a base demo. Antes de um piloto corporativo, combine com o time de TI o controle de acesso, a retenção dos dados, as permissões de monitoramento e a implantação com HTTPS/servidor WSGI apropriado. Não versione `.env` nem credenciais reais.

## Capturas de tela

![Visão geral com indicadores e gráficos](docs/screenshots/dashboard.png)

![Cartões de monitoramento com detalhes dos equipamentos](docs/screenshots/monitoramento.png)

## Testes

```bash
python manage.py test
python manage.py makemigrations --check --dry-run
```

A CI roda com SQLite. Os testes cobrem SLA, autenticação, fluxo de chamados, métricas, endpoint autenticado, sondas com mocks e a criação opcional de incidentes.

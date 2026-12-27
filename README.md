# Artex MCP

Servidor **MCP (Model Context Protocol)** leve e otimizado para economia de tokens (**apenas 4 tools**) que conecta qualquer IDE ou cliente compatível com MCP (Antigravity, Claude Desktop, Cursor, Windsurf, OpenCode, etc.) aos containers Docker do **ARTEX** (`artex` e `artex_db`).

Em vez de carregar dezenas de schemas pesados na janela de contexto a cada mensagem, o **Artex MCP** expõe apenas 4 ferramentas essenciais: descoberta sob demanda do catálogo do ARTEX, execução controlada no container com truncamento automático de saída, leitura paginada de logs e acesso à API REST e ao PostgreSQL do ARTEX.

---

## Sumário

- [Por que usar o Artex MCP?](#por-que-usar-o-artex-mcp)
- [Arquitetura](#arquitetura)
- [Pré-requisitos](#pré-requisitos)
- [Instalação](#instalação)
  - [Opção 1: Usando `uv` (Recomendado)](#opção-1-usando-uv-recomendado)
  - [Opção 2: Usando `pip` tradicional](#opção-2-usando-pip-tradicional)
- [Configuração das Variáveis de Ambiente](#configuração-das-variáveis-de-ambiente)
- [Configuração nos Clientes MCP](#configuração-nos-clientes-mcp)
  - [Antigravity IDE / Cursor / Claude Desktop / Windsurf](#antigravity-ide--cursor--claude-desktop--windsurf)
  - [OpenCode (`opencode.json`)](#opencode-opencodejson)
- [Ferramentas Disponíveis (4 Tools)](#ferramentas-disponíveis-4-tools)
  - [1. `artex_catalog`](#1-artex_catalog)
  - [2. `artex_exec`](#2-artex_exec)
  - [3. `artex_read_output`](#3-artex_read_output)
  - [4. `artex_api`](#4-artex_api)
- [Desenvolvimento e Testes](#desenvolvimento-e-testes)
- [Solução de Problemas](#solução-de-problemas)
- [Licença](#licença)

---

## Por que usar o Artex MCP?

- **Economia máxima de tokens:** evita injetar 60+ schemas individuais no prompt inicial. O agente consulta o catálogo (`artex_catalog`) somente quando precisa de uma ferramenta específica.
- **Controle de saída grande:** saídas extensas do terminal são truncadas automaticamente no retorno (padrão: 60 linhas / 4000 caracteres) e salvas em arquivo local para leitura paginada via `artex_read_output`.
- **Use a LLM da sua própria IDE:** permite orquestrar as ferramentas do container e consultar/gerenciar o banco e a API do ARTEX diretamente pelo modelo da sua IDE.
- **Proteção contra path traversal e containers pausados:** verifica o status do container antes de executar comandos e restringe a leitura de logs ao diretório de saída configurado.

---

## Arquitetura

```text
+---------------------------+        stdio (MCP)        +----------------------+
| Cliente MCP / IDE         | <-----------------------> |      artex-mcp       |
| (Antigravity, Cursor...)  |                           |  (4 tools Python)    |
+---------------------------+                           +----------+-----------+
                                                                   |
                          +----------------------------------------+----------------------------------------+
                          |                                        |                                        |
                          v                                        v                                        v
            +---------------------------+            +---------------------------+            +---------------------------+
            |   docker exec -> artex    |            |  psql via docker exec     |            |  API REST (HTTP :10000)   |
            |   Execução de comandos    |            |  Catálogo, tasks, assets  |            |  /api/health, /api/tasks  |
            +---------------------------+            +---------------------------+            +---------------------------+
```

---

## Pré-requisitos

Antes de instalar o **Artex MCP**, garanta que você possui:

1. **Python 3.11 ou superior** instalado (`python --version`).
2. **Docker** instalado e em execução (`docker ps` funcionando no terminal).
3. **Containers do ARTEX** ativos na máquina:
   - Container da aplicação ARTEX (nome padrão: `artex`).
   - Container do PostgreSQL do ARTEX (nome padrão: `artex_db`).
   - *(Opcional)* Se os seus containers tiverem outros nomes, basta ajustar `ARTEX_CONTAINER` e `ARTEX_DB_CONTAINER`.
4. **Git** instalado para clonar o repositório.
5. *(Opcional, recomendado)* **`uv`** para criação rápida do ambiente virtual.

---

## Instalação

Clone este repositório para uma pasta da sua preferência:

```bash
git clone https://github.com/nks1097/artex-mcp.git
cd artex-mcp
```

### Opção 1: Usando `uv` (Recomendado)

**Windows (PowerShell):**

```powershell
uv venv
uv pip install -e ".[dev]"
```

**Linux / macOS:**

```bash
uv venv
uv pip install -e ".[dev]"
```

### Opção 2: Usando `pip` tradicional

**Windows (PowerShell):**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

**Linux / macOS:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

---

## Configuração das Variáveis de Ambiente

Copie o arquivo de exemplo para criar o seu `.env`:

**Windows (PowerShell):**

```powershell
Copy-Item .env.example .env
```

**Linux / macOS:**

```bash
cp .env.example .env
```

Edite o `.env` conforme o seu ambiente (ou passe as variáveis diretamente no JSON do seu cliente MCP).

**Exemplo completo de arquivo `.env`:**

```dotenv
# Containers Docker da stack do ARTEX
ARTEX_CONTAINER=artex
ARTEX_DB_CONTAINER=artex_db

# URL da interface web / API REST do ARTEX no host
ARTEX_API_URL=http://127.0.0.1:10000

# Credenciais do painel ARTEX (necessárias para rotas protegidas /api/*)
ARTEX_API_USERNAME=seu_usuario
ARTEX_API_PASSWORD=sua_senha_aqui

# Comportamento, timeouts (em segundos) e limites para economia de tokens
ARTEX_AUTO_UNPAUSE=false
ARTEX_DEFAULT_TIMEOUT=3600
ARTEX_MAX_TIMEOUT=3600
ARTEX_HTTP_TIMEOUT=3600
ARTEX_DB_TIMEOUT=3600
ARTEX_PREVIEW_LINES=60
ARTEX_PREVIEW_CHARS=4000
ARTEX_OUTPUT_DIR=outputs
```

| Variável | Padrão | Descrição |
| :--- | :--- | :--- |
| `ARTEX_CONTAINER` | `artex` | Nome do container principal do ARTEX onde `artex_exec` executará os comandos. |
| `ARTEX_DB_CONTAINER` | `artex_db` | Nome do container PostgreSQL onde `artex_catalog` e `artex_api` consultam os dados. |
| `ARTEX_API_URL` | `http://127.0.0.1:10000` | URL base da interface/API REST do ARTEX exposta no host. |
| `ARTEX_API_USERNAME` | *(vazio)* | Usuário do painel ARTEX (necessário para rotas protegidas como `http_get` / `http_post` em `/api/*`). |
| `ARTEX_API_PASSWORD` | *(vazio)* | Senha do painel ARTEX para autenticação JWT automática. |
| `ARTEX_AUTO_UNPAUSE` | `false` | Se `true`, executa `docker unpause` automaticamente caso o container esteja pausado. |
| `ARTEX_DEFAULT_TIMEOUT` | `3600` | Timeout padrão (em segundos) para comandos e inspeção do container (`1` a `7200`). |
| `ARTEX_MAX_TIMEOUT` | `3600` | Timeout máximo permitido (em segundos) para `artex_exec` (`10` a `7200`). |
| `ARTEX_HTTP_TIMEOUT` | `3600` | Timeout (em segundos) das requisições HTTP feitas pela `artex_api` (`1` a `7200`). |
| `ARTEX_DB_TIMEOUT` | `3600` | Timeout (em segundos) das consultas ao PostgreSQL no `artex_db` (`1` a `7200`). |
| `ARTEX_PREVIEW_LINES` | `60` | Máximo de linhas retornadas diretamente no preview do `artex_exec` (`5` a `500`). |
| `ARTEX_PREVIEW_CHARS` | `4000` | Máximo de caracteres retornados no preview (`500` a `50000`). |
| `ARTEX_OUTPUT_DIR` | `outputs` | Pasta onde os logs completos de saídas truncadas são salvos. |

> **Dica de segurança:** Nunca faça commit do seu arquivo `.env` nem compartilhe arquivos de configuração contendo `ARTEX_API_PASSWORD`.

---

## Configuração nos Clientes MCP

### Antigravity IDE / Cursor / Claude Desktop / Windsurf

Adicione o bloco abaixo dentro de `"mcpServers"` no arquivo de configuração MCP do seu cliente (no Antigravity, o `mcp_config.json`), substituindo os caminhos e credenciais pelos do seu ambiente:

**Exemplo no Windows:**

```json
{
  "mcpServers": {
    "artex-mcp": {
      "command": "C:\\caminho\\para\\artex-mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "artex_mcp"],
      "cwd": "C:\\caminho\\para\\artex-mcp",
      "disabled": false,
      "env": {
        "ARTEX_CONTAINER": "artex",
        "ARTEX_DB_CONTAINER": "artex_db",
        "ARTEX_API_URL": "http://127.0.0.1:10000",
        "ARTEX_API_USERNAME": "SEU_USUARIO",
        "ARTEX_API_PASSWORD": "SUA_SENHA",
        "ARTEX_AUTO_UNPAUSE": "false",
        "ARTEX_DEFAULT_TIMEOUT": "3600",
        "ARTEX_MAX_TIMEOUT": "3600",
        "ARTEX_HTTP_TIMEOUT": "3600",
        "ARTEX_DB_TIMEOUT": "3600",
        "FASTMCP_LOG_LEVEL": "CRITICAL",
        "FASTMCP_SHOW_SERVER_BANNER": "false",
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

**Exemplo no Linux / macOS:**

```json
{
  "mcpServers": {
    "artex-mcp": {
      "command": "/caminho/para/artex-mcp/.venv/bin/python",
      "args": ["-m", "artex_mcp"],
      "cwd": "/caminho/para/artex-mcp",
      "env": {
        "ARTEX_CONTAINER": "artex",
        "ARTEX_DB_CONTAINER": "artex_db",
        "ARTEX_API_URL": "http://127.0.0.1:10000",
        "ARTEX_API_USERNAME": "SEU_USUARIO",
        "ARTEX_API_PASSWORD": "SUA_SENHA",
        "FASTMCP_LOG_LEVEL": "CRITICAL",
        "FASTMCP_SHOW_SERVER_BANNER": "false",
        "PYTHONIOENCODING": "utf-8"
      }
    }
  }
}
```

### OpenCode (`opencode.json`)

```json
{
  "mcp": {
    "artex-mcp": {
      "type": "local",
      "command": [
        "C:\\caminho\\para\\artex-mcp\\.venv\\Scripts\\python.exe",
        "-m",
        "artex_mcp"
      ],
      "environment": {
        "ARTEX_CONTAINER": "artex",
        "ARTEX_DB_CONTAINER": "artex_db",
        "ARTEX_API_URL": "http://127.0.0.1:10000",
        "ARTEX_API_USERNAME": "SEU_USUARIO",
        "ARTEX_API_PASSWORD": "SUA_SENHA",
        "FASTMCP_LOG_LEVEL": "CRITICAL",
        "FASTMCP_SHOW_SERVER_BANNER": "false",
        "PYTHONIOENCODING": "utf-8"
      },
      "enabled": true
    }
  }
}
```

Após salvar a configuração, **recarregue os servidores MCP** na IDE (ou reinicie o cliente).

---

## Ferramentas Disponíveis (4 Tools)

### 1. `artex_catalog`

Pesquisa sob demanda na tabela `tools` do `artex_db` (ferramentas `shell` e `builtin` habilitadas no ARTEX).

- **Parâmetros:**
  - `query` (`string`, opcional): trecho para buscar no nome (`key`) ou descrição.
  - `kind` (`"all" | "shell" | "builtin"`, padrão `"all"`): filtra pelo tipo de ferramenta.
  - `limit` (`int`, padrão `20`, máximo `50`): quando `<= 5`, retorna a descrição completa; acima disso, retorna um resumo de 200 caracteres.

**Exemplo:**
```json
{ "query": "tshark", "kind": "shell", "limit": 5 }
```

### 2. `artex_exec`

Executa comandos dentro do container `artex` via `docker exec -w <workdir> <container> sh -lc <command>`.

- **Parâmetros:**
  - `command` (`string`, obrigatório): comando shell a ser executado no container.
  - `timeout_seconds` (`int`, padrão `3600`): tempo limite da execução (limitado por `ARTEX_MAX_TIMEOUT`).
  - `workdir` (`string`, padrão `"/app"`): diretório de trabalho dentro do container.

Se a saída exceder `ARTEX_PREVIEW_LINES` ou `ARTEX_PREVIEW_CHARS` (ou houver timeout), o log completo é salvo automaticamente em `ARTEX_OUTPUT_DIR` e o campo `output_file` é retornado.

### 3. `artex_read_output`

Lê em partes (paginado por linha) os arquivos de saída gerados pelo `artex_exec`.

- **Parâmetros:**
  - `file_path` (`string`, obrigatório): caminho ou nome do arquivo retornado em `output_file`.
  - `start_line` (`int`, padrão `1`): linha inicial (base 1).
  - `max_lines` (`int`, padrão `100`, máximo `300`): quantidade de linhas por página.

### 4. `artex_api`

Consulta informações consolidadas do ARTEX no PostgreSQL ou chama endpoints da API REST (`/api/...`) com login JWT automático.

- **Parâmetros:**
  - `action` (`string`, obrigatório):
    - `"health"` — status dos containers (`artex`, `artex_db`) e `GET /api/health`
    - `"summary"` — contagem de ferramentas ativas, MCPs, tasks, assets, findings e snapshots de tráfego
    - `"tasks"` — lista tasks do banco (`limit`, `offset`)
    - `"assets"` — lista assets descobertos (`limit`, `offset`)
    - `"findings"` — lista findings registrados (`limit`, `offset`)
    - `"mcp_servers"` — lista servidores MCP cadastrados no ARTEX
    - `"traffic_hosts"` — hosts capturados pelo proxy gravador do ARTEX
    - `"http_get"` — faz `GET` autenticado em qualquer rota `/api/...`
    - `"http_post"` — faz `POST` autenticado em qualquer rota `/api/...`
  - `params` (`object`, opcional): parâmetros adicionais, como `{"limit": 20, "offset": 0}` ou `{"path": "/api/tasks", "body": {...}}`.

---

## Desenvolvimento e Testes

Com o ambiente virtual ativo, execute os testes unitários e o linter (`ruff`):

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\ruff.exe check src tests
```

**Linux / macOS:**

```bash
.venv/bin/pytest -v
.venv/bin/ruff check src tests
```

---

## Solução de Problemas

- **`Container 'artex' is not running (status=paused)`**
  O Docker Desktop pausou o container ou ele foi pausado manualmente. Rode `docker unpause artex artex_db` ou defina `ARTEX_AUTO_UNPAUSE=true` no `.env`.
- **`401 unauthorized` nas ações `http_get` / `http_post`**
  Configure `ARTEX_API_USERNAME` e `ARTEX_API_PASSWORD` com o mesmo login usado na interface web do ARTEX (`http://127.0.0.1:10000`) e recarregue o MCP.
- **O cliente MCP não carrega o servidor / erro de JSON**
  Confirme que `FASTMCP_LOG_LEVEL=CRITICAL` e `FASTMCP_SHOW_SERVER_BANNER=false` estão definidos no `env` para evitar mensagens extras na saída `stdio`, e verifique se `cwd` aponta para a raiz do repositório.
- **Erro `psql` ao chamar `artex_catalog` ou `artex_api`**
  Garanta que o container `artex_db` está em execução (`docker ps`) e que o nome corresponde ao valor de `ARTEX_DB_CONTAINER`.

---

## Aviso de Uso Responsável

Utilize o ARTEX e este servidor MCP exclusivamente em ambientes próprios, laboratórios ou sistemas com autorização explícita e documentada.

## Licença

Distribuído sob a licença [MIT](LICENSE).

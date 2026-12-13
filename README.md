# bnpl-tracker

A Buy Now, Pay Later tracker. A purchase with a provider such as Klarna, Afterpay or PayPal Pay in 3 is split into instalments, each with a due date. The tracker records those purchases, marks instalments paid, detects late payments and their fees, reminds you when an instalment is due soon or overdue, and shows the total debt per provider and per month.

## Team

| Member | Module | Shared job |
| --- | --- | --- |
| Teun Schulten | `purchases` — record purchases and split them into instalments | Cloud deployment (Azure) |
| Carolina Romo | `providers` — BNPL providers (Klarna, Afterpay, PayPal Pay in 3) and their rules (number of instalments, fees) | Documentation and board |
| Justin Van Vuren | `schedule` — due dates, marking instalments paid, upcoming payments | Database |
| Adrián Bernal | `fees` — detect late payments and calculate late fees | Containers and configuration (Docker Compose) |
| Apollo Brown | `overview` — total debt per provider and per month | Continuous integration |
| Máximo Beras-Goico | `reminders` — alerts for instalments that are due soon or overdue | Frontend shell and dashboard |

The shared-job column is the split agreed on 8 December 2026 for Milestone 3. Code review is not a separate shared job: every member reviews teammates' pull requests.

Each member owns one module, as a package under `src/bnpl/<module>/`. The package has a docstring that names the responsibility and the owner; the owner implements the domain logic, the module's database table, the FastAPI router and, later, the page. `models` is the shared data model and `db` is the shared database (Justin Van Vuren). `cli` is the command line that will call the modules (Máximo Beras-Goico). `api` is the one FastAPI application that includes every module's router.

## Conventions

This is the team's agreement for how the product is built. Follow it in every module.

### Stack

- Python 3.14 (pinned in `.python-version`) and [uv](https://docs.astral.sh/uv/)
- SQLAlchemy for the shared database. The default is a local SQLite file (`bnpl.db`). The URL is `DATABASE_URL`, so it can later be a PostgreSQL database on Azure without changing the modules.
- FastAPI for the HTTP API, run with uvicorn
- Ruff for linting, with the rules `E`, `F`, `I`, `B`, `UP` and `SIM`
- GitHub Actions runs `uv run ruff check` and `uv run pytest`, and builds the API and web Docker images, on pull requests and on pushes to `main` (see `.github/workflows/ci.yml`)

### Package names

The application package is `bnpl`, under `src/bnpl/`.

| Package | Owner | Role |
| --- | --- | --- |
| `bnpl.purchases` | Teun Schulten | record purchases and split them into instalments |
| `bnpl.providers` | Carolina Romo | providers and their rules |
| `bnpl.schedule` | Justin Van Vuren | due dates, marking instalments paid, upcoming payments |
| `bnpl.fees` | Adrián Bernal | late payments and late fees |
| `bnpl.overview` | Apollo Brown | total debt per provider and per month |
| `bnpl.reminders` | Máximo Beras-Goico | alerts for instalments due soon or overdue |
| `bnpl.db` | Justin Van Vuren | shared connection, session and declarative base |
| `bnpl.models` | Justin Van Vuren | shared data model |
| `bnpl.api` | shared (see below) | the one FastAPI application |
| `bnpl.cli` | Máximo Beras-Goico | the command line |

`bnpl.api` is the single application the team runs. Each module adds its router there. The include list lives in `bnpl.api` so the team runs one application; the router of each module still belongs to that module's owner. `bnpl.db` is Justin Van Vuren's shared job (database); a minimal skeleton is only there so modules can declare their tables before the full model lands.

### API routes

Every module exposes its HTTP API under `/api/<module>/`. The two endpoints Milestone 2 requires are:

- `POST /api/<module>/` — create an item and write it to the database
- `GET /api/<module>/` — list the items already stored (read from the database)

Hard-coded data does not count. Later endpoints stay under the same prefix, for example `/api/purchases/`. Interactive docs are at `/docs` when the API is running.

### Money and dates

- **Money:** `decimal.Decimal` in Python, never `float`. In SQLite an amount is stored as a whole number of cents (an integer: `100.00` → `10000`), because SQLite has no exact decimal type. In PostgreSQL the same amounts are stored as `NUMERIC`. In the JSON API, amounts are decimal strings, for example `"100.00"`, not JSON numbers.
- **Dates:** `datetime.date` in Python and a SQL `DATE` in the database. In the JSON API, dates are ISO 8601 calendar dates, `YYYY-MM-DD`, for example `"2026-11-25"`.

## Run it

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14 (pinned in `.python-version`).

```sh
uv sync
uv run bnpl
uv run ruff check
```

`uv run bnpl` prints help. Module commands are added as each member implements their package.

Start the API from the repository root:

```sh
uv sync
uv run uvicorn bnpl.api:app --reload
```

The API is at [http://127.0.0.1:8000](http://127.0.0.1:8000), and the interactive docs are at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs). To use another database, set `DATABASE_URL` before you start the server, for example `DATABASE_URL=sqlite:///bnpl.db`. The default is a SQLite file called `bnpl.db` in the folder where you run the command. That file is gitignored.

Pull requests and pushes to `main` run `uv run ruff check` and `uv run pytest`, and build both Docker images (`Dockerfile` and `web/Dockerfile`) without pushing them (see `.github/workflows/ci.yml`). The tests use a temporary SQLite database, so CI does not start PostgreSQL.

## Team rules

How we work in one repository. These rules match the workflow already agreed in Milestone 1, and they are now enforced on `main`.

- **Trunk-based development, not Gitflow.** There is one long-lived branch, `main`. We do not use `develop`, release branches or a second merge into `main`.
- **`main` is protected.** A ruleset named "Protect main" is active on this repository. Changes reach `main` only through a pull request. The pull request needs at least one approving review from another member. The only allowed merge method is **Create a merge commit**. Force-pushes and deleting `main` are blocked. Nobody is on the bypass list, including the repository owner.
- **A short-lived branch per task.** Start the branch from an up-to-date `main`. One branch per issue or per small task, named after the work, for example `feature/purchases`. Delete the branch after it is merged.
- **Small pull requests.** A pull request should do one thing, so it is easy to review. Each module arrives through its own reviewed pull request.
- **Every pull request is reviewed.** At least one other member reads and approves the change before it is merged. The author does not approve their own work and does not merge without that review.
- **Bring `main` in often.** While a branch is open, merge `main` into it (or rebase it onto `main`) so the branch does not drift. Merge back into `main` in small, frequent steps, not in a long-lived feature branch at the end.
- **Do not push commits directly to `main`,** and do not change history on `main`.

## Run it with Docker

You need Docker Desktop running.

1. Copy `.env.example` to `.env` and choose a password for the local database.
2. Start the API and PostgreSQL:

   ```
   docker compose up --build
   ```

3. Open http://localhost:8080 for the web page, or http://localhost:8000/docs for the API.

The data lives in the `pgdata` volume, so it survives a restart. To start from an empty database, run `docker compose down -v`.

## Cloud deployment (Azure)

The product runs on Azure in the resource group `rg-smd-g7` (West Europe, subscription "Azure Simple IE Instituto de Empresa, S.L."). The API and the web frontend are two separate Container Apps, each with its own public address.

| | Address |
| --- | --- |
| Web frontend | https://ca-bnpl-web.greencoast-0dd9ff7a.westeurope.azurecontainerapps.io |
| API | https://ca-bnpl-api.greencoast-0dd9ff7a.westeurope.azurecontainerapps.io |
| API docs | https://ca-bnpl-api.greencoast-0dd9ff7a.westeurope.azurecontainerapps.io/docs |

Both apps scale to zero when idle, so the first request after a quiet period can take about 20 to 30 seconds.

### Azure resources

| Resource | Name | SKU or size | Cost per month (list price) |
| --- | --- | --- | --- |
| Container Registry | `acrsmdg7` | Basic, admin user disabled | about 5.07 USD |
| PostgreSQL flexible server | `psql-smd-g7` | PostgreSQL 16, Burstable `Standard_B1ms`, 32 GiB, 7-day backups, no high availability | about 18.91 USD (compute 14.53, storage 4.38) |
| Container Apps environment | `cae-smd-g7` | Consumption | 0 USD |
| Container App, API | `ca-bnpl-api` | 0.25 vCPU, 0.5 GiB, 0 to 1 replicas, port 8000 | about 0 USD (scaled to zero, inside the free grant) |
| Container App, web frontend | `ca-bnpl-web` | 0.25 vCPU, 0.5 GiB, 0 to 1 replicas, port 80 (nginx) | about 0 USD (scaled to zero, inside the free grant) |
| Managed identity | `smd-g7-github` | Used by GitHub Actions to log in, and by the Container Apps to pull images | 0 USD |
| **Total** | | | **about 24 USD per month** |

The costs are public West Europe list prices in USD, read from the Azure Retail Prices API on 11 December 2026. They are estimates, not the invoiced amount. There is no Log Analytics workspace and no Key Vault. The database is the part that costs money, and it is billed while the apps are scaled to zero.

### How it is deployed

- `.github/workflows/deploy.yml` runs on every push to `main` (and by hand from the Actions tab).
- It has two jobs. `deploy-api` builds the root `Dockerfile` as `bnpl-api:<commit sha>`. `deploy-web` builds `web/Dockerfile` (the nginx image) as `bnpl-web:<commit sha>`. Both images are built in `acrsmdg7` with `az acr build`, and each job then points its Container App at the new image with `az containerapp update`.
- GitHub logs in to Azure with OpenID Connect and the managed identity `smd-g7-github`. No password or key is stored in GitHub or in the repository. The repository has one secret (`AZURE_CLIENT_ID`) and three variables (`AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`, `ACR_NAME`), which are identifiers, not passwords.
- `DATABASE_URL` is a Container Apps secret on `ca-bnpl-api`. `CORS_ORIGINS` lets the browser call the API from the web frontend's address.
- `web/config.js` holds the API address the browser calls. Docker Compose replaces it with `web/config.local.js`.

The one-time setup, the checks and the troubleshooting steps are in [docs/deployment-azure.md](docs/deployment-azure.md).



## System Architecture

The BNPL Tracker uses a modular architecture with a web frontend, a shared FastAPI backend, and a PostgreSQL database hosted on Azure.

```mermaid
flowchart TD
    A["User / Browser"]
    B["Web Frontend - nginx"]
    C["FastAPI Backend"]
    D["Purchases"]
    E["Providers"]
    F["Schedule"]
    G["Fees"]
    H["Overview"]
    I["Reminders"]
    J["Shared SQLAlchemy Database Layer"]
    K[("Azure PostgreSQL")]

    A --> B
    B -->|HTTP API requests| C
    C --> D
    C --> E
    C --> F
    C --> G
    C --> H
    C --> I
    D --> J
    E --> J
    F --> J
    G --> J
    H --> J
    I --> J
    J --> K
```

### Architecture Overview

- **Frontend:** A web interface served by nginx in an Azure Container App.
- **Backend:** A FastAPI application exposing endpoints for six independent modules.
- **Database:** SQLAlchemy manages database connections, using SQLite locally and PostgreSQL on Azure.
- **Deployment:** GitHub Actions builds and deploys the frontend and backend container images through Azure Container Registry.
- **CI:** GitHub Actions runs Ruff and pytest to validate code changes.



## AI Usage Disclosure — Milestone 4

The team used AI tools to support learning, implementation, debugging, testing, and documentation. Each member reviewed and validated their own work before committing changes to the repository.

### Teun Schulten — Purchases / Azure

Used ChatGPT to help deploy the application to Azure and write the deployment guide. Worked through the deployment step by step using separate prompts and verified the results by running and testing the output after each step.

### Carolina Romo — Providers / Documentation

Used ChatGPT as a step-by-step guide to understand and implement the providers module, including FastAPI endpoints, SQLAlchemy database operations, CRUD functionality, plan-duration calculations, and automated tests. Also used it to understand Git commands, resolve Ruff errors, and prepare documentation and pull request descriptions. Reviewed the code and tested the endpoints in Swagger UI, ran Ruff and pytest, and made the commits and repository changes herself.

### Justin Van Vuren — Schedule / Database

Used Claude (Anthropic) as a step-by-step guide for the schedule module and shared database. It helped explain FastAPI, SQLAlchemy, PostgreSQL, Docker Compose, and CORS; draft endpoints, service functions, frontend sections, and tests; troubleshoot Ruff, CI, Docker, and PostgreSQL errors; and word pull request descriptions. Reviewed, ran, and tested the generated code himself and made all commits and repository changes.

### Adrián Bernal — Fees / Docker

Used Claude to understand Docker and Docker Compose, implement fees CRUD functionality and the fees frontend page, and assist with writing code. Ran and tested the implementation himself before opening pull requests.

### Apollo Brown — Overview / CI

Used an AI assistant to help write code and tests for the overview module and continuous integration. Reviewed and executed the generated code and tests himself.

### Máximo Beras-Goico — Reminders / Frontend

Used Claude as a coding assistant to help build the frontend pages and navigation, implement reminders CRUD endpoint tests, and review pull requests. Checked and tested the generated work himself before opening pull requests.


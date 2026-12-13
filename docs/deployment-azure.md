# Deploy the BNPL tracker to Azure

The product runs on Azure as two Container Apps: the API (`ca-bnpl-api`) and the web frontend (`ca-bnpl-web`, the nginx image from `web/Dockerfile`). These commands are the one-time setup Teun Schulten ran with the Azure CLI (`az`) and the GitHub CLI (`gh`). The workflow in `.github/workflows/deploy.yml` builds both images in Azure Container Registry and points both Container Apps at the new images on every push to `main`. It does not create the Azure resources.

The subscription, tenant, resource group and the GitHub login identity are already decided:

| Fact | Value |
| --- | --- |
| Subscription | Azure Simple IE Instituto de Empresa, S.L. |
| Tenant | `5ca2bc70-353c-4d1f-b7d7-7f2b2259df68` |
| Resource group | `rg-smd-g7` |
| Region | West Europe (`westeurope`) |
| GitHub OIDC identity | user-assigned managed identity `smd-g7-github` |
| GitHub repository | `teunschulten-cmd/bnpl-tracker` |

`smd-g7-github` is expected to exist already. The steps below find it. They do not create a second identity.

## What runs where

| Piece | Azure service | Tier used here |
| --- | --- | --- |
| API and web images | Azure Container Registry (`acrsmdg7`) | Basic, admin user disabled |
| FastAPI API | Azure Container Apps (`ca-bnpl-api`) | Consumption, scale to zero |
| Web frontend (nginx) | Azure Container Apps (`ca-bnpl-web`) | Consumption, scale to zero |
| Database | Azure Database for PostgreSQL flexible server | Burstable `Standard_B1ms`, 32 GiB |
| Deploy login | Managed identity `smd-g7-github` plus a federated credential | No password stored in GitHub |
| `DATABASE_URL` | Container Apps secret (Key Vault is an optional alternative) | Never committed |

Docker Compose, the Dockerfiles and local configuration stay with Adrián Bernal. This guide does not add them.

## Names

Set these in the shell before the later commands. Change a name only when Azure says it is already taken, and then use the new name everywhere below.

```bash
ACR_NAME=acrsmdg7
PG_SERVER=psql-smd-g7
SWA_NAME=swa-smd-g7   # only used by step 7, which is not used
IDENTITY_NAME=smd-g7-github
GITHUB_REPO=teunschulten-cmd/bnpl-tracker
```

`ACR_NAME` must be 5 to 50 letters and digits, globally unique. `PG_SERVER` must be globally unique as a DNS name. Both are lowercase.

## 1. Sign in and select the subscription

```bash
az login --tenant "5ca2bc70-353c-4d1f-b7d7-7f2b2259df68"
az account set --subscription "Azure Simple IE Instituto de Empresa, S.L."
az account show --query "{name:name, id:id, tenantId:tenantId}" --output table
```

Copy the subscription `id` from that table. It is the GitHub variable `AZURE_SUBSCRIPTION_ID` in step 8. The tenant id in the table must be `5ca2bc70-353c-4d1f-b7d7-7f2b2259df68`.

Creating role assignments needs permission to write role assignments on this subscription (Owner or User Access Administrator on the resource group is enough). If a later `az role assignment create` returns `AuthorizationFailed`, ask whoever administers the IE subscription to grant that on `rg-smd-g7`.

## 2. Resource group and providers

```bash
az group create --name rg-smd-g7 --location westeurope
```

If the group already exists, the command updates it and keeps what is inside.

The first time this subscription uses these services, register the providers. This can take several minutes. It is safe to run again later.

```bash
az provider register --namespace Microsoft.ContainerRegistry --wait
az provider register --namespace Microsoft.App --wait
az provider register --namespace Microsoft.DBforPostgreSQL --wait
az provider register --namespace Microsoft.Web --wait
```

If `az containerapp` is not found:

```bash
az extension add --name containerapp --upgrade --yes
```

## 3. Find `smd-g7-github`

```bash
az identity list \
  --query "[?name=='smd-g7-github'].{name:name, resourceGroup:resourceGroup, clientId:clientId, principalId:principalId}" \
  --output table
```

If the table is empty, the identity is not in this subscription. Stop. Check that step 1 selected the IE subscription. Do not create another identity with the same name until you have confirmed the existing one is missing.

When the row is there, load its ids. `IDENTITY_RG` is the resource group from the table, which may or may not be `rg-smd-g7`.

```bash
IDENTITY_RG="<resource group from the table>"
CLIENT_ID=$(az identity show \
  --name "$IDENTITY_NAME" \
  --resource-group "$IDENTITY_RG" \
  --query clientId \
  --output tsv)
PRINCIPAL_ID=$(az identity show \
  --name "$IDENTITY_NAME" \
  --resource-group "$IDENTITY_RG" \
  --query principalId \
  --output tsv)
IDENTITY_ID=$(az identity show \
  --name "$IDENTITY_NAME" \
  --resource-group "$IDENTITY_RG" \
  --query id \
  --output tsv)
```

`CLIENT_ID` is the GitHub secret `AZURE_CLIENT_ID`. It is an identifier, not a password. Keep it out of the repository anyway, so the workflow reads it from GitHub rather than from a committed file.

## 4. Federated credential for GitHub Actions

The workflow uses `azure/login@v2` with OpenID Connect. GitHub proves which workflow is running, and Azure accepts that proof only when the issuer, audience and subject match a federated credential on `smd-g7-github`. No client secret is created and none is stored in GitHub.

List what is already there before creating one:

```bash
az identity federated-credential list \
  --identity-name "$IDENTITY_NAME" \
  --resource-group "$IDENTITY_RG" \
  --output table
```

Create the credential for pushes to `main` and for a manual run of the workflow from `main`. Both use the same subject.

```bash
az identity federated-credential create \
  --name github-bnpl-tracker-main \
  --identity-name "$IDENTITY_NAME" \
  --resource-group "$IDENTITY_RG" \
  --issuer "https://token.actions.githubusercontent.com" \
  --subject "repo:${GITHUB_REPO}:ref:refs/heads/main" \
  --audiences "api://AzureADTokenExchange"
```

The subject must be exactly `repo:teunschulten-cmd/bnpl-tracker:ref:refs/heads/main`. A pull request has a different subject, and this credential does not trust it.

GitHub now sends this repository's OIDC subject in the immutable-ID form `repo:teunschulten-cmd@336900056/bnpl-tracker@1465526715:ref:refs/heads/main`. The first deploy run on `main` failed with `AADSTS700213: No matching federated identity record found for presented assertion subject 'repo:teunschulten-cmd@336900056/bnpl-tracker@1465526715:ref:refs/heads/main'`. A second credential with that subject fixed it:

```bash
az identity federated-credential create \
  --name github-bnpl-tracker-main-immutable \
  --identity-name "$IDENTITY_NAME" \
  --resource-group "$IDENTITY_RG" \
  --issuer "https://token.actions.githubusercontent.com" \
  --subject "repo:teunschulten-cmd@336900056/bnpl-tracker@1465526715:ref:refs/heads/main" \
  --audiences "api://AzureADTokenExchange"
```

Both credentials exist on `smd-g7-github`. Keep both. The deploy workflow does not run on pull requests for that reason. The job also runs only when the ref is `main`, so start a manual run from `main`.

## 5. Container Registry

```bash
az acr check-name --name "$ACR_NAME" --query nameAvailable --output tsv
az acr create \
  --name "$ACR_NAME" \
  --resource-group rg-smd-g7 \
  --location westeurope \
  --sku Basic \
  --admin-enabled false
```

`nameAvailable` must print `true` before `az acr create`. If it prints `false`, pick another name, set `ACR_NAME` again, and use that name in the GitHub variable as well. Admin access stays disabled: the registry has no username or password. The workflow and the Container App authenticate with the managed identity.

Grant the GitHub identity the two roles `az acr build` needs. `AcrPush` lets the build push the image. `Container Registry Tasks Contributor` lets it schedule the build. `AcrPush` alone cannot schedule a task.

```bash
ACR_ID=$(az acr show \
  --name "$ACR_NAME" \
  --resource-group rg-smd-g7 \
  --query id \
  --output tsv)

az role assignment create \
  --assignee-object-id "$PRINCIPAL_ID" \
  --assignee-principal-type ServicePrincipal \
  --role AcrPush \
  --scope "$ACR_ID"

az role assignment create \
  --assignee-object-id "$PRINCIPAL_ID" \
  --assignee-principal-type ServicePrincipal \
  --role "Container Registry Tasks Contributor" \
  --scope "$ACR_ID"
```

If Azure rejects that role name, print the name your subscription uses and assign that instead:

```bash
az role definition list \
  --query "[?contains(roleName, 'Container Registry Tasks')].roleName" \
  --output tsv
```

Role assignments can take a few minutes to take effect.

`AcrPush` includes pull, so the same identity can pull the image when it is attached to the Container App in step 10.

## 6. PostgreSQL

This command often runs for ten minutes or more. Burstable `Standard_B1ms` with 32 GiB is the smallest flexible-server size. High availability and geo-redundant backup stay off because they cost more.

The password is created in the shell. It uses letters and digits only, so it can sit in the connection URL without encoding, and it satisfies Azure's complexity rules. Do not write it into a file in this repository. Do not paste it into a pull request, an issue, or the chat log you commit.

```bash
PG_PASSWORD=$(python3 -c 'import secrets,string; alphabet=string.ascii_letters+string.digits; print("Aa1"+"".join(secrets.choice(alphabet) for _ in range(29)))')

az postgres flexible-server create \
  --name "$PG_SERVER" \
  --resource-group rg-smd-g7 \
  --location westeurope \
  --tier Burstable \
  --sku-name Standard_B1ms \
  --storage-size 32 \
  --version 16 \
  --admin-user bnpladmin \
  --admin-password "$PG_PASSWORD" \
  --backup-retention 7 \
  --geo-redundant-backup Disabled \
  --high-availability Disabled \
  --public-access 0.0.0.0 \
  --yes

az postgres flexible-server db create \
  --resource-group rg-smd-g7 \
  --server-name "$PG_SERVER" \
  --name bnpl
```

If the server name is taken, pick another `PG_SERVER` and run the create again. If the server was created and only the database command failed, run the database command again. It is not necessary to create a second server.

`--public-access 0.0.0.0` adds the firewall rule that allows connections from Azure services. Container Apps on the consumption profile has no single outbound IP unless you add a NAT gateway, which is a separate cost, so this is the cheap way for the API to reach the database. The rule is broad: any Azure service, including resources in other subscriptions, may open a TCP connection. The password is what keeps those connections out. Use the generated password, and do not reuse it anywhere else.

If you choose your own password and it contains `@`, `:`, `/`, `%` or `#`, URL-encode it before building `DATABASE_URL`:

```bash
python3 -c 'import urllib.parse,os; print(urllib.parse.quote(os.environ["PG_PASSWORD"], safe=""))'
```

Build the URL the API expects. `src/bnpl/db.py` already documents the scheme `postgresql+psycopg://`. Azure requires TLS, so the URL ends with `sslmode=require`.

```bash
DATABASE_URL="postgresql+psycopg://bnpladmin:${PG_PASSWORD}@${PG_SERVER}.postgres.database.azure.com:5432/bnpl?sslmode=require"
```

Leave `DATABASE_URL` in the shell for step 10. If you close the terminal before that, do not invent a new password and leave the server on the old one. Set a new password and rebuild the URL:

```bash
az postgres flexible-server update \
  --resource-group rg-smd-g7 \
  --name "$PG_SERVER" \
  --admin-password "$PG_PASSWORD"
DATABASE_URL="postgresql+psycopg://bnpladmin:${PG_PASSWORD}@${PG_SERVER}.postgres.database.azure.com:5432/bnpl?sslmode=require"
```

Then update the Container App secret (step 10) so it matches.

### How the API reads `DATABASE_URL`

`src/bnpl/db.py` already reads the URL from the environment when the process starts:

```python
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///bnpl.db")
engine = create_engine(DATABASE_URL)
```

The default remains a local SQLite file. No change was made in that file: the shared database module is Justin Van Vuren's, and it already had the hook the Azure database needs. Container Apps injects the variable before `uvicorn` starts, so the engine is created with the PostgreSQL URL.

The value is stored as a Container App secret named `database-url` and exposed to the process as `DATABASE_URL=secretref:database-url`. It is not a GitHub secret, not a build argument, and not a layer in the image.

On startup the app runs `Base.metadata.create_all`, so the first successful boot creates tables that are not there yet. That is the current shared skeleton. Migrations, and any move of money columns to PostgreSQL `NUMERIC`, belong to Justin. Today `bnpl.db.Money` stores every amount as an integer number of cents on every database, including this PostgreSQL server.

Opening that URL needs the `psycopg` driver (psycopg 3). `psycopg[binary]` is in `pyproject.toml` (added with PR #19), so the image can open the PostgreSQL URL. `psycopg[binary]` ships the client library, so the image does not need extra system packages for `libpq`.

## 7. Static Web App (not used)

The IE subscription has no Free Static Web Apps left. `az staticwebapp create --sku Free` returned `Sku is invalid. This subscription has too many static sites with SKU: Free.` Alberto Martín Izquierdo confirmed on 9 December that the frontend runs as a second Container App instead, `ca-bnpl-web`, in the same environment `cae-smd-g7`. See step 12. The commands below are kept for reference only.

Create the Static Web App without a GitHub source. Do not pass `--source`, `--branch`, `--token` or `--login-with-github`. Passing those would attach this repository and Azure would try to add its own workflow. The frontend is now in the repository (`web/`), but it is not deployed this way: step 12 describes the Container App that serves it.

```bash
az staticwebapp create \
  --name "$SWA_NAME" \
  --resource-group rg-smd-g7 \
  --location westeurope \
  --sku Free

SWA_HOST=$(az staticwebapp show \
  --name "$SWA_NAME" \
  --resource-group rg-smd-g7 \
  --query defaultHostname \
  --output tsv)
echo "https://${SWA_HOST}"
```

Keep `SWA_HOST`. The API's allowed browser origin is `https://` plus that hostname, with no path and no trailing slash.

The site is empty until Máximo Beras-Goico's frontend has a build output. Deploying that output is step 12. The deployment token is a secret. Read it only when you are about to deploy, and do not commit it:

```bash
az staticwebapp secrets list \
  --name "$SWA_NAME" \
  --resource-group rg-smd-g7 \
  --query "properties.apiKey" \
  --output tsv
```

## 8. GitHub secret and variables

The workflow reads these. Names must match `.github/workflows/deploy.yml`.

| Kind | Name | Value |
| --- | --- | --- |
| Secret | `AZURE_CLIENT_ID` | `CLIENT_ID` of `smd-g7-github` |
| Variable | `AZURE_TENANT_ID` | `5ca2bc70-353c-4d1f-b7d7-7f2b2259df68` |
| Variable | `AZURE_SUBSCRIPTION_ID` | subscription id from step 1 |
| Variable | `ACR_NAME` | the registry name you actually created |

In the GitHub website: Settings, Secrets and variables, Actions. Or from a machine that is logged in to GitHub:

```bash
gh secret set AZURE_CLIENT_ID --repo "$GITHUB_REPO" --body "$CLIENT_ID"
gh variable set AZURE_TENANT_ID --repo "$GITHUB_REPO" --body "5ca2bc70-353c-4d1f-b7d7-7f2b2259df68"
gh variable set AZURE_SUBSCRIPTION_ID --repo "$GITHUB_REPO" --body "$(az account show --query id --output tsv)"
gh variable set ACR_NAME --repo "$GITHUB_REPO" --body "$ACR_NAME"
```

`DATABASE_URL` is not in this list. GitHub Actions never sees the database password. The workflow only replaces the container image.

The resource group `rg-smd-g7`, the Container App name `ca-bnpl-api` and the image name `bnpl-api` are written in the workflow file. They are not secrets.

Do not mark this workflow as a required check on pull requests. It does not run on pull requests. A required check that never runs would leave module pull requests waiting.

## 9. Build the first image

Do this only after Adrián's `Dockerfile` is on `main` and you have checked that commit out. The file this guide expects is `Dockerfile` at the repository root. The build context is the repository root. There is no Dockerfile in the repository at the time this guide was written, and this change does not add one.

The image must:

- target `linux/amd64` (the workflow passes `--platform linux/amd64`)
- use Python 3.14, the version pinned in `.python-version`
- install the project from `pyproject.toml` and `uv.lock`, including `psycopg`
- listen on `0.0.0.0:8000`, because the Container App ingress targets port 8000
- start `uvicorn bnpl.api:app --host 0.0.0.0 --port 8000`
- leave `DATABASE_URL` unset, and not copy `.env` or `bnpl.db`

A `.dockerignore` that drops `.git`, `.venv`, `.env` and `*.db` belongs with that Dockerfile. Without it, `az acr build` uploads those files as build context.

From the repository root:

```bash
az acr build \
  --registry "$ACR_NAME" \
  --resource-group rg-smd-g7 \
  --image bnpl-api:bootstrap \
  --file Dockerfile \
  --platform linux/amd64 \
  .
```

If this fails with an authorization error, wait a few minutes and run it again. The role assignments from step 5 may still be propagating. This manual build uses your own `az login`, so it also requires that your user can push to the registry. The GitHub identity is what the workflow uses later.

## 10. Container Apps environment, app, and the database secret

`--logs-destination none` skips a Log Analytics workspace. Console logs are still available with `az containerapp logs show`. A workspace is an extra monthly cost this setup does not need.

```bash
az containerapp env create \
  --name cae-smd-g7 \
  --resource-group rg-smd-g7 \
  --location westeurope \
  --logs-destination none
```

The frontend is the Container App `ca-bnpl-web` (step 12), not a Static Web App, so `CORS_ORIGINS` uses the `ca-bnpl-web` hostname. Read it before the commands below. If `ca-bnpl-web` does not exist yet, create it in step 12 first and then run this step, or leave `CORS_ORIGINS` out of the commands and set it with the `az containerapp update` in step 12.

```bash
WEB_FQDN=$(az containerapp show --name ca-bnpl-web --resource-group rg-smd-g7 \
  --query "properties.configuration.ingress.fqdn" --output tsv)
```

Create the app only after `bnpl-api:bootstrap` exists. The identity must already have `AcrPush` on the registry (step 5), because that includes pull. Wait a minute after the role assignment before this command if you have just created it.

The secret argument is one quoted `name=value` pair. The CLI splits on the first `=` only, so the `=` inside `sslmode=require` stays in the value. A comma in that value is reserved for a Key Vault reference. The generated password has no comma. Keep it that way for a direct secret.

```bash
LOGIN_SERVER=$(az acr show \
  --name "$ACR_NAME" \
  --resource-group rg-smd-g7 \
  --query loginServer \
  --output tsv)

az containerapp create \
  --name ca-bnpl-api \
  --resource-group rg-smd-g7 \
  --environment cae-smd-g7 \
  --image "${LOGIN_SERVER}/bnpl-api:bootstrap" \
  --target-port 8000 \
  --ingress external \
  --min-replicas 0 \
  --max-replicas 1 \
  --cpu 0.25 \
  --memory 0.5Gi \
  --user-assigned "$IDENTITY_ID" \
  --registry-server "$LOGIN_SERVER" \
  --registry-identity "$IDENTITY_ID" \
  --secrets "database-url=${DATABASE_URL}" \
  --env-vars "DATABASE_URL=secretref:database-url" "CORS_ORIGINS=https://${WEB_FQDN},http://localhost:8080"
```

Confirm the URL is a secret reference and not the password in plain text in the environment list:

```bash
az containerapp show \
  --name ca-bnpl-api \
  --resource-group rg-smd-g7 \
  --query "properties.template.containers[0].env" \
  --output json
```

`DATABASE_URL` must show `secretref:database-url`. `CORS_ORIGINS` must be `https://` plus the `ca-bnpl-web` hostname (step 12; the step 7 hostname if you use a Static Web App), with no trailing slash.

Allow the GitHub identity to update this app. Scope the role to the app, not the whole subscription.

```bash
APP_ID=$(az containerapp show \
  --name ca-bnpl-api \
  --resource-group rg-smd-g7 \
  --query id \
  --output tsv)

az role assignment create \
  --assignee-object-id "$PRINCIPAL_ID" \
  --assignee-principal-type ServicePrincipal \
  --role "Container Apps Contributor" \
  --scope "$APP_ID"
```

Changing the secret later (for example after a password reset):

```bash
az containerapp secret set \
  --name ca-bnpl-api \
  --resource-group rg-smd-g7 \
  --secrets "database-url=${DATABASE_URL}"

az containerapp update \
  --name ca-bnpl-api \
  --resource-group rg-smd-g7 \
  --set-env-vars "DATABASE_URL=secretref:database-url" "CORS_ORIGINS=https://${WEB_FQDN},http://localhost:8080"
```

`--set-env-vars` adds or updates the named variables and leaves the others in place. Pass both anyway, so the database URL and the frontend origin are set together. Then run the `az containerapp show` query again and check that `DATABASE_URL` is still `secretref:database-url`.

### Optional: Key Vault instead of a direct secret

The direct Container Apps secret above is enough for this course project. Use Key Vault if you want the password to live outside the Container App. Do not do both with two different passwords.

Key Vault names are globally unique, 3 to 24 characters, letters, digits and hyphens.

```bash
VAULT_NAME=kv-smd-g7
az keyvault create \
  --name "$VAULT_NAME" \
  --resource-group rg-smd-g7 \
  --location westeurope \
  --enable-rbac-authorization true \
  --sku standard

VAULT_ID=$(az keyvault show \
  --name "$VAULT_NAME" \
  --query id \
  --output tsv)

az role assignment create \
  --assignee-object-id "$PRINCIPAL_ID" \
  --assignee-principal-type ServicePrincipal \
  --role "Key Vault Secrets User" \
  --scope "$VAULT_ID"
```

Your own user needs a role that can write secrets, such as Key Vault Secrets Officer, on that vault. Then:

```bash
az keyvault secret set \
  --vault-name "$VAULT_NAME" \
  --name database-url \
  --value "$DATABASE_URL"

az containerapp secret set \
  --name ca-bnpl-api \
  --resource-group rg-smd-g7 \
  --secrets "database-url=keyvaultref:https://${VAULT_NAME}.vault.azure.net/secrets/database-url,identityref:${IDENTITY_ID}"

az containerapp update \
  --name ca-bnpl-api \
  --resource-group rg-smd-g7 \
  --set-env-vars "DATABASE_URL=secretref:database-url" "CORS_ORIGINS=https://${WEB_FQDN},http://localhost:8080"
```

`identityref` is the full resource id of `smd-g7-github`, the same identity already attached to the app with `--user-assigned`. The app reads the secret as the variable `DATABASE_URL`. The GitHub workflow still does not receive the value.

## 11. What the workflow does after that

`.github/workflows/deploy.yml` runs on every push to `main`, and when someone starts it by hand from the Actions tab on `main`.

It has two jobs that run side by side, `deploy-api` and `deploy-web`. Each job:

1. Stops if its Dockerfile is missing: the root `Dockerfile` for the API, `web/Dockerfile` for the frontend.
2. Stops if `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` or `ACR_NAME` is empty.
3. Logs in with `azure/login@v2` and the federated credential from step 4.
4. Runs `az acr build` and tags the image `bnpl-api:<git sha>` (build context: the repository root) or `bnpl-web:<git sha>` (build context: `web/`).
5. Runs `az containerapp update` so `ca-bnpl-api` or `ca-bnpl-web` uses that image.

It does not change secrets, `CORS_ORIGINS`, or the ingress port. The first runs fail until the Dockerfiles are on `main`, the GitHub secret and variables exist, the registry exists, and both Container Apps exist. Those failures show on the `main` commit. They do not run on pull requests.

After a push to `main`, give the new revision a minute if the app was scaled to zero, then:

```bash
FQDN=$(az containerapp show \
  --name ca-bnpl-api \
  --resource-group rg-smd-g7 \
  --query "properties.configuration.ingress.fqdn" \
  --output tsv)
curl -sS -o /dev/null -w "%{http_code}\n" "https://${FQDN}/docs"
```

`200` means the API process is up. Interactive docs are at `https://<FQDN>/docs`. Module routes stay under `/api/<module>/`.

If the revision is unhealthy:

```bash
az containerapp logs show \
  --name ca-bnpl-api \
  --resource-group rg-smd-g7 \
  --tail 100
```

| Log or error | What to do |
| --- | --- |
| `AADSTS70021` or subject does not match | The federated credential subject is not `repo:teunschulten-cmd/bnpl-tracker:ref:refs/heads/main`, or the workflow was started from another branch. |
| `AuthorizationFailed` on `az acr build` or `az containerapp update` | The role assignment is missing or still propagating. Wait and re-run the workflow from the Actions tab. |
| `No module named 'psycopg'` | `psycopg[binary]` is missing from the lockfile or the image was built before it was added. Check `pyproject.toml` and `uv.lock`, then rebuild the image. |
| Password authentication failed | `DATABASE_URL` does not match the server password. Repeat the secret update in step 10. |
| Connection timeout to PostgreSQL | The firewall rule from `--public-access 0.0.0.0` is missing. Recreate it with the command below. |
| Browser error about CORS | `CORS_ORIGINS` does not contain exactly `https://<ca-bnpl-web FQDN>`. No trailing slash. The frontend and the API are different sites, so the browser sends an `Origin` header. |
| Container exits before listening | The Dockerfile is not listening on `0.0.0.0:8000`. Ingress target port is 8000. |

Firewall rule, if the server was created without `--public-access 0.0.0.0`:

```bash
az postgres flexible-server firewall-rule create \
  --resource-group rg-smd-g7 \
  --server-name "$PG_SERVER" \
  --name AllowAzureServices \
  --start-ip-address 0.0.0.0 \
  --end-ip-address 0.0.0.0
```

If the log says the server closed an idle connection, that is the pool in `bnpl.db`. A later change there can pass `pool_pre_ping=True` to `create_engine`. That file is Justin's. This deployment does not edit it.

## 12. Frontend as a second Container App

Agreed with Alberto on 9 December: no Static Web App. The frontend is the nginx image from `web/Dockerfile` (the `web` service in Docker Compose). It is built in `acrsmdg7` and runs as the Container App `ca-bnpl-web` in `cae-smd-g7`, with external ingress on port 80.

`web/config.js` is the deployment config: its `API_BASE` is the Azure API URL. `web/config.local.js` is the local version and Docker Compose mounts it over `config.js`, so the image on Azure uses `config.js` as committed.

One-time setup, already done on 9 December:

```bash
az acr build --registry "$ACR_NAME" --resource-group rg-smd-g7 \
  --image bnpl-web:bootstrap --file web/Dockerfile --platform linux/amd64 web

az containerapp create \
  --name ca-bnpl-web \
  --resource-group rg-smd-g7 \
  --environment cae-smd-g7 \
  --image "${LOGIN_SERVER}/bnpl-web:bootstrap" \
  --target-port 80 \
  --ingress external \
  --min-replicas 0 \
  --max-replicas 1 \
  --cpu 0.25 \
  --memory 0.5Gi \
  --user-assigned "$IDENTITY_ID" \
  --registry-server "$LOGIN_SERVER" \
  --registry-identity "$IDENTITY_ID"

WEB_FQDN=$(az containerapp show --name ca-bnpl-web --resource-group rg-smd-g7 \
  --query "properties.configuration.ingress.fqdn" --output tsv)

az containerapp update --name ca-bnpl-api --resource-group rg-smd-g7 \
  --set-env-vars "CORS_ORIGINS=https://${WEB_FQDN},http://localhost:8080"
```

`CORS_ORIGINS` is a comma-separated list: the frontend's `https://` origin with no trailing slash, plus `http://localhost:8080` for the Compose frontend. Everywhere this guide says "Static Web App hostname", read the `ca-bnpl-web` FQDN.

The `deploy-web` job in `.github/workflows/deploy.yml` redeploys the frontend on every push to `main`: it builds `web/` as `bnpl-web:<git sha>` and updates `ca-bnpl-web` the same way as the API. To redeploy by hand, run the `az acr build` above with a new tag and then `az containerapp update --name ca-bnpl-web --resource-group rg-smd-g7 --image "${LOGIN_SERVER}/bnpl-web:<tag>"`.

Check it:

```bash
curl -sS -o /dev/null -w "%{http_code}\n" "https://${WEB_FQDN}/"
curl -sS -i -X OPTIONS "https://<API FQDN>/api/purchases/" \
  -H "Origin: https://${WEB_FQDN}" -H "Access-Control-Request-Method: POST"
```

The second command must show `access-control-allow-origin: https://<WEB_FQDN>`. A CORS error in the browser means `CORS_ORIGINS` and the address bar origin differ.

## Current state (11 December 2026)

| Resource | Name | State |
| --- | --- | --- |
| Container Registry | `acrsmdg7` | Basic, admin user disabled |
| Container Apps environment | `cae-smd-g7` | Consumption |
| API | `ca-bnpl-api` | Live at `https://ca-bnpl-api.greencoast-0dd9ff7a.westeurope.azurecontainerapps.io`, deployed by the `deploy-api` job, 0.25 vCPU, 0.5 GiB, 0 to 1 replicas, target port 8000, registry login via `smd-g7-github` |
| PostgreSQL | `psql-smd-g7` | PostgreSQL 16, Burstable `Standard_B1ms`, 32 GiB, 7-day backups, database `bnpl`, `DATABASE_URL` as Container App secret `database-url` |
| Frontend | `ca-bnpl-web` | Live at `https://ca-bnpl-web.greencoast-0dd9ff7a.westeurope.azurecontainerapps.io`, built from `web/Dockerfile`, 0.25 vCPU, 0.5 GiB, 0 to 1 replicas, deployed by the `deploy-web` job |

## Cost

The figures below are public list prices for West Europe in USD, read from the Azure Retail Prices API on 11 December 2026 (`https://prices.azure.com/api/retail/prices`), for the SKUs that exist in `rg-smd-g7`. A month is 730 hours, or about 30.4 days. They are not a quote, and the IE subscription may meter them differently.

| Resource | SKU | List price | Per month |
| --- | --- | --- | --- |
| Container Registry `acrsmdg7` | Basic | 0.1666 USD per day | about 5.07 USD |
| PostgreSQL compute `psql-smd-g7` | Burstable `Standard_B1ms` | 0.0199 USD per hour | about 14.53 USD |
| PostgreSQL storage | 32 GiB, premium SSD | 0.1369 USD per GiB per month | about 4.38 USD |
| PostgreSQL backups | 7 days, locally redundant | Backup storage up to the size of the provisioned storage is included | about 0 USD |
| Container Apps `ca-bnpl-api` and `ca-bnpl-web` | Consumption, 0.25 vCPU and 0.5 GiB each, 0 to 1 replicas | Scaled to zero, nothing is billed while idle. A small demo stays inside the monthly free grant (180,000 vCPU-seconds, 360,000 GiB-seconds, 2 million requests). | about 0 USD |
| Container Apps environment `cae-smd-g7` | Consumption workload profile | No charge for the environment itself | 0 USD |
| Managed identity `smd-g7-github` | | Free | 0 USD |
| Log Analytics, Key Vault | Not created. The environment sends no logs to Log Analytics, and `DATABASE_URL` is a Container Apps secret. | | 0 USD |
| **Total** | | | **about 24 USD per month, about 0.80 USD per day** |

The invoiced cost could not be read: the account used for this check has no access to Cost Management for the subscription. Check it in the Azure portal under Cost Management for `rg-smd-g7`.

The database is billed while the app is scaled to zero, because the server stays running. Stop it when the team is not using the project. Storage is still billed while it is stopped. Azure starts a stopped flexible server again after 7 days.

```bash
az postgres flexible-server stop --resource-group rg-smd-g7 --name "$PG_SERVER"
az postgres flexible-server start --resource-group rg-smd-g7 --name "$PG_SERVER"
```

Watch Cost Management for `rg-smd-g7`. When the course no longer needs these resources, delete the ones this guide created (registry, Container Apps environment and both Container Apps, PostgreSQL server, and the Key Vault if you created one). Before deleting the resource group, check step 3: if `smd-g7-github` lives in `rg-smd-g7`, deleting the group deletes the identity the university may still want.

## Dependencies on the rest of the team

| Owner | What this deployment needs from them |
| --- | --- |
| Adrián Bernal | The root `Dockerfile` (done) and the `web` nginx service in `compose.yaml` with its Dockerfile (done, PR #23). |
| Apollo Brown | `psycopg[binary]` in the shared dependencies (done). CI is in `.github/workflows/ci.yml` (Ruff and pytest). This guide does not edit that file. |
| Justin Van Vuren | The database the app already uses. Tables appear through `create_all` on startup. Schema changes and PostgreSQL `NUMERIC` money columns are his. |
| Máximo Beras-Goico | The frontend with `config.js` (`API_BASE`), served by the `web` nginx image as `ca-bnpl-web`. The `deploy-web` job publishes it. |
| Carolina Romo | Documentation and the board. This file is the Azure runbook for Teun's shared job. |

Code review is everyone's job. This change does not assign reviewers.

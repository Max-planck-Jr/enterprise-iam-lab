# Local installation

[Project overview](../README.md) · [Architecture](architecture.md) · [Roadmap](roadmap.md)

## Prerequisites

- Git, Python 3, and Docker Engine with Docker Compose v2. On Windows, use Docker Desktop with the WSL 2 backend and Linux containers. Run the same commands in PowerShell, using `py -3` if `python` is unavailable.
- The lab recommends at least 8 GB of available Docker memory and 10 GB of free disk space. The pinned OrangeHRM image is Linux AMD64. On ARM hosts, enable AMD64 emulation in Docker Desktop or use a Linux AMD64 machine.
- Internet access for the first image pull. The Compose services use loopback host bindings and two separate Docker networks. Database ports stay inside Docker.

```sh
docker version
docker compose version
```

## Start the stack

```sh
git clone https://github.com/Max-planck-Jr/enterprise-iam-lab.git
cd enterprise-iam-lab
python scripts/setup.py
docker compose up --wait --wait-timeout 600
docker compose ps --all
```

Use `python3` if that is the Python command on your host. The setup command creates `.env` with independent credentials and leaves an existing file intact. To change port bindings before starting, edit `ORANGEHRM_PORT` and `MIDPOINT_PORT` in `.env`. Keep that file with the local instance and out of Git. The database containers use the credentials when their volumes are first initialized.

## Complete the one-time setup

### OrangeHRM

Use the vendor installer at [http://127.0.0.1:8081/](http://127.0.0.1:8081/) or run the same installation from the terminal.

```sh
docker compose exec --user www-data orangehrm php /var/www/html/installer/console install:on-existing-database
```

| Installer field | Value |
| --- | --- |
| Database setup | Existing empty database |
| Database host and port | `orangehrm-db`, `3306` |
| Database name | `orangehrm` |
| Database username | `orangehrm` |
| Database password | `ORANGEHRM_DB_PASSWORD` from your local `.env` |
| Organization | `NovaBank` |
| Administrator | Choose a local username and password |

Complete the license and system-check prompts, and use synthetic contact details. If the installer reports a failed prerequisite, review the [OrangeHRM installation guide](https://starterhelp.orangehrm.com/hc/en-us/articles/5295915003666-OrangeHRM-Starter-Installation-Guide) and the service logs before continuing.

### midPoint

Open [http://127.0.0.1:8080/midpoint/](http://127.0.0.1:8080/midpoint/) and sign in as `administrator` using `MIDPOINT_ADMIN_PASSWORD` from `.env`. The `midpoint-init` service prepares the native PostgreSQL repository and audit schemas before the server starts. An `Exited (0)` status for this one-shot service is expected. The initial administrator password applies on the first startup. Change it in midPoint after first login.

## Stop, restart, and inspect

```sh
docker compose logs --tail=100 orangehrm orangehrm-db midpoint-init midpoint midpoint-db
docker compose down
docker compose up --wait --wait-timeout 600
```

The two application volumes and two database volumes persist across those commands. After initial setup, verify that both administrative logins still work after restarting. Avoid `docker compose down --volumes` unless you intend to erase this instance's databases and application state.

## Cloud tenants

The local stack requires zero cloud credentials. Use the existing Okta Workforce and Microsoft Entra ID demo tenants when the corresponding connectors are introduced. A fresh clone uses the operator's own lab tenants for those later integrations. The Compose file contains no tenant URLs or credentials.

## Upstream references

- [OrangeHRM container image and versions](https://hub.docker.com/r/orangehrm/orangehrm/tags) and [command-line installer](https://starterhelp.orangehrm.com/hc/en-us/articles/13087529184540-How-can-I-install-upgrade-OrangeHRM-if-I-m-facing-issues-with-the-web-installer-upgrader)
- [Evolveum Docker Compose installation](https://docs.evolveum.com/midpoint/get-started/install/containers/docker/) and [initial administrator password](https://docs.evolveum.com/midpoint/reference/support-4.10/security/authentication/administrator-initial-password/)

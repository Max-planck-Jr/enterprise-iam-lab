# Enterprise Identity Security & Governance Lab

NovaBank is a fictional bank used to demonstrate how an enterprise decides, grants, reviews, and revokes access. The lab follows a workforce identity from an OrangeHRM record through governance in midPoint to accounts and entitlements in Okta Workforce, Active Directory, Microsoft Entra ID, and downstream applications.

**Status:** Local OrangeHRM intake, profile synchronization, Finance Reporting approval, Okta account staging and group assignment, the OIDC employee portal, and leaver revocation are implemented. The architecture and lifecycle diagrams also show planned integrations.

## Run the local lab

From a fresh clone, run these commands with Docker running and Python 3 available. Use `python3` on hosts that expose Python under that name.

```sh
git clone https://github.com/Max-planck-Jr/enterprise-iam-lab.git
cd enterprise-iam-lab
python scripts/setup.py
docker compose up --wait --wait-timeout 600
```

Open [OrangeHRM](http://127.0.0.1:8081/) for its one-time setup and [midPoint](http://127.0.0.1:8080/midpoint/) to sign in. The [local installation guide](docs/local-installation.md) has the setup values and verification commands. Use your Okta Workforce demo org for the [governed provisioning walkthrough](docs/okta-provisioning.md). Microsoft Entra ID is the final integration phase.

## Start already-created containers without recreating them:

Run these commands with Docker running and Python 3 available.

```sh
docker compose start
```

## Start here

| Document | What it covers |
| --- | --- |
| [Local installation](docs/local-installation.md) | Prerequisites, startup commands, one-time setup, and troubleshooting |
| [First HR identity import](docs/hr-import.md) | OAuth setup, preview, and stable midPoint correlation |
| [Scheduled HR intake](docs/hr-sync.md) | Identity intake, optional profile updates, and Windows scheduling |
| [Joiner policy](docs/joiner-policy.md) | Activation, automatic Finance request submission, and owner approval |
| [Okta provisioning](docs/okta-provisioning.md) | Service app setup, OAuth token generation with DPoP, provisioning preview, and verification |
| [Finance mover](docs/mover.md) | Verify an HR transfer, remove Finance access, and retain the portal baseline |
| [Leaver revocation](docs/leaver.md) | Effective HR termination, midPoint disablement, and Okta access revocation |
| [Employee portal](docs/employee-portal.md) | NovaBank OIDC setup, group assignment, dashboard tile, and Finance access demo |
| [Integrate a web app with Okta](docs/okta-app-integration.md) | Choosing OIDC, SAML, or a catalog integration and configuring SSO and group access |
| [Architecture](docs/architecture.md) | Component ownership, deployment boundaries, and labeled integration paths |
| [Workforce lifecycle](docs/workforce-lifecycle.md) | Joiner approvals, mover access transitions, leaver revocation, and expected audit evidence |
| [Implementation roadmap](docs/roadmap.md) | Delivery order, Phase 1 prerequisites, and acceptance criteria for each milestone |

## First client demo

Create a Finance employee in OrangeHRM, import their profile, and enable the midPoint identity after checking the start date. Run the separate Finance request command to find eligible employees by subunit and open their approval cases. The Finance owner reviews each case in midPoint. Approval assigns the midPoint role.

Follow the [joiner walkthrough](docs/joiner-policy.md#request-finance-reporting-from-the-orangehrm-subunit) for the exact commands. Automatic execution requires scheduling the Finance command separately from the HR intake task. The [Okta provisioning command](docs/okta-provisioning.md) uses a local PEM to obtain a short-lived access token, stages one eligible employee, and adds the groups backed by granted midPoint roles. Activate the synthetic Okta user and follow the [employee portal guide](docs/employee-portal.md) to verify sign-in and Finance access before and after approval.

Use Mermaid code fences in the Markdown source so diagrams render in GitHub and can be reviewed alongside changes to the design.

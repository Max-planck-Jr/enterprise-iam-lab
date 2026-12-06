# Enterprise Identity Security & Governance Lab

NovaBank is a fictional bank used to demonstrate how an enterprise decides, grants, reviews, and revokes access. The lab follows a workforce identity from an OrangeHRM record through governance in midPoint to accounts and entitlements in Okta Workforce, Active Directory, Microsoft Entra ID, and downstream applications.

**Status:** Phase 2 local deployment. OrangeHRM and midPoint can be started independently of the cloud tenants. The architecture and workflow diagrams also show integrations planned for later milestones.

## Run the local lab

From a fresh clone, run these commands with Docker running and Python 3 available. Use `python3` on hosts that expose Python under that name.

```sh
git clone https://github.com/Max-planck-Jr/enterprise-iam-lab.git
cd enterprise-iam-lab
python scripts/setup.py
docker compose up --wait --wait-timeout 600
```

Open [OrangeHRM](http://127.0.0.1:8081/) for its one-time setup and [midPoint](http://127.0.0.1:8080/midpoint/) to sign in. The [local installation guide](docs/local-installation.md) has the setup values and verification commands. Okta Workforce and Entra ID accounts are used in later integration milestones.

## Start here

| Document | What it covers |
| --- | --- |
| [Local installation](docs/local-installation.md) | Prerequisites, startup commands, one-time setup, and troubleshooting |
| [First HR identity import](docs/hr-import.md) | OAuth setup, preview, and stable midPoint correlation |
| [Scheduled HR intake](docs/hr-sync.md) | Create-only synchronization, service account, and local scheduling |
| [Joiner policy](docs/joiner-policy.md) | MidPoint baseline and Finance owner approval walkthrough |
| [Architecture](docs/architecture.md) | Component ownership, deployment boundaries, and labeled integration paths |
| [Workforce lifecycle](docs/workforce-lifecycle.md) | Joiner approvals, mover access transitions, leaver revocation, and expected audit evidence |
| [Implementation roadmap](docs/roadmap.md) | Delivery order, Phase 1 prerequisites, and acceptance criteria for each milestone |

## First client demo

An employee joins NovaBank as a Finance Analyst. The employee portal becomes available on the effective start date through a pre-authorized policy. Finance Reporting stays unavailable while its role owner reviews the request. After approval, the downstream app grants report access and the lab captures evidence of the decision and the provisioning outcome.

Use Mermaid code fences in the Markdown source so diagrams render in GitHub and can be reviewed alongside changes to the design.

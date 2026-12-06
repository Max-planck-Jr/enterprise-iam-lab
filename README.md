# Enterprise Identity Security & Governance Lab

NovaBank is a fictional bank used to demonstrate how an enterprise decides, grants, reviews, and revokes access. The lab follows a workforce identity from an OrangeHRM record through governance in midPoint to accounts and entitlements in Okta Workforce, Active Directory, Microsoft Entra ID, and downstream applications.

**Status:** Phase 1 repository foundation. The architecture and reference workflows below describe the target design. Service deployment begins in Phase 2.

## Start here

| Document | What it covers |
| --- | --- |
| [Architecture](docs/architecture.md) | Component ownership, deployment boundaries, and labeled integration paths |
| [Workforce lifecycle](docs/workforce-lifecycle.md) | Joiner approvals, mover access transitions, leaver revocation, and expected audit evidence |
| [Implementation roadmap](docs/roadmap.md) | Delivery order, Phase 1 prerequisites, and acceptance criteria for each milestone |

## First client demo

An employee joins NovaBank as a Finance Analyst. The employee portal becomes available on the effective start date through a pre-authorized policy. Finance Reporting stays unavailable while its role owner reviews the request. After approval, the downstream app grants report access and the lab captures evidence of the decision and the provisioning outcome.

Use Mermaid code fences in the Markdown source so diagrams render in GitHub and can be reviewed alongside changes to the design.

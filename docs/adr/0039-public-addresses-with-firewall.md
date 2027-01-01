# ADR 0039: No private network: firewalls and identities instead

- Status: Accepted
- Date: 2026-12-27
- Spec: §15.4, §15.7, §15.9, §15.10
- Changes: rule 5 of [ADR 0013](0013-security-baseline.md), for the database
- Builds on: [ADR 0035](0035-manual-azure-setup-and-identities.md)

## Context

The spec allows two ways to protect the database in the cloud: a private network, or a firewall that lets in only our Container Apps.

With a private network, Azure adds a load balancer and two public addresses to Container Apps. At the list prices of December 2026 that is about 37 CAD per month, also when nobody uses the app. The owner wants to run TerraScan without cost.

The network type of the database and of the Container Apps environment cannot be changed after they are created.

## Decision

**Database**

- It has a public address. Its firewall lets in only the outbound addresses of our container apps, and the address of the developer while they work on it.
- "Allow public access from any Azure service" stays off. It would let in the computers of all customers of Azure.
- Only logins with Microsoft Entra are allowed. There is no password that somebody could guess or steal.
- TLS is required, and our apps check the certificate of the server (ADR 0035).

**Storage**

- Until the container apps exist, only the address of the developer is allowed.
- After that, all networks are allowed. The firewall of a storage account cannot limit requests that come from its own region, so it cannot let in only our apps.
- Account keys and anonymous access are off. A request needs one of our identities with a role on the container.

**Container Apps**

- The environment uses the network that Azure provides. Only the API can be reached from the internet. The explain service has internal ingress, and the worker has none.

## Alternatives considered

- **A private network:** the database cannot be reached from the internet at all. This is the safer choice. Rejected because of the monthly cost.
- **Storage in another region than the apps:** then its firewall would work with addresses. Rejected: slower, traffic between regions costs money, and the addresses can change.
- **Let in all of Azure:** no list of addresses to keep. Rejected: everybody can rent a computer in Azure.

## Consequences

- One layer of protection less. If an identity had too many rights, or the login of the server had a fault, the network would not stop an attacker.
- Azure lists 161 outbound addresses for our API (December 2026), not a few. They belong to Azure, and other customers in the region use them too. The owner chose to allow exactly these. That keeps out most of the internet, and the login keeps out the rest. It is stricter than letting in all of Azure.
- Azure can change the list. Then the database can refuse the apps until the rules are updated. The readiness check of the API shows this.
- The rules are too many to type. They are named `apps-<address>`, so that a script can add and remove them without touching the rule of the developer.
- Moving to a private network later means a new database and a new Container Apps environment, and copying the data.
- The settings and their checks are in [docs/cloud.md](../cloud.md). They are repeated before the app is public (T-9.7).

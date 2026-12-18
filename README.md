# Developer platform

[Contributing](CONTRIBUTING.md) · [Architecture](docs/architecture.md) · [Bounded contexts](docs/bounded-contexts.md) · [State and recovery](docs/state-management.md) · [Deployment strategies](docs/deployment-strategies.md) · [MVP and pilot](docs/mvp.md) · [Testing](docs/testing.md)

An internal developer platform for one company with several engineering teams. The Next.js portal opens on **My apps**, a searchable list of services you own or collaborate on. It calls a Python modular monolith with PostgreSQL, a resumable worker and a local deployment runner.

**[MVP implementation plan](docs/implementation-plan.md)** — Track the four active milestones, task dependencies, acceptance criteria and evidence needed to move from the simulator to a two-team pilot.

**Current scope** — Import a trusted Git fixture, build an OCI image and promote the verified staging digest to production. Local rollouts include Initial, Blue-Green, manual Canary, Canary-Safe and Rolling Update. You can also release settings independently and roll back both code and settings. Identities are synthetic. Company sign-in, GitHub and AWS remain planned. The local MVP and planned pilot run without AI. The [deferred backlog](docs/deferred/ai.md) preserves the assistant proposal for later.

## Run the portal

With Docker Compose and Make available, run this from the repository root.

```sh
make up
```

First startup generates a database password in an ignored root `.env` file using OpenSSL. For an existing database, [configure its password first](CONTRIBUTING.md#local-setup).

Open [My apps](http://127.0.0.1:3000/). Choose **Import app**, select **shipping-api** and keep four replicas to try all strategies. After staging verifies, select **Promote staging**, review **Initial** and confirm. Run `make merge APP=shipping-api` for another revision. Follow the [local walkthrough](docs/local-development.md#import-and-promote-a-service) to try a failed update, retry and rollback.

For a ready-made incident, open [orders-api](http://127.0.0.1:3000/apps/orders-api). On fresh volumes a private probe rejects release 42 while [production](http://127.0.0.1:8088/) stays on 41. Run `make healthy` and review a retry.

Run `make test` for the PostgreSQL suite. For browser tests, run `make bootstrap` once followed by `make test-live` and `make test-demo`. Use `make down` to stop the workspace while preserving data. See [local development and recovery](docs/local-development.md) for ports, access, failure injection and reset instructions.

## Test AWS integration locally

Run `make test-aws` to check the sandbox template, SDK contracts and [ECS strategy prerequisites](docs/aws-emulator.md#m302-strategy-prerequisites). Docker runs three isolated AWS Emulator suites, up to two at a time. Use `make test-aws-strategies` for just the strategy checks, including a one-minute timeout. The tests need no AWS account, credentials or running portal. See the [sandbox record and operation coverage](docs/aws-emulator.md) for individual commands and remaining cloud checks.

## Run the optional in-memory simulator

This separate mode uses the same default ports. Stop the Compose workspace first. The simulator resets on API restart.

Tested with Python 3.13 and Node.js 26. In one terminal, start the API from the repository root.

```sh
cd backend
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m uvicorn developer_platform.api:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the portal from the repository root.

```sh
cd frontend
npm ci
npm run dev
```

Open [the portal](http://127.0.0.1:3000/) or [the API reference](http://127.0.0.1:8000/docs). Next.js proxies `/api` to FastAPI. The scripts use webpack for development and builds. To serve an optimized build, use `npm run build && npm start` in place of `npm run dev`.

1. Open **Review retry**, select **Canary-Safe** and start the simulation.
2. Pass the private check to send 5% of simulated traffic to release 42. Choose **No data** to hold at 5%. Fail the check to restore release 41.
3. Retry and pass every check to verify release 42. Review a rollback to restore the earlier image and settings.

The **Strategies** tab describes nine workflows. Six support retries here. Initial, All-In and Migration belong to different workflows. The [standalone prototype](docs/portal.html) offers **Explore rollouts** for all nine without starting a server. Keep `docs/rollouts.js` beside the HTML file.

## Three concepts in the portal

| Concept | What it means | Example |
| --- | --- | --- |
| **App** | One service owned by a team | Fulfillment owns `orders-api`. |
| **Environment** | A place that runs the app with its own settings and access rules | Staging and Production. |
| **Release** | The exact image and settings deployed to one environment | Production release 41 contains image `1cc2…` and settings version 12. |

The recorded owner sees an app under **Owned**. Team members and people with an explicit read grant see it under **Collaborating**. Team roles determine who can deploy. A build produces an image. A deployment records how a release reached an environment. Cloud resource names, task definitions and registry details are available under technical details. **Local demo** is a separate workspace with its own data, never a source of production artifacts.

## Pilot experience

On a fresh workspace, open **orders-api**. The production panel shows #41 serving traffic. **Release summary** shows that the private check on #42 returned HTTP 503 before traffic moved. Follow **Inspect probe** to the event or expand **Compare changes** to inspect the commit and settings.

Once the dependency recovers, **Review retry** shows the target, checks, exposure and recovery release. A maintainer confirms the change. Rollback becomes relevant after a successful switch. The [pilot decision](docs/mvp.md#pilot-decision) measures how quickly engineers can diagnose and recover using these controls.

## Planned release workflow

1. Import a GitHub repository. Confirm the inferred owner, port and health path, then deploy to staging.
2. Build the tracked commit once. Show the staging URL, checks and timeline. Merge subsequent changes to repeat.
3. Promote the verified image with production's own versioned configuration. Review the diff and confirm.
4. Verify the stable endpoint. If a release needs to be undone, restore the previous image and settings together. Database writes and external effects are outside that guarantee.

## Target architecture

- **Portal first.** Next.js App Router, TypeScript, Tailwind CSS and shadcn/ui. An app list, one app page, a deployment timeline and a common review panel. Make failures understandable before adding more services.
- **One backend.** A Python modular monolith exposes FastAPI routes. Its API and private worker share [bounded contexts](docs/bounded-contexts.md) and one PostgreSQL database. Only the worker can execute authorized changes.
- **Two runtime implementations.** Docker and a local proxy for fast testing. Amazon ECS on Fargate with an Application Load Balancer for AWS. Emulators supplement the local tests.
- **One pilot.** Two teams, a few stateless HTTP services, one AWS region and an existing company identity provider. Defer additional workload types and self-service data services until the release workflow proves useful.

[Mercado Libre's account of Fury](https://medium.com/mercadolibre-tech/the-true-power-of-an-internal-developer-platform-ade8e88626f4) informs the emphasis on ownership and self-service. The first experiment here is whether a developer can diagnose a failed release and review a safe next action in a minute.

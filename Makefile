.PHONY: up down stop logs healthy fail test test-live test-demo bootstrap reset restart-worker
APP ?= shipping-api
NUMBER ?= 0
MODE ?= load
up:
	sh scripts/up.sh

down:
	docker compose --profile test down

stop:
	docker compose --profile test stop

logs:
	docker compose logs --tail=50 -f api worker

healthy:
	docker compose exec -T app42 touch /data/healthy

fail:
	docker compose exec -T app42 python -c 'from pathlib import Path; Path("/data/healthy").unlink(missing_ok=True)'

restart-worker:
	docker compose restart worker

.PHONY: merge break-build exercise
merge:
	docker compose exec -T runner python3 builds.py "$(APP)"

break-build:
	docker compose exec -T runner python3 builds.py "$(APP)" --broken

exercise:
	docker compose exec -T runner python3 drill.py "$(APP)" "$(MODE)" "$(NUMBER)"

reset:
	@test "$(CONFIRM)" = "developer-platform-local" || (echo "This erases fixture volumes. Use make reset CONFIRM=developer-platform-local" && exit 1)
	docker compose -p developer-platform-local --profile test down --volumes
	$(MAKE) up

test:
	sh scripts/init-db-env.sh
	docker compose run --build --rm test

bootstrap:
	python3.13 -m venv backend/.venv
	backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
	cd frontend && npm ci && npx playwright install chromium --only-shell

test-demo:
	sh scripts/check-demo.sh

test-live:
	sh scripts/test-live.sh

# M3 runs in disposable network namespaces. No published ports or host profiles.
AWS_TEST_IMAGE := platform-m3-emulator:1.0.1289
AWS_TEST_RUN := docker run --rm --network none --read-only \
	--tmpfs /tmp:rw,nosuid,nodev,noexec,size=144m --cap-drop ALL \
	--security-opt no-new-privileges --memory 2g --memory-swap 2g \
	--cpus 2 --pids-limit 256 $(AWS_TEST_IMAGE)

.PHONY: test-aws test-aws-sandbox test-aws-contracts test-aws-strategies test-aws-pilot aws-test-image aws-sandbox-template
test-aws:
	$(MAKE) -j2 test-aws-sandbox test-aws-contracts test-aws-strategies test-aws-pilot

aws-test-image:
	docker build -f infra/aws/Dockerfile -t $(AWS_TEST_IMAGE) .

test-aws-sandbox: aws-test-image
	$(AWS_TEST_RUN) sandbox.py

test-aws-contracts: aws-test-image
	$(AWS_TEST_RUN) test_contracts.py

test-aws-strategies: aws-test-image
	$(AWS_TEST_RUN) -m unittest -v test_ecs test_strategies

aws-sandbox-template:
	@python3 infra/aws/template.py

test-aws-pilot: aws-test-image
	$(AWS_TEST_RUN) -m unittest -v test_pilot
	@set -eu; \
	export AWS_TEST_IMAGE=$(AWS_TEST_IMAGE) PILOT_PASSWORD=$$(openssl rand -hex 32); \
	compose() { docker compose --env-file /dev/null -p "m304-$$$$" -f infra/aws/pilot-postgres.yaml "$$@"; }; \
	trap 'compose down --volumes' EXIT; \
	compose up --pull never --exit-code-from checks

.PHONY: aws-pilot-template
aws-pilot-template:
	@python3 infra/aws/pilot_template.py

.PHONY: test-pilot-portal
test-pilot-portal:
	docker build --build-arg PLATFORM_MODE=pilot -t platform-m304-portal frontend
	docker run --rm -i --network none --read-only --tmpfs /tmp --cap-drop ALL \
		--security-opt no-new-privileges platform-m304-portal \
		node --input-type=module < infra/aws/check-portal.mjs

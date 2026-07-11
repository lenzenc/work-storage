-include .env
export

.DEFAULT_GOAL := help

.PHONY: help up down logs migrate run e2e test test-unit test-integration tamper clean

help: ## Show this list of commands
	@grep -hE '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

up: ## Start MinIO + Postgres
	docker compose up -d
	@echo "Waiting for services to become healthy..."
	@until [ "$$(docker inspect -f '{{.State.Health.Status}}' work-storage-postgres 2>/dev/null)" = "healthy" ]; do sleep 1; done
	@until [ "$$(docker inspect -f '{{.State.Health.Status}}' work-storage-minio 2>/dev/null)" = "healthy" ]; do sleep 1; done
	@echo "Postgres + MinIO are up."

down: ## Stop and remove containers (volumes persist)
	docker compose down

clean: ## Stop containers and wipe volumes (all data, including WORM-locked objects)
	docker compose down -v

logs: ## Tail service logs
	docker compose logs -f

migrate: ## Apply Alembic migrations
	uv run alembic upgrade head

run: ## Run the API locally (expects `make up && make migrate` first)
	uv run uvicorn app.main:app --reload --port 8000

e2e: ## Scripted functional walkthrough against a running API
	uv run python scripts/e2e_flow.py

tamper: ## Bypass the append-only triggers and mutate one audit row, to demonstrate that /audit/verify still catches it
	docker compose exec -T postgres psql -U $${POSTGRES_USER:-worm_app} -d $${POSTGRES_DB:-worm_documents} -f /dev/stdin < scripts/tamper.sql

test: test-unit test-integration ## Run the full test suite

test-unit: ## Fast tests, no docker services required
	uv run pytest tests/unit -v

test-integration: ## Requires `make up && make migrate` first
	uv run pytest tests/integration -v -m integration

.PHONY: help install dev db-init db-migrate db-upgrade test lint format

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

install: ## Install dependencies
	pip install -e ".[dev]"

dev: ## Run development server with auto-reload
	uvicorn src.main:app --reload --host 0.0.0.0 --port 8000

db-init: ## Initialize database with pgvector
	psql -U raguser -d personalrag -c "CREATE EXTENSION IF NOT EXISTS vector;"

db-migrate: ## Create new alembic migration
	alembic revision --autogenerate -m "$(msg)"

db-upgrade: ## Run alembic migrations
	alembic upgrade head

db-downgrade: ## Rollback one migration
	alembic downgrade -1

test: ## Run tests
	pytest

lint: ## Run linter
	ruff check src/ tests/

format: ## Format code
	ruff format src/ tests/

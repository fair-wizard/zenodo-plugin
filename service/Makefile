.PHONY: install
install:
	uv sync

.PHONY: lint
lint:
	uv run ruff check

.PHONY: typecheck
typecheck:
	uv run ty check

.PHONY: format
format:
	uv run ruff format

.PHONY: requirements
requirements:
	uv pip compile pyproject.toml > requirements.txt

.PHONY: dev
dev:
	uv run $(if $(wildcard .env),--env-file .env) uvicorn zenodo_plugin_service:create_app --factory --reload --proxy-headers --host "$(or $(HOST),127.0.0.1)" --port 8000

.PHONY: build
build:
	uv build

.PHONY: dist
dist: build
	uv dist

.PHONY: test
test:
	uv run pytest

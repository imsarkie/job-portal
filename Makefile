.PHONY: up down test lint typecheck

up:
	docker compose up --build

down:
	docker compose down

test:
	docker compose run --rm --no-deps api pytest -q

lint:
	docker compose run --rm --no-deps api ruff check app tests

typecheck:
	docker compose run --rm --no-deps api mypy app

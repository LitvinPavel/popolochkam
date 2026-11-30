# Makefile

.PHONY: migrate
migrate:
	docker compose run --rm server alembic upgrade head

.PHONY: test
test:
	docker compose run --rm server pytest -s

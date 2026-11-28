.PHONY: up migrate test integration eval-run eval-score eval-sync hooks ollama-models

ADAPTER ?= phase1

up:
	docker compose up -d --build

migrate:
	alembic upgrade head

test:
	pytest

integration:
	pytest -m integration

eval-run:
	REPOSITORY_BACKEND=memory python -m eval.harness.run --adapter $(ADAPTER)

eval-score:
	python -m eval.harness.score $(RUN)

eval-sync:
	python -m eval.harness.sync

ollama-models:
	python -m eval.harness.ollama_models --where $(WHERE)

hooks:
	ln -sf "$(CURDIR)/scripts/check_status_updated.sh" "$$(git rev-parse --git-path hooks)/commit-msg"

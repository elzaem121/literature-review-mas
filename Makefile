.PHONY: up migrate test integration eval-run eval-score eval-sync hooks ollama-models eval-compare \
	eval-judge eval-calibrate eval-confirm eval-search-judge-validate eval-search-judge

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
	REPOSITORY_BACKEND=memory python -m eval.harness.run --adapter $(ADAPTER) $(if $(RETRIEVAL_ONLY),--retrieval-only) $(if $(PAPERS),--papers $(PAPERS)) $(if $(MAX_EXTRACTION_S),--max-extraction-s $(MAX_EXTRACTION_S)) $(if $(RUN_SEARCH),--run-search) $(if $(SEARCH_ONLY),--search-only)

eval-score:
	python -m eval.harness.score $(RUN) $(if $(JUDGE),--judge $(JUDGE))

eval-sync:
	python -m eval.harness.sync

ollama-models:
	python -m eval.harness.ollama_models --where $(WHERE)

eval-compare:
	python -m eval.harness.compare --cand $(CAND) $(if $(TARGET),--target $(TARGET)) $(if $(FIX),--fix) $(if $(BASE),--base $(BASE)) $(if $(JUDGE),--judge $(JUDGE))

eval-judge:
	python -m eval.harness.judge $(RUN) $(if $(JUDGE),--judge $(JUDGE)) $(if $(REPEAT),--repeat) $(if $(CORRECTNESS_ONLY),--correctness-only)

eval-calibrate:
	$(if $(SET),,$(error SET is required, for example SET=calibration_v1))
	python -m eval.harness.judge --calibration --judge $(JUDGE) $(if $(REPEAT),--repeat) $(if $(NO_SELECT),--no-select) $(if $(SET),--set $(SET))

eval-confirm:
	CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 python -m eval.harness.confirm $(RUN) $(if $(JUDGE),--judge $(JUDGE)) $(if $(FORCE),--force)

eval-search-judge-validate:
	python -m eval.harness.search_judge $(if $(SEARCH_JUDGE),--judge $(SEARCH_JUDGE)) validate

eval-search-judge:
	$(if $(RUN),,$(error RUN is required, for example RUN=<run_id>))
	python -m eval.harness.search_judge $(if $(SEARCH_JUDGE),--judge $(SEARCH_JUDGE)) run $(RUN)

hooks:
	ln -sf "$(CURDIR)/scripts/check_status_updated.sh" "$$(git rev-parse --git-path hooks)/commit-msg"

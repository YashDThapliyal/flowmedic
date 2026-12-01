# FlowMedic developer commands. Run `make setup` once, then `make test`.
VENV   := .venv
PY     := $(VENV)/bin/python
IMAGE  := flowmedic-tools:latest
# one tools container per checkout; must match flowmedic.docker.container_name
CONTAINER := flowmedic-tools-$(shell printf '%s' "$(CURDIR)" | shasum | cut -c1-8)

.PHONY: setup venv docker-check docker-build docker-up docker-down smoke test bench check check-or-debug eval report db memory demo demo-replay demo-fail demo-fail-replay record-demo demo-hard demo-hard-replay neo4j-up neo4j-down cirfix ui-install ui-dev ui-build ui ui-test demo-ui screens ui-runs

setup: docker-check docker-build venv docker-up smoke
	@echo "Setup complete."

docker-check:
	@bash scripts/check_docker.sh

venv:
	@test -x $(PY) || uv venv --python 3.12 $(VENV) || python3 -m venv $(VENV)
	@if command -v uv >/dev/null 2>&1; then uv pip install --python $(PY) -q -e .; \
	 else $(PY) -m pip install -q -e .; fi

docker-build: docker-check
	docker build -t $(IMAGE) docker/
	@# recreate the container so it always runs the freshly built image
	-@docker rm -f $(CONTAINER) >/dev/null 2>&1

docker-up: docker-check venv
	@$(PY) -c "from flowmedic.docker import ensure_container; ensure_container()"
	@echo "Container $(CONTAINER) is running."

docker-down:
	-docker rm -f $(CONTAINER)

smoke: venv
	$(PY) -m pytest -q tests/test_smoke.py

test: venv
	$(PY) -m pytest -q

bench: venv docker-up
	$(PY) -m flowmedic.inject

# make check DESIGN=designs/fifo        (or a bench case folder)
DESIGN ?= designs/fifo
check: venv
	$(PY) -m flowmedic.cli check $(DESIGN)

# Run the checks; if anything fails, hand the design to the agent.
check-or-debug: venv
	@$(PY) -m flowmedic.cli check $(DESIGN) || $(PY) -m flowmedic.cli debug $(DESIGN) $(DEBUG_ARGS)

# make eval SPLIT=dev CONDITIONS=oneshot,full MODEL=dev   (MODEL: dev | main | exact name)
SPLIT ?= dev
CONDITIONS ?= oneshot,full
MODEL ?= dev
WORKERS ?= 4
eval: venv docker-up
	$(PY) -m flowmedic.eval --split $(SPLIT) --conditions $(CONDITIONS) --model $(MODEL) --workers $(WORKERS)

report: venv
	$(PY) -m flowmedic.report

# Restore data/flowmedic.db (gitignored) from the tracked snapshot data/flowmedic.seed.db. Offline.
db: venv
	$(PY) -m flowmedic.memory --restore

# Index kb/ and rebuild past-fix memory from solved dev-split runs (never test); refreshes the snapshot.
memory: venv
	$(PY) -m flowmedic.memory $(if $(MEMORY_MODEL),--model $(MEMORY_MODEL),)

# ---- demo
DEMO_CASE = $(shell cat demo/demo_case.txt 2>/dev/null)
FAIL_CASE = $(shell cat demo/demo_fail_case.txt 2>/dev/null)
SPEED ?= 1

# Live: the agent debugs the curated case with the main model; you approve the fix.
demo: venv docker-up
	$(PY) -m flowmedic.cli debug $(DEMO_CASE) --model main

# Offline: replays traces/demo.json. No API key, no network, no Docker.
demo-replay:
	$(PY) -m flowmedic.cli debug $(DEMO_CASE) --replay traces/demo.json --speed $(SPEED)

# Honest limitation, live: cheap model, verify step off, on a two-site bug. The agent usually
# fixes one site confidently and stops; rerunning the checks afterwards shows it is incomplete.
demo-fail: venv docker-up
	-$(PY) -m flowmedic.cli debug $(FAIL_CASE) --model dev --no-verify --auto-approve
	-$(PY) -m flowmedic.cli check $(FAIL_CASE) --last-run

demo-fail-replay:
	$(PY) -m flowmedic.cli debug $(FAIL_CASE) --replay traces/demo_fail.json --speed $(SPEED)

# Record fresh traces (demo: only from a fixed run; fail: only from a run whose fix is incomplete).
record-demo: venv docker-up
	$(PY) -m flowmedic.demo record
	$(PY) -m flowmedic.demo record --fail

# Second demo (phase 11): an end-to-end failure where one-shot fails and the agent wins by
# probing internal signals across modules.
HARD_CASE = $(shell cat demo/demo_hard_case.txt 2>/dev/null)
demo-hard: venv docker-up
	$(PY) -m flowmedic.cli debug $(HARD_CASE) --model main

demo-hard-replay:
	$(PY) -m flowmedic.cli debug $(HARD_CASE) --replay traces/demo_hard.json --speed $(SPEED)

# ---- design graph (phase 9): optional Neo4j backend; NetworkX is used when it is not running
NEO4J := flowmedic-neo4j
# local-only password; if you change it, set the same NEO4J_PASSWORD in .env for the client
NEO4J_PASSWORD ?= flowmedic-graph
neo4j-up: docker-check
	@docker start $(NEO4J) >/dev/null 2>&1 || docker run -d --name $(NEO4J) -p 127.0.0.1:7474:7474 -p 127.0.0.1:7687:7687 \
		-e NEO4J_AUTH=neo4j/$(NEO4J_PASSWORD) -e NEO4J_server_memory_heap_max__size=1G neo4j:5-community >/dev/null
	@$(PY) -c "import time; from flowmedic.design_graph import neo4j_available as ok; \
	[time.sleep(2) for _ in range(30) if not ok()]; print('Neo4j is up at bolt://localhost:7687' if ok() else 'Neo4j did not start')"

neo4j-down:
	-docker rm -f $(NEO4J)

# ---- external validation (phase 12): CirFix benchmark, fetched at a pinned commit (MIT license)
# Writes bench/external/cirfix/ (gitignored) and its hidden answers; then:
#   make eval SPLIT=cirfix CONDITIONS=oneshot,full MODEL=dev
cirfix: venv docker-up
	bash scripts/fetch_cirfix.sh
	$(PY) -m flowmedic.cirfix

# ---- review UI (phase 13): FastAPI on 127.0.0.1:8765 serving ui/dist
UI_DIR := ui
ui-install:
	cd $(UI_DIR) && npm install --no-audit --no-fund

ui-build: ui-install
	cd $(UI_DIR) && npm run build

# Build and serve at http://127.0.0.1:8765 (local only)
ui: venv ui-build ui-runs
	$(PY) -m flowmedic.server --port 8765

# Vite dev server on :5173 (proxies /api to a running `python -m flowmedic.server`)
ui-dev: ui-install
	cd $(UI_DIR) && npm run dev

# Unit tests (Vitest) and end-to-end tests (Playwright; starts the server if needed).
# FM_SKIP_LIVE=1 skips the two live runs (gpt-6-luna: a small case, about $0.002, and the
# rv32_soc_bug_014 demo path, about $0.01).
ui-test: venv ui-build ui-runs
	cd $(UI_DIR) && npx vitest run && npx playwright install chromium && npx playwright test

# Build, serve, and open the Review inbox (recorded runs work offline; live runs need an API key)
demo-ui: venv ui-build ui-runs
	@(sleep 2 && (open http://127.0.0.1:8765/ 2>/dev/null || xdg-open http://127.0.0.1:8765/ 2>/dev/null || true)) &
	$(PY) -m flowmedic.server --port 8765

# V3 screenshots for the README: real screens from recorded runs, into docs/screenshots/v3/
screens: venv ui-build ui-runs
	@mkdir -p results/logs
	@pid=""; if ! curl -s 127.0.0.1:8765/api/health >/dev/null; then \
	  $(PY) -m flowmedic.server --port 8765 > results/logs/server.log 2>&1 & pid=$$!; \
	  for i in $$(seq 1 60); do curl -s 127.0.0.1:8765/api/health >/dev/null && break; sleep 0.5; done; fi; \
	(cd ui && node scripts/v3-screens.mjs); status=$$?; \
	if [ -n "$$pid" ]; then kill $$pid 2>/dev/null; fi; \
	exit $$status

# Recorded runs for the UI (runs/ is gitignored): unpack the tracked bundle if they are missing
ui-runs:
	@scripts/ui_runs.sh unpack

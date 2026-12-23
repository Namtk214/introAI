PY := .venv/bin/python
HOST ?= 127.0.0.1
PORT ?= 8000
.PHONY: setup build start test login check-model docker
setup:
	python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt && cd frontend && npm install
build:
	cd frontend && npm run build
start: build
	$(PY) -m uvicorn --app-dir backend --factory campus.api.app:server --env-file .env --host $(HOST) --port $(PORT)
test:
	./run_tests.sh
	cd frontend && npm test
docker:
	docker build -t eventlab .
	docker run --rm --name eventlab --env-file .env -p $(PORT):8000 -v "$(CURDIR)/data:/app/data" eventlab
login:
	node --experimental-strip-types --no-warnings tools/mistral-login/login.ts
check-model:
	$(PY) tools/check_model.py

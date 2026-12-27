.PHONY: install dev-api dev-web test build db up down

install:   ## install the backend and the web app
	cd backend && pip install -e ".[dev]"
	cd web && npm install

dev-api:   ## API on http://localhost:8000, reloads on change
	cd backend && uvicorn app.main:app --reload $(if $(wildcard .env),--env-file ../.env)

dev-web:   ## web app on http://localhost:5173, reloads on change
	cd web && npm run dev

test:      ## no AI key or database needed
	cd backend && pytest -q -n auto

build:     ## check types and build the web app
	cd web && npm run build

db:        ## start only Postgres
	docker compose up -d db

up:        ## everything in Docker, on http://localhost:8000
	docker compose up --build

down:
	docker compose down

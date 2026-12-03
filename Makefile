.PHONY: run test lint migrate seed

run:
	uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

test:
	pytest

lint:
	ruff check app tests
	mypy app tests

migrate:
	alembic upgrade head

seed:
	python -m app.db.seeds

webhooks:
	python -m app.bot.webhooks set

webhooks-info:
	python -m app.bot.webhooks info
	
webhooks-delete:
	python -m app.bot.webhooks delete
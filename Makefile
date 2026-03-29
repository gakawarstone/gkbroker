dev:
	uv run uvicorn main:app --host 0.0.0.0 --reload

lock:
	uv export --no-hashes --format requirements-txt > requirements.txt

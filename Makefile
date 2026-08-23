.PHONY: test doctor demo-minute demo-hour demo-day serve

test:
	uv run --extra test pytest -q -s
	uv run python -m compileall -q src tests

doctor:
	uv run urban-microclimate doctor --config examples/synthetic_minute.json

demo-minute:
	uv run urban-microclimate run --config examples/synthetic_minute.json --output-dir runs

demo-hour:
	uv run urban-microclimate run --config examples/synthetic_hour.json --output-dir runs

demo-day:
	uv run urban-microclimate run --config examples/synthetic_day.json --output-dir runs

serve:
	uv run --extra service urban-microclimate serve --host 127.0.0.1 --port 8000 --output-dir runs

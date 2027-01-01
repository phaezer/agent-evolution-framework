.PHONY: up down test ui demo
up: ; ./scripts/up.sh
down: ; docker compose --env-file $${AEF_HOME:-$$HOME/.aef}/admin.env down
test: ; uv run pytest -q
ui: ; uv run aef ui
demo: ; uv run aef demo

# Developing

```bash
make up      # once, the tests use its database server
make test    # each test makes and removes its own database
```

| File | Checks |
|---|---|
| `tests/test_properties.py` | The promises, on every case of a small model |
| `tests/test_security.py` | Attempts to approve, forge, edit and hide |
| `tests/test_service.py` | Memory, git, versions, undo, ten writers at once |
| `tests/test_reflection.py` | Signatures, classes, adapters, redaction |
| `tests/test_mcp.py` | Every tool, through a real stdio client |

`AEF_OFFLINE=1` skips the one test that needs the embedding model.

To teach AEF a new failure, add a rule in `signatures.py`, its wording in `_ADVICE` in `engine.py`, and a case in `test_signatures`. Keep log text out of the wording, because it can reach a prompt.

| Variable | Meaning |
|---|---|
| `AEF_HOME` | Data folder, default `~/.aef` |
| `AEF_PORT` | Database port at first `make up`, default 5439 |
| `AEF_EMBEDDER=lexical` | No model, match shared words |
| `AEF_LOG=INFO` | One JSON line per operation on stderr |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Send traces there. Nothing is sent without it |

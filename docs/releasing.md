# Releasing

For maintainers.

Every push to `main` and every pull request runs `.github/workflows/ci.yml`: lint and types, all tests on Python 3.12, 3.13 and 3.14 with a real database and real containers, and an install of the built package on Linux and macOS.

`.github/workflows/docs.yml` builds these pages on every push to `main` and every pull request, and publishes them from `main` once the repository is public.

Pushing a tag such as `v0.2.0` runs `.github/workflows/release.yml`:

1. It stops unless the tag matches `pyproject.toml`, the commit is on `main`, and a `LICENSE` file exists.
2. All CI checks run again.
3. The package is built once and published to PyPI.
4. A GitHub release gets the same files.
5. On a Mac, the Homebrew formula is written, installed and tested. Only then does it go to the tap.

## Make a release

```bash
uv version --bump minor                 # or patch; changes pyproject.toml and uv.lock
git commit -am "Release $(uv version --short)" && git push
git tag "v$(uv version --short)" && git push origin "v$(uv version --short)"
```

A version on PyPI can never be replaced. If something is wrong, release a new one. If only a later step failed, run the failed jobs again on GitHub.

## Set up once

1. **Repositories.** `phaezer/agent-evolution-framework` for this code and a public `phaezer/homebrew-tap` with at least one commit. Another owner or name means changing the addresses in `pyproject.toml`, `mkdocs.yml`, `README.md`, `docs/getting-started.md`, this page and `packaging/formula.py`.
2. **PyPI.** At <https://pypi.org/manage/account/publishing/> add a pending publisher: project `agent-evolution-framework`, owner `phaezer`, repository `agent-evolution-framework`, workflow `release.yml`, environment `pypi`. No token is stored anywhere.
3. **Tap key.** Make a key pair with `ssh-keygen -t ed25519 -N "" -f tap-key`. The public half becomes a deploy key with write access on `homebrew-tap`. The private half becomes the secret `HOMEBREW_TAP_KEY` in the environment `homebrew` of this repository. Then delete both files. This key can change only the tap.
4. **Environments.** Create `pypi` and `homebrew` in the repository settings and allow only tags `v*`. Add yourself as a required reviewer on `pypi` to confirm each release by hand.
5. **Pages.** In the repository settings under Pages, choose GitHub Actions as the source. This needs a public repository on a free plan.

## Good to know

- The formula installs ready-made wheels, checked against the checksums in `uv.lock`, because building onnxruntime from source is not practical. Homebrew's own collection does not accept that, so it lives in a tap.
- Actions are pinned to exact commits. Dependabot proposes updates to them and to the Python packages once a month.
- Look at the formula without releasing: `uv build && python3 packaging/formula.py dist/*.tar.gz`.

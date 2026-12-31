set dotenv-load
set shell := ['bash', '-c']

@_:
    just --list

# Run tests
[group('qa')]
test args='':
    uv run -m pytest {{args}}

[group('qa')]
test-live args='':
    USE_MOCKS=false uv run -m pytest {{args}}

# Run all code style and lint checks
[group('qa')]
check:
    uv run black --check src/ tests/
    uv run isort --check-only src/ tests/
    uv run flake8 src/ tests/
    uv run pyright

# Run pre-commit hooks (default: all files; omit args on commit for staged-only)
[group('qa')]
pre-commit args='--all-files':
    uv run pre-commit run {{args}}

# Auto-fix formatting (black, isort)
[group('qa')]
format:
    uv run black src/ tests/
    uv run isort src/ tests/

[group('build')]
build:
    uv build
    docker buildx build --platform linux/amd64,linux/arm64 -t xorrkaz/cml-mcp:latest -t xorrkaz/cml-mcp:$(uv version --short) .

# Update dependencies
[group('lifecycle')]
update:
    uv sync --upgrade --all-extras

# Ensure project virtualenv is up to date (production only)
[group('lifecycle')]
install:
    uv sync --all-extras --no-dev

# Install with development dependencies
[group('lifecycle')]
dev-install:
    uv sync --all-extras

[group('lifecycle')]
publish_pypi:
    @echo -n PyPi Token: ; \
    read -s token ; \
    echo ; \
    echo "Publishing package to PyPi..." ; \
    uv publish --token "$token"

[group('lifecycle')]
publish_mcp:
    mcp-publisher login github
    mcp-publisher publish

[group('lifecycle')]
publish_docker:
    docker login
    docker buildx build --platform linux/amd64,linux/arm64 -t xorrkaz/cml-mcp:latest -t xorrkaz/cml-mcp:$(uv version --short) --push .

[group('lifecycle')]
publish: build publish_pypi publish_mcp publish_docker

# Remove temporary files
[group('lifecycle')]
[confirm("This will delete .venv, caches, and __pycache__ directories. Continue?")]
clean:
    rm -rf .venv .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov
    find . -type d -name "__pycache__" -exec rm -r {} +

[group('lifecycle')]
distclean:
    rm -rf dist

# Recreate project virtualenv from nothing
[group('lifecycle')]
[confirm("This will delete and recreate the entire virtual environment. Continue?")]
fresh: clean dev-install

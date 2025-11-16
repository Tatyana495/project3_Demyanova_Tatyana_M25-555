.PHONY: install project build publish package-install lint

install:
	poetry install

project:
	poetry run project --help

build:
	poetry build

publish:
	poetry publish --dry-run

package-install:
	pip install dist/*.whl

lint:
	poetry run ruff check .

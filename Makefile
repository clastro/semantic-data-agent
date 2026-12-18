export DBT_PROFILES_DIR := $(CURDIR)/dbt_project
DBT := cd dbt_project && dbt

.PHONY: seeds build test replay all

seeds:
	python scripts/generate_seeds.py

build:
	$(DBT) build --exclude fct_conversion_scores
	python ml/train_conversion_model.py
	$(DBT) build --select fct_conversion_scores

test:
	python -m pytest -q

replay:
	python -m evals.replay check

all: build test replay

# Développement

## Prérequis

- Python 3.12 ;
- uv ;
- Git.

## Commandes

```bash
uv sync --group dev
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run pytest
uv run pytest --cov=smartwatch --cov-report=term-missing --cov-fail-under=85
uv run bandit -r src -x src/smartwatch/synthetic.py
uv export --format requirements-txt --no-hashes --no-editable --output-file /tmp/smartwatch-requirements.txt
uv run pip-audit -r /tmp/smartwatch-requirements.txt
```

Ces vérifications doivent passer avant chaque commit. Les hooks Git ne doivent pas être contournés. Avant une livraison, ajouter :

```bash
uv build
uv run smartwatch --help
sh -n deploy/daily-update.sh
```

Le smoke test HTTP doit utiliser une interface loopback, par exemple `127.0.0.1`, jamais une exposition publique du sandbox. Voir [l’architecture](ARCHITECTURE.md), [la validation des analyses](VALIDATION.md), [l’audit sécurité](SECURITY.md) et [le déploiement](DEPLOYMENT.md). L’exclusion Bandit est limitée au fichier de fixtures déterministes `synthetic.py` et documentée dans l’audit.

## Branches

1. Partir de `dev` à jour.
2. Créer une branche de fonctionnalité.
3. Ajouter des tests avec le changement.
4. Mettre à jour le README et les documents concernés.
5. Fusionner dans `dev` avec `git merge --no-ff` après validation.
6. Promouvoir `dev` vers `main` seulement après validation de la version.

## Données locales

Le répertoire `var/` est prévu pour la base SQLite et les imports locaux. Il est ignoré par Git. Utiliser uniquement des données synthétiques ou anonymisées dans les tests et les exemples.

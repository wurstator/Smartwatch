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
```

Ces quatre vérifications doivent passer avant chaque commit. Les hooks Git ne doivent pas être contournés.

## Branches

1. Partir de `dev` à jour.
2. Créer une branche de fonctionnalité.
3. Ajouter des tests avec le changement.
4. Mettre à jour le README et les documents concernés.
5. Fusionner dans `dev` avec `git merge --no-ff` après validation.
6. Promouvoir `dev` vers `main` seulement après validation de la version.

## Données locales

Le répertoire `var/` est prévu pour la base SQLite et les imports locaux. Il est ignoré par Git. Utiliser uniquement des données synthétiques ou anonymisées dans les tests et les exemples.

# Smartwatch

Application Python mono-utilisateur pour importer les données d’une Withings ScanWatch 2, conserver un journal de vie et étudier des signaux associés au sommeil et aux perturbations respiratoires.

> Outil personnel d’exploration et de suivi. Il ne diagnostique pas l’apnée du sommeil et ne remplace pas un avis médical.

## État

Le socle, l’import Withings et le générateur synthétique sont fonctionnels. L’analyse, l’interface web et le journal sont en cours d’implémentation.

## Socle technique

- Python 3.12 et [uv](https://docs.astral.sh/uv/) ;
- FastAPI, Jinja2 et SQLite pour l’application à venir ;
- pandas, NumPy et statsmodels pour les analyses ;
- Ruff, ty et pytest à chaque commit.

## Installation

```bash
uv sync --group dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run ty check
```

## Import et données synthétiques

```bash
uv run smartwatch init-db
uv run smartwatch import /chemin/vers/export-withings.zip
uv run smartwatch generate-synthetic var/synthetic.zip --nights 14 --scenario mixed --seed 42
uv run smartwatch import var/synthetic.zip
```

L’import accepte les archives ZIP et les CSV pris en charge, conserve une copie brute dans `var/raw/` et ignore une archive déjà importée. Les scénarios synthétiques disponibles sont `normal`, `desaturation`, `artifacts`, `missing` et `mixed`.

## Organisation Git

- `main` contient la production ;
- `dev` contient l’intégration ;
- les branches de fonctionnalité partent de `dev` et y sont fusionnées avec `--no-ff` ;
- le README est mis à jour avec chaque changement significatif ;
- les commits utilisent l’identité `Anna & Robbie`, sans co-auteur.

## Documentation

- [Formats et limites des exports Withings](docs/DATA_WITHINGS.md)
- [Développement et vérifications](docs/DEVELOPMENT.md)

## Confidentialité

Les exports de santé, la base SQLite, les secrets et le répertoire `var/` ne doivent jamais être commités. Le fichier `.env.example` documente les variables sans contenir de secret.

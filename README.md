# Smartwatch

Application Python mono-utilisateur pour importer les données d’une Withings ScanWatch 2, conserver un journal de vie et étudier des signaux associés au sommeil et aux perturbations respiratoires.

> Outil personnel d’exploration et de suivi. Il ne diagnostique pas l’apnée du sommeil et ne remplace pas un avis médical.

## État

Le MVP est fonctionnel : import Withings, données synthétiques, analyse nocturne, interface web, comptes, journal, météo, statistiques exploratoires, sauvegarde et déploiement systemd. Des passes approfondies de tests, fuzzing, audit sécurité et validation statistique ont corrigé les défauts détectés.

## Socle technique

- Python 3.12 et [uv](https://docs.astral.sh/uv/) ;
- FastAPI, Jinja2 et SQLite pour l’application web ;
- pandas, NumPy et statsmodels pour les analyses ;
- Ruff, ty et pytest à chaque commit.

## Installation

```bash
uv sync --group dev
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run ty check
uv run pytest --cov=smartwatch --cov-report=term-missing --cov-fail-under=85
uv run bandit -r src -x src/smartwatch/synthetic.py
```

## Import et données synthétiques

```bash
uv run smartwatch init-db
uv run smartwatch import /chemin/vers/export-withings.zip
uv run smartwatch generate-synthetic var/synthetic.zip --nights 14 --scenario mixed --seed 42
uv run smartwatch import var/synthetic.zip
uv run smartwatch analyze
```

L’import accepte les archives ZIP et les CSV pris en charge, conserve une copie brute dans `var/raw/` et ignore une archive déjà importée. Les limites sont de 50 MiB par membre, 200 MiB décompressés et 1 000 fichiers. Les scénarios synthétiques disponibles sont `normal`, `desaturation`, `artifacts`, `missing` et `mixed`.

## Analyse nocturne

`uv run smartwatch analyze` calcule la couverture SpO₂, les artefacts exclus, les désaturations à 3/4 %, un ODI exploratoire, le temps sous 90 % et plusieurs indicateurs cardiaques et du sommeil. La méthode 2.0 normalise les chevauchements et pondère les indicateurs par leur durée ; les événements utilisent un Q3 distinct de la médiane. Les alertes comparent chaque nuit de bonne qualité aux nuits précédentes avec une médiane et un MAD, et affichent leur règle et leurs justificatifs.

Ces indicateurs ne sont pas un AHI médical. Une nuit mal couverte est signalée sans alerte physiologique et ses trous ne sont pas interpolés. Voir [la méthode et ses limites](docs/ANALYSIS.md).

## Météo et statistiques

```bash
uv run smartwatch weather-sync --days 30
uv run smartwatch stats
```

La météo Open-Meteo n’est agrégée que si au moins 50 % des heures de la nuit sont disponibles. Les sources `open-meteo-archive` et `open-meteo-forecast` sont distinguées. La page `/stats` rattache les nuits au journal local et présente des comparaisons descriptives ainsi que des modèles OLS robustes HC3 avec distribution de Student lorsqu’au moins 30 observations sont disponibles. Une correction de Holm est appliquée à tous les modèles affichés. Les covariables colinéaires sont écartées et les associations ne sont pas des effets causaux.

## Application web

```bash
uv run smartwatch create-user --username admin --role admin
uv run smartwatch create-user --username alice --role user
uv run smartwatch serve
```

Le serveur écoute par défaut sur `127.0.0.1:8000`. Les mots de passe sont saisis sans être visibles et doivent contenir entre 12 et 256 caractères. L’admin gère les imports, les comptes et les paramètres ; l’utilisateur saisit son journal, consulte les nuits et peut relancer l’analyse.

Les sessions utilisent des cookies HttpOnly/SameSite et seuls leurs hashes sont stockés. Les formulaires sont protégés contre le CSRF et les connexions sont temporairement limitées après cinq échecs. En production, placer le serveur loopback derrière HTTPS et définir `SMARTWATCH_COOKIE_SECURE=true`.

## Sauvegarde et déploiement

```bash
uv run smartwatch backup
```

La sauvegarde SQLite est cohérente avec le WAL et placée dans `var/backups/` par défaut. Le répertoire `deploy/` contient le service web loopback, un timer quotidien et un exemple Caddy. Suivre le [guide de déploiement](docs/DEPLOYMENT.md) pour la VM, HTTPS, les sauvegardes externes et les mises à jour.

## Validation et sécurité

La suite couvre les migrations, imports hostiles, fuzzing, permissions, authentification, CSRF, XSS et parcours de bout en bout. Elle vérifie aussi les calculs par cas calculés à la main, les chevauchements, les données manquantes, les simulations étiquetées, la confusion temporelle et les faux positifs avec correction de Holm. Les pages dynamiques sont en `no-store`, les graphiques sont auto-échappés et les fichiers de santé locaux sont en `0600` dans des répertoires `0700` sur POSIX. Le schéma v2 conserve l’historique de toutes les analyses.

Voir [la validation des analyses](docs/VALIDATION.md) pour les protocoles et résultats exacts, le [rapport PDF de validation](docs/rapport-validation-analyses.pdf) pour une synthèse de sept pages avec cinq figures légendées, et [l’audit sécurité et ses limites](docs/SECURITY.md) pour les défauts corrigés, les commandes Bandit/pip-audit, le benchmark de 180 nuits et les risques résiduels.

## Organisation Git

- `main` contient la production ;
- `dev` contient l’intégration ;
- les branches de fonctionnalité partent de `dev` et y sont fusionnées avec `--no-ff` ;
- le README est mis à jour avec chaque changement significatif ;
- les commits utilisent l’identité `Anna & Robbie`, sans co-auteur.

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Audit sécurité et robustesse](docs/SECURITY.md)
- [Formats et limites des exports Withings](docs/DATA_WITHINGS.md)
- [Méthode d’analyse et limites](docs/ANALYSIS.md)
- [Météo Open-Meteo](docs/WEATHER.md)
- [Statistiques d’interventions](docs/STATISTICS.md)
- [Validation des analyses](docs/VALIDATION.md)
- [Rapport PDF : méthodes, résultats et figures](docs/rapport-validation-analyses.pdf)
- [Déploiement et exploitation](docs/DEPLOYMENT.md)
- [Développement et vérifications](docs/DEVELOPMENT.md)

## Confidentialité

Les exports de santé, la base SQLite, les secrets et le répertoire `var/` ne doivent jamais être commités. Le fichier `.env.example` documente les variables sans contenir de secret.

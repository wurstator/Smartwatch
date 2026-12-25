# Instructions du projet

- Application Python 3.12 mono-utilisateur, simple à héberger sur une VM de 4 cœurs et 4 Go de RAM.
- Utiliser uv pour les dépendances et SQLite pour le stockage.
- Ne jamais committer de données de santé, secrets, fichiers `.env`, base SQLite ou exports Withings.
- Exécuter `uv run ruff check .`, `uv run ruff format --check .`, `uv run ty check` et `uv run pytest` avant chaque commit.
- Mettre à jour le README et la documentation concernée à chaque changement significatif.
- `main` est la production, `dev` l’intégration. Fusionner les fonctionnalités dans `dev` avec `--no-ff`.
- Auteur des commits : `Prof. Taborgnaud`, sans co-auteur ni identité Mistral.
- L’analyse est un outil de suivi personnel, pas un diagnostic médical. Ne pas présenter une désaturation isolée comme une apnée avérée ni une importance de modèle comme un effet causal.
- Conserver les données brutes, distinguer zéro/absent/invalide et rendre les imports idempotents.
- Privilégier les changements petits, les tests ciblés et une interface web simple.

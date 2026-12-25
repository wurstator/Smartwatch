# Architecture

## Modules

- `config.py` : environnement, chemins, fuseau et cookies.
- `db.py` : schéma SQLite, connexions et sauvegarde cohérente.
- `importers.py` : ZIP/CSV Withings, expansion des blocs et déduplication.
- `synthetic.py` : archives de test reproductibles.
- `analysis.py` : features nocturnes et alertes explicables versionnées.
- `auth.py` : hash Argon2id, utilisateurs et sessions opaques.
- `journal.py` : validation et upsert du journal quotidien.
- `weather.py` : client Open-Meteo et cache horaire.
- `stats.py` : jointure nuit/jour, descriptives, modèles HC3/Student et correction de Holm.
- `settings.py` : paramètres persistants et paramètres d’analyse.
- `web.py` : routes FastAPI, droits, CSRF et rendu Jinja2.
- `cli.py` : commandes d’administration et serveur loopback.

## Flux de données

1. L’archive originale est hashée puis conservée dans `var/raw/`.
2. Les samples normalisés et les nuits sont insérés dans SQLite avec déduplication.
3. Une analyse crée un `analysis_runs`, des `night_features` et des `anomalies` avec paramètres et version de méthode. Le schéma v2 conserve les features de tous les runs avec la clé `(run_id, night_start)`.
4. Le journal et la météo sont joints au dataset statistique à la demande.
5. Jinja2 rend les pages ; aucun framework frontend ni CDN n’est requis.

## Sécurité

- Mots de passe Argon2id, jamais stockés en clair.
- Token de session aléatoire ; seul son SHA-256 est en base.
- Cookies HttpOnly, SameSite=Lax et Secure en production.
- CSRF sur les formulaires authentifiés et double cookie pour le login.
- Cinq échecs de connexion par IP avant limitation temporaire et vérification factice pour les utilisateurs inconnus.
- Rôles admin/utilisateur vérifiés côté serveur et mots de passe de 12 à 256 caractères.
- CSP sans script, `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, HSTS en mode Secure et `no-store` sur les pages dynamiques.
- Requêtes SQL paramétrées et échappement Jinja2, y compris les templates SVG.
- Limites de 50 MiB par membre, 200 MiB décompressés et 1 000 fichiers par archive.
- Répertoires `0700` et fichiers de santé/sauvegardes `0600` sur POSIX ; serveur loopback derrière HTTPS.

## Stockage local

`var/` contient la base, le WAL et les imports bruts. Il est ignoré par Git. Les sauvegardes doivent être chiffrées et copiées hors de la VM. Les fichiers `account.csv` et `user.csv` sont ignorés par l’import.

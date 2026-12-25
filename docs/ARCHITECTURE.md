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
- `stats.py` : jointure nuit/jour, descriptives et modèles HAC.
- `settings.py` : paramètres persistants et paramètres d’analyse.
- `web.py` : routes FastAPI, droits, CSRF et rendu Jinja2.
- `cli.py` : commandes d’administration et serveur loopback.

## Flux de données

1. L’archive originale est hashée puis conservée dans `var/raw/`.
2. Les samples normalisés et les nuits sont insérés dans SQLite avec déduplication.
3. Une analyse crée un `analysis_runs`, des `night_features` et des `anomalies` avec paramètres et version de méthode.
4. Le journal et la météo sont joints au dataset statistique à la demande.
5. Jinja2 rend les pages ; aucun framework frontend ni CDN n’est requis.

## Sécurité

- Mots de passe Argon2id, jamais stockés en clair.
- Token de session aléatoire ; seul son SHA-256 est en base.
- Cookies HttpOnly, SameSite=Lax et Secure en production.
- CSRF sur les formulaires authentifiés et double cookie pour le login.
- Cinq échecs de connexion avant limitation temporaire.
- Rôles admin/utilisateur vérifiés côté serveur.
- CSP, `nosniff`, `X-Frame-Options: DENY` et `Referrer-Policy: no-referrer`.
- Requêtes SQL paramétrées et échappement Jinja2.
- Limite de 50 MiB par import et serveur loopback derrière HTTPS.

## Stockage local

`var/` contient la base, le WAL et les imports bruts. Il est ignoré par Git. Les sauvegardes doivent être chiffrées et copiées hors de la VM. Les fichiers `account.csv` et `user.csv` sont ignorés par l’import.

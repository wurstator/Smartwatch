# Audit sécurité et robustesse

## Périmètre

Revue du code Python, des parcours web, des imports de fichiers, du stockage local, de l’authentification et des dépendances. Les tests utilisent uniquement des données synthétiques.

Les APIs GitHub Code Scanning et Secret Scanning ont refusé l’accès avec **HTTP 403 `Resource not accessible by integration`**. Ce contrôle n’a donc pas été réalisé et aucune conclusion n’est tirée à son sujet. Les analyseurs locaux Bandit et pip-audit ont été utilisés à la place pour leurs périmètres respectifs.

## Défauts démontrés puis corrigés

### Imports et disponibilité

- Valeurs `NaN`/infinies et tableaux JSON non finis rejetés.
- Nombres malformés et intervalles de nuit invalides rejetés au lieu d’être interprétés.
- Limites ajoutées : 50 MiB par fichier compressé ou membre, 200 MiB décompressés au total et 1 000 membres par archive.
- Membres ZIP chiffrés refusés et chemins normalisés avec `Path.name` pour empêcher toute traversal.
- Erreurs `csv.Error` et récursion JSON converties en erreurs de validation HTTP 400 plutôt qu’en erreurs 500.
- Fuzzing déterministe de 150 entrées CSV malformées.

### Analyse et intégrité

- Artefacts de fréquence cardiaque hors 20–250 bpm exclus, y compris dans les résumés de secours.
- Nuits invalides rejetées aussi lors d’une insertion directe en base.
- Schéma SQLite v2 : clé `(run_id, night_start)` pour conserver l’historique des features au lieu de l’écraser.
- Migration v1→v2 testée, idempotente et sans perte des features existantes.
- Méthode 2.0 : chevauchements normalisés, indicateurs pondérés par la durée et alertes physiologiques désactivées sur couverture insuffisante.
- Statistiques : couverture météo minimale, résultats subjectifs non filtrés par la SpO₂, erreurs HC3/Student et correction de Holm. Voir [la validation des analyses](VALIDATION.md).

### Authentification et web

- Mots de passe limités à 256 caractères en plus du minimum de 12.
- Vérification Argon2 factice pour un utilisateur inexistant afin de réduire le leak de timing.
- Rate limiting par IP cliente et non par couple IP/nom, ce qui empêche la rotation de noms de contourner la limite.
- `Cache-Control: no-store` sur les pages dynamiques contenant des données de santé.
- HSTS lorsque `SMARTWATCH_COOKIE_SECURE=true`.
- CSP renforcée avec `script-src 'none'` et `connect-src 'none'`.
- Graphiques SVG rendus par Jinja auto-échappé plutôt que par `Markup`, avec test d’injection de label.
- Tests d’échappement du journal, de mots de passe longs, de nombres non finis et d’uploads malformés.

### Fichiers locaux et configuration

- Répertoires de données en `0700`, base, imports bruts et sauvegardes en `0600` sur POSIX.
- Fuseau, coordonnées et durée de session validés.
- `SMARTWATCH_COOKIE_SECURE` doit être un booléen explicite ; une valeur inconnue ne peut plus désactiver silencieusement Secure.

## Vérifications obtenues

- **89 tests** passent, incluant migrations, fuzzing, sécurité, parcours web, cas analytiques calculés à la main et simulations statistiques.
- Parcours HTTP réel validé avec Uvicorn sur `127.0.0.1` : login, import de 40 nuits, analyse 2.0, dashboard, nuits et statistiques avec six modèles estimés et champs Holm.
- Couverture mesurée : **93,07 %** ; la CI impose un minimum de 85 %.
- `pip-audit` : aucune vulnérabilité connue dans les dépendances exportées.
- Bandit : aucun finding sur le périmètre CI. Hors exclusion du générateur de fixtures, le finding `B311` documenté ci-dessous reste limité à `random.Random` dans `synthetic.py`.
- Benchmark actuel de 180 nuits : 259 946 samples, 71–73 s pour génération, import, analyse, statistiques et sauvegarde, avec 200 MiB de RSS maximal et une base de 86,8 MiB. Le profil détaillé attribue environ 60 s à l’import, 10 s à l’analyse, 1,2 s à la sauvegarde et 0,5 s à la génération.

`B311` est accepté uniquement pour le générateur synthétique : `random.Random(seed)` produit des fixtures déterministes et n’est jamais utilisé pour un token, une session, un mot de passe ou une décision de sécurité. La CI exclut uniquement `src/smartwatch/synthetic.py` et échoue sur tout finding dans les autres fichiers.

## Commandes reproductibles

```bash
uv sync --group dev --locked
uv run pytest --cov=smartwatch --cov-report=term-missing --cov-fail-under=85
uv run bandit -r src -x src/smartwatch/synthetic.py
uv export --format requirements-txt --no-hashes --no-editable --output-file /tmp/smartwatch-requirements.txt
uv run pip-audit -r /tmp/smartwatch-requirements.txt
```

## Risques résiduels

- Authentification à un seul facteur : pas de MFA dans le MVP. Le reverse proxy HTTPS, les mots de passe longs et le rate limiting sont donc essentiels.
- Les imports sont réservés à l’admin, mais un administrateur malveillant reste un acteur de confiance. Les limites réduisent les dénis de service accidentels sans constituer une sandbox antivirus.
- Les sauvegardes doivent être chiffrées et copiées hors de la VM ; les permissions POSIX ne protègent pas contre un administrateur de la machine.
- Les variantes réelles de la ScanWatch 2 doivent encore être validées avec un export anonymisé.
- Le benchmark précédent était d’environ 25 s ; l’écart actuel est dominé par un import mesuré à 60 s et peut dépendre du stockage du sandbox. Re-mesurer l’I/O sur la VM cible avant de tirer des conclusions de capacité.
- Les données synthétiques valident le logiciel, pas la performance clinique de détection de l’apnée. Les protocoles et limites statistiques sont détaillés dans [Validation des analyses](VALIDATION.md).

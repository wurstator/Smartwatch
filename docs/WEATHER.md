# Météo Open-Meteo

## Collecte

`uv run smartwatch weather-sync --days 30` interroge Open-Meteo sans clé API avec la latitude et la longitude configurées dans l’interface d’administration.

- L’endpoint d’archive couvre les dates assez anciennes.
- L’endpoint de prévision couvre les sept derniers jours et la journée courante.
- Les timestamps sont demandés et stockés en UTC.
- Les variables sont température à 2 m, humidité relative, précipitations et pression au niveau de la mer.

La source `open-meteo-archive` est distinguée de `open-meteo-forecast`. Une synchronisation récente peut donc contenir des prévisions et non uniquement des observations. À timestamp identique, la donnée récente remplace l’ancienne. Les valeurs absentes restent `NULL`.

## Utilisation

Le dataset statistique agrège les heures comprises entre le début et la fin de chaque nuit : moyenne de température et d’humidité, somme des précipitations lorsqu’au moins une mesure existe. Sans mesure de précipitations, le résultat reste absent plutôt que de devenir zéro.

La synchronisation peut être lancée depuis `/weather` par un admin ou planifiée avec cron/systemd. En cas d’erreur réseau ou de réponse invalide, l’erreur est affichée et les anciennes données restent disponibles.

## Confidentialité

La position approximative est une donnée de configuration sensible. Ne pas committer le fichier d’environnement réel ni la base SQLite.

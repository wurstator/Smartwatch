# Météo Open-Meteo

## Collecte

`uv run smartwatch weather-sync --days 30` interroge Open-Meteo sans clé API avec la latitude et la longitude configurées dans l’interface d’administration.

- L’endpoint d’archive couvre les dates assez anciennes.
- L’endpoint de prévision couvre les sept derniers jours et la journée courante.
- Les timestamps sont demandés et stockés en UTC.
- Les variables sont température à 2 m, humidité relative, précipitations et pression au niveau de la mer.

La source `open-meteo-archive` est distinguée de `open-meteo-forecast`. Une synchronisation récente peut donc contenir des prévisions et non uniquement des observations. À timestamp identique, la donnée récente remplace l’ancienne. Les valeurs absentes restent `NULL`.

## Utilisation

Le dataset statistique sélectionne les heures dans l’intervalle `[début de nuit, fin de nuit[`. Il publie :

- `weather_hours` : nombre d’enregistrements horaires disponibles ;
- `weather_coverage` : ce nombre divisé par la durée de la nuit en heures ;
- moyenne de température et d’humidité, somme des précipitations.

Les agrégats ne sont calculés que si `weather_coverage >= 0.5`. Une seule heure sur une nuit de huit heures donne une couverture de 0,125 et des agrégats manquants. Huit heures disponibles donnent une couverture de 1. En dessous du seuil, température, humidité et précipitations restent `None`/NaN. Une valeur météorologique absente n’est jamais transformée en zéro.

La synchronisation peut être lancée depuis `/weather` par un admin ou planifiée avec cron/systemd. En cas d’erreur réseau ou de réponse invalide, l’erreur est affichée et les anciennes données restent disponibles.

## Confidentialité

La position approximative est une donnée de configuration sensible. Ne pas committer le fichier d’environnement réel ni la base SQLite.

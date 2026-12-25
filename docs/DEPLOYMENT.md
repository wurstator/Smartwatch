# Déploiement sur une petite VM

## Cible

- Linux avec systemd ;
- 4 cœurs et 4 Go de RAM sont largement suffisants ;
- Python 3.12 et uv ;
- un reverse proxy HTTPS existant ou Caddy ;
- un utilisateur système dédié `smartwatch`.

L’application écoute uniquement sur `127.0.0.1:8000`. Ne pas exposer directement Uvicorn sur Internet.

## Installation

```bash
sudo useradd --system --home /var/lib/smartwatch --create-home smartwatch
sudo mkdir -p /etc/smartwatch
sudo git clone --branch main https://github.com/wurstator/Smartwatch.git /opt/smartwatch
cd /opt/smartwatch
sudo -u smartwatch uv sync --locked --no-dev
sudo cp deploy/smartwatch.service /etc/systemd/system/
sudo cp deploy/smartwatch-daily.service /etc/systemd/system/
sudo cp deploy/smartwatch-daily.timer /etc/systemd/system/
sudo chmod 755 /opt/smartwatch/deploy/daily-update.sh
```

Créer `/etc/smartwatch/env` à partir de `.env.example`, avec au minimum :

```sh
SMARTWATCH_DATA_DIR=/var/lib/smartwatch
SMARTWATCH_TIMEZONE=Europe/Paris
SMARTWATCH_COOKIE_SECURE=true
SMARTWATCH_LATITUDE=48.8566
SMARTWATCH_LONGITUDE=2.3522
```

Protéger la configuration et les données :

```bash
sudo chmod 600 /etc/smartwatch/env
sudo chown -R smartwatch:smartwatch /var/lib/smartwatch
sudo chmod 700 /var/lib/smartwatch
```

Créer les comptes depuis la VM, en chargeant le même environnement :

```bash
cd /opt/smartwatch
sudo -u smartwatch -H sh -c 'set -a; . /etc/smartwatch/env; set +a; cd /opt/smartwatch; .venv/bin/smartwatch create-user --username admin --role admin'
sudo -u smartwatch -H sh -c 'set -a; . /etc/smartwatch/env; set +a; cd /opt/smartwatch; .venv/bin/smartwatch create-user --username alice --role user'
```

Puis activer les services :

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now smartwatch.service
sudo systemctl enable --now smartwatch-daily.timer
curl http://127.0.0.1:8000/health
```

## HTTPS

`deploy/Caddyfile.example` montre le proxy vers le service loopback. Remplacer `smartwatch.example.com` par le nom DNS réel et ouvrir uniquement les ports HTTP/HTTPS nécessaires au reverse proxy. Le cookie de session est marqué `Secure` avec la configuration fournie.

## Tâche quotidienne

Le timer exécute `deploy/daily-update.sh` : sauvegarde, synchronisation météo sur 30 jours puis nouvelle analyse. L’import Withings reste manuel via `/import` ou la CLI. Vérifier :

```bash
systemctl status smartwatch.service
systemctl list-timers smartwatch-daily.timer
journalctl -u smartwatch-daily.service
```

## Sauvegarde et restauration

```bash
uv run smartwatch backup --output /var/lib/smartwatch/backups/manual.db
```

La sauvegarde utilise l’API SQLite `backup`, donc elle est cohérente même avec le WAL. Copier également les fichiers de `/var/lib/smartwatch/raw/` et `/etc/smartwatch/env` dans une sauvegarde chiffrée externe à la VM.

Pour restaurer, arrêter l’application, remplacer `smartwatch.db` par la sauvegarde, restaurer les fichiers bruts si nécessaire, vérifier les permissions puis redémarrer. Cette opération écrase la base actuelle : faire une copie préalable et valider la restauration sur un fichier de test.

## Migration du schéma v2

Le schéma v2 conserve les features de chaque analyse avec la clé `(run_id, night_start)`. Au premier démarrage, `init_db` migre automatiquement une base v1, préserve les features existantes et vérifie la version. Faire une sauvegarde avant toute mise à jour :

```bash
uv run smartwatch backup --output /var/lib/smartwatch/backups/avant-v2.db
```

La migration est idempotente. Une base plus récente que celle supportée par l’application est refusée plutôt que modifiée.

## Mise à jour

Depuis une version validée sur `main` :

```bash
cd /opt/smartwatch
sudo git pull --ff-only
sudo -u smartwatch uv sync --locked --no-dev
sudo systemctl restart smartwatch.service
curl http://127.0.0.1:8000/health
```

Lire les notes de version pour d’éventuelles migrations de schéma avant de redémarrer.

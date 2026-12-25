# Données Withings

## Périmètre

Le projet cible la ScanWatch 2. Les mesures disponibles dépendent du modèle, de la région, du micrologiciel et des fonctionnalités activées. La documentation constructeur liste notamment la fréquence cardiaque, la HRV, la SpO₂, les phases du sommeil, la fréquence respiratoire, la température, l’activité et l’ECG.

Sources :

- [Mesures du ScanWatch 2](https://support.withings.com/hc/en-us/articles/17091453216657-ScanWatch-2-What-can-I-track-with-my-watch) ;
- [Export des données](https://support.withings.com/hc/en-us/articles/31647944317201-Withings-App-Exporting-your-data) ;
- [Respiratory Scan](https://support.withings.com/hc/en-us/articles/17091445888401-ScanWatch-2-Respiratory-Scan-EU-ROW).

## Structure de l’archive

L’export contient plusieurs CSV plutôt qu’une table unique. Les fichiers rencontrés dans les exports publics incluent :

- `sleep.csv` : `from`, `to`, durées léger/profond/REM/éveil, réveils, fréquence cardiaque et événements nocturnes ;
- `raw_hr_hr.csv` : fréquence cardiaque brute ;
- `raw_spo2_auto_spo2.csv` : SpO₂ automatique ;
- `raw_tracker_sleep-state.csv` : états du sommeil ;
- fichiers de poids, activité, température et mesures ponctuelles.

Les fichiers bruts utilisent souvent trois colonnes :

```text
start,duration,value
2023-08-02T11:17:01+02:00,"[59,60,60]","[98,97,95]"
```

Chaque valeur s’applique pendant la durée correspondante. Les durées sont cumulées à partir de `start`. L’import doit vérifier que les deux tableaux ont la même longueur et conserver les trous plutôt que les interpoler silencieusement.

## Import implémenté

La commande `uv run smartwatch import <fichier>` prend en charge `sleep.csv`, les fichiers `raw_*.csv` au format `start,duration,value`, ainsi que `weight.csv`, `activity.csv`, `spo2.csv`, `temperature.csv`, `calories.csv` et `height.csv` lorsque leurs en-têtes correspondent aux alias documentés dans le code. Les autres fichiers sont signalés sans être importés. `account.csv` et `user.csv` sont ignorés.

Les timestamps ISO avec fuseau sont convertis en UTC. Pour les timestamps sans fuseau, `SMARTWATCH_TIMEZONE` est utilisé. L’empreinte SHA-256 de l’archive évite les doubles imports et une clé de déduplication évite les samples identiques dans des exports qui se chevauchent.

## Limites

- La SpO₂ nocturne du Respiratory Scan peut être intégrée à un résultat dans l’application Withings sans produire de mesure autonome dans l’export.
- Les colonnes réelles doivent être vérifiées sur un export ScanWatch 2 anonymisé avant d’ajouter un parseur spécialisé.
- Une désaturation isolée n’établit pas une apnée. Les critères cliniques d’hypopnée mobilisent aussi le flux respiratoire et, selon la règle, un éveil cortical.
- Les données synthétiques testent le logiciel et les règles implémentées ; elles ne mesurent pas une sensibilité ou une spécificité clinique.

## Confidentialité

Ne pas ajouter d’export personnel au dépôt. Les fixtures de tests doivent être synthétiques. Les fichiers `account.csv` et `user.csv` peuvent contenir des données identifiantes et ne sont pas nécessaires à l’analyse.

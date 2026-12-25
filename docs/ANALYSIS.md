# Analyse nocturne

## Principe

La version 1.1 de l’analyse privilégie des règles explicables à un modèle opaque et filtre les artefacts de fréquence cardiaque hors 20–250 bpm. Elle traite chaque ligne de `sleep.csv` comme une nuit et lui associe les samples SpO₂ et cardiaques dont l’intervalle intersecte cette nuit.

## Contrôle qualité

- Les valeurs SpO₂ non finies ou hors de l’intervalle configurable 50–100 % sont exclues des indicateurs et comptées comme invalides.
- La couverture est la durée union des mesures valides divisée par la durée de la nuit. Les chevauchements ne sont pas comptés deux fois.
- Par défaut, une couverture inférieure à 50 % ou moins de 10 mesures valides produit une alerte `data_quality`.
- Les trous ne sont pas interpolés. Les seuils sont des paramètres de suivi, pas des critères diagnostiques.

## Indicateurs

Pour chaque nuit, l’application calcule :

- moyenne pondérée par la durée, médiane, minimum, maximum et écart-type de la SpO₂ ;
- pourcentage du temps valide sous 90 % ;
- événements sous la médiane nocturne moins 3 ou 4 points, avec durée minimale et tolérance de trou configurables ;
- `odi3` et `odi4` : nombre de ces événements divisé par les heures de mesure valide ;
- durée continue sous le seuil sévère configurable, 88 % par défaut ;
- fréquence cardiaque moyenne/min/max, réveils et durées des phases fournies par Withings.

L’ODI calculé ici est **exploratoire** : la référence nocturne est la médiane de la nuit et non un scoring clinique complet avec flux respiratoire et éveils. Il ne doit pas être renommé AHI.

## Comparaison personnelle

À partir de sept nuits précédentes de bonne qualité, l’analyse compare l’ODI 3 %, le temps sous 90 %, les réveils et la SpO₂ minimale à leur historique :

- médiane et MAD avec un score robust z seuil de 3,5 ;
- si le MAD est nul, une variation hors de la plage historique doit aussi dépasser un delta minimal propre à chaque indicateur.

Cette approche évite d’entraîner un modèle sur quelques nuits et n’utilise pas la nuit courante pour construire sa propre référence.

## Alertes

Chaque alerte enregistre la nuit, le type, la sévérité, le score, un message et un JSON de justificatifs. `severe_desaturation` signale une durée continue sous le seuil configurable ; le message recommande de discuter ce signal avec un professionnel sans poser de diagnostic.

Les paramètres et la version de méthode sont stockés dans `analysis_runs`. Depuis le schéma v2, les features de toutes les exécutions restent disponibles pour audit avec la clé `(run_id, night_start)`.

## Validation

Les tests utilisent des archives synthétiques normales, avec désaturations, artefacts et trous. Ils vérifient les calculs logiciels, les alertes et les cas limites. Ils ne démontrent ni sensitivity ni specificity clinique. Une validation clinique nécessiterait des données réelles annotées et un protocole séparé.

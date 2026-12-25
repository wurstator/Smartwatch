# Analyse nocturne

## Principe

La version 2.0 de l’analyse privilégie des règles explicables à un modèle opaque et filtre les artefacts de fréquence cardiaque hors 20–250 bpm. Elle traite chaque ligne de `sleep.csv` comme une nuit et lui associe les samples SpO₂ et cardiaques dont l’intervalle intersecte cette nuit.

## Normalisation temporelle et contrôle qualité

- Les valeurs SpO₂ non finies ou hors de l’intervalle configurable 50–100 % sont exclues des indicateurs et comptées comme invalides.
- Les intervalles qui se chevauchent sont normalisés par un balayage temporel. À chaque instant, la valeur retenue est la moyenne des mesures actives ; aucun chevauchement n’est compté deux fois.
- La couverture est la durée de ces segments non chevauchants divisée par la durée de la nuit.
- La moyenne, la médiane, le Q3, l’écart-type, le temps sous 90 % et les événements utilisent des durées, pas un simple comptage de lignes. Les quantiles sont lus sur la distribution cumulée pondérée par la durée.
- Par défaut, une couverture inférieure à 50 % ou moins de 10 mesures valides produit `spo2_quality="low"` et une alerte `data_quality`.
- Une nuit de mauvaise qualité ne produit ni alerte physiologique personnelle ni alerte sévère : ses features restent disponibles pour audit, mais ne doivent pas être sur-interprétées.
- Les trous ne sont pas interpolés. Les seuils sont des paramètres de suivi, pas des critères diagnostiques.

## Indicateurs

Pour chaque nuit, l’application calcule :

- moyenne, médiane (`spo2_median`), minimum, maximum et écart-type pondérés par la durée ;
- `spo2_baseline` : Q3 pondéré, conservé séparément de la médiane ;
- pourcentage du temps valide sous 90 % ;
- événements sous `spo2_baseline - 3` ou `spo2_baseline - 4` points, avec durée minimale et tolérance de trou configurables ;
- `odi3` et `odi4` : nombre de ces événements divisé par les heures de mesure valide ;
- durée continue sous le seuil sévère configurable, 88 % par défaut ;
- fréquence cardiaque moyenne/min/max, réveils et durées des phases fournies par Withings.

Le Q3 évite qu’une médiane déjà abaissée par de nombreuses désaturations masque les événements. Si plus de 75 % de la nuit est à un niveau bas, le Q3 peut cependant rester bas : les alertes sévères et les tendances personnelles complémentaires ne remplacent pas une revue des données brutes.

L’ODI calculé ici est **exploratoire** : la référence nocturne est un Q3 et non un scoring clinique complet avec flux respiratoire et éveils. Il ne doit pas être renommé AHI.

## Comparaison personnelle

À partir de sept nuits précédentes de bonne qualité, l’analyse compare l’ODI 3 %, le temps sous 90 %, les réveils et la SpO₂ minimale à leur historique :

- médiane et MAD avec un score robust z seuil de 3,5 ;
- si le MAD est nul, une variation hors de la plage historique doit aussi dépasser un delta minimal propre à chaque indicateur.

Cette approche évite d’entraîner un modèle sur quelques nuits et n’utilise pas la nuit courante pour construire sa propre référence. La nuit courante doit également être de bonne qualité.

## Alertes

Chaque alerte enregistre la nuit, le type, la sévérité, le score, un message et un JSON de justificatifs. `severe_desaturation` signale une durée continue sous le seuil configurable uniquement si la couverture est suffisante ; le message recommande de discuter ce signal avec un professionnel sans poser de diagnostic.

Les paramètres et la version de méthode sont stockés dans `analysis_runs`. Depuis le schéma v2, les features de toutes les exécutions restent disponibles pour audit avec la clé `(run_id, night_start)`. Les features historiques créées par les versions antérieures ne sont pas réécrites.

## Validation

Les tests utilisent des archives synthétiques, des cas calculés à la main et des simulations étiquetées ou nulles. Les protocoles et résultats exacts sont dans [Validation des analyses](VALIDATION.md). Ils ne démontrent ni sensibilité ni spécificité clinique. Une validation clinique nécessiterait des données réelles annotées et un protocole séparé.

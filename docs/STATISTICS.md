# Statistiques d’interventions

## Dataset

`build_dataset` joint les features de la dernière analyse, le journal et la météo. La date du journal est la date locale de fin de nuit, configurable avec le fuseau horaire. Une absence de journal reste une valeur manquante et n’est pas transformée en « pas de sport » ou « pas de masque ».

Seules les nuits avec une qualité SpO₂ suffisante entrent dans les analyses physiologiques (`odi3`). La qualité de sommeil ressentie (`sleep_quality`) utilise toutes les nuits éligibles, sans filtre SpO₂, car il s’agit d’un résultat subjectif distinct. `dataset_rows`, `analyzed_rows` et `sleep_quality_rows` rendent ces effectifs visibles.

Les expositions actuellement structurées sont masque, sport, natation, alcool et repas tardif. Les valeurs absentes restent manquantes et sont exclues ligne par ligne des calculs qui les nécessitent.

## Couverture météo

`weather_hours` compte les enregistrements horaires dans la nuit et `weather_coverage` les divise par le nombre d’heures attendu. Les agrégats de température, d’humidité et de précipitations ne sont utilisés qu’à partir de **50 % de couverture**. En dessous, ils restent `None`/NaN au lieu de représenter toute la nuit à partir d’une seule heure. Les valeurs manquantes ne sont jamais converties en zéro.

## Comparaisons descriptives

Pour chaque exposition, l’application affiche les effectifs et moyennes des groupes exposé/non exposé ainsi que leur différence. Un avertissement apparaît si le total est inférieur à 30 ou si un groupe contient moins de cinq nuits.

## Modèles

Les modèles OLS incluent une tendance temporelle et des covariables disponibles : poids, météo et autres expositions. Ils utilisent des erreurs robustes **HC3** et une distribution de **Student** pour les intervalles et les p-values. HC3 limite le biais des petits échantillons et l’hétéroscédasticité ; il ne supprime pas toute autocorrélation résiduelle.

- Moins de 30 observations : pas d’estimation.
- Trop peu de lignes par rapport au nombre de paramètres : pas d’estimation.
- Covariables constantes ou parfaitement colinéaires : elles sont écartées ; si la matrice reste singulière, le modèle n’est pas estimé.
- Les coefficients, intervalles à 95 % et valeurs p sont présentés comme des associations exploratoires, jamais comme des effets causaux.

## Comparaisons multiples

Une correction de **Holm** est appliquée à la famille de tous les modèles estimés affichés dans le rapport. `p_value` conserve le résultat brut, `p_value_holm` donne la p-value ajustée et `reject_holm_05` indique un rejet au seuil familial de 5 %. Les modèles non estimés n’entrent pas dans la famille.

La correction contrôle les comparaisons multiples sous ses hypothèses ; elle ne corrige ni les biais de mesure, ni les confondants absents, ni une autocorrélation mal modélisée. Les simulations de calibration et leurs limites sont documentées dans [Validation des analyses](VALIDATION.md).

XGBoost n’est pas activé dans ce MVP. Avec une seule personne, une importance de variables ne serait ni une preuve d’efficacité ni une estimation causale. Pour approcher la causalité, il faudra définir des périodes d’intervention alternées ou randomisées et un critère principal à l’avance.

# Statistiques d’interventions

## Dataset

`build_dataset` joint les features de la dernière analyse, le journal et la météo. La date du journal est la date locale de fin de nuit, configurable avec le fuseau horaire. Une absence de journal reste une valeur manquante et n’est pas transformée en « pas de sport » ou « pas de masque ».

Seules les nuits avec une qualité SpO₂ suffisante entrent dans les analyses physiologiques. Les expositions actuellement structurées sont masque, sport, natation, alcool et repas tardif. Les résultats sont ODI 3 exploratoire et qualité de sommeil ressentie.

## Comparaisons descriptives

Pour chaque exposition, l’application affiche les effectifs et moyennes des groupes exposé/non exposé ainsi que leur différence. Un avertissement apparaît si le total est inférieur à 30 ou si un groupe contient moins de cinq nuits.

## Modèles

Les modèles OLS utilisent des erreurs standard HAC avec un maximum de sept retards. Ils incluent une tendance temporelle et des covariables disponibles : poids, météo et autres expositions.

- Moins de 30 observations : pas d’estimation.
- Trop peu de lignes par rapport au nombre de paramètres : pas d’estimation.
- Covariables constantes ou parfaitement colinéaires : elles sont écartées ; si la matrice reste singulière, le modèle n’est pas estimé.
- Les coefficients, intervalles à 95 % et valeurs p sont présentés comme des associations exploratoires, jamais comme des effets causaux.

XGBoost n’est pas activé dans ce MVP. Avec une seule personne, une importance de variables ne serait ni une preuve d’efficacité ni une estimation causale. Pour approcher la causalité, il faudra définir des périodes d’intervention alternées ou randomisées et un critère principal à l’avance.

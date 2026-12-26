# Validation des analyses

## Périmètre

Cette validation porte sur les calculs logiciels et le comportement statistique sur données synthétiques. Elle ne mesure pas la performance clinique de détection de l’apnée du sommeil. L’ODI reste exploratoire, n’est pas un AHI et aucune association n’est présentée comme un effet causal.

Les tests sont dans `tests/test_analysis_validation.py` et `tests/test_stats_validation.py`. Toutes les graines sont fixes et aucun export de santé réel n’est utilisé.

Une synthèse mise en page de ces méthodes et résultats est disponible dans le [rapport PDF de validation](rapport-validation-analyses.pdf) : sept pages, cinq figures vectorielles légendées, tableaux de résultats, vérifications et limites.

## Cas calculés indépendamment

| Cas | Résultat attendu et vérifié |
|---|---|
| Chevauchements SpO₂ | Segments de 5 min à 90, 5 min à 93 et 20 min à 96 : 1 800 s valides, moyenne 94,5, médiane 96 et variance calculée à partir de ces trois durées. |
| Forte charge de désaturation | 60 % de valeurs à 90 et 40 % à 96 : médiane 90, baseline Q3 96 et cinq événements à 3 points détectés. |
| Couverture insuffisante | Dix minutes à 85 dans une nuit de huit heures : `data_quality`, sans alerte sévère ni alerte personnelle. |
| Météo partielle | Une heure sur huit : couverture 0,125 et agrégats NaN. Huit heures de 10 à 17 °C avec 1 mm/h : couverture 1, moyenne 13,5 °C et 8 mm. |
| Qualité subjective | Une nuit SpO₂ bonne et une nuit SpO₂ faible avec journal : deux lignes éligibles pour `sleep_quality`. |
| Confusion temporelle | Une tendance temporelle seule ne doit pas être attribuée au masque ; le coefficient absolu du masque doit rester inférieur à 0,25 dans le cas déterministe. |
| Holm manuel | p-values triées 0,01, 0,04, 0,04 dans une famille de trois : p ajustées 0,03, 0,08, 0,08 ; seul le premier test est rejeté à 5 %. |

## Simulation étiquetée de désaturation

Le protocole utilise 8 graines × 20 nuits. Chaque nuit contient 120 samples d’une minute autour de 96 % avec un bruit gaussien d’écart-type 0,25. Les 8 premières nuits servent d’historique. Parmi les 12 nuits évaluées par graine, une nuit sur deux contient quatre événements étiquetés de 8 minutes avec une baisse de 6 points, commençant aux minutes 10, 40, 70 et 100.

Une détection est un signal `personal_odi3`, `personal_t90`, `personal_spo2_min` ou `severe_desaturation`. Sur les 96 nuits évaluées :

| Vrais positifs | Faux positifs | Vrais négatifs | Faux négatifs | Sensibilité synthétique | Taux de faux positifs |
|---:|---:|---:|---:|---:|---:|
| 48 | 0 | 48 | 0 | 1,00 | 0,00 |

Le test impose des bornes minimales de sensibilité ≥ 0,75 et de faux positifs ≤ 0,25, puis vérifie les comptes exacts comme régression. Ce résultat parfait est propre à ce générateur simple : il ne doit pas être extrapolé à des exports Withings réels.

## Simulations nulles des modèles

Chaque protocole exécute 100 simulations avec cinq expositions binaires aléatoires et deux résultats indépendants des expositions. Les modèles incluent la tendance, les autres expositions et les covariables disponibles. Chaque simulation produit dix tests estimés, soit 1 000 tests par protocole. Un « faux positif familial » signifie au moins un rejet dans les dix tests d’une simulation.

| Résidus | Lignes par simulation | Familles avec faux positif brut | Familles avec faux positif Holm | Tests bruts < 5 % | Tests Holm < 5 % |
|---|---:|---:|---:|---:|---:|
| Indépendants | 80 | 36/100 | 3/100 | 47/1 000 | 4/1 000 |
| AR(1), coefficient 0,5 | 200 | 35/100 | 2/100 | 41/1 000 | 2/1 000 |

Ces résultats ont motivé le choix HC3 + Student + Holm à la place du HAC à sept retards avec p-values normales, qui était anti-conservateur dans le protocole de 80 lignes. Les tests imposent une réduction des faux positifs et un taux familial Holm ≤ 10 %, puis figent les comptes obtenus avec les versions verrouillées.

Ces simulations ne garantissent pas un taux nominal dans tous les contextes. Elles ne couvrent ni toutes les formes d’autocorrélation, ni les confondants non mesurés, ni les biais de sélection des nuits et des journaux.

## Reproduction

```bash
uv run pytest tests/test_analysis_validation.py tests/test_stats_validation.py -q
uv run pytest
```

## Limites et travail clinique futur

- Le Q3 peut rester bas si plus de 75 % de la nuit est à un niveau bas ; inspecter les données brutes et les alertes complémentaires.
- Les chevauchements sont moyennés à chaque instant ; ce choix logiciel ne résout pas un désaccord de capteurs.
- Les données manquantes ne sont pas imputées et les nuits de mauvaise qualité ne déclenchent pas d’alerte physiologique.
- Une validation clinique exige des nuits réelles annotées par des professionnels, un critère de référence indépendant et des jeux d’entraînement/test séparés.
- L’évaluation d’interventions chez une personne reste exposition à la tendance temporelle, à l’observance et aux confondants ; un protocole alterné ou randomisé prédéfini est nécessaire pour approcher un effet causal.

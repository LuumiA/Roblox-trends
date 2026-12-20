# Roblox Trends

Tableau de bord des jeux Roblox : ce qui marche, les tendances, les jeux en difficulté, revenus estimés.

- `collector/collect.py` : relève les classements publics Roblox + stats (aucune dépendance, Python 3).
- `site/` : le site (HTML/JS pur) affiché par GitHub Pages.
- `.github/workflows/update.yml` : toutes les heures, collecte -> sauvegarde sur la branche `data` -> publication du site.

## Mise en ligne (une seule fois)
1. Créer un dépôt GitHub (ex. `roblox-trends`), public (Pages gratuit).
2. Pousser ce dossier sur la branche `main`.
3. Dépôt > Settings > Pages > Source : **GitHub Actions**.
4. Onglet Actions > "Mise à jour des données et du site" > Run workflow.
Le site sera sur `https://<pseudo>.github.io/roblox-trends/`.

## Tester en local
    python collector/collect.py site/data
    cd site && python -m http.server 8000   # puis http://localhost:8000

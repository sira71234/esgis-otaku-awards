# Anime Awards 2026 — Club Otaku ESGIS

Application web complète pour organiser les **Anime Awards 2026** du **Club Otaku ESGIS** :
11 catégories, 68 nominés, un **vote par classement** (top 5 minimum, jusqu'à tous les nominés),
un score final confidentiel **65 % membres internes / 35 % public externe**, un espace public
soigné (mobile-first) et un tableau de bord « Coulisses » pour les organisateurs.

> **V1.1** — Le vote à choix unique est remplacé par un classement ordonné par catégorie.
> Les pourcentages de pondération sont **confidentiels** : ils n'apparaissent sur aucune page
> votant·e ou publique, uniquement dans l'espace organisateurs.

- **Stack** : Django 6.0.11, django-allauth 65.23.3, PostgreSQL (production) / SQLite (développement), Gunicorn, WhiteNoise, Docker Compose, templates Django, CSS/JS vanilla, polices auto-hébergées.
- **Design** : esthétique « affiche de festival anime » — bordeaux `#5D1519`, vermillon `#E8471D`, crème `#F6EFE2`, or `#D7A84B` ; Anton, Instrument Serif, Plus Jakarta Sans.

---

## 1. Démarrage rapide

```bash
cd /home/sira/esgis-otaku-awards
source .venv/bin/activate
pip install -r requirements.txt

# Base et données de démonstration (idempotent, --reset repart de zéro)
python manage.py migrate
python manage.py seed_demo --reset

# Serveur de développement
python manage.py runserver 0.0.0.0:8000
```

L'application est alors disponible sur **http://127.0.0.1:8000/** (ou `http://<ip-machine>:8000/`).

> Le dépôt contient déjà `db.sqlite3`, `media/` et les assets de démo. `seed_demo` recopie les affiches
> et personnages depuis `seed_assets/` vers `media/` : le dossier `media/` est donc reconstructible.

### Comptes de démonstration

| Rôle | Accès | Identifiants |
| --- | --- | --- |
| Super admin | `/espace-organisateurs/connexion/` | `super@otaku.esgis` / `Otaku2026!` |
| Admin | `/espace-organisateurs/connexion/` | `admin@otaku.esgis` / `Otaku2026!` |
| Votant·e externe | `/connexion/google-demo/` | Awa Diop (`awa.diop@demo.otaku.esgis`) — un clic, sans mot de passe |
| Votant·e externe | `/connexion/google-demo/` | Kossi Mensah, Elom Tettey |
| Votant·e interne | `/connexion/google-demo/` | Yasmine Adjo (`yasmine.adjo@demo.otaku.esgis`) |
| Lien secret du club | `/rejoindre/ESGIS-CLUB-2026-7K4M/` | Promeut le compte connecté (ou le suivant) en **interne** |

Le sélecteur `/connexion/google-demo/` imite l'écran « Choisir un compte » de Google et permet aussi
de saisir un nouvel e-mail : un compte votant **externe** est alors créé automatiquement, comme le ferait
une première connexion Google. Les comptes organisateurs ne peuvent pas être créés par ce biais.

### Fenêtre de vote par défaut

- Ouverture : **19 décembre 2026 à 09:00** (WAT, `Africa/Porto-Novo`)
- Clôture : **31 décembre 2026 à 23:59** (WAT)
- Classements de démonstration : 835 classements répartis du 19 au 23 décembre 2026, avec deux pics horaires détectés.
- L'ouverture et la clôture sont **automatiques** : l'état est calculé à chaque requête à partir de `Edition.opens_at` / `Edition.closes_at`.
- Pour tester un autre état, le super admin peut modifier la programmation dans **Horaires & publication**.

---

## 2. Parcours et règles métier

### Rôles

| Capacité | Visiteur | Votant externe | Votant interne | Admin | Super admin |
| --- | :---: | :---: | :---: | :---: | :---: |
| Consulter le site, les catégories, le règlement | ✅ | ✅ | ✅ | ✅ | ✅ |
| Classer les nominés (1 classement par catégorie, modifiable jusqu'à la clôture) | — | ✅ | ✅ | — | — |
| Gérer catégories, nominés, animes | — | — | — | ✅ | ✅ |
| Voir la participation et le contrôle (pics, comptes) | — | — | — | ✅ | ✅ |
| Voir les scores détaillés et la pondération | — | — | — | après clôture uniquement | ✅ en direct, même avant clôture |
| Corriger un profil / bloquer un compte | — | — | — | — | ✅ |
| Créer des admins | — | — | — | — | ✅ |
| Programmer l'ouverture/clôture, publier/dépublier le palmarès | — | — | — | — | ✅ |
| Régénérer le lien club | — | — | — | — | ✅ |

- La connexion votant·e se fait via **Google** (django-allauth) ou, à défaut de clés Google, via le sélecteur local de démonstration.
- En cliquant sur « Voter » en étant déconnecté·e, on passe par la connexion puis on revient directement à la catégorie ou au bulletin demandé (`?next=`).
- La connexion des organisateurs est une page séparée **e-mail + mot de passe** : `/espace-organisateurs/connexion/`. Aucun lien vers cet espace n'est présent dans l'interface publique ; un administrateur connecté qui revient sur le site public reste dans l'interface publique sans raccourci vers les coulisses.
- Un compte bloqué est déconnecté immédiatement par middleware et ne peut plus voter ni se reconnecter.

### Lien et code club

- `/rejoindre/<code>/` enregistre le lien en session et redirige vers la connexion si besoin ; à la connexion, le votant passe **interne**.
- `/rejoindre/` (POST) accepte aussi la saisie directe du **code** ou du lien complet : sur `/connexion/` avant la connexion Google, ou depuis `/voter/` (« Mon bulletin ») pour un votant externe déjà connecté.
- Si un votant externe déjà connecté saisit le code ou ouvre le lien, il est promu immédiatement ; son bulletin existant est conservé.
- Un lien ou code inactif/inconnu renvoie vers la page publique avec un message.
- Le super admin peut régénérer le lien : l'ancien devient invalide instantanément. Les coulisses affichent le lien complet et le code à saisir.

### Vote par classement

- 11 catégories : 5 œuvres, 4 personnages, 2 moments/musique ; chaque catégorie active doit compter **4 à 15 nominés** avec un nom et une image (fichier ou affiche d'un anime lié).
- Une catégorie active hors 4–15 nominés est invisible au public et refuse les votes.
- Dans chaque catégorie, le votant **classe les nominés par ordre de préférence** :
  - minimum **top 5** (5 nominés classés) ;
  - si la catégorie compte moins de 5 nominés, il faut classer **tous** les nominés (`min(5, N)`) ;
  - il peut classer jusqu'à **tous les nominés** (top 8, top 10, top 15…).
- Un nominé ne peut apparaître qu'une fois dans le classement ; aucun nominé étranger à la catégorie n'est accepté.
- Un votant a **un seul classement par catégorie**, modifiable librement tant que le vote est ouvert ; classer dans toutes les catégories reste facultatif.
- Aucun vote n'est accepté avant l'ouverture ou après la clôture ; un classement existant ne peut plus être modifié après clôture.
- L'interface propose : cartes nominés avec badge de rang, boutons monter/descendre/retirer, récapitulatif en direct et barre d'action collante ; sans JavaScript, des menus de rang restent disponibles.
- Le vote AJAX renvoie la progression, le classement enregistré, la catégorie suivante non classée et déclenche une confirmation visuelle (dock, toast, confettis quand tout est classé).
- **Confidentialité** : aucune interface ne montre qui a classé qui. Le tableau de bord ne montre que des agrégats (inscriptions, votants, classements par jour/catégorie/heure, nombre de classements par compte).

### Scores (réservé aux organisateurs)

Le barème exact est **confidentiel vis-à-vis des votants** : le règlement public explique le classement
et les points par rang, mais précise que les pourcentages de pondération ne sont pas communiqués aux
votants. Ils sont affichés uniquement dans l'espace organisateurs.

Pour une catégorie à **N nominés** et un classement donné :

- rang 1 = **N points**, rang 2 = **N − 1 points**, …, rang N = **1 point**, non classé = **0 point** ;
- `score_groupe(nominé) = points obtenus dans le groupe / (N × nombre de votants du groupe dans la catégorie) × 100` ;
- `score_final = 0,65 × score_interne + 0,35 × score_externe`.

Exemple : 50 % interne et 20 % externe donnent `0,65 × 50 + 0,35 × 20 = 39,5 %`.

- Si **un seul groupe** a voté, son pourcentage est utilisé tel quel.
- Si **aucun vote** : score 0, pas de vainqueur.
- Départage : pourcentage interne, puis pourcentage externe, puis ordre alphabétique. En cas d'égalité exacte, les nominés partagent le rang et sont co-vainqueurs (« Ex æquo »).
- Le profil interne/externe utilisé est toujours le profil **actuel** du votant : corriger un profil recalcule donc les scores.

### Publication des résultats

- Tant que le vote est ouvert, ou si le palmarès n'est pas publié, `/resultats/` affiche une page scellée avec compte à rebours et aucune donnée de score.
- Le super admin ne peut publier qu'**après la clôture effective**. Il peut dépublier à tout moment.
- Un palmarès publié bloque toute reprogrammation d'un vote encore ouvert : il faut d'abord dépublier.
- La page d'accueil, les fiches catégories et `/resultats/` n'affichent vainqueurs et scores qu'une fois le vote clôturé **et** le palmarès publié, sans révéler la pondération.

---

## 3. Pages publiques

| URL | Description |
| --- | --- |
| `/` | Accueil éditorial : hero, compte à rebours, étapes, catégorie à la une, les 11 catégories, CTA |
| `/categories/` | Toutes les catégories avec filtres (œuvres, personnages, moments & musique) |
| `/categories/<slug>/` | Fiche catégorie : nominés, classement interactif, navigation catégorie précédente/suivante |
| `/voter/` | « Mon bulletin » : progression, classements actuels (top 5 + reste), boutons modifier/classer |
| `/resultats/` | Palmarès scellé puis publié (podium, vainqueurs, classements) |
| `/reglement/` | Règlement complet du vote (classement et points, pondération confidentielle) |
| `/connexion/` | Connexion votant·e (Google ou démo) |
| `/connexion/google-demo/` | Sélecteur de comptes local (si `DEMO_AUTH` actif et Google non configuré) |
| `/rejoindre/<code>/` | Lien secret du club |
| `/rejoindre/` | Saisie du code ou du lien club (POST) |
| `/deconnexion/` | Déconnexion (POST) |
| `/healthz/`, `/health/` | Sonde de santé (statut JSON + vérification base de données) |

## 4. Espace organisateurs (« Coulisses »)

Préfixe : `/espace-organisateurs/` — connexion : `/espace-organisateurs/connexion/`.

- **Vue d'ensemble** : KPI (comptes, participation, classements, catégories prêtes), état du vote + compte à rebours, répartition interne/externe, classements par jour, avancement par catégorie, scores en direct (super admin uniquement avant clôture), pics inhabituels, derniers événements, raccourcis.
- **Participation & contrôle** : taux de participation global et par catégorie, classements par jour, répartition par profil, pics horaires suspects (seuil : ≥ 8 votes et ≥ max(moyenne + 2σ, 2× moyenne)), histogramme sur 24 h, liste des comptes pour vérification.
- **Scores & classements** : barres comparatives interne / externe / score final par catégorie, classements, vainqueur ou ex æquo ; barème 65/35 affiché ici uniquement. Verrouillé pour les admins pendant le vote, accessible après clôture ; aperçu en direct réservé au super admin.
- **Catégories & nominés** : création/édition, activation/désactivation, réordonnancement, ajout/édition/suppression de nominés avec image (upload ou affiche d'anime), règles 4–15 appliquées, suppression bloquée dès qu'un classement mentionne le nominé.
- **Bibliothèque d'animes** : recherche, ajout/édition avec affiche, suppression bloquée si l'anime est lié à des nominés.
- **Comptes** : onglets Tous / Votants / Internes / Externes / Organisateurs / Bloqués, recherche et pagination. Super admin : corriger nom/e-mail/profil interne-externe, bloquer/débloquer (jamais soi-même ni un super admin).
- **Administrateurs** (super admin) : création de comptes admin e-mail + mot de passe avec validation, ajout automatique au groupe Django `Organisateurs` (permissions de gestion du contenu, sans accès aux votes).
- **Horaires & publication** (super admin) : programmation ouverture/clôture en WAT, publication/dépublication du palmarès, lien club (copier/tester/régénérer), repères.
- **Journal d'activité** : trace horodatée des actions sensibles (connexions coulisses, programmation, publication, création d'admin, corrections de profil, blocages, contenu, lien club…).

Un site Django admin est également disponible sur `/django-admin/` pour les comptes staff ; le modèle `Vote` n'y est **pas** enregistré.

---

## 5. Configuration

Les variables sont lues depuis `.env` (voir `.env.example` pour le développement et
`.env.production.example` pour la production).

| Variable | Rôle | Défaut |
| --- | --- | --- |
| `DEBUG` | Mode debug Django | `1` |
| `SECRET_KEY` | Clé secrète Django (≥ 32 caractères obligatoires avec `DEBUG=0`) | clé de dev (refusée en production) |
| `ALLOWED_HOSTS` | Hôtes autorisés (liste séparée par des virgules) | `*` si DEBUG, sinon obligatoire |
| `CSRF_TRUSTED_ORIGINS` | Origines HTTPS de confiance | vide |
| `SITE_DOMAIN` | Domaine du `Site` django.contrib.sites (utilisé par `seed_demo`) | `localhost:8000` |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Active la vraie connexion Google (désactive la démo) | vide |
| `DEMO_AUTH` | Sélecteur local de démonstration | `not GOOGLE_ENABLED and DEBUG` (donc désactivé en production) |
| `DATABASE_URL` | `postgresql://…` ou `sqlite:///…` | SQLite `db.sqlite3` |
| `DB_CONN_MAX_AGE` | Persistance des connexions PostgreSQL | `0` |
| `SERVE_MEDIA` | Sert `/media/` via Django | `1` en dev, `0` par défaut avec `DEBUG=0` |
| `USE_MANIFEST_STATIC` | Active le stockage manifeste WhiteNoise (hash + compression) | `1` (désactivé en DEBUG) |
| `WHITENOISE_MAX_AGE` | Cache des statiques | `0` en dev, `31536000` en production |
| `SECURE_SSL_REDIRECT`, cookies `Secure`, HSTS… | Sécurité HTTPS | activés par défaut dès `DEBUG=0` |
| `ACCOUNT_DEFAULT_HTTP_PROTOCOL` | Protocole des URLs OAuth/redirections (django-allauth) | `http` en dev, `https` en production |
| `EMAIL_*` | Configuration e-mail | backend console par défaut |

### Commandes utiles

```bash
python manage.py seed_demo              # complète la démo si nécessaire
python manage.py seed_demo --reset      # réinitialise édition + votants + classements de démo
python manage.py seed_demo --catalog-only
# crée uniquement l'édition, les 11 catégories, les 68 nominés et les animes,
# sans compte ni vote de démonstration (utilisé en production au premier déploiement)

python manage.py seed_demo --reset --catalog-only
# réinitialise le catalogue sans supprimer les comptes votants existants

python manage.py test                   # suite de tests complète
python manage.py check --deploy         # vérification de configuration de production
```

### Passage en production

La configuration `DEBUG=0` active automatiquement :
redirection HTTPS, cookies de session/CSRF `Secure`, HSTS, en-têtes de sécurité, stockage
statique manifeste WhiteNoise, `DEMO_AUTH` désactivé et journalisation console.

Tout le pipeline est fourni :

- `Dockerfile` (image non-root, Gunicorn), `docker/entrypoint.sh` (migrations, `collectstatic`,
  catalogue optionnel, super admin optionnel, démarrage Gunicorn) ;
- `docker-compose.yml` (service `db` PostgreSQL 16 + service `web`, healthchecks, volumes
  `postgres_data` et `media_data`) ;
- `.env.production.example` (toutes les variables à renseigner) ;
- `.github/workflows/ci.yml` (PostgreSQL de service, `check --deploy`, migrations, 112 tests,
  `collectstatic` manifeste, `node --check`, build Docker) ;
- `deploy/Caddyfile.example` et `deploy/nginx.conf.example` (reverse proxy HTTPS) et `Procfile` (PaaS) ;
- **guide complet : [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)** ;
- **hébergement gratuit sans carte bancaire : [`docs/PYTHONANYWHERE.md`](docs/PYTHONANYWHERE.md)** (Django + SQLite + médias sur `TON_PSEUDO.pythonanywhere.com`).

Résumé express avec Docker Compose :

```bash
cp .env.production.example .env.production
# Édite .env.production : SECRET_KEY forte, ALLOWED_HOSTS, Google OAuth, mots de passe DB…
docker compose build
docker compose up -d
curl -fsS http://127.0.0.1:8000/healthz/
```

> Place un reverse proxy HTTPS devant Gunicorn, garde `RUN_SEED_CATALOG=1` uniquement au premier
> démarrage, supprime le sélecteur de démo (`DEMO_AUTH=0`) et renseigne les identifiants Google.

---

## 6. Tests

```bash
python manage.py test
```

La suite couvre **112 tests** répartis en trois applications :

- `accounts/tests.py` : rôles et drapeaux staff/superuser, helpers de profil (sans libellé de poids), lien club (anonyme, connecté, invalide, nouveau compte, messages sans pondération), connexion démo (création externe, comptes admin/bloqués refusés, redirections sûres, désactivation, aucun lien mort si Google absent), blocage middleware, déconnexion POST.
- `awards/tests.py` : fenêtre de vote (à venir/ouverte/clôturée), classement top 5 minimum / tous les nominés / catégorie à 4 nominés, refus des classements trop courts, doublons ou nominés étrangers, création/modification avec unicité `(voter, category)`, vote anonyme/JSON/redirection, fallback sans JavaScript, scoring par points de rang et 65/35 (exemple 39,5 %), groupe absent, zéro vote, départages et ex æquo, recalcul après changement de profil, visibilité et publication des résultats sans fuite de pondération, pages publiques et règlement, statistiques de participation et détection de pics, endpoints de santé.
- `dashboard/tests.py` : contrôle d'accès par rôle, verrouillage des scores pour les admins, connexion organisateurs, création d'admin + permissions du groupe `Organisateurs` + accès Django admin, correction de profil, blocage/déblocage, filtres de comptes, programmation (validations et fuseau), publication/dépublication, régénération du lien club, CRUD catégories/nominés/animes avec règles 4–15, upload d'images, protection des nominés déjà classés, affichage 65/35 côté organisateurs, journal et participation.

---

## 7. Structure du projet

```
esgis-otaku-awards/
├── otaku_awards/          # settings (env/DB/sécurité/statiques), urls (+/healthz/), wsgi/asgi
├── accounts/              # User (rôle, interne, bloqué), ClubInvite, auth démo/Google, middleware, signaux
├── awards/                # Edition, Category, Anime, Nominee, Vote(ranking JSON), AuditLog
│   ├── services.py        # cast_ranking, category_score (points de rang 65/35), participation_stats, pics
│   ├── views.py           # accueil, catégories, classement AJAX/no-JS, bulletin, résultats, règlement, healthz, erreurs
│   ├── context_processors.py
│   ├── templatetags/ui.py # icônes SVG, filtres pourcentages/barres, tons d'avatar
│   ├── migrations/        # 0001_initial, 0002 classement (Vote.ranking)
│   └── management/commands/seed_demo.py
├── dashboard/             # espace organisateurs : vues, formulaires, URLs
├── templates/             # base publique, pages awards, comptes, dashboard, erreurs
├── static/
│   ├── css/               # base, public, pages, dashboard, dashboard-pages
│   ├── js/                # app.js (public + classement AJAX), dashboard.js
│   ├── fonts/             # polices woff2 auto-hébergées
│   └── img/               # logos, favicon, placeholder
├── seed_assets/           # affiches d'animes et visuels de personnages pour la démo
├── media/                 # médias servis (copiés par seed_demo et uploads)
├── deploy/                # exemple de reverse proxy Nginx HTTPS
├── docs/DEPLOYMENT.md     # runbook de mise en production et checklist sécurité
├── docs/PYTHONANYWHERE.md # guide de déploiement gratuit sur PythonAnywhere
├── docker/entrypoint.sh   # migrations, collectstatic, catalogue, Gunicorn
├── .github/workflows/ci.yml
├── Dockerfile
├── docker-compose.yml
├── Procfile
├── .env.example
├── .env.production.example
├── requirements.txt
└── README.md
```

### Points d'architecture utiles

- `Edition` est un singleton (`pk=1`) : `edition.state()` détermine `upcoming/open/closed` à la volée ; aucune tâche planifiée n'est nécessaire pour ouvrir ou clôturer.
- `Vote` stocke le classement dans `Vote.ranking` (JSONField, liste ordonnée d'identifiants de nominés) avec une contrainte d'unicité `(voter, category)` ; `cast_ranking()` verrouille l'édition et gère création/modification de façon atomique.
- `required_ranking_length(N) = min(5, N)` centralise le minimum de classement ; `nominee_has_rankings()` protège la suppression d'un nominé déjà classé.
- `category_score()` calcule les points de rang `N…1` (0 pour non classé), les pourcentages par groupe et le score final 65/35 ; les égalités sont comparées avec tolérance puis départagées par pourcentage interne, externe, puis nom.
- `Category.objects.visible()` centralise la règle « active + 4 à 15 nominés ».
- Les erreurs 403/404/500 personnalisées sont branchées dans `otaku_awards/urls.py`.
- `BlockedUserMiddleware` déconnecte immédiatement un compte bloqué, même avec une session existante.
- Les formulaires du dashboard valident les règles métier (limites de nominés, suppression protégée, programmation cohérente, publication verrouillée avant clôture).
- En production, `DEBUG=0` refuse de démarrer avec une `SECRET_KEY` de développement ou des `ALLOWED_HOSTS` vides, et `/healthz/` vérifie la base de données pour les sondes de conteneur.

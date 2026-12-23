# Déploiement en production — Anime Awards 2026

Ce guide couvre le déploiement de l'application (Django + Gunicorn + PostgreSQL) avec Docker Compose, ou sur une plateforme PaaS, ainsi que la checklist de mise en ligne.

## 1. Prérequis

- Un serveur Linux (2 vCPU / 2 Go RAM suffisent pour un vote de club) avec :
  - Docker Engine + Docker Compose v2,
  - un nom de domaine pointant vers le serveur (ex. `otakuawards.esgis.example`),
  - un reverse proxy TLS (Nginx, Caddy, Traefik) ou un certificat Let's Encrypt.
- Un projet Google Cloud avec un **ID client OAuth 2.0** de type « Application Web » :
  - Origines JavaScript autorisées : `https://otakuawards.esgis.example`
  - URI de redirection autorisés :
    - `https://otakuawards.esgis.example/accounts/google/login/callback/`
    - `https://otakuawards.esgis.example/accounts/google/login/callback/` (sans slash final, ajoute les deux variantes si besoin)
    - `http://localhost:8000/accounts/google/login/callback/` pour les tests locaux.
- En production, **désactive le sélecteur de démonstration** (`DEMO_AUTH=0`) et renseigne les identifiants Google.

## 2. Déploiement Docker Compose (recommandé)

### 2.1 Préparer la configuration

```bash
cd /chemin/vers/esgis-otaku-awards
cp .env.production.example .env.production
# Générer une clé secrète forte :
python3 -c "import secrets; print(secrets.token_urlsafe(50))"
```

Édite ensuite `.env.production` :

| Variable | Rôle |
| --- | --- |
| `SECRET_KEY` | clé aléatoire ≥ 32 caractères (obligatoire, l'application refuse de démarrer sinon) |
| `ALLOWED_HOSTS` | domaines autorisés, séparés par des virgules |
| `CSRF_TRUSTED_ORIGINS` | origines HTTPS complètes (`https://...`) |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | identifiants Google OAuth |
| `DEMO_AUTH=0` | désactive le sélecteur de connexion de démo |
| `POSTGRES_*` et `DATABASE_URL` | mots de passe et URL PostgreSQL **cohérents entre eux** |
| `SERVE_MEDIA=1` | Django sert les médias ; mets `0` si Nginx/Caddy sert un volume média dédié |
| `SECURE_SSL_REDIRECT=1` | redirige HTTP → HTTPS (à laisser à 1 derrière un proxy TLS) |
| `RUN_SEED_CATALOG=1` | premier démarrage uniquement : crée l'édition + 11 catégories + 68 nominés, sans comptes ni votes de démo |
| `DJANGO_SUPERUSER_EMAIL` / `DJANGO_SUPERUSER_PASSWORD` | optionnel : crée le premier super admin au démarrage |

> **Important :** si tu testes le conteneur en HTTP local sans proxy TLS, mets temporairement
> `SECURE_SSL_REDIRECT=0`, `SESSION_COOKIE_SECURE=0`, `CSRF_COOKIE_SECURE=0`, et retire
> `https://...` de `CSRF_TRUSTED_ORIGINS`.

### 2.2 Lancer la pile

```bash
docker compose build
docker compose up -d
docker compose ps
docker compose logs -f web
```

Au démarrage, l'entrée `docker/entrypoint.sh` :

1. applique les migrations (`RUN_MIGRATIONS=1`) ;
2. collecte les fichiers statiques avec le stockage manifeste WhiteNoise (`RUN_COLLECTSTATIC=1`) ;
3. crée le catalogue si `RUN_SEED_CATALOG=1` (idempotent) ;
4. crée le super admin si `DJANGO_SUPERUSER_EMAIL` et `DJANGO_SUPERUSER_PASSWORD` sont fournis ;
5. lance Gunicorn sur `0.0.0.0:8000`.

Vérifie la santé :

```bash
curl -fsS http://127.0.0.1:8000/healthz/
# {"status": "ok", "database": "ok", "service": "anime-awards-2026"}
```

### 2.3 Compte organisateur et suite

- Créer un super admin si tu ne l'as pas fait par variables d'environnement :

  ```bash
  docker compose exec web python manage.py createsuperuser
  ```

- Se connecter sur `https://<domaine>/espace-organisateurs/connexion/`.
- Vérifier/ajuster la programmation et le **lien secret du club** dans « Horaires & publication ».
  Le lien généré au catalogue est aléatoire ; régénère-le avant diffusion.
- Passer `RUN_SEED_CATALOG=0` dans `.env.production` puis redémarrer (`docker compose up -d`) pour
  éviter toute réécriture au prochain démarrage.

### 2.4 Reverse proxy HTTPS

Le port de Gunicorn est publié uniquement sur `127.0.0.1:8000` par `docker-compose.yml`.
Place **Caddy** (le plus simple : HTTPS automatique) ou **Nginx** devant.

**Caddy (recommandé pour démarrer)**

```bash
sudo apt install -y caddy
sudo cp deploy/Caddyfile.example /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile   # remplace par ton domaine
sudo systemctl reload caddy
```

Le fichier [`deploy/Caddyfile.example`](../deploy/Caddyfile.example) fait le proxy vers
`127.0.0.1:8000` et obtient le certificat TLS tout seul. Caddy transmet automatiquement
`X-Forwarded-Proto https`, attendu par `USE_X_FORWARDED_PROTO=1`.

**Nginx**

Un exemple complet est fourni dans [`deploy/nginx.conf.example`](../deploy/nginx.conf.example).
Points clés dans les deux cas :

- transmettre `Host`, `X-Forwarded-For` et `X-Forwarded-Proto https` ;
- `client_max_body_size 10m` avec Nginx (affiches et images uploadées) ;
- laisser `SERVE_MEDIA=1` si le proxy ne sert pas directement le volume `media_data` ;
- les statiques sont servis par WhiteNoise avec cache long (noms de fichiers hachés par le manifeste) ;
- n'ouvre au pare-feu que les ports 80 et 443 (jamais 8000 publiquement).

## 3. Déploiement sans Docker (VPS classique)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # puis édite avec DEBUG=0 et les valeurs de production
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py seed_demo --catalog-only
python manage.py createsuperuser
gunicorn otaku_awards.wsgi:application \
  --bind 127.0.0.1:8000 --workers 3 --threads 2 --timeout 60
```

Utilise ensuite un service systemd (ou Supervisor) pour maintenir Gunicorn, et Nginx/Caddy pour
TLS + proxy. Pense à `SERVE_MEDIA=0` si Nginx sert `media/` directement.

### Alternative PaaS (Render, Railway, Fly.io, Heroku…)

Un `Procfile` est fourni :

- `release: python manage.py migrate --noinput`
- `web: gunicorn otaku_awards.wsgi:application ...`

Variables à définir dans la plateforme : `DEBUG=0`, `SECRET_KEY`, `ALLOWED_HOSTS`,
`CSRF_TRUSTED_ORIGINS`, `DATABASE_URL` (PostgreSQL managé), `GOOGLE_CLIENT_ID`,
`GOOGLE_CLIENT_SECRET`, `DEMO_AUTH=0`, `SERVE_MEDIA=0` (stockage média persistant ou S3 à
brancher ensuite), `USE_MANIFEST_STATIC=1`. Pour les fichiers statiques, le build/collectstatic
doit s'exécuter au déploiement (`python manage.py collectstatic --noinput`) ; WhiteNoise les sert
depuis le conteneur.

## 4. Checklist sécurité et exploitation

- [ ] `DEBUG=0`, `SECRET_KEY` forte et unique, `ALLOWED_HOSTS` limité aux vrais domaines.
- [ ] `DEMO_AUTH=0` et identifiants Google configurés (sinon les votants ne peuvent pas se connecter).
- [ ] HTTPS actif, `SECURE_SSL_REDIRECT=1`, cookies `Secure`, HSTS activé (valeurs par défaut avec `DEBUG=0`).
- [ ] `python manage.py check --deploy` ne remonte aucune alerte.
- [ ] Base PostgreSQL sauvegardée régulièrement (`pg_dump` ou snapshot du volume `postgres_data`).
- [ ] Volume `media_data` sauvegardé (affiches/nominés uploadés).
- [ ] `python manage.py test` vert (la CI GitHub Actions le vérifie aussi).
- [ ] Le lien secret du club a été régénéré avant diffusion et n'est pas public.
- [ ] Les résultats ne sont publiés qu'après clôture via « Publier le palmarès ».
- [ ] Accès au tableau de bord réservé aux comptes admin/super admin (vérifier les comptes créés).
- [ ] Limiter les accès SSH, pare-feu (ports 80/443 uniquement), mises à jour système.

## 5. CI/CD

Le workflow [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) s'exécute à chaque push/PR :

1. installe les dépendances sur Python 3.13 ;
2. démarre un PostgreSQL 16 de service ;
3. exécute `python manage.py check --deploy` ;
4. applique les migrations et lance tous les tests ;
5. vérifie `collectstatic` avec le stockage manifeste et `node --check static/js/app.js` ;
6. construit l'image Docker.

Branche ensuite ton hébergeur (Render, Fly.io, VPS avec registry, etc.) sur ce dépôt pour publier
l'image après succès de la CI.

## 6. Commandes utiles

```bash
# logs
docker compose logs -f web
docker compose logs -f db

# sauvegarde base
docker compose exec -T db pg_dump -U otaku otakuawards > backup-$(date +%F).sql

# restauration
cat backup-2026-12-20.sql | docker compose exec -T db psql -U otaku otakuawards

# sauvegarde médias (volume nommé)
docker run --rm -v esgis-otaku-awards_media_data:/data -v "$PWD":/backup alpine \
  tar czf /backup/media-$(date +%F).tgz -C /data .

# console Django
docker compose exec web python manage.py shell
```

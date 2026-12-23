# Déploiement sur PythonAnywhere (offre gratuite)

Guide adapté au projet **Anime Awards 2026** pour un hébergement à budget zéro sur
l'offre **Beginner** de PythonAnywhere (`https://TON_PSEUDO.pythonanywhere.com`).
Les informations sur l'offre gratuite reflètent les conditions officielles de 2026.

## 1. Ce que permet réellement l'offre gratuite

| Ressource | Offre gratuite | Remarque pour le projet |
| --- | --- | --- |
| Application web | 1 app sur `TON_PSEUDO.pythonanywhere.com`, SSL gratuit | Suffisant pour un vote de club |
| Workers web | **1 worker** | Les requêtes sont mises en file quand le worker est occupé |
| Disque | 512 Mo | Le projet + `media/` + `staticfiles/` tiennent largement |
| Base de données | **SQLite uniquement** (pas de PostgreSQL/MySQL pour les nouveaux comptes gratuits) | Le projet bascule sur SQLite quand `DATABASE_URL` est vide |
| CPU | 100 s/jour pour les **consoles et tâches planifiées**, **pas** pour les applications web | Ne pas payer pour cette limite : le trafic web n'est pas décompté |
| Internet sortant | Limité à une liste blanche de sites | Google OAuth fonctionne (`.google.com`, `.googleapis.com`, `.googleusercontent.com`) ; le SMTP externe peut être bloqué |
| Consoles | 2 consoles Bash/Python | Pour `git`, `pip`, `migrate`, `seed_demo` |
| Expiration | Une app web inutilisée expire après **1 mois** d'inactivité | Se connecter / confirmer régulièrement, surtout avant et pendant le vote |

L'offre payante **Developer** à 10 $/mois apporte 3 workers, 5 Go de disque, un domaine
personnel et un accès Internet illimité. Elle n'est pas nécessaire pour le vote d'un club :
elle peut dépanner si la fréquentation simultanée sature le worker unique, mais SQLite
reste limité à un écrivain à la fois.

> **À retenir :** la limite de 100 secondes de CPU par jour ne s'applique pas aux requêtes
> web. Le vrai plafond de l'offre gratuite est **1 worker web + SQLite + bande passante
> faible**. C'est adapté à un vote de club, pas à des milliers de votants simultanés.

## 2. Préparer le dépôt GitHub

Le dépôt doit contenir tout le projet, notamment `seed_assets/` (nécessaire à
`seed_demo --catalog-only` pour recopier les affiches dans `media/`). Ne pas commiter :

- `.env` (secrets) ;
- `db.sqlite3` ;
- `media/` (reconstructible via `seed_demo --catalog-only`) ;
- `staticfiles/` (reconstructible via `collectstatic`) ;
- `.venv/`.

Le `.gitignore` du projet couvre déjà ces éléments.

## 3. Installer le projet dans une console Bash

Se connecter à PythonAnywhere, ouvrir **Consoles → Bash**, puis :

```bash
git clone URL_DE_TON_DEPOT app
cd app
mkvirtualenv --python=/usr/bin/python3.13 awards
pip install -r requirements.txt
```

- Utiliser Python **3.13** (ou 3.12 si le compte est plus ancien) : Django 6.0 exige
  Python ≥ 3.12. Le Python choisi ici doit être le même que dans l'onglet **Web**.
- `gunicorn` et `psycopg` ne servent pas sur PythonAnywhere (pas de Gunicorn/PostgreSQL
  sur l'offre gratuite) mais leur installation est normalement sans effet. Si
  `psycopg[binary]` pose problème sur l'offre gratuite, installer les autres paquets
  individuellement ou retirer ces deux lignes pour l'installation.

## 4. Configurer avec `.env` (ne pas modifier `settings.py`)

Le projet lit déjà `DEBUG`, `SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`,
`SITE_DOMAIN`, `SERVE_MEDIA`, etc. depuis l'environnement et le fichier `.env` à la
racine du projet. Les `export` faits dans une console Bash ne sont **pas** transmis à
l'application web : il faut donc un fichier `.env` dans `/home/TON_PSEUDO/app`.

```bash
cd ~/app
cp .env.production.example .env
python -c "import secrets; print(secrets.token_urlsafe(50))"
nano .env
```

Contenu minimal à adapter :

```dotenv
DEBUG=0
SECRET_KEY=COLLER_LA_CLE_GENEREE_CI_DESSUS
ALLOWED_HOSTS=TON_PSEUDO.pythonanywhere.com
CSRF_TRUSTED_ORIGINS=https://TON_PSEUDO.pythonanywhere.com
SITE_DOMAIN=TON_PSEUDO.pythonanywhere.com
DEMO_AUTH=0
GOOGLE_CLIENT_ID=...
GOOGLE_CLIENT_SECRET=...

# Pas de DATABASE_URL : l'application utilise SQLite (BASE_DIR/db.sqlite3).
# Pas de PostgreSQL sur l'offre gratuite.

# Les fichiers statiques et médias sont servis par les mappings de l'onglet Web.
SERVE_MEDIA=0
USE_MANIFEST_STATIC=1

# La redirection HTTP -> HTTPS est gérée par le bouton « Force HTTPS » de
# l'onglet Web (qui couvre aussi /static/ et /media/). On désactive donc celle
# de Django pour éviter un double traitement.
SECURE_SSL_REDIRECT=0
SESSION_COOKIE_SECURE=1
CSRF_COOKIE_SECURE=1
ACCOUNT_DEFAULT_HTTP_PROTOCOL=https
```

Notes :

- `ALLOWED_HOSTS` et `SITE_DOMAIN` prennent le domaine **sans** `https://` ni slash final.
- `CSRF_TRUSTED_ORIGINS` prend l'origine complète **avec** `https://`.
- `ACCOUNT_DEFAULT_HTTP_PROTOCOL=https` garantit que les URLs de redirection Google
  OAuth sont bien générées en HTTPS.
- Après toute modification de `.env`, cliquer sur **Reload** dans l'onglet Web.
- Pour tester d'abord sans HTTPS forcé, garder `SECURE_SSL_REDIRECT=0` et ne pas activer
  « Force HTTPS » ; les cookies `Secure` empêchent alors la connexion en HTTP simple.

## 5. Initialiser la base et le catalogue

Toujours dans la console Bash, avec l'environnement virtuel activé (`workon awards`) :

```bash
cd ~/app
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py seed_demo --catalog-only
python manage.py createsuperuser
```

Rôle de chaque commande :

- `migrate` crée les tables SQLite dans `db.sqlite3` ;
- `collectstatic --noinput` remplit `staticfiles/` (noms hachés + compression) ;
- `seed_demo --catalog-only` crée l'édition 2026, les 11 catégories, les 68 nominés,
  les 21 animes, le lien club et copie les images de `seed_assets/` vers `media/`,
  **sans** créer de comptes ni de votes de démonstration. Il met aussi à jour
  `django.contrib.sites` avec `SITE_DOMAIN` ;
- `createsuperuser` crée un compte **super admin** (e-mail + mot de passe) qui donne
  accès à `/espace-organisateurs/` et `/django-admin/`.

> Les dates par défaut de l'édition sont le **19 décembre 2026 09:00** au
> **31 décembre 2026 23:59** (heure de Porto-Novo). Les ajuster ensuite dans
> « Horaires & publication » du tableau de bord, et régénérer le lien club avant
> diffusion.

## 6. Configurer l'application web

Dans l'onglet **Web** : **Add a new web app** → **Manual configuration** → Python 3.13
(ou 3.12, identique au virtualenv).

1. **Virtualenv** : `awards`
2. **Code** :
   - Source code : `/home/TON_PSEUDO/app`
   - Working directory : `/home/TON_PSEUDO/app`
3. **WSGI file** (`/var/www/TON_PSEUDO_pythonanywhere_com_wsgi.py`) : remplacer tout le
   contenu par :

   ```python
   import os
   import sys

   path = "/home/TON_PSEUDO/app"
   if path not in sys.path:
       sys.path.insert(0, path)

   os.environ["DJANGO_SETTINGS_MODULE"] = "otaku_awards.settings"

   from django.core.wsgi import get_wsgi_application

   application = get_wsgi_application()
   ```

   Le module de settings est **`otaku_awards.settings`** (pas `config.settings`).
   Inutile de remettre `SECRET_KEY` ici : `settings.py` charge automatiquement `.env`.

4. **Static files** : ajouter les deux mappings :

   | URL | Répertoire |
   | --- | --- |
   | `/static/` | `/home/TON_PSEUDO/app/staticfiles` |
   | `/media/` | `/home/TON_PSEUDO/app/media` |

5. **Security** : activer **Force HTTPS** (certificat gratuit sur
   `.pythonanywhere.com`). C'est ce qui remplace `SECURE_SSL_REDIRECT=1` et couvre aussi
   les fichiers statiques/médias servis par PythonAnywhere.
6. Cliquer sur **Reload**.

Vérifications rapides :

- `https://TON_PSEUDO.pythonanywhere.com/healthz/` retourne un JSON `status: ok` ;
- la page d'accueil s'affiche avec les styles ;
- une affiche sous `/media/...` se charge.

## 7. Google Cloud Console

Dans le projet Google Cloud, créer/éditer l'identifiant OAuth 2.0 de type
**Application Web** :

- Origines JavaScript autorisées :
  `https://TON_PSEUDO.pythonanywhere.com`
- URI de redirection autorisés :
  `https://TON_PSEUDO.pythonanywhere.com/accounts/google/login/callback/`

Passer l'écran de consentement en **Production** (ou ajouter les comptes de test tant
qu'il est en mode test). Renseigner `GOOGLE_CLIENT_ID` et `GOOGLE_CLIENT_SECRET` dans
`.env`, puis **Reload**. Les domaines Google nécessaires à OAuth figurent dans la liste
blanche des comptes gratuits ; si la connexion échoue, consulter le lien **Error log**
de l'onglet Web.

## 8. Mises à jour et sauvegardes

Pour déployer une nouvelle version :

```bash
cd ~/app
workon awards
git pull
pip install -r requirements.txt   # seulement si les dépendances ont changé
python manage.py migrate
python manage.py collectstatic --noinput
```

Puis **Reload** dans l'onglet Web. Ne pas relancer `seed_demo --catalog-only` à chaque
déploiement : il est destiné à l'initialisation du catalogue (ou après un changement de
catalogue décidé par les organisateurs).

Sauvegardes manuelles régulières (surtout avant tout `migrate` ou reset) :

```bash
cd ~/app
mkdir -p ~/backups
cp db.sqlite3 ~/backups/db-$(date +%F-%H%M).sqlite3
tar czf ~/backups/media-$(date +%F-%H%M).tgz media
```

- `db.sqlite3` et `media/` sont les deux seules données à sauvegarder (le reste est
  reconstructible depuis GitHub).
- Penser à se connecter à PythonAnywhere au moins une fois par mois pour éviter
  l'expiration de l'application web gratuite.
- En cas de souci, l'onglet **Web** donne accès au **Error log** et au **Server log**.

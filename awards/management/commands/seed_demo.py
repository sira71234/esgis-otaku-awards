"""Seed the Anime Awards 2026 demo: edition, 11 categories, 68 nominees, voters and votes.

Usage:
    python manage.py seed_demo            # idempotent: completes what is missing
    python manage.py seed_demo --reset    # wipes awards data + voter accounts, then reseeds
"""
from __future__ import annotations

import os
import random
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.sites.models import Site
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.utils.text import slugify

from accounts.models import ClubInvite, User
from accounts.services import ensure_organizer_group
from awards.models import (
    Anime,
    AuditLog,
    Category,
    CategoryGroup,
    Edition,
    Nominee,
    Vote,
)

SEED_DIR = Path(settings.BASE_DIR) / "seed_assets"
SUPER_EMAIL = "super@otaku.esgis"
ADMIN_EMAIL = "admin@otaku.esgis"
PASSWORD = "Otaku2026!"
CLUB_CODE = "ESGIS-CLUB-2026-7K4M"

ANIMES = [
    {
        "slug": "frieren-s2",
        "title": "Frieren : Au-delà de la fin du voyage",
        "original_title": "Sousou no Frieren 2nd Season",
        "year": 2026,
        "studio": "MADHOUSE",
        "genres": "Fantasy, Aventure, Drame",
        "synopsis": "Frieren, Fern et Stark poursuivent leur route vers les terres du Nord. Entre démons tenaces et souvenirs enfouis, chaque étape rappelle que le temps file, même pour une elfe.",
    },
    {
        "slug": "jjk-s3",
        "title": "Jujutsu Kaisen : The Culling Game",
        "original_title": "Jujutsu Kaisen: Shimetsu Kaiyuu - Zenpen",
        "year": 2026,
        "studio": "MAPPA",
        "genres": "Action, Surnaturel, Drame",
        "synopsis": "Après l'incident de Shibuya, Yuji Itadori plonge dans le Jeu de l'extermination. Dix colonies, des sorciers hors norme et une seule issue : survivre.",
    },
    {
        "slug": "atelier-sorciers",
        "title": "L'Atelier des Sorciers",
        "original_title": "Tongari Boushi no Atelier",
        "year": 2026,
        "studio": "BUG FILMS",
        "genres": "Fantasy, Aventure, Drame",
        "synopsis": "Coco rêve de magie depuis toujours. Lorsqu'elle découvre le secret interdit des sorcières, son destin bascule et l'entraîne dans un atelier pas comme les autres.",
    },
    {
        "slug": "rezero-s4",
        "title": "Re:ZERO — Commencer une vie dans un autre monde",
        "original_title": "Re:Zero kara Hajimeru Isekai Seikatsu 4th Season",
        "year": 2026,
        "studio": "WHITE FOX",
        "genres": "Fantasy, Drame, Action",
        "synopsis": "Subaru et ses alliés sortent meurtris de la bataille de Priestella. En quête d'un moyen de sauver Rem, ils affrontent de nouveaux périls et des vérités difficiles.",
    },
    {
        "slug": "carnets-apothicaire-s3",
        "title": "Les Carnets de l'apothicaire",
        "original_title": "Kusuriya no Hitorigoto 3rd Season",
        "year": 2026,
        "studio": "OLM",
        "genres": "Drame, Mystère, Historique",
        "synopsis": "Maomao retrouve le quartier des plaisirs, mais le palais n'a pas dit son dernier mot. Entre poisons, intrigues de cour et énigmes, son esprit affûté vaut de l'or.",
    },
    {
        "slug": "polar-opposites",
        "title": "You and I Are Polar Opposites",
        "original_title": "Seihantai na Kimi to Boku",
        "year": 2026,
        "studio": "Lapin Track",
        "genres": "Romance, Comédie, Tranche de vie",
        "synopsis": "Suzuki est solaire, Tani est un ours. Tout les oppose, et pourtant… Une comédie romantique pleine de maladresse et de sincérité.",
    },
    {
        "slug": "cyberpunk-edgerunners-2",
        "title": "Cyberpunk : Edgerunners 2",
        "original_title": "Cyberpunk: Edgerunners 2",
        "year": 2026,
        "studio": "TRIGGER",
        "genres": "Action, Science-fiction, Drame",
        "synopsis": "Retour à Night City, où les légendes se brûlent les ailes. Weak, ancienne gloire du mercenariat, doit reprendre du service dans une ville qui ne pardonne rien.",
    },
    {
        "slug": "jojo-steel-ball-run",
        "title": "JoJo's Bizarre Adventure : Steel Ball Run",
        "original_title": "JoJo no Kimyou na Bouken: Steel Ball Run - 1st STAGE",
        "year": 2026,
        "studio": "david production",
        "genres": "Action, Aventure, Mystère",
        "synopsis": "1890. La Steel Ball Run lance une course équestre à travers l'Amérique. Johnny Joestar et Gyro Zeppeli y cherchent bien plus que la victoire.",
    },
    {
        "slug": "black-clover-s2",
        "title": "Black Clover",
        "original_title": "Black Clover 2nd Season",
        "year": 2026,
        "studio": "Studio Pierrot",
        "genres": "Action, Fantasy",
        "synopsis": "Le Royaume de Trèfle suffoque sous la tyrannie. Asta, Yuno et les Chevaliers Magiques lancent un raid désespéré pour sauver leurs capitaines.",
    },
    {
        "slug": "bleach-tybw-calamity",
        "title": "BLEACH : Thousand-Year Blood War — The Calamity",
        "original_title": "BLEACH: Sennen Kessen-hen - Kashin-tan",
        "year": 2026,
        "studio": "PIERROT FILMS",
        "genres": "Action, Aventure, Surnaturel",
        "synopsis": "La guerre millénaire atteint son paroxysme. La chute du Roi de l'Âme menace les trois mondes, et Ichigo doit se dresser face à Yhwach.",
    },
    {
        "slug": "hells-paradise-s2",
        "title": "Hell's Paradise",
        "original_title": "Jigokuraku 2nd Season",
        "year": 2026,
        "studio": "MAPPA",
        "genres": "Action, Aventure, Mystère",
        "synopsis": "Gabimaru et Sagiri atteignent la forteresse des Tensen. Pour quitter l'île vivants, condamnés et bourreaux devront apprendre à se battre ensemble.",
    },
    {
        "slug": "daemons-shadow-realm",
        "title": "Daemons of the Shadow Realm",
        "original_title": "Yomi no Tsugai",
        "year": 2026,
        "studio": "bones film",
        "genres": "Action, Aventure, Fantasy",
        "synopsis": "Dans un village isolé, Yuru mène une vie paisible entre deux gardiens de pierre. Jusqu'au jour où un secret de famille fait basculer son monde.",
    },
    {
        "slug": "smoking-supermarket",
        "title": "Smoking Behind the Supermarket with You",
        "original_title": "Super no Ura de Yani Suu Futari",
        "year": 2026,
        "studio": "Asahi Production",
        "genres": "Romance, Comédie, Tranche de vie",
        "synopsis": "Sasaki, salaryman épuisé, trouve un peu de réconfort derrière le supermarché. Et si la caissière au sourire lumineux n'était pas celle qu'il croit ?",
    },
    {
        "slug": "second-prettiest-girl",
        "title": "I Made Friends with the Second Prettiest Girl in My Class",
        "original_title": "Class de 2-banme ni Kawaii Onnanoko to Tomodachi ni Natta",
        "year": 2026,
        "studio": "CONNECT",
        "genres": "Romance, Comédie",
        "synopsis": "Maki, élève discret, se lie d'amitié avec Umi, la deuxième plus belle fille de la classe. Une relation qui vacille joyeusement entre amitié et sentiments.",
    },
    {
        "slug": "ramparts-of-ice",
        "title": "The Ramparts of Ice",
        "original_title": "Koori no Jouheki",
        "year": 2026,
        "studio": "Studio KAI",
        "genres": "Romance, Drame, Tranche de vie",
        "synopsis": "Koyuki dresse un mur entre elle et les autres. Minato, lui, s'obstine à franchir la glace, un petit geste à la fois.",
    },
    {
        "slug": "angel-next-door-s2",
        "title": "The Angel Next Door Spoils Me Rotten",
        "original_title": "Otonari no Tenshi-sama ni Itsunomanika Dame Ningen ni Sareteita Ken 2nd Season",
        "year": 2026,
        "studio": "project No.9",
        "genres": "Romance, Tranche de vie",
        "synopsis": "Amane et Mahiru filent désormais le parfait amour. Entre lycée, doutes et petits bonheurs du quotidien, ils apprennent à grandir ensemble.",
    },
    {
        "slug": "love-game",
        "title": "I Want to End This Love Game",
        "original_title": "Aishiteru Game wo Owarasetai",
        "year": 2026,
        "studio": "Felix Film",
        "genres": "Romance, Comédie",
        "synopsis": "Yukiya et Miku se défient au jeu du « je t'aime » depuis l'enfance. Cette fois, l'un des deux compte bien mettre fin à la partie.",
    },
    {
        "slug": "sentenced-to-be-a-hero",
        "title": "Sentenced to Be a Hero",
        "original_title": "Yuusha Kei ni Shosu: Choubatsu Yuusha 9004-tai Keimu Kiroku",
        "year": 2026,
        "studio": "Studio KAI",
        "genres": "Action, Fantasy, Drame",
        "synopsis": "Dans un monde où l'héroïsme est une peine, Xylo Forbartz, tueur de déesse condamné, combat au sein de l'unité pénale 9004. La mort est sa seule échappatoire… en théorie.",
    },
    {
        "slug": "marriagetoxin",
        "title": "MARRIAGETOXIN",
        "original_title": "MARRIAGETOXIN",
        "year": 2026,
        "studio": "bones film",
        "genres": "Action, Comédie, Romance",
        "synopsis": "Hikaru Gero, héritier d'un clan d'empoisonneurs, doit trouver l'âme sœur pour perpétuer sa lignée. Le problème ? Il n'a aucune idée de comment draguer.",
    },
    {
        "slug": "oshi-no-ko-s3",
        "title": "OSHI NO KO",
        "original_title": "[Oshi no Ko] 3rd Season",
        "year": 2026,
        "studio": "Doga Kobo",
        "genres": "Drame, Mystère, Psychologique",
        "synopsis": "Six mois après « POP IN 2 », B-Komachi s'apprête à percer. Derrière les projecteurs, Aqua poursuit sa quête de vérité, quel qu'en soit le prix.",
    },
    {
        "slug": "fire-force-s3",
        "title": "Fire Force",
        "original_title": "Enen no Shouboutai: San no Shou Part 2",
        "year": 2026,
        "studio": "david production",
        "genres": "Action, Drame, Science-fiction",
        "synopsis": "Le chaos gagne du terrain. Shinra et la 8e brigade affrontent un dernier brasier susceptible d'embraser le monde entier.",
    },
]

# Each nominee: (name, anime_slug or None, subtitle, character_asset_key or None)
CATEGORIES = [
    {
        "slug": "meilleur-anime",
        "name": "Meilleur Anime",
        "group": CategoryGroup.WORKS,
        "kanji": "神作",
        "description": "Le sommet de l'année. Celui qu'on recommandera encore dans dix ans.",
        "weights_internal": [34, 14, 18, 10, 8, 6, 5, 5],
        "weights_external": [26, 24, 10, 9, 8, 8, 9, 6],
        "nominees": [
            ("Frieren — Saison 2", "frieren-s2", "MADHOUSE", None),
            ("Jujutsu Kaisen — The Culling Game", "jjk-s3", "Partie 1 · MAPPA", None),
            ("L'Atelier des Sorciers", "atelier-sorciers", "BUG FILMS", None),
            ("Re:ZERO — Saison 4", "rezero-s4", "WHITE FOX", None),
            ("Les Carnets de l'apothicaire — Saison 3", "carnets-apothicaire-s3", "OLM", None),
            ("You and I Are Polar Opposites", "polar-opposites", "Lapin Track", None),
            ("Cyberpunk : Edgerunners 2", "cyberpunk-edgerunners-2", "TRIGGER", None),
            ("JoJo's Bizarre Adventure : Steel Ball Run", "jojo-steel-ball-run", "1re étape · david production", None),
        ],
    },
    {
        "slug": "meilleur-shonen",
        "name": "Meilleur Shōnen",
        "group": CategoryGroup.WORKS,
        "kanji": "熱血",
        "description": "L'énergie brute, les amitiés indéfectibles et les combats qui font trembler l'écran.",
        "weights_internal": [18, 24, 16, 14, 12, 16],
        "weights_external": [28, 16, 22, 12, 10, 12],
        "nominees": [
            ("Jujutsu Kaisen — The Culling Game", "jjk-s3", "Partie 1 · MAPPA", None),
            ("Black Clover — Saison 2", "black-clover-s2", "Studio Pierrot", None),
            ("BLEACH — The Calamity", "bleach-tybw-calamity", "PIERROT FILMS", None),
            ("Hell's Paradise — Saison 2", "hells-paradise-s2", "MAPPA", None),
            ("Daemons of the Shadow Realm", "daemons-shadow-realm", "bones film", None),
            ("Fire Force — Saison 3, Partie 2", "fire-force-s3", "david production", None),
        ],
    },
    {
        "slug": "meilleure-romance",
        "name": "Meilleure Romance",
        "group": CategoryGroup.WORKS,
        "kanji": "恋",
        "description": "Les regards qui traînent, les confessions ratées et ce petit quelque chose qui nous tient en haleine.",
        "weights_internal": [28, 14, 16, 10, 12, 20],
        "weights_external": [24, 20, 12, 8, 10, 26],
        "nominees": [
            ("You and I Are Polar Opposites", "polar-opposites", "Lapin Track", None),
            ("Smoking Behind the Supermarket with You", "smoking-supermarket", "Asahi Production", None),
            ("I Made Friends with the Second Prettiest Girl in My Class", "second-prettiest-girl", "CONNECT", None),
            ("The Ramparts of Ice", "ramparts-of-ice", "Studio KAI", None),
            ("The Angel Next Door Spoils Me Rotten — Saison 2", "angel-next-door-s2", "project No.9", None),
            ("I Want to End This Love Game", "love-game", "Felix Film", None),
        ],
    },
    {
        "slug": "meilleure-histoire",
        "name": "Meilleure Histoire",
        "group": CategoryGroup.WORKS,
        "kanji": "物語",
        "description": "Un scénario qui nous retourne le cerveau et nous laisse incapables de dormir.",
        "weights_internal": [28, 20, 12, 16, 10, 14],
        "weights_external": [24, 16, 18, 12, 16, 14],
        "nominees": [
            ("Frieren — Saison 2", "frieren-s2", "MADHOUSE", None),
            ("Les Carnets de l'apothicaire — Saison 3", "carnets-apothicaire-s3", "OLM", None),
            ("OSHI NO KO — Saison 3", "oshi-no-ko-s3", "Doga Kobo", None),
            ("L'Atelier des Sorciers", "atelier-sorciers", "BUG FILMS", None),
            ("Cyberpunk : Edgerunners 2", "cyberpunk-edgerunners-2", "TRIGGER", None),
            ("JoJo's Bizarre Adventure : Steel Ball Run", "jojo-steel-ball-run", "1re étape · david production", None),
        ],
    },
    {
        "slug": "meilleure-nouveaute",
        "name": "Meilleure Nouveauté",
        "group": CategoryGroup.WORKS,
        "kanji": "新星",
        "description": "La surprise de l'année : une première saison qui a tout changé sur son passage.",
        "weights_internal": [28, 20, 12, 14, 10, 16],
        "weights_external": [17, 26, 18, 14, 10, 15],
        "nominees": [
            ("L'Atelier des Sorciers", "atelier-sorciers", "BUG FILMS", None),
            ("You and I Are Polar Opposites", "polar-opposites", "Lapin Track", None),
            ("Smoking Behind the Supermarket with You", "smoking-supermarket", "Asahi Production", None),
            ("Daemons of the Shadow Realm", "daemons-shadow-realm", "bones film", None),
            ("Sentenced to Be a Hero", "sentenced-to-be-a-hero", "Studio KAI", None),
            ("MARRIAGETOXIN", "marriagetoxin", "bones film", None),
        ],
    },
    {
        "slug": "meilleur-personnage-masculin",
        "name": "Meilleur Personnage Masculin",
        "group": CategoryGroup.CHARACTERS,
        "kanji": "彼氏",
        "description": "Charisme, courage et répliques qui restent. Messieurs, à vous de jouer.",
        "weights_internal": [24, 18, 16, 14, 12, 16],
        "weights_external": [16, 22, 12, 14, 10, 26],
        "nominees": [
            ("Jinshi", "carnets-apothicaire-s3", "Les Carnets de l'apothicaire", "jinshi"),
            ("Yuji Itadori", "jjk-s3", "Jujutsu Kaisen", "yuji"),
            ("Natsuki Subaru", "rezero-s4", "Re:ZERO", "subaru"),
            ("Stark", "frieren-s2", "Frieren", "stark"),
            ("Qifrey", "atelier-sorciers", "L'Atelier des Sorciers", "qifrey"),
            ("Yusuke Tani", "polar-opposites", "You and I Are Polar Opposites", "yusuke"),
        ],
    },
    {
        "slug": "meilleur-personnage-feminin",
        "name": "Meilleur Personnage Féminin",
        "group": CategoryGroup.CHARACTERS,
        "kanji": "彼女",
        "description": "Elles portent l'histoire, cassent les codes et volent la vedette.",
        "weights_internal": [30, 22, 16, 10, 12, 10],
        "weights_external": [24, 20, 12, 12, 18, 14],
        "nominees": [
            ("Frieren", "frieren-s2", "Frieren", "frieren"),
            ("Maomao", "carnets-apothicaire-s3", "Les Carnets de l'apothicaire", "maomao"),
            ("Coco", "atelier-sorciers", "L'Atelier des Sorciers", "coco"),
            ("Emilia", "rezero-s4", "Re:ZERO", "emilia"),
            ("Miyu Suzuki", "polar-opposites", "You and I Are Polar Opposites", "miyu"),
            ("Yamada", "smoking-supermarket", "Smoking Behind the Supermarket with You", "yamada"),
        ],
    },
    {
        "slug": "meilleur-antagoniste",
        "name": "Meilleur Antagoniste",
        "group": CategoryGroup.CHARACTERS,
        "kanji": "悪役",
        "description": "Impossible de les aimer. Impossible de les oublier.",
        "weights_internal": [26, 18, 14, 16, 10, 16],
        "weights_external": [28, 20, 12, 14, 8, 18],
        "nominees": [
            ("Ryomen Sukuna", "jjk-s3", "Jujutsu Kaisen", "sukuna"),
            ("Yhwach", "bleach-tybw-calamity", "BLEACH", "yhwach"),
            ("Regulus Corneas", "rezero-s4", "Re:ZERO", "regulus"),
            ("Naoya Zenin", "jjk-s3", "Jujutsu Kaisen", "naoya"),
            ("Iguin", "atelier-sorciers", "L'Atelier des Sorciers", "iguin"),
            ("Dante Zogratis", "black-clover-s2", "Black Clover", "dante"),
        ],
    },
    {
        "slug": "meilleur-chara-design",
        "name": "Meilleur Chara Design",
        "group": CategoryGroup.CHARACTERS,
        "kanji": "デザイン",
        "description": "Un trait, une silhouette, un regard : le personnage qu'on reconnaîtrait entre mille.",
        "weights_internal": [26, 22, 18, 12, 10, 12],
        "weights_external": [22, 18, 16, 18, 14, 12],
        "nominees": [
            ("Coco", "atelier-sorciers", "L'Atelier des Sorciers", "coco"),
            ("Frieren", "frieren-s2", "Frieren", "frieren"),
            ("Maomao", "carnets-apothicaire-s3", "Les Carnets de l'apothicaire", "maomao"),
            ("Gyro Zeppeli", "jojo-steel-ball-run", "JoJo's Bizarre Adventure : Steel Ball Run", "gyro"),
            ("Emilia", "rezero-s4", "Re:ZERO", "emilia"),
            ("Ryomen Sukuna", "jjk-s3", "Jujutsu Kaisen", "sukuna"),
        ],
    },
    {
        "slug": "meilleur-opening",
        "name": "Meilleur Opening",
        "group": CategoryGroup.MOMENTS,
        "kanji": "音楽",
        "description": "Trois minutes pour donner le ton. Le générique qu'on ne saute jamais.",
        "weights_internal": [28, 18, 20, 12, 10, 12],
        "weights_external": [20, 24, 14, 14, 16, 12],
        "nominees": [
            ("lulu.", "frieren-s2", "Mrs. GREEN APPLE · Frieren S2", None),
            ("AIZO", "jjk-s3", "King Gnu · Jujutsu Kaisen S3", None),
            ("Kaze no Anthem", "atelier-sorciers", "Eve feat. suis · L'Atelier des Sorciers", None),
            ("Recollect", "rezero-s4", "Konomi Suzuki feat. Ashnikko · Re:ZERO S4", None),
            ("Kumo wo Nuke Kazeshita e Watashi Dake", "carnets-apothicaire-s3", "Yorushika · Les Carnets de l'apothicaire S3", None),
            ("Megane o Hazushite", "polar-opposites", "noa · You and I Are Polar Opposites", None),
        ],
    },
    {
        "slug": "meilleur-combat",
        "name": "Meilleur Combat",
        "group": CategoryGroup.MOMENTS,
        "kanji": "戦闘",
        "description": "L'animation à son paroxysme. Le genre de scène qu'on rembobine encore et encore.",
        "weights_internal": [26, 20, 16, 14, 12, 12],
        "weights_external": [22, 18, 16, 12, 18, 14],
        "nominees": [
            ("Stark & Genau vs Revolte", "frieren-s2", "Frieren — Saison 2", None),
            ("Yuji Itadori vs Hiromi Higuruma", "jjk-s3", "Jujutsu Kaisen — The Culling Game", None),
            ("Maki Zenin vs Naoya Zenin", "jjk-s3", "Jujutsu Kaisen — The Culling Game", None),
            ("Asta & Yuno vs Lucifero", "black-clover-s2", "Black Clover — Saison 2", None),
            ("Ichigo Kurosaki vs Yhwach", "bleach-tybw-calamity", "BLEACH — The Calamity", None),
            ("Gabimaru & Sagiri face aux Tensen", "hells-paradise-s2", "Hell's Paradise — Saison 2", None),
        ],
    },
]

FIRST_NAMES = [
    "Awa", "Kossi", "Yasmine", "Elom", "Afi", "Kodjo", "Mawuli", "Akouvi", "Sena", "Kofi",
    "Ama", "Yao", "Délali", "Komlan", "Esi", "Koami", "Mawuena", "Akosua", "Sédjro", "Nadia",
    "Abla", "Kévin", "Mireille", "Jean-Marc", "Fatou", "Ibrahim", "Mariam", "Sophie", "David", "Grâce",
    "Prisca", "Cédric", "Rachid", "Aïcha", "Brice", "Léa", "Samir", "Noémie", "Hervé", "Ornella",
    "Wilfried", "Chantal", "Dodji", "Pascaline", "Étienne", "Rafiatou", "Sylvain", "Mélissa", "Arnaud", "Bénédicte",
    "Farid", "Josué", "Lauriane", "Ismaël", "Adjoa", "Térence", "Nawal", "Gildas", "Rebecca", "Ousmane",
    "Sonia", "Thierry", "Viviane", "Zakari", "Estelle", "Fabrice", "Hélène", "Idriss", "Joëlle", "Landry",
    "Murielle", "Souleymane", "Chloé", "Emmanuel", "Rokhaya", "Bastien", "Nour", "Cynthia", "Marius", "Salimata",
]
LAST_NAMES = [
    "Diop", "Mensah", "Adjo", "Tettey", "Kponou", "Amevor", "Agbeko", "Dossou", "Lawson", "Akakpo",
    "Gbodjo", "Sodji", "Atchou", "Kpodar", "Bakari", "Traoré", "Koffi", "Zinsou", "Ahouandjinou", "Gbaguidi",
    "Houngbédji", "Adjovi", "Assogba", "Sagna", "Ndiaye", "Sow", "Diallo", "Camara", "Tchalla", "Bodjona",
    "Amoussou", "Tossou", "Dagba", "Kouassi", "Yao", "Dossou-Yovo", "Aholou", "Guede", "Sossou", "Hounkpatin",
]

QUICK_ACCOUNTS = [
    ("Awa Diop", "awa.diop@demo.otaku.esgis", False),
    ("Kossi Mensah", "kossi.mensah@demo.otaku.esgis", False),
    ("Yasmine Adjo", "yasmine.adjo@demo.otaku.esgis", True),
    ("Elom Tettey", "elom.tettey@demo.otaku.esgis", False),
]
TOTAL_VOTERS = 84
INTERNAL_COUNT = 38
BURST_INDICES = {62, 63, 64, 65, 66}


class Command(BaseCommand):
    help = "Crée l'édition 2026, les catégories, les nominés, les comptes de démo et des votes réalistes."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true", help="Efface les données de l'édition et les votants de démo.")
        parser.add_argument(
            "--catalog-only",
            action="store_true",
            help="Crée uniquement l'édition, les animes, catégories et nominés (sans comptes ni votes de démo).",
        )

    def handle(self, *args, **options):
        catalog_only = options["catalog_only"]
        if options["reset"]:
            self.stdout.write(self.style.WARNING("Réinitialisation des données de l'édition…"))
            with transaction.atomic():
                Vote.objects.all().delete()
                AuditLog.objects.all().delete()
                Nominee.objects.all().delete()
                Category.objects.all().delete()
                Anime.objects.all().delete()
                ClubInvite.objects.all().delete()
                if not catalog_only:
                    User.objects.filter(role=User.Role.VOTER).delete()

        with transaction.atomic():
            self._seed(catalog_only=catalog_only)

    # ------------------------------------------------------------------
    def _copy_asset(self, src: Path, rel_dest: str) -> str:
        dest = Path(settings.MEDIA_ROOT) / rel_dest
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists() or dest.stat().st_size != src.stat().st_size:
            shutil.copyfile(src, dest)
        return rel_dest

    def _seed(self, catalog_only=False):
        if catalog_only:
            self.stdout.write(self.style.MIGRATE_HEADING("Otaku Awards 2026 — préparation du catalogue"))
        else:
            self.stdout.write(self.style.MIGRATE_HEADING("Otaku Awards 2026 — préparation de la démo"))

        # 1. Accounts -----------------------------------------------------
        superadmin = None
        admin = None
        if not catalog_only:
            superadmin, created = User.objects.get_or_create(
                email=SUPER_EMAIL,
                defaults={"display_name": "Afi Mensah", "role": User.Role.SUPER_ADMIN},
            )
            superadmin.display_name = superadmin.display_name or "Afi Mensah"
            superadmin.role = User.Role.SUPER_ADMIN
            superadmin.is_blocked = False
            superadmin.is_active = True
            superadmin.set_password(PASSWORD)
            superadmin.save()

            admin, _ = User.objects.get_or_create(
                email=ADMIN_EMAIL,
                defaults={"display_name": "Kodjo Amevor", "role": User.Role.ADMIN},
            )
            admin.display_name = admin.display_name or "Kodjo Amevor"
            admin.role = User.Role.ADMIN
            admin.is_blocked = False
            admin.is_active = True
            admin.set_password(PASSWORD)
            admin.save()
            ensure_organizer_group(admin)

        # 2. Edition & club link -----------------------------------------
        tz = ZoneInfo(settings.TIME_ZONE)
        opens_at = datetime(2026, 12, 19, 9, 0, tzinfo=tz)
        closes_at = datetime(2026, 12, 31, 23, 59, tzinfo=tz)
        edition = Edition.load()
        edition.title = "Anime Awards 2026"
        edition.year = 2026
        edition.club_name = "Club Otaku ESGIS"
        edition.tagline = "Une année de frissons. Une seule soirée pour trancher."
        edition.opens_at = opens_at
        edition.closes_at = closes_at
        if not Vote.objects.exists():
            edition.results_published = False
            edition.results_published_at = None
        edition.updated_by = superadmin
        edition.save()

        if not ClubInvite.objects.filter(is_active=True).exists():
            if catalog_only:
                ClubInvite.objects.create(
                    label="Lien officiel du club — Édition 2026",
                    is_active=True,
                    created_by=superadmin,
                )
            else:
                ClubInvite.objects.update_or_create(
                    code=CLUB_CODE,
                    defaults={"label": "Lien officiel du club — Édition 2026", "is_active": True, "created_by": superadmin},
                )

        site_domain = (os.environ.get("SITE_DOMAIN") or "localhost:8000").strip() or "localhost:8000"
        Site.objects.update_or_create(pk=1, defaults={"domain": site_domain, "name": "Otaku Awards 2026"})

        # 3. Anime library ------------------------------------------------
        anime_by_slug = {}
        for data in ANIMES:
            src = SEED_DIR / "animes" / f"{data['slug']}.jpg"
            if not src.exists():
                self.stderr.write(self.style.ERROR(f"Asset manquant : {src}"))
                continue
            rel_cover = self._copy_asset(src, f"animes/{data['slug']}.jpg")
            anime, _ = Anime.objects.update_or_create(
                slug=data["slug"],
                defaults={
                    "title": data["title"],
                    "original_title": data["original_title"],
                    "year": data["year"],
                    "studio": data["studio"],
                    "genres": data["genres"],
                    "synopsis": data["synopsis"],
                    "cover": rel_cover,
                },
            )
            anime_by_slug[data["slug"]] = anime

        # 4. Categories & nominees ----------------------------------------
        nominee_by_key = {}
        for position, cat_data in enumerate(CATEGORIES, start=1):
            category, _ = Category.objects.update_or_create(
                slug=cat_data["slug"],
                defaults={
                    "name": cat_data["name"],
                    "group": cat_data["group"],
                    "description": cat_data["description"],
                    "kanji": cat_data["kanji"],
                    "order": position,
                    "is_active": True,
                },
            )
            for n_position, (name, anime_slug, subtitle, char_key) in enumerate(cat_data["nominees"], start=1):
                anime = anime_by_slug.get(anime_slug) if anime_slug else None
                if char_key:
                    src = SEED_DIR / "characters" / f"{char_key}.webp"
                    image_name = self._copy_asset(src, f"nominees/seed/{char_key}.webp")
                elif anime is not None:
                    image_name = anime.cover.name
                else:
                    image_name = ""
                nominee, _ = Nominee.objects.update_or_create(
                    category=category,
                    name=name,
                    defaults={
                        "anime": anime,
                        "subtitle": subtitle,
                        "image": image_name,
                        "order": n_position,
                    },
                )
                nominee_by_key[(cat_data["slug"], n_position - 1)] = nominee

        self.stdout.write(
            f"  • {Category.objects.count()} catégories, {Nominee.objects.count()} nominés, {Anime.objects.count()} animes"
        )

        if catalog_only:
            invite = ClubInvite.active()
            self.stdout.write("")
            self.stdout.write(self.style.SUCCESS("Catalogue prêt !"))
            self.stdout.write(f"  Édition : {edition.title} ({edition.opens_at:%d/%m/%Y %H:%M} → {edition.closes_at:%d/%m/%Y %H:%M})")
            if invite:
                self.stdout.write(f"  Lien club : /rejoindre/{invite.code}/")
            self.stdout.write("  Compte organisateur : python manage.py createsuperuser")
            self.stdout.write("  Aucun compte ni vote de démonstration n'a été créé.")
            return

        # 5. Demo voters ---------------------------------------------------
        voters = self._seed_voters(edition, tz)

        # 6. Ranking ballots ------------------------------------------------
        votes_created = 0
        if not Vote.objects.exists():
            votes_created = self._seed_votes(voters, nominee_by_key, opens_at, closes_at, tz)
            self.stdout.write(
                f"  • {votes_created} classements générés pour "
                f"{Vote.objects.values('voter').distinct().count()} votants"
            )
        else:
            self.stdout.write("  • Des classements existent déjà : génération ignorée (utilise --reset pour repartir de zéro).")

        # 7. Journal -------------------------------------------------------
        if not AuditLog.objects.exists():
            AuditLog.objects.bulk_create(
                [
                    AuditLog(
                        actor=superadmin,
                        action="Programmation du vote",
                        target_label="19/12/2026 09:00 → 31/12/2026 23:59",
                        created_at=datetime(2026, 12, 18, 17, 30, tzinfo=tz),
                    ),
                    AuditLog(
                        actor=superadmin,
                        action="Lien club généré",
                        target_label="Lien officiel du club — Édition 2026",
                        created_at=datetime(2026, 12, 18, 17, 35, tzinfo=tz),
                    ),
                    AuditLog(
                        actor=admin,
                        action="Nominés ajoutés",
                        target_label="Meilleur Anime · 8 nominés",
                        created_at=datetime(2026, 12, 19, 8, 10, tzinfo=tz),
                    ),
                    AuditLog(
                        actor=superadmin,
                        action="Connexion aux coulisses",
                        target_label="Afi Mensah",
                        created_at=datetime(2026, 12, 22, 21, 40, tzinfo=tz),
                    ),
                    AuditLog(
                        actor=admin,
                        action="Connexion aux coulisses",
                        target_label="Kodjo Amevor",
                        created_at=datetime(2026, 12, 23, 8, 45, tzinfo=tz),
                    ),
                ]
            )

        # 8. Summary -------------------------------------------------------
        state = edition.state()
        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("Démo prête !"))
        self.stdout.write(f"  État du vote : {state.label}")
        self.stdout.write(f"  Super admin  : {SUPER_EMAIL} / {PASSWORD}")
        self.stdout.write(f"  Admin        : {ADMIN_EMAIL} / {PASSWORD}")
        self.stdout.write(f"  Lien club    : /rejoindre/{CLUB_CODE}/")
        self.stdout.write("  Votants démo : /connexion/google-demo/ (choisis un compte en un clic)")
        self.stdout.write("  Lancement    : python manage.py runserver")

    # ------------------------------------------------------------------
    def _seed_voters(self, edition, tz):
        now = timezone.now()
        opens_local = edition.opens_at.astimezone(tz)
        vote_end = min(now - timedelta(minutes=4), edition.closes_at - timedelta(minutes=15))
        reg_start = datetime(2026, 12, 15, 9, 0, tzinfo=tz)
        reg_end = max(reg_start + timedelta(hours=12), min(vote_end - timedelta(minutes=30), datetime(2026, 12, 23, 10, 0, tzinfo=tz)))
        rng = random.Random(20261223)

        # Build a deterministic list of unique identities.
        identities = []
        used_emails = set()
        for name, email, is_internal in QUICK_ACCOUNTS:
            identities.append((name, email, is_internal))
            used_emails.add(email)
        cursor = 0
        last_cursor = -1
        while len(identities) < TOTAL_VOTERS:
            first = FIRST_NAMES[cursor % len(FIRST_NAMES)]
            last_shift = (cursor // len(FIRST_NAMES)) + 2 * (cursor // len(LAST_NAMES))
            last = LAST_NAMES[(cursor * 7 + last_shift + cursor // len(FIRST_NAMES)) % len(LAST_NAMES)]
            slug = f"{slugify(first)}.{slugify(last)}"
            email = f"{slug}@demo.otaku.esgis"
            if email not in used_emails:
                is_internal = len(identities) < INTERNAL_COUNT
                identities.append((f"{first} {last}", email, is_internal))
                used_emails.add(email)
                last_cursor = cursor
            cursor += 1
            if cursor > 5000:
                raise RuntimeError("Impossible de générer assez d'identités uniques")

        voters = []
        for index, (name, email, is_internal) in enumerate(identities):
            if index < len(QUICK_ACCOUNTS):
                created_at = datetime(2026, 12, 16 + (index % 3), 10 + index, 15, tzinfo=tz)
            elif index in BURST_INDICES:
                created_at = datetime(2026, 12, 21, 20, 12 + (index % 5) * 7, tzinfo=tz)
            else:
                span_seconds = max(1, int((reg_end - reg_start).total_seconds()))
                created_at = reg_start + timedelta(seconds=rng.randint(0, span_seconds))

            user, _ = User.objects.update_or_create(
                email=email,
                defaults={
                    "display_name": name,
                    "role": User.Role.VOTER,
                    "is_internal": is_internal,
                    "is_blocked": False,
                    "is_active": True,
                    "avatar_url": "",
                    "created_at": created_at,
                },
            )
            if user.has_usable_password():
                user.set_unusable_password()
                user.save(update_fields=["password"])
            voters.append(user)
        self.stdout.write(
            f"  • {len(voters)} comptes votants ({sum(1 for v in voters if v.is_internal)} internes / "
            f"{sum(1 for v in voters if not v.is_internal)} externes)"
        )
        return voters

    # ------------------------------------------------------------------
    def _seed_votes(self, voters, nominee_by_key, opens_at, closes_at, tz):
        now = timezone.now()
        rng = random.Random(6026)
        vote_start = opens_at + timedelta(minutes=12)
        vote_end = min(now - timedelta(minutes=2), closes_at - timedelta(minutes=5))
        if vote_end <= vote_start:
            vote_end = vote_start + timedelta(hours=2)

        burst_start = datetime(2026, 12, 21, 21, 0, tzinfo=tz)
        if not (vote_start + timedelta(hours=3) < burst_start and burst_start + timedelta(hours=1) < vote_end):
            midpoint = vote_start + (vote_end - vote_start) / 2
            burst_start = midpoint.replace(minute=0, second=0, microsecond=0)

        cat_slugs = [c["slug"] for c in CATEGORIES]
        weights = {}
        nominees_by_slug = {}
        for cat in CATEGORIES:
            slug = cat["slug"]
            cat_nominees = [nominee_by_key[(slug, pos)] for pos in range(len(cat["nominees"]))]
            # Drop any nominee whose asset/seed entry was missing, keeping the order.
            cat_nominees = [nominee for nominee in cat_nominees if nominee is not None]
            nominees_by_slug[slug] = cat_nominees
            weights[slug] = (cat["weights_internal"], cat["weights_external"])

        votes = []
        for index, voter in enumerate(voters):
            is_burst = index in BURST_INDICES
            if is_burst:
                participation = 0.95
            elif index < 4:
                participation = 0.9
            else:
                participation = 0.82 + (index % 7) * 0.02

            for cat_slug in cat_slugs:
                if rng.random() > participation:
                    continue
                cat_nominees = nominees_by_slug[cat_slug]
                n = len(cat_nominees)
                if n < 5:
                    continue
                w_int, w_ext = weights[cat_slug]
                w_int = list(w_int)[:n]
                w_ext = list(w_ext)[:n]
                if len(w_int) < n:
                    w_int += [1] * (n - len(w_int))
                if len(w_ext) < n:
                    w_ext += [1] * (n - len(w_ext))
                category_weights = w_int if voter.is_internal else w_ext

                minimum = min(5, n)
                # Most voters rank a top 5 to top 8; some go all the way.
                if rng.random() < 0.2:
                    ranking_length = n
                else:
                    ranking_length = rng.randint(minimum, min(n, minimum + 4))

                # Weighted sampling without replacement, keeping preference order.
                remaining = list(range(n))
                remaining_weights = list(category_weights)
                ranking = []
                for _ in range(ranking_length):
                    picked = rng.choices(range(len(remaining)), weights=remaining_weights, k=1)[0]
                    ranking.append(cat_nominees[remaining[picked]].id)
                    remaining.pop(picked)
                    remaining_weights.pop(picked)

                if is_burst:
                    cast_at = burst_start + timedelta(seconds=rng.randint(40, 3500))
                else:
                    earliest = max(vote_start, voter.created_at + timedelta(minutes=8))
                    if earliest >= vote_end:
                        earliest = vote_end - timedelta(minutes=20)
                    # Keep today's ballots spread over the day, not in the future.
                    cast_at = earliest + timedelta(seconds=rng.uniform(0, (vote_end - earliest).total_seconds()))

                votes.append(
                    Vote(
                        voter=voter,
                        category_id=cat_nominees[0].category_id,
                        ranking=ranking,
                        created_at=cast_at,
                    )
                )

        Vote.objects.bulk_create(votes, batch_size=400, ignore_conflicts=True)
        Vote.objects.update(updated_at=F("created_at"))
        return len(votes)

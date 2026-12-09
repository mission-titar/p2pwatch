---
description: "Les réglages courants d'un nœud en route : cataloguer sans télécharger, changer un port, brancher la supervision."
---

# Régler le nœud

Les réglages que vous êtes le plus susceptible de vouloir changer une fois le nœud en route : ne
rien télécharger, déplacer un port, brancher votre supervision.

## Cataloguer sans télécharger

Avec le `crawler.yml` livré, un nœud télécharge les candidats qu'il identifie avec certitude (sans section `download:`, il ne fait que cataloguer). Pour seulement
cataloguer et être notifié, sans qu'aucun fichier n'atterrisse sur votre disque :

1. Dans `crawler.yml`, passez `download.enabled` de `true` à `false`.
2. Relancez depuis votre dossier de travail :

   ```bash
   docker compose up -d
   ```

Rien d'autre ne change. Les mêmes conteneurs démarrent, le catalogue web est servi pareil et les
notifications partent toujours. Seul le job de téléchargement n'est pas câblé, donc
`ed2k/downloads/incoming` reste vide.

C'est un simple réglage, pas une autre façon de monter le nœud : il n'y a aucun profil compose à
ajouter ni à retirer.

## Changer un port

Les ports ne sont pas des variables : ils sont écrits en clair dans les sections `ports:` des
fichiers compose. Le `8080`, le catalogue, est dans `compose.yml`. Le `4711`, l'interface d'aMule,
est dans `ed2k/direct.compose.yml`, avec les ports eD2k et Kad, ou dans `ed2k/vpn.compose.yml` si
vous êtes derrière un VPN (il y est publié par le service `ed2k-gluetun`).

Ne changez que **le nombre de gauche**, celui côté hôte : `"8090:8080"` publie le catalogue sur
8090. Dans le conteneur, les ports sont figés.

Si un port est déjà pris au lancement, voyez
[« Le port est déjà pris »](troubleshooting-start.md#le-port-est-déjà-pris).

## Derrière un reverse proxy

Si vous mettez un proxy devant le port 8080, réglez `webui.amule_url` dans `crawler.yml` sur
l'adresse à laquelle **le navigateur** peut joindre l'interface d'aMule. Cette clé n'est que la
cible du lien « aMule » de la navigation, et c'est le navigateur, pas le conteneur, qui la résout :
sa valeur par défaut, `http://localhost:4711`, ne veut rien dire pour un visiteur distant.

L'exemple de configuration complet est dans
[Faire tourner un nœud](operate.md#exposition-derrière-un-reverse-proxy).

## Métriques Prometheus

Le catalogue web sert les métriques du nœud à Prometheus sur la route `/metrics`, sur le même port
8080 que ses pages, au format texte 0.0.4. Aucun réglage ne l'active ni ne la coupe : elle est
servie dès que le catalogue l'est. **Ni Prometheus ni Grafana ne sont livrés avec la pile** : si
vous voulez des tableaux de bord, faites pointer votre propre Prometheus sur le nœud.

Exemple de `scrape_config` pour votre propre `prometheus.yml` :

```yaml
scrape_configs:
  - job_name: 'p2pwatch'
    static_configs:
      - targets: ['node.example.lan:8080']   # l'hôte qui publie le 8080 du catalogue
```

Si vous avez remappé le 8080 ([Changer un port](#changer-un-port)), visez le port de l'hôte. Si le
catalogue web tombe, le crawl continue mais `/metrics` ne répond plus : Prometheus marque alors la
cible hors ligne (sa série `up` à 0).

`/metrics` n'a **aucune authentification**, comme le reste du 8080. Derrière un reverse proxy, elle
est joignable partout où le catalogue l'est, sauf si le proxy la filtre : gardez-la hors de
l'Internet ouvert.

## Le seuil de l'alerte reappeared

`download.reappeared_after_seconds` (`43200` par défaut, soit 12 h) règle l'alerte `reappeared`
([Historique des sources](operate.md#historique-des-sources)) : une source utile ne la déclenche que
si le nœud n'a rien appris de ce qu'elle détient pendant plus de ce nombre de secondes. Plus court, une source qui revient chaque soir alerte plus souvent ; plus long, seules les
longues absences alertent.

La clé accepte tout nombre positif, décimales comprises, mais une valeur sous l'heure (`3600`) a
peu de sens : aMule ne réinterroge une source en attente que toutes les 15 minutes, et une source
peut quitter sa liste puis y revenir sans s'être absentée. Une valeur nulle, négative, infinie,
`.nan` ou supérieure à 30 jours (`2592000`) est refusée au démarrage, avec un message qui nomme la
clé ([Les bornes des durées](#les-bornes-des-durées)). La valeur est lue au démarrage :
relancez le crawler (`docker compose restart p2pwatch`) après l'avoir changée.

## La fréquence de relevé des sources

`download.sources_interval_seconds` (`300` par défaut, soit 5 minutes) règle tous les combien le
crawler relève les sources de ses téléchargements
([Historique des sources](operate.md#historique-des-sources)). L'intervalle sépare le début d'un
relevé du début du suivant, que le relevé ait abouti ou non : un relevé qui échoue, aMule injoignable
par exemple, est retenté un intervalle entier après son début, et un relevé plus long que
l'intervalle est suivi du suivant dès sa fin.

Chaque relevé ajoute au catalogue une observation par source : à 5 minutes, de l'ordre de 0,13 Go par an
pour une cinquantaine de sources (estimation du 2026-10-13). Plus court, l'historique est plus fin
et les alertes `first_useful` et `reappeared` partent plus tôt, mais le catalogue grossit d'autant
et le crawler interroge amuleapi plus souvent. Plus long, une source restée moins longtemps que
l'intervalle peut passer inaperçue. Si vous le changez, ajustez aussi
[l'écart qui coupe une période](#lécart-qui-coupe-une-période-de-source).

Une valeur nulle, négative, infinie, `.nan` ou supérieure à un jour (`86400`) est refusée au
démarrage, avec un message qui nomme la clé ([Les bornes des durées](#les-bornes-des-durées)). La valeur est lue au démarrage : relancez le crawler
après l'avoir changée.

## L'écart qui coupe une période de source

`webui.source_period_gap_seconds` (`990` par défaut) règle l'affichage de l'historique des sources
dans le catalogue web : deux observations d'une même source plus éloignées que ce nombre de secondes ouvrent
une nouvelle période. 990, c'est 3 x (300 + 30), trois intervalles entre relevés aux réglages par
défaut, chacun avec une marge égale à `download.poll_interval_seconds`, pour qu'une lecture manquée
ne coupe pas une période. Si vous changez
`download.sources_interval_seconds` ou `download.poll_interval_seconds`, gardez-le à
3 x (`sources_interval_seconds` + `poll_interval_seconds`).

Il ne change que l'affichage : le catalogue garde ses observations, et rien n'est réécrit. Un catalogue
fusionné est coupé par l'écart du nœud qui l'affiche : les observations d'un nœud qui relève plus rarement
y apparaissent en périodes d'une seule observation, et augmenter l'écart les réunit. La clé vaut aussi sur un
nœud qui ne télécharge pas, puisqu'il peut afficher un catalogue fusionné.

Une valeur nulle, négative, infinie, `.nan` ou supérieure à un jour (`86400`) est refusée au
démarrage, avec un message qui nomme la clé ([Les bornes des durées](#les-bornes-des-durées)). La valeur est lue au démarrage : relancez le crawler
après l'avoir changée.

## La fréquence de lecture du statut d'aMule

`health.client_status_interval_seconds` (`60` par défaut, soit une minute) règle tous les combien le
crawler lit le statut d'amuled : s'il répond, et si chacun de ses canaux est sur son réseau.
L'intervalle sépare la fin d'une lecture du début de la suivante.

Les alertes de ces lectures se comptent en lectures : amuled injoignable alerte à sa troisième
lecture sans réponse, deux intervalles après la première (2 minutes par défaut), un canal hors de son
réseau à sa sixième, cinq intervalles après (5 minutes). Une durée de moins d'une minute, ou qui ne
tombe pas sur une minute entière, s'écrit en secondes : `amuled unreachable for 4 s` à `2`. Le même
intervalle rythme le regard qui cherche
[une activité sans progrès](#le-délai-de-lalerte-sans-progrès), et le catalogue web tient une
lecture pour à jour pendant deux intervalles. Plus court, une panne d'amuled alerte plus tôt, mais le
crawler interroge amuleapi d'autant plus souvent.

Une valeur nulle, négative, infinie, `.nan` ou supérieure à un jour (`86400`) est refusée au
démarrage, avec un message qui nomme la clé ([Les bornes des durées](#les-bornes-des-durées)). La
valeur est lue au démarrage : relancez le crawler après l'avoir changée.

## Le délai de l'alerte sans progrès

`health.no_progress_alert_after_seconds` (`900` par défaut, soit 15 minutes) règle au bout de combien
de secondes sans progrès les recherches d'un canal, ou les téléchargements d'un client, alertent :
`search stalled on amuled kad for 15 min`.

Le délai doit valoir au moins deux fois l'attente la plus longue du backoff des recherches,
`search.backoff.cap_seconds` x (1 + `search.backoff.jitter_ratio`) : `780` avec le `crawler.yml`
livré (2 x 300 x 1,3). En dessous, un canal dont le réseau refuse deux recherches de suite
attendrait entre elles plus longtemps que le délai, et alerterait sans panne : le crawler refuse
alors de démarrer, en nommant la clé. Pour un délai plus court, baissez d'abord
`search.backoff.cap_seconds`. De même, `download.poll_interval_seconds` doit rester sous le tiers du
délai (sous `300` par défaut), pour qu'une itération de téléchargement saine ne passe jamais pour un arrêt.

Une valeur nulle, négative, infinie, `.nan` ou supérieure à un jour (`86400`) est refusée au
démarrage, avec un message qui nomme la clé ([Les bornes des durées](#les-bornes-des-durées)). La
valeur est lue au démarrage : relancez le crawler après l'avoir changée.

## Les bornes des durées

Chaque durée de `crawler.yml` est un nombre de secondes strictement positif et fini, et borné : un
jour pour un délai, 30 jours pour une absence, 25 secondes pour l'arrêt propre (au-delà, le
`stop_grace_period` de 30 secondes de `compose.yml` tue le crawler avant la fin de sa fermeture).
Deux durées sont en plus bornées par une autre clé. Au-delà, le crawler refuse de démarrer, avec un
message qui nomme la clé et sa borne, chaque clé fautive listée d'un coup.

| Clé | Borne |
|---|---|
| `shutdown_deadline_seconds` | 25 secondes (`25`) |
| `search.backoff.base_seconds`, `search.backoff.cap_seconds` | 1 jour (`86400`) |
| `observability.notification_timeout_seconds` | 1 jour (`86400`) |
| `download.poll_interval_seconds` | sous le tiers de `health.no_progress_alert_after_seconds` (`300` par défaut) |
| `download.sources_interval_seconds` | 1 jour (`86400`) |
| `webui.source_period_gap_seconds` | 1 jour (`86400`) |
| `health.client_status_interval_seconds` | 1 jour (`86400`) |
| `health.no_progress_alert_after_seconds` | 1 jour (`86400`), et au moins 2 x `search.backoff.cap_seconds` x (1 + `search.backoff.jitter_ratio`) |
| `download.lost_after_seconds` | 30 jours (`2592000`) |
| `download.reappeared_after_seconds` | 30 jours (`2592000`) |

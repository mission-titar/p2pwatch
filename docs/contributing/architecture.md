---
description: "Vue d'ensemble du crawler : sous-systèmes, interactions et cycles de vie à l'exécution."
---

# Architecture et comportement : p2pwatch

> Une vue d'ensemble lisible du système : sous-systèmes, interactions et cycles de vie à l'exécution.
> Pour la **conception détaillée**, voir `agents/specs/` (la spec du MVP fait autorité) ; pour
> **exploiter** un nœud, voir [Faire tourner un nœud](../operate.md) ; pour l'**état courant et la prochaine étape**, voir
> `agents/handoffs/` (le plus récent). Ce document décrit *comment ça marche*, pas *comment le
> déployer*.

## 1. En une phrase

`p2pwatch` surveille en continu le réseau eMule (eD2k + Kad, via un `amuled` piloté par l'API REST
d'**amuleapi**) pour retrouver les épisodes perdus du doublage français de *Keroro mission Titar*, en
cataloguant au passage chaque métadonnée croisée. **Le catalogue enregistre des fichiers et, là où
un protocole en publie un, l'identifiant pseudonyme de la source qui les partageait ; jamais
l'adresse réseau d'un pair.**

## 2. Vue d'ensemble des sous-systèmes

Un **workspace uv** de sept paquets, plus des dépendances externes.

**Contexte : le nœud et le monde extérieur.** Un nœud est **deux conteneurs**, de deux images. Le
cœur, `p2pwatch`, ne porte que le crawler et sa webui : pas de superviseur, il tourne directement
sous `PUID:PGID`. Le client eMule, `ed2k` (image `p2pwatch-amule`), fait tourner **s6**
(`s6-svscan` est PID 1), qui en supervise deux services, `amuled` et le port-sync ; c'est `amuled`
qui démarre `amuleapi`, et qui l'emporte avec lui en s'arrêtant. Un service qui sort sans que s6
l'ait demandé arrête le conteneur, que Docker relance (§13). Sous la variante VPN, seul `ed2k`
partage le namespace réseau d'`ed2k-gluetun` : le cœur reste hors du tunnel.

```mermaid
flowchart LR
  subgraph core["p2pwatch · PUID:PGID"]
    crawler["crawler + webui"]
  end
  subgraph client["ed2k · s6"]
    amuled["amuled"]
    amuleapi["amuleapi · REST + web UI"]
    sync["port-sync"]
  end
  gluetun["ed2k-gluetun · VPN"]
  net(("eD2k / Kad"))
  prom["Prometheus · operator's own"]
  notif["Mail / Slack / Discord"]
  out[("ed2k/downloads/incoming")]

  crawler -->|"REST · ed2k:4711"| amuleapi
  amuled -->|"starts, one-off EC token"| amuleapi
  amuleapi -->|"EC · 127.0.0.1:4712"| amuled
  sync -->|"REST · 127.0.0.1:4711"| amuleapi
  client -->|"all traffic, vpn variant"| gluetun
  gluetun --> net
  amuled -->|"finished files"| out
  crawler -.->|"free space · statvfs, read-only mount"| out
  prom -->|"scrapes /metrics · 8080"| crawler
  crawler -->|"notifications · apprise URL"| notif
```

Conséquences de cette forme, chacune porteuse ailleurs dans ce document :

- **Le point d'accès est une constante de code** (`ed2k:4711`, nom de client `amuled`), comme le
  bind `0.0.0.0:8080` de la webui. `ed2k` est le service d'aMule dans la variante directe, et un
  alias porté par `ed2k-gluetun` dans la variante VPN : changer de variante ne touche pas
  `crawler.yml`. Celui-ci ne configure que le mot de passe, depuis `${AMULE_API_PASSWORD}` : c'est
  le mot de passe admin d'amuleapi, le même que celui de son interface web. `${AMULE_EC_PASSWORD}`
  ne sert qu'au lien interne amuleapi ↔ amuled, et le cœur ne le voit pas.
- **Redémarrer `amuled`, c'est redémarrer `ed2k`** (`docker compose restart ed2k`) : un service
  qui sort sans que s6 l'ait demandé arrête le conteneur (§13), et le port-sync change les ports
  d'amuled à chaud, sans le redémarrer (§9).
- **Les conteneurs démarrent sans ordre** (pas de `depends_on` entre eux), donc le crawler frappe
  couramment à la porte avant qu'`amuled` n'ait démarré `amuleapi` ; « démon injoignable au
  démarrage » est toléré et absorbé par le backoff.
- **Une requête à amuleapi dure 60 s au plus en tout** : le timeout de httpx (10 s) borne chacune
  de ses phases (la connexion, l'envoi, chaque lecture) et jamais l'ensemble, si bien qu'un serveur
  qui égrène sa réponse octet par octet la garderait ouverte sans fin. Passé 60 s, aMule est
  injoignable, comme pour une connexion refusée.
- **Le PID 1 d'`ed2k` est root** (son one-shot `python -m p2pwatch_amule boot` crée
  l'utilisateur `amule` depuis `PUID`/`PGID` et prend les bind mounts), puis chaque service
  abandonne ses privilèges avec `setpriv`. Le cœur n'a ni point d'entrée ni root : `user:` dans
  `compose.yml` suffit à ce que `data/` reste à l'opérateur. Les deux gardent `no-new-privileges`,
  `pids_limit` et `mem_limit`, sans `read_only:` ni `cap_drop: ALL`.
- **Docker relance le cœur après toute sortie** (`restart: unless-stopped`), donc une config
  invalide se voit comme une boucle `Restarting`. Une sortie propre (le contrôle de redémarrage de
  la webui) ramène le crawler seul, et `amuled` garde ses sessions eD2k et Kad.

Aucun conteneur Prometheus ou Grafana n'est livré avec la pile : la webui sert `/metrics` sur 8080
et un opérateur qui veut des tableaux de bord y pointe son propre Prometheus.

**Composants internes et données partagées** (le crawler écrit, la webui lit) :

```mermaid
flowchart RL
  crawler["Crawler"]
  webui["WebUI · in-process"]
  catalog[("catalog.db")]
  local[("local.db")]

  crawler -->|writes| catalog
  crawler -->|writes| local
  webui -->|"read-only"| catalog
```

| Paquet | Dist | Rôle |
|---|---|---|
| `p2pwatch` | `p2pwatch` | **Crawler** : pilote `amuled` par amuleapi, fait tourner les recherches et le suivi des téléchargements, la persistance, l'observabilité. Contient le sous-paquet webui in-process `p2pwatch.adapters.driving.webui` (visualiseur de catalogue en lecture seule). |
| `p2pwatch_amule` | `p2pwatch-amule` | **Le conteneur d'aMule**, bibliothèque standard seule : son one-shot de démarrage (`python -m p2pwatch_amule boot`), le port-sync (`python -m p2pwatch_amule port-sync`, §9) et le healthcheck (`python -m p2pwatch_amule health`, §13). |
| `pytest_settings` | `pytest-settings` | **Configuration de test partagée**, un seul module et non un hexagone : les réglages de pytest que la suite de chaque paquet applique, chargés par son point d'entrée `pytest11`. Hors de la portée de vulture, comme les tests. Jamais livré dans une image de prod. |
| `vex_checks` | `vex-checks` | **Outillage dev/CI** : garde honnêtes nos affirmations OpenVEX. Jamais livré dans une image de prod. |
| `template_checks` | `template-checks` | **Outillage dev/CI** : vérifie que les templates de la webui ne portent aucune logique (`poe template-check`), et liste les noms qu'ils lisent, que `poe dead-code-check` ne doit pas signaler. Jamais livré dans une image de prod. |
| `coverage_checks` | `coverage-checks` | **Outillage dev/CI** : vérifie que chaque module est couvert par ses propres tests, les fichiers de test qui portent son nom dans le miroir de `src` (lancé par `poe test`). Jamais livré dans une image de prod. |
| `amule_bump` | `amule-bump` | **Outillage CI** : monte l'épingle d'aMule et rédige la PR ([Mettre à jour aMule](amule-bump.md)). Jamais livré dans une image de prod. |

**Frontières strictes** (invariants) : `p2pwatch_amule` et `p2pwatch` ne s'importent jamais l'un
l'autre ; `pytest_settings`, `vex_checks`, `template_checks`, `coverage_checks` et `amule_bump` ne
sont jamais importés par du code livré.

## 3. Deux modes d'exécution, une seule topologie

Le mode découle **de la config** (`crawler.yml`, section `download`), pas d'un flag séparé ni d'un
profil compose. Les deux variantes compose assemblent les mêmes services dans les deux cas.

```mermaid
flowchart TB
  app["Supervision · TaskGroup"]
  app --> s["Search"]
  app --> st["Status"]
  app -->|"if download"| d["Download"]
  app -->|"if download"| so["Sources"]
```

- **Téléchargement** (`download.enabled: true`, le défaut livré) : recherche **plus**
  téléchargement.
- **Catalogue seul** (`download` absent ou `enabled: false`) : **seules les recherches
  tournent**, avec la lecture du statut. Le nœud catalogue et notifie, et ne télécharge rien.

Le port-sync n'est pas un job du crawler : il tourne dans le conteneur `ed2k` (§9), et
`crawler.yml` refuse une section `port_sync:`.

Les recherches, la lecture du statut, le suivi des téléchargements, celui des sources et la
surveillance du thread de la webui sont des jobs (`Job`) : une attente, puis une itération
(`run_once()`), encore. Le `Supervisor` fait tourner chacun dans sa tâche d'un `TaskGroup`. Chaque
job a sa limite de temps (`SupervisedJob`) : la somme des bornes sur le chemin de son itération,
plus 5 minutes de marge pour ce qui croît avec ce que le nœud suit
(`composition/job_time_limits.py`). Une itération encore en cours à sa limite est coupée, écrite en
une ligne, `<job>: past its time limit of <secondes> s`, et compte comme un bug. Une itération qui
lève échoue seule, et les autres jobs continuent. Une erreur attendue (`ExpectedError`, la base de
toute erreur qu'un port piloté déclare : aMule injoignable, une recherche refusée, un mot de passe
refusé) s'écrit en une ligne d'avertissement, `<job>: <erreur>`. Toute autre exception est un bug,
écrit avec sa trace, `bug in <job>`, et l'itération suivante de ce job attend au moins 60 s : le
plus tardif de ces 60 s et de sa propre attente, jamais leur somme. Une attente qui lève arrête
encore le nœud. Chaque job se nomme dans ces lignes : `status reading amuled`,
`download tracking amuled`, `source tracking amuled`, `search 'keroro' amuled kad`,
`webui thread watch`. Les bugs des itérations sont comptés pour chaque job, dont trois d'affilée
ouvrent l'alerte, les autres jobs continuant (§10.3). À l'arrêt demandé, il annule chaque job, sous
le délai d'arrêt armé dès la demande (§13). L'attente vient avant chaque itération, la première
comprise, et chaque job la calcule depuis son propre état : pour une recherche, la fin du backoff de
son client et de son canal, si bien qu'un backoff repris au démarrage retarde aussi la première
(§5) ; pour le statut, ce qui reste de `health.client_status_interval_seconds` depuis la fin de la
lecture précédente, rien avant la première ; pour les téléchargements,
`download.poll_interval_seconds` ou le réveil d'une décision, au premier venu, rien avant la
première itération ; pour les sources, ce qui reste de `download.sources_interval_seconds` depuis le
début de l'itération précédente, rien avant la première ; pour la surveillance de la webui, une
minute, avant la première itération comprise.

## 4. Architecture interne : six hexagones (Clean / Hexagonal)

Le dépôt compte six hexagones : six applications, chacune avec son cœur et ses adaptateurs, qui ne
s'importent jamais l'une l'autre. Les trois outils de contrôle et `amule_bump` ne tournent qu'en
développement et en CI, jamais dans une image.

| Hexagone | Paquet | Ports pilotants | Ce que pilotent ses adaptateurs |
|---|---|---|---|
| `p2pwatch` | `packages/crawler/` | `ValidateConfigUseCase`, `MergeCatalogsUseCase`, `CheckHealthUseCase` pour la ligne de commande, un port par page ou contrôle de la webui, `/metrics` compris, que Prometheus appelle | amuleapi, les deux bases SQLite, les horloges, apprise, le `/health` de sa propre webui |
| `p2pwatch_amule` | `packages/amule/` | `BootContainerUseCase`, `CheckApiHealthUseCase` | `amule.conf`, s6, gluetun, les comptes et répertoires d'amuled, `amuleapi --set-admin-pass-stdin`, le REST d'amuleapi (santé, préférences) |
| `vex_checks` | `packages/vex_checks/` | `CheckImageClaimsUseCase`, `CheckAppliedClaimsUseCase`, `CheckClaimCoverageUseCase` | les VEX, le SBOM Syft, Grype, le SARIF, les règles de code d'ast-grep |
| `template_checks` | `packages/template_checks/` | `CheckLogicFreeUseCase`, `ListTemplateAttributesUseCase` | les gabarits de la webui |
| `coverage_checks` | `packages/coverage_checks/` | `CheckUnitCoverageUseCase` | `.coverage`, l'arbre du paquet et son `pyproject.toml` |
| `amule_bump` | `packages/amule_bump/` | `BumpAmuleUseCase` | l'API GitHub, le Dockerfile, le corps de la pull request, `GITHUB_OUTPUT` |

Chaque hexagone se découpe en quatre **cercles**, lus dans le chemin : `domain/`, `application/`,
`adapters/` et `composition/`, les ports et `adapters/` séparés en `driving/` (ce qui appelle le
cœur : la ligne de commande, la webui) et `driven/` (ce que le cœur appelle : SQLite, amuleapi). Les
ports, les services, les étapes et le cycle de vie sont les couches de tach dans le cercle
`application/`. Un `__main__.py` racine appartient à la composition. Le graphe des imports est un DAG qui pointe vers
le **domaine pur**.

```mermaid
flowchart TB
  comp["composition/ · __main__.py"]
  drivingAdp["adapters/driving/"]
  appl["application/ · cycle de vie, étapes, services"]
  ports["application/ports/ · ABC"]
  dom["domain/ · pure"]
  drivenAdp["adapters/driven/ · I/O"]

  comp --> drivingAdp
  comp --> appl
  comp -->|injecte| drivenAdp
  drivingAdp -->|appelle| ports
  appl -.->|implémente| ports
  drivenAdp -.->|implémente| ports
  ports --> dom
  appl --> dom
```

- Un adaptateur n'importe jamais un autre adaptateur ; un adaptateur pilotant ne dépend que des
  ports pilotants, un adaptateur piloté que des ports pilotés qu'il implémente ou consomme.
- Un callback n'est typé par un `Protocol` que dans un adaptateur, là où l'autre côté n'est pas
  notre code (`subprocess.run`, SQLite qui nous appelle) : ailleurs, notre code est atteint par sa
  classe, une classe abstraite, un bloc `with` ou un `match`, et la règle
  `no-protocol-outside-adapters` de `code-pattern-check` refuse le `Protocol`.
- `application/` range ses ports (`ports/`, un port par fichier, nommé d'après lui), ses
  services (`services/`), ses étapes (`steps/`) et au plus un cycle de vie (`<x>_lifecycle.py`).
  Un cas d'usage est une opération que le cœur offre au dehors, son port pilotant
  (`MergeCatalogsUseCase`) ; un service l'implémente sur des ports pilotés (`MergeCatalogsService`).
  `code-pattern-check` réserve chaque suffixe à son rôle : une classe finit par `UseCase` si et
  seulement si c'est un port pilotant, par `Service` si et seulement si elle est sous `services/`.
  Une étape est un morceau du programme que la composition assemble, qu'aucun port pilotant
  n'expose : une classe, une par module, nommé d'après elle (`steps/node_id_resolver.py` contient
  `NodeIdResolver`). Elle reçoit à sa construction ses dépendances et ce qui vaut pour tout le run
  (le `node_id`), à l'appel ce qui change d'un appel à l'autre (un fichier). Le cycle de vie
  (`CrawlerLifecycle`, `PortSyncLifecycle`) est le programme de son démarrage à son arrêt, que la
  composition lance ; il n'a pas de port. Services et étapes ne
  s'importent pas entre eux, ni le cycle de vie. Ce qui n'appelle aucun port va au domaine.
- Chaque hexagone a son `main`, dans `composition/main.py` : il construit la ligne de commande, lui
  fait lire `argv` (`parse_arguments`), puis construit les seuls objets de la sous-commande choisie,
  par leur classe, une branche par sous-commande ; `__main__.py` lit l'état du processus et appelle
  `main`. La composition n'implémente aucun port pilotant : `main` passe un service à la méthode
  de la ligne de commande nommée d'après sa sous-commande, qui l'appelle par son cas d'usage, et
  lance un cycle de vie (le crawl, le port-sync) par le `run` de sa composition, dans le bloc `with`
  que lui donne la ligne de commande (`exit_status_of_crawl()`). La ligne de commande change ainsi
  l'issue de chaque sous-commande en lignes et en code de sortie. `code-pattern-check` refuse un
  port pilotant importé sous `composition/` ou dans un `__main__.py`.
- Seul un `__main__.py` lit l'état du processus (`argv`, l'environnement, le répertoire courant, le
  logger racine, le répertoire temporaire) et le passe en valeurs ; un adaptateur reçoit de la composition ce qu'il pilote (un
  répertoire, une URL, un exécutable). Aucun test ne patche un module : `monkeypatch` et
  `unittest.mock.patch` sont refusés par `code-pattern-check`.
- Un contrôle rend un rapport, un `<Thing>Report` et ses `problems`, que la ligne de commande
  imprime.
- `tach check` tient ces règles sur `tach.toml`, où chaque module est déclaré avec ses dépendances ;
  les règles ast-grep `*-imports.yml` gardent le cœur sans I/O.

### Le crawler

- **`domain/`** est **pur** : pas d'I/O, pas de `yaml`/DB/réseau/horloge/logging, aucune lecture
  d'env. L'adapter de config résout `${VAR}` dans toute valeur texte de `crawler.yml` **avant**
  que quoi que ce soit n'atteigne le domaine.
- **`application/`** orchestre ses services et ses étapes, asynchrones, en parlant à des **ports**
  (des ABC).
  Ses journaux passent eux aussi par un port, `Logger`, que `StdlibLogger` implémente sous le nom
  que la composition dérive du code qui journalise, celui de son module
  (`p2pwatch.application.steps.search_worker`), que filtre un opérateur.
- **`adapters/`** portent toutes les I/O et héritent des ports qu'ils implémentent.
- **`composition/`** (`CrawlerComposition`) charge la config par l'adapter de config, qui contrôle
  les trois fichiers et en liste chaque problème, puis ouvre chaque ressource du crawler dans un seul
  `async with`, dans son ordre (les signaux du processus, la borne de l'arrêt, `catalog.db`,
  `local.db`, la webui, le client aMule), qui les ferme dans l'ordre inverse ; aucune autre de ses
  fonctions n'ouvre l'une de ces ressources, chaque page de la webui ouvrant ses propres connexions
  en lecture. Trois composeurs construisent ce qu'elle assemble, chaque objet une
  fois, à sa première lecture : celui du processus (`ProcessComposer`) ce qui vit autant que lui,
  ses ressources comprises, celui du crawl (`CrawlComposer`) ce qui vit tant qu'elles sont
  ouvertes, et celui de la requête d'une page de la webui (`ReadingComposer`) ce qui vit autant
  qu'elle, sur les deux connexions en lecture seule qu'elle ouvre et ferme.
  Dans son corps, elle résout le `node_id` une fois les ressources ouvertes, demande au
  premier le second, qui donne le `node_id` à chaque étape qui l'écrit, puis lance
  `CrawlerLifecycle` (`application/crawler_lifecycle.py`), la racine du graphe : sous le chien de
  garde de sa boucle (§13), il annonce le démarrage, réévalue tout le catalogue et notifie ce qu'il
  a fait, puis le `Supervisor` fait tourner les jobs que la composition a construits (§10.3).
- **`composition/main.py`** (`main`) fait lire la sous-commande à la ligne de commande,
  `adapters/driving/cli/`, puis construit les seuls objets de celle-ci : pour `crawl`, la
  `CrawlerComposition`, qu'il lance dans le bloc où la ligne de commande change ses refus en lignes
  et en code de sortie ; pour `validate-config`, `merge` et `health`, le service
  (`ValidateConfigService`, `MergeCatalogsService`, `CheckHealthService`, qui lit le `/health` de
  la webui sur `127.0.0.1` en 2 s au plus), qu'il passe à la ligne de commande, qui l'appelle par
  son cas d'usage et rend son code de sortie ; `python -m p2pwatch` lit l'état du processus et
  appelle `main`.

## 5. Les recherches

C'est le cœur du système et sa raison d'être : **être là 24/7** pour attraper un fichier rare à
l'instant où une source le partage. Un job par *(client, canal, mot-clé)*, `KeywordSearch`, que
la composition énumère, cherche sans fin, tous en même temps
(`application/steps/keyword_search.py`).

```mermaid
flowchart TD
  backoff["Sleep until the backoff ends"]
  search["search(keyword, channel, budget)"]
  record["Record each observation"]
  persist["Persist the backoff<br/>if it changed"]

  backoff --> search --> record --> persist --> backoff
```

Points clés en chemin :

- **Deux canaux** par mot-clé : `ed2k` (multi-serveurs eD2k) et `kad`. Les noms de canaux sont
  opaques pour le cœur, qui ne teste jamais leur valeur.
- **Pas d'intervalle dans le cœur** : un canal cherche aussi souvent que les règles de son réseau
  le permettent, et c'est l'adaptateur qui les applique dans `search()`. Pour aMule : deux départs
  `ed2k` à 60 s d'écart au moins, un seul en vol ; deux départs Kad sur un même mot Kad (le premier
  mot de 3 octets du mot-clé) à 60 s d'écart au moins. Un canal lent ne retient jamais un canal
  rapide. Le client écrit chaque départ dans `latest_search_starts` de `local.db`, par client,
  canal et portée (`''` pour tout le canal `ed2k`, le mot Kad sur Kad) : un client construit à
  nouveau, au démarrage du nœud par exemple, espace ses premiers départs de ceux-là, l'attente
  restante bornée à 60 s par `remaining_wait`.
- **Mots-clés minimaux, depuis la config** : `search.keywords`, obligatoire et sans défaut dans le code
  (`keroro` + `titar` dans le `crawler.yml` livré). `keroro`
  ratisse large ; `titar` est une **sentinelle française** rare et non saturable (voir le handoff de
  simplification de la recherche pour le *pourquoi* : les données réelles ont montré que chercher
  davantage n'aide pas). La génération de mots-clés par cible a été supprimée.
- **Une recherche en backoff dort** jusqu'à la fin de son backoff (celui du client ou celui du
  canal), elle ne boucle jamais à vide. L'attente se mesure sur l'horloge monotone ; `backoff_states` en
  garde le début et le délai, et au démarrage suivant le temps écoulé est borné à `[0, délai]` par
  `remaining_wait`, si bien qu'une horloge reculée pendant l'arrêt n'allonge jamais l'attente. La
  redondance multi-nœuds est entièrement affaire de faire tourner plusieurs nœuds et de fusionner
  leurs catalogues.
- **Le statut n'est pas la liveness** : « le processus est vivant » n'implique pas « on peut
  trouver quelque chose là, maintenant ». `StatusWatcher` lit le statut de chaque client, par
  canal (`connected`, `connectable`), toutes les minutes par défaut, et alerte sur un échec qui
  dure : 2 min pour l'API injoignable, 5 min pour un canal hors de son réseau. La fin de l'alerte
  part après autant de lectures saines d'affilée (§10.1).
- **Résilience** : une recherche refusée ou un client injoignable fait échouer l'itération une fois
  le backoff posé et l'événement émis, et le superviseur le journalise en une ligne (§3).
  `BackoffSaver`, que les recherches partagent, écrit le backoff après chaque recherche qui l'a
  changé, échouée ou annulée comprise ; une `StoreError` à l'écriture est journalisée, et l'écriture
  retentée après la recherche suivante.

### 5.1 Une recherche, de bout en bout

```mermaid
sequenceDiagram
  participant W as SearchWorker
  participant A as amuled
  participant C as catalog.db
  participant E as MatchingEngine
  participant D as Waker

  W->>A: search(keyword, channel, budget)
  A-->>W: SearchAnswer (reported files, skipped results)
  loop each reported file
    W->>C: record_observation(FileObservation)
    W->>C: read_known_filenames(file)
    W->>E: evaluate_file(candidates)
    E-->>W: list[MatchDecision]
    W->>C: record_decisions(changed DatedDecisions), one transaction
    W-)D: wake (if a download tier)
  end
```

- Un résultat devient un `ReportedFile` via `adapters/driven/amule_api/mapping.py` (capture
  exhaustive : l'identité du fichier, une `FileKey` dont le hash MD4 est l'identifiant natif sur le
  réseau `ed2k`, le nom, la taille, le nombre de sources, plus chaque clé non mappée).
  **La durée, le débit et le codec arrivent maintenant avec le résultat**, quand le serveur qui
  répond les annonce : c'est une déclaration du réseau, jamais une mesure locale, et le champ vaut
  `null` sur la plupart des résultats globaux et Kad. Rien n'ouvre jamais le fichier pour en savoir
  plus. Un fichier annoncé sous plusieurs noms arrive **replié** en un seul résultat ; le mapper le
  redéplie en un `ReportedFile` par nom, comme l'EC en produisait un par entrée. Un résultat sans
  hash, sans taille exploitable, sans aucun nom ou qui n'est pas un objet est écarté et compté : la
  `SearchAnswer` porte ce compte jusqu'à `SearchExecuted`, qui l'ajoute à
  `p2pwatch_search_results_skipped`.
- amuleapi ne date pas ses résultats : `Cataloguer` (`application/steps/cataloguer.py`)
  fait de chaque `ReportedFile` un `FileObservation` daté par `wall_clock.now()` juste avant
  l'écriture, l'instant où le crawler a appris l'existence du fichier, et marqué du nœud qui
  l'observe.
- `search()` rend la main quand amuled signale la fin de la recherche, au plus tard 120 s
  (le budget, constante du cœur) après son départ réseau. Attendre est l'affaire de l'adaptateur.
- Dans l'adaptateur, une recherche **Kad** est élargie à chaque sondage à partir du deuxième
  (`POST /search/{id}/more`, le bouton « More » d'aMule) jusqu'à ce que Kad réponde
  `409 kad_more_exhausted`. Au premier sondage, Kad n'a encore interrogé personne : relancer
  gaspillerait l'une de ses 4 relances. Un échec de cet appel n'arrête jamais la recherche : on
  cesse simplement de l'élargir.
- L'observation est écrite (`files`, `observation_variants`, `observations`) **puis** matchée. La décision
  (`target_id`, `rule_name`, `tier`) va dans `match_decisions`. En mode téléchargement, un tier
  `download` *réveille* le suivi des téléchargements pour qu'il réagisse sans attendre son intervalle.
- Une opération que le démon refuse (`400 amuled_rejected`) met ce **canal** en **backoff**
  (base × factor^échecs + jitter), persisté à chaque changement.

## 6. Du fichier à la décision : le moteur de matching

Maintenant que la recherche est « bête » (2 mots-clés), **c'est le matcher qui porte toute la
précision**. C'est un **moteur fixe minimal plus une politique 100 % YAML** (des données contrôlées
au chargement, chaque problème listé, pas de code par cible).

```mermaid
flowchart LR
  yaml["YAML policy"]
  tgt["targets"]
  eng["MatchingEngine"]
  cand["FileCandidate"]
  dec{"decision?"}

  yaml --> eng
  tgt --> eng
  cand --> eng --> dec
  dec -->|download| a1["download"]
  dec -->|notify| a2["alert"]
  dec -->|catalog| a3["catalog"]
  dec -->|None| a4["discard"]
```

- **Deux natures de conditions** : les *identifiants d'épisode* (spécifiques à une cible : numéro de
  segment, couverture du titre) face aux *marqueurs de source* (agnostiques : `teletoon`, `idf1`,
  `vf`). Un marqueur seul n'identifie aucun épisode, donc il ne fait que **rehausser** une
  identification faible (`notify -> download`), il n'en porte jamais une à lui seul.
- **Vetos : ce que le fichier n'est pas.** La section `vetoes:` liste des conditions évaluées sur
  **tous** les noms connus d'un fichier : un seul nom qui déclenche un veto exclut la cible pour
  tout le fichier, à tous les tiers. `foreign_lang` (version étrangère, écritures chinoise,
  japonaise ou coréenne) et `not_episode` (film, générique, extrait) excluent toutes les cibles ;
  `other_episode` (un numéro d'épisode explicite de 1 à 3 chiffres, comme `N°065A`, `#065`, `ep 65`
  ou `S02E14`, qui n'est pas celui de la cible) n'exclut que les autres épisodes. Le nom de la série
  n'annonce pas de numéro : `Titar 2008` ou `keroro 1080p` n'excluent rien. Les règles restent
  positives : elles disent ce que le fichier **est**.
- **Fragments** : `fragments:` nomme des morceaux de regex bruts (le repère d'un numéro d'épisode,
  la garde contre les dates), substitués en `{nom}` dans les conditions `regex` au chargement. Un
  fragment ne peut ni porter le nom d'un champ de cible (`absolute_number`, `title`…) ni en citer un
  autre.
- **Portée des règles** : chaque règle déclare un `scope` obligatoire. `segment` désigne un segment
  (un titre, un numéro lettré), `episode` désigne l'épisode entier (un numéro nu, donc chacun de ses
  segments), `unattributed` ne désigne rien. Un `matcher.yml` sans `scope` est refusé au démarrage.
- **Séparation des formats en trois** : la vidéo obtient les tiers actionnables ; une archive obtient
  `notify` (pour revue) ; tout le reste (mp3, pdf et compagnie) n'obtient que le tier catalogue
  permissif (l'invariant « cataloguer chaque métadonnée »).
- **Décision déterministe** : par cible, la meilleure règle sur tous les noms (le **tier le plus
  haut**, `download > notify > catalog`, puis l'index de règle). Les règles `segment` et `episode`
  donnent une décision par segment désigné ; sans elles, une seule décision `unattributed` (même
  ordre, puis le plus petit `target_id`). L'explication est *retournée* (pour la webui), jamais
  loggée.

## 7. Du téléchargement à la complétion

Actif en mode téléchargement seulement. Une itération de `DownloadCycle`, un job, est un cycle sur
une seule session amuleapi, dans cet ordre : appliquer les actions de l'opérateur aux lignes de
`downloads`, lister les téléchargements du client, suivre leurs états et leurs complétions, mettre
en file les nouveaux candidats, annuler dans aMule ce que l'opérateur a abandonné, demander les
reprises, puis démarrer ce que le client ne liste pas. Un client injoignable met fin au cycle ; un
échec de base n'arrête que son étape. `SourceWatcher`, un autre job sur la même session, relève
toutes les `download.sources_interval_seconds` les sources des téléchargements du crawler (§8.3).

```mermaid
flowchart TD
  dec["Decision<br/>download tier"]
  cand["New candidates"]
  pol["decide_download"]
  add["start · amuled"]
  mon["Monitor"]
  comp["Completion<br/>completed flag"]
  done["state = completed<br/>+ notification"]

  dec --> cand --> pol --> add
  add --> mon --> comp --> done
```

**Les actions de l'opérateur** viennent de la page Node, sur un thread de la webui, qui n'écrit
aucune base : un clic enregistre une `DownloadAction` dans `AsyncioDownloadActionStore`, en mémoire,
qui réveille aussitôt le cycle sur la boucle du crawler, où `DownloadActionApplier` l'applique.

- « Retry », sur une ligne `abandoned`, ou `failed` avec la raison `rejected` ou `lost`, supprime la
  ligne : le même cycle décide de nouveau du fichier.
- « Abandon », sur une ligne `queued` ou `downloading`, la passe à `abandoned`.
- « Resume », sur une ligne `downloading` en attente `stopped` ou `paused`, n'écrit rien : la ligne
  suit ce que le client liste ensuite.

Une action que le cycle ne peut pas appliquer attend le suivant ; un arrêt entre-temps la perd.

Invariants porteurs (à ne pas violer) :

- **Le crawler PROD ne lit jamais les octets téléchargés, et ne touche jamais au répertoire de sortie
  du tout.** La complétion est un **signal positif** du client, jamais un compte d'octets : chez
  aMule, une entrée de la file au statut `completed` (déplacée, en attente de retrait), ou un fichier
  présent dans les fichiers partagés d'`amuled` **et** absent de la file (terminé puis retiré). Une
  entrée encore en file n'est pas complète, même listée dans les partagés : amuled partage aussi les
  téléchargements partiels. Ce n'est jamais une inférence sur le contenu.
- **Rien ne déplace le fichier terminé.** amuled écrit directement dans son propre `IncomingDir`,
  bind-mounté sur `ed2k/downloads/incoming` côté hôte ; le crawler enregistre le changement d'état et
  notifie, rien de plus.
- **Rien n'inspecte le fichier.** Il n'y a pas de sniffing de type, pas d'`ffprobe`, pas d'analyse
  antivirus : depuis la réduction de périmètre du 2026-09-13, juger si un téléchargement terminé est
  réellement l'épisode est une étape manuelle effectuée par l'opérateur sur le répertoire de sortie.
- La décision (`decide_download`) est conservatrice : on saute si `tier != download`, si la cible est
  `complete`, si le hash a déjà été téléchargé (dédup), ou si admettre un fichier qu'amuled ne liste
  pas encore casserait le plancher disque.
  Un épisode déjà `found` **est retéléchargé** quand un *nouveau* hash lui correspond (redondance
  d'archivage délibérée).
- Le plancher disque (`download.min_free_bytes`) est **mesuré, pas comptabilisé** (2026-09-13) : un
  candidat n'est admis que quand `free - outstanding - size >= min_free`, où `free` est un seul appel
  `shutil.disk_usage` sur `download.output_dir` et `outstanding` ce qu'il reste à transférer à la
  file d'amuled, pris dans l'instantané de file déjà présent dans le cycle. Le plancher ne
  s'applique pas à un candidat qu'amuled liste déjà, comme un téléchargement abandonné puis réessayé
  avant son annulation : il est déjà parti, le refuser ne libérerait rien et perdrait son suivi ; ce
  qu'il lui reste est déjà dans `outstanding`. Le cœur monte le répertoire de sortie **en lecture
  seule**, et n'y ouvre aucun fichier : `statvfs` lit des métadonnées de système de fichiers, jamais
  des octets. Le `ed2k/downloads` de l'hôte est monté
  **en entier**, pas comme ses deux sous-répertoires, précisément pour que ce `statvfs` mesure le
  système de fichiers qui se remplit plutôt que la couche inscriptible du conteneur. Le cœur ne
  mesure qu'un répertoire de sortie, celui d'aMule.
  L'espace libre seul serait faux, puisque le système de fichiers ne sait rien des octets encore à
  venir.
- **Un téléchargement que le client ne liste plus est relancé**, d'un `start()` par cycle, tant
  qu'il est `queued` ou `downloading` et jusqu'à ce que le client le liste de nouveau : aMule garde
  ses téléchargements à travers un redémarrage, slskd non. amuled ne refuse jamais un fichier qu'il
  détient encore, donc relancer coûte une requête. Au-delà de `download.lost_after_seconds` (24 h par
  défaut) sans apparaître, la ligne devient `failed` avec la raison `lost`. L'absence se mesure en
  mémoire, sur l'horloge monotone : `DownloadTracker` tient l'échéance de chaque
  téléchargement `queued` ou `downloading`, repoussée à chaque cycle où le client le liste. Chaque
  cycle estampille aussi `latest_seen_at` pour chaque fichier que `downloads()` liste, en file
  **ou** partagé : au démarrage suivant, l'échéance repart de cette date, le temps écoulé borné à
  `[0, lost_after]` par `remaining_wait` (`domain/persisted_wait.py`), si bien qu'une horloge
  reculée pendant l'arrêt n'allonge jamais l'attente au-delà de sa durée. C'est sûr parce
  qu'une entrée reste dans la file d'amuled même avec zéro source : une absence signifie vraiment
  disparu. Le client reste l'autorité : une ligne `failed` qui réapparaît dans sa liste repasse en
  `downloading`, sauf s'il y signale lui-même une erreur (raison `error`), et une ligne qui se
  complète notifie, même `failed`.
- Le plancher ne supprime jamais rien, et `is_tracked()` reste aveugle à l'état : une ligne
  `failed` continue de bloquer la remise en file automatique, donc les fichiers terminés
  s'accumulent toujours sans borne et une nouvelle tentative passe par « Retry », qui supprime la
  ligne.

`DownloadState` est une enum fermée : `queued -> downloading -> completed`, ou `failed`, ou
`abandoned`. `completed` est terminal ; `failed` n'est terminal que jusqu'à ce qu'amuled en décide
autrement ; `abandoned` l'est jusqu'à « Retry » : seule une complétion l'en sort d'elle-même, et
chaque cycle annule dans aMule le fichier abandonné qu'il liste encore.

## 8. Persistance : deux bases, deux rôles

```mermaid
flowchart LR
  subgraph cat["catalog.db · append-only"]
    f["files"]
    ov["observation_variants"]
    o["observations"]
    md["match_decisions"]
    s["sources"]
    sv["source_variants"]
    so["source_observations"]
  end
  subgraph loc["local.db · per node"]
    ni["node_identity"]
    dl["downloads"]
    bs["backoff_states"]
    ls["latest_search_starts"]
  end
```

- **`catalog.db`** (version de schéma 15) : la connaissance accumulée, **append-only**, chaque table
  (triggers `BEFORE UPDATE/DELETE -> ABORT`), pour que N nœuds fusionnent en un seul catalogue
  (`python -m p2pwatch merge`). Les insertions sont **idempotentes** (`ON CONFLICT DO NOTHING`),
  donc sans danger en cas de redémarrage en pleine écriture ; jamais `INSERT OR IGNORE`, qui
  avalerait aussi une violation de `NOT NULL` ou de `CHECK`.
- **`local.db`** (version de schéma 19) : l'état d'exécution du nœud (identité, suivi des
  téléchargements et de leur progression, backoff des recherches, derniers départs de recherche).
  **Jamais fusionnée** : elle appartient à un seul nœud.

La migration `catalog/0005` a supprimé `file_verifications` et `local/0004` a supprimé
`verification_tasks`, en réécrivant en `completed` toute ligne de téléchargement `quarantined`
survivante (cette valeur a quitté `DownloadState`, et la relire lèverait une erreur). `local/0005` a
ajouté `downloads.last_seen_at`, rempli avec `queued_at` pour qu'aucune ligne antérieure à la mise à
niveau ne soit condamnée au premier démarrage. `catalog/0006` a supprimé `sources`,
`source_observations` et `file_observation_ranges`, que plus rien n'écrit ; un catalogue dont
`file_observation_ranges` contient une ligne refuse de migrer, car un jour compacté ne redevient
pas des observations.

`catalog/0007` stocke les observations en variantes plus horodatages : une variante
(`observation_variants`) porte ce qui se répète d'une observation à l'autre (nom, durée, débit,
`raw_meta`, mot-clé, nœud ; la taille reste dans `files`, une seule par fichier, un hash eD2k
nommant un seul contenu), et `observations` ne garde par ligne que l'instant, en
microsecondes, et le nombre de sources. `raw_meta` devient un objet JSON : `codec`, `file_type`
et `complete_source_count` à son premier niveau, le reste sous `unmapped`.
`catalog/0008` identifie un fichier par `(network, native_id)`, avec pour
clé `file_id`, un UUID v5 de ce couple, identique sur tous les nœuds ; `aich_hash` disparaît.
`catalog/0009` est vide depuis la v5 : l'ouverture rend au disque la place que ces réécritures
ont libérée (§8.1).
`catalog/0010` crée l'historique des sources en plages de présence. `catalog/0011` le refait en
observations (§8.3) : il supprime `source_ranges` et `source_variants`, et recrée la seconde avec
`node_id`, vide, à côté de `source_observations`. Aucune version livrée n'avait écrit ces plages.
`catalog/0012` donne à trois colonnes le nom du code (`duration_seconds`, `connectable`,
`session_received_bytes`) : un `RENAME COLUMN` réécrit le schéma, aucune ligne.
`local/0006` efface l'état du cycle de recherche, qui n'existe plus, et la carte des backoffs.
`local/0007` identifie un téléchargement par le même `file_id` que le catalogue, et garde
`(network, native_id)` : `file_id` est à sens unique, et le suivi des téléchargements doit
retrouver le fichier.
`local/0008` ajoute le cycle de vie d'un téléchargement : octets reçus, dernier progrès, raison
d'attente et raison d'échec. `bytes_done` reste `NULL` sur les lignes existantes, dont on ignore
la progression passée, pour que la première lecture n'invente pas un progrès.
`local/0009` renomme la table et la colonne de l'empreinte de la politique, désormais
`reevaluation_state.policy_fingerprint`, sans toucher à sa valeur. `local/0010` renomme la raison
d'attente d'un fichier qu'aMule vérifie ou alloue, désormais `local_processing`. `local/0011`
remplace `scheduler_state` par la table `backoff_states`, `STRICT`, une ligne par client ou canal
en backoff : ses tentatives, le début de son attente en microsecondes et son délai. Les attentes en
cours à la mise à niveau sont perdues, et chaque backoff repart de sa base.
`catalog/0013` renomme `raw_meta` en `raw_metadata`
dans `observation_variants` et `source_variants`, `local/0012` `downloads.last_seen_at` et
`last_progress_at` en `latest_seen_at` et `latest_progress_at` : des `RENAME COLUMN`, comme
`catalog/0012`, qui ne réécrivent aucune ligne. `catalog/0014` renomme `observed_at` en
`observed_at_micros` dans `observations` et `source_observations`, `local/0013`
`backoff_states.started_at` en `started_at_micros` : un instant stocké en entier de microsecondes
porte son unité dans son nom, par des `RENAME COLUMN` eux aussi.
`catalog/0015` reconstruit `match_decisions` pour stocker l'instant d'une décision en
microsecondes, `decided_at_micros`, au lieu du texte ISO-8601 ; chaque ligne garde son `id`, qui
départage deux décisions du même instant. `local/0014` reconstruit `downloads` en table `STRICT`,
ses quatre instants en microsecondes : `queued_at_micros`, `completed_at_micros`,
`latest_seen_at_micros` et `latest_progress_at_micros`. `local/0015` remplace la table clé-valeur
`node_runtime` par `node_identity`, une seule ligne typée : `node_id` et `created_at_micros`. Une
base dont `node_runtime` porte un `node_id` sans son `created_at` refuse de migrer plutôt que de
perdre l'identité du nœud. `reevaluation_state` est reconstruite elle aussi, si bien que chaque table
de `local.db` est désormais `STRICT`. `local/0016` crée `latest_search_starts`, `STRICT` elle aussi :
le dernier départ de recherche de chaque client par canal et portée, en microsecondes.
`local/0017` crée `pending_notifications`, `STRICT` aussi : la boîte d'envoi des notifications, une
ligne par notification et service, dans l'ordre où elles attendent, les champs de la notification en
objet JSON que `kind` nomme. `local/0018` supprime `reevaluation_state` : chaque démarrage réévalue
tout le catalogue, et rien hors de lui ne dit si ses décisions sont à jour. `local/0019` supprime
`pending_notifications` : la boîte d'envoi ne vit plus qu'en mémoire. Chaque table
du catalogue l'est aussi, déclarée ainsi là où
`catalog/0008`, `0010`, `0011` et `0015` la créent, avec un `CHECK` sur chaque quantité (`>= 0`), sur
`tier` et `connectable`, et sur chaque `*_micros`, entre `datetime.min` et `datetime.max` en UTC.

### 8.1 Écrire une migration

À chaque ouverture d'une base, au démarrage du crawler comme pour la destination de `merge`,
le connecteur (`SqliteDatabaseConnector`, dans `adapters/driven/persistence_sqlite/sqlite_database_connector.py`)
applique dans l'ordre chaque script `NNNN_*.sql` de `migrations/catalog/` ou `migrations/local/` dont
le numéro dépasse le `PRAGMA user_version` de la base, puis y inscrit le dernier numéro. Une base plus
récente que le code est refusée. Les règles d'écriture :

- **Le nom.** Un préfixe à quatre chiffres, strictement croissant ; les trous sont permis. Une
  migration ne s'insère jamais sous un numéro déjà livré : une base inscrite plus haut ne la verrait
  pas.
- **Une transaction par ouverture, pas par script.** Le connecteur ouvre la transaction, y exécute
  chaque script, inscrit la dernière version et la valide : un échec, un disque plein compris,
  annule tous les scripts et laisse la base à sa version de départ, dont le démarrage suivant
  retrouve la copie d'avant migration au lieu d'en écrire une seconde. Le script n'écrit donc ni
  `BEGIN`, ni `COMMIT`, ni `ROLLBACK` ; un `COMMIT` égaré lève `MigrationError`, mais a déjà validé
  ce qui le précède.
- **Pas de `CREATE TEMP TABLE`.** Le connecteur change `temp_store` autour des migrations, ce qui
  détruit toute table temporaire.
- **`foreign_keys` reste actif.** `PRAGMA foreign_keys = OFF` est ignoré dans une transaction, sans
  erreur : la recette ci-dessous s'en passe.
- **Remplacer une table**, dans cet ordre :
    1. supprimer les triggers et les index des anciennes tables ;
    2. renommer les anciennes tables ;
    3. créer les nouvelles sous leur nom définitif ;
    4. copier ;
    5. supprimer les anciens enfants avant l'ancien parent ;
    6. recréer les triggers append-only.

    Trois comportements de SQLite dictent cet ordre. Renommer une table réécrit les `REFERENCES` de
    ses enfants vers le nouveau nom : un enfant qui doit désigner la nouvelle table est donc
    reconstruit lui aussi. Un index garde son nom quand sa table est renommée, et entrerait en
    collision avec celui de la nouvelle table. Enfin, chaque enfant d'un parent supprimé doit être
    supprimé aussi, même vide : il garderait un `REFERENCES` vers une table absente, et toute
    insertion échouerait ensuite sur `no such table`.
- **Les grosses réécritures** posent en tête de script `PRAGMA secure_delete = OFF` et
  `PRAGMA cache_size = -262144` (256 Mo). Là où SQLite est compilé avec `SECURE_DELETE`, comme dans
  l'image, le `DROP` d'une grosse table garde tout son contenu dans le journal de l'instruction, en
  mémoire, jusqu'au manque de mémoire ; le cache plus grand accélère une copie limitée par les
  entrées-sorties. Le connecteur ferme sa connexion après la transaction et en ouvre une neuve, qui repart
  des pragmas de la compilation : un script règle ce dont il a besoin et ne remet jamais rien en
  place.
- **Les tris passent par des fichiers temporaires** (`temp_store = FILE`) : un tri en mémoire n'a pas
  de plafond. L'image les met dans `/data` (`SQLITE_TMPDIR`), sur le disque que mesure la
  vérification de place libre.
- **La mémoire des migrations est rendue.** Les fonctions SQL mémoïsées (`content_hash`,
  `fold_raw_meta`) gardent au plus 65 536 entrées. La connexion neuve laisse derrière elle leur
  mémo et le cache de pages de la transaction, puis le connecteur demande à la bibliothèque C de rendre
  au système ce qu'elle garde de libre (`malloc_trim` de la glibc, via `GlibcMemoryReleaser`).
- **Pas de `VACUUM`**, que SQLite refuse dans une transaction. Le connecteur rend la place libérée
  lui-même, après la transaction, sur la connexion neuve : un `VACUUM` puis un
  `PRAGMA wal_checkpoint(TRUNCATE)`, à toute ouverture où les pages libres font au moins le quart
  du fichier, après des migrations comme sans. Une mise à niveau libère au moins ses anciennes
  tables, si bien qu'un arrêt pendant ce compactage le fait reprendre au démarrage suivant ; une
  migration qui ne libère rien (une colonne ajoutée) ne réécrit pas le catalogue, et un catalogue
  ordinaire, qui ne fait que grandir, n'atteint jamais ce quart.
- **La directive `-- migration: copy-before`**, seule et exacte en première ligne, marque un script
  qui supprime ou réécrit des lignes : un `DELETE`, un `UPDATE`, un `DROP TABLE`, un
  `INSERT ... SELECT`, un `INSERT OR REPLACE`, un `REPLACE INTO`, un
  `INSERT ... ON CONFLICT DO UPDATE` ou un `ALTER TABLE ... DROP COLUMN`. Le corps d'un
  `CREATE TRIGGER` ne compte pas : il ne s'exécute pas quand le script crée le trigger. Avant
  d'appliquer des migrations dont une au moins la porte, le connecteur copie la base à côté d'elle
  ([la copie d'avant migration](../operate.md#la-copie-davant-migration)). `test_migration_directives.py`
  analyse chaque script livré avec sqlfluff et exige la directive exactement quand le script contient
  l'une de ces instructions : un script qui l'oublie fait échouer la gate.
- **Toute autre première ligne commençant par `-- migration:`** est refusée au chargement des
  scripts.

### 8.2 Ce qui mérite un `CHECK`

SQLite ne sait pas modifier un `CHECK` : en changer un reconstruit la table (la recette de §8.1). Une
colonne reçoit donc un `CHECK` seulement si les trois conditions tiennent :

1. **Quelque chose en dépend** : une règle, une jointure, une unicité ou une route la lit, et une
   mauvaise valeur la casserait, au lieu de seulement paraître étrange.
2. **La ligne seule l'énonce** : un `CHECK` ne voit aucune autre table.
3. **Elle ne change qu'avec le schéma** (un nouveau réseau, un nouveau rôle), jamais avec la version
   d'un client ni un détail d'adaptateur.

Sinon, le domaine la valide, et lui seul. Le `CHECK` n'est jamais la seule défense : le domaine
valide d'abord, car son erreur nomme la valeur fautive, là où celle du `CHECK` ne nomme que son
expression. Le `CHECK`
arrête les écrivains qui contournent le domaine : `merge`, une migration. Par exemple,
`sources.native_id` en 32 caractères hexadécimaux minuscules sur eD2k en a un (une majuscule ferait
une seconde identité de la même source), mais pas `source_variants.server`, dont le format
dépend d'un réseau que la ligne ne porte pas.

### 8.3 L'historique des sources

Le suivi des sources (`SourceWatcher`), un job à part du suivi des téléchargements, lit à
chaque itération la file du client, puis les sources de chaque téléchargement du crawler qu'elle
liste sans le dire terminé (`SourceClient.sources` : `GET /downloads/{hash}/clients` en pages, puis
un `GET /clients/{ecid}` par source), et les écrit en une transaction par téléchargement. À part,
une erreur en lisant des sources ne saute aucune étape des téléchargements. Sa première itération
part au démarrage, chaque suivante `download.sources_interval_seconds` (300 s par défaut) après le
début de la précédente, que la lecture ait abouti ou non : une itération plus longue que
l'intervalle est suivie de la suivante dès sa fin. `SourceWatcher` tient cet instant en mémoire, sur
l'horloge monotone.

```mermaid
flowchart LR
  s["sources<br/>network, native_id"] --> v["source_variants<br/>file_id, name, software,
  role,<br/>server, connectable,<br/>raw_metadata, node_id"] v -->
  o["source_observations<br/>observed_at_micros, session_received_bytes"]
```

- **`sources`**, l'identité : `source_id` est un UUID v5 de `network:native_id`, comme `file_id`
  mais sous son propre espace de noms. Sur eD2k, `native_id` est le user hash en minuscules ; un
  hash de 32 zéros, celui d'un pair qui ne l'a pas encore envoyé, ne fait pas une identité.
- **`source_variants`**, un jeu de propriétés qu'un nœud a vu sur un fichier, `node_id` compris,
  dédupliqué par `content_hash`, comme `observation_variants`. `source_id` est `NULL` sans user
  hash. `raw_metadata` ne garde que les clés stables que l'adaptateur choisit : une vitesse, un rang
  de file ou un compteur ferait une variante à chaque lecture. Aucune colonne ne porte l'adresse
  d'un pair ; `server` est celle du serveur eD2k où la source est connectée.
- **`source_observations`**, une observation par variante et par lecture, en microsecondes, avec
  `session_received_bytes`, le compteur d'octets qu'aMule tient pour ce client (reçus de lui tous
  fichiers confondus, remis à zéro quand aMule recrée le client). La clé primaire
  `(variant_id, observed_at_micros)` refuse une seconde observation au même instant ; l'écrivain
  l'insère avec `ON CONFLICT DO NOTHING`, jamais `OR IGNORE`, qui avalerait aussi le `CHECK` du
  compteur (§8.2).

Un état qu'aMule traverse de lui-même (`idle`, `connecting`...) prend l'utilité de la dernière
observation de la source sur ce fichier et ce nœud (par `source_id`, ou par nom sans user hash), si
cette observation tombe dans les
`3 x (download.sources_interval_seconds + download.poll_interval_seconds)` qui précèdent la lecture
(le poll n'y est qu'une marge par intervalle) et que son compteur ne dépasse pas celui de la
lecture ; sinon le rôle est `undetermined`. Le délai tolère une lecture manquée.

Toutes ces tables sont append-only, comme le reste du catalogue. `merge` copie `sources` et
`source_variants` comme les autres tables, et `source_observations` comme `observations`, la
variante retrouvée par son `content_hash` : une union, indépendante de l'ordre et rejouable.

La webui ne stocke aucune période : elle les calcule à l'affichage, en SQL, par des fonctions de
fenêtre sur les seules observations de l'intervalle de la page, 7 jours au plus. Une période réunit
les observations consécutives d'une source sur un fichier et un nœud, et se coupe quand la variante
change, quand l'écart entre deux observations passe `webui.source_period_gap_seconds`, ou quand le
compteur baisse. Seule une période `sending` montre des octets reçus : la croissance du compteur
entre sa première et sa dernière observation.

Les alertes `first_useful` et `reappeared` se décident pour chaque lecture utile d'un téléchargement,
une fois sa transaction validée, d'après les observations de la source antérieures au début de
l'itération ([Historique des sources](../operate.md#historique-des-sources)). La dernière
observation de chaque variante avant ce début coûte une recherche sur la clé primaire, quelle que
soit la longueur de l'historique.

## 9. Port-sync High-ID (optionnel)

Derrière un VPN, le port entrant change ; sans High-ID, la connectabilité (et donc la couverture) se
dégrade. Le port-sync appartient au client : c'est un service s6 du conteneur `ed2k`
(`python -m p2pwatch_amule port-sync`, sous l'utilisateur `amule`), et le cœur n'en sait rien.
Toutes les `PORT_SYNC_POLL_SECONDS` (60 s par défaut), il compare le **port forwardé** de gluetun
au port TCP d'amuled, lu par `GET /api/v1/preferences` sur amuleapi (`127.0.0.1:4711`). S'ils
diffèrent, il pose les deux ports à chaud par `PATCH /api/v1/preferences` : amuled les rebinde sans
redémarrer, garde ses transferts et sa session Kad, et enregistre lui-même `amule.conf`.

```mermaid
flowchart LR
  g["gluetun's port<br/>differs"] --> p["PATCH tcp_port + udp_port"]
  p -->|"200"| ok["set live"]
  p -->|"anything else"| n["logged,<br/>next poll"]
```

- **Les deux ports reçoivent la même valeur** (`tcp_port`, `udp_port` pour Kad) : un tunnel ne
  forwarde qu'un port.
- **Un jeton gardé.** Le port-sync se connecte une fois avec `AMULE_API_PASSWORD`, garde le jeton et
  ne se reconnecte qu'une fois sur un `401`, jamais en boucle (amuleapi verrouille un client qui
  rejoue ses `401`).
- **amuleapi pas prêt** (connexion refusée, délai dépassé, `503` avant son premier instantané, `401`
  après la reconnexion) : journalisé, réessayé au prochain sondage. Le premier sondage tourne avant
  qu'amuleapi n'écoute : une attente prévue, journalisée en information, sans trace.
- **Un refus** (`400` : au-delà de 65532, un port déjà pris, le port EC) : journalisé en erreur,
  amuled reste sur son port, le prochain sondage réessaie.
- **Toute autre erreur d'un sondage**, un bug compris (un `401` ou un `404` à la connexion, des
  préférences mal formées) : journalisée avec sa trace, réessayée au prochain sondage. Le port-sync
  ne sort que sur un réglage invalide au démarrage ou la mort du processus, et son `finish` arrête
  alors le conteneur (§13) : en sortir pour une erreur d'un sondage redémarrerait amuled, sans rien
  réparer.
- **Interrupteur.** `PORT_SYNC` reçoit `VPN_PORT_FORWARDING` tel quel ; éteint, le one-shot de
  démarrage pose le fichier `down` du service, et s6 ne le lance jamais. Allumé, il valide les
  réglages ([Devenir High-ID](../high-id.md)) avant tout, et sort en nommant une valeur invalide.
- **Aucun événement, aucune métrique.** Le port-sync journalise chaque changement et chaque échec,
  rien de plus. Le Low-ID se lit dans le cœur, par la lecture du statut : la jauge
  `p2pwatch_channel_connectable` et le `Connectable` du tableau de bord, sans alerte (§10.2).

*Risque accepté : un High-ID augmente l'exposition, voir [Devenir High-ID](../high-id.md).*

## 10. Observabilité

```mermaid
flowchart LR
  uc["étape<br/>EventDispatcher.dispatch(Event)"]
  desc["plan_observability()<br/>→ ObservabilityPlan"]
  disp["Dispatcher"]
  log["logs"]
  store[("InMemoryNodeMetricStore")]
  prom["webui /metrics"]
  outbox[("AsyncioPendingNotificationStore")]
  sender["NotificationSender"]
  notif["Notifications<br/>apprise URL"]

  uc --> desc --> disp
  disp --> log
  disp -->|NodeMetricWriter| store
  prom -->|"ListNodeMetricsService · NodeMetricReader"| store
  disp -->|PendingNotificationWriter| outbox
  sender -->|"PendingNotificationReader · PendingNotificationWriter"| outbox
  sender -->|best-effort| notif
```

Le **domaine** émet des `Event` purs ; une **politique** pure (`plan_observability`) les route vers des
`ObservabilityPlan` (sévérité de log + `CounterIncrement` et `GaugeSetting` des métriques du
nœud + notification, dont le genre donne l'audience COMMUNITY ou OPERATIONS) ;
l'**adaptateur piloté** `ObservabilityEventDispatcher` (`adapters/driven/observability/`) les
applique. Les étapes l'appellent par leur port piloté `EventDispatcher`, synchrone : leurs tests y
branchent un espion qui garde chaque événement, les textes se vérifiant dans les tests de la
politique, du rendu par apprise et du câblage.
Il n'envoie pas la notification : il la laisse, sans rien attendre, dans la boîte d'envoi, le store
en mémoire `AsyncioPendingNotificationStore`, par son `PendingNotificationWriter`, une entrée par
destination de son audience, sauf celle que son plan saute (`skipped_destination`, la destination
dont l'alerte dit les refus, §10.2). Chaque destination a son job du notifieur (`NotificationSender`,
`notification sending discord community` dans le journal), qui envoie la plus ancienne de celle-ci
à chaque itération, dans `notification_timeout_seconds`, puis la retire, par le
`PendingNotificationReader` et le `PendingNotificationWriter` du même store ; un envoi annulé garde
son entrée. Une destination qui ne répond plus ne retient que les siennes. Une notification à la
communauté y est une valeur typée (`TierRise`, `SourceAlert`,
`CompletedDownload`) : le domaine n'écrit que du texte brut, l'adaptateur `AppriseNotifier` en écrit
le Markdown. Aux opérations, la notification relaie la ligne de log (`RelayedLogLine`). Celle d'une
alerte a deux lignes : ce qui échoue, puis un texte fixe, ce que la panne coûte (`impact: ...`) ou
où chercher sa cause (`cause: ...`) ; le journal les joint par `: `, apprise écrit la seconde sous
la première. Un nom de fichier venu du réseau y est entre accents graves (`code_span`), du code que
Markdown montre tel quel, comme dans les notifications à la communauté. Un événement qui notifie
porte son `node_id`, que sa notification reprend. Une notification déjà décidée part même quand son
itération est coupée : l'évaluateur des fichiers, après l'écriture d'une décision, le suivi des
téléchargements, après celle d'une complétion, le suivi des sources, après celle de ses
observations, et `NodeHealth`, une fois l'état de sa règle changé, la laissent sans rien attendre
entre les deux, si bien qu'aucune coupure de l'itération, par sa limite de temps ou par l'arrêt, ne
tombe entre l'écriture et l'entrée. Leurs limites de temps ne comptent donc aucun envoi. À l'arrêt,
le cycle de vie envoie ce que garde la boîte d'envoi, par un notifieur à lui, toutes les
destinations à la fois (`empty_the_outbox`), dans la borne de l'arrêt, avant de fermer les
ressources. La boîte d'envoi ne vit qu'en mémoire : ce qu'elle garde quand le processus meurt, ou
quand la borne de l'arrêt coupe ses derniers envois, est perdu. Les métriques du nœud sont un état à
nous : le dispatcher les écrit par le `NodeMetricWriter` d'`InMemoryNodeMetricStore`, et la route
`/metrics` de la webui les lit par le cas d'usage `ListNodeMetricsUseCase`, qu'implémente le service
`ListNodeMetricsService`, puis écrit elle-même le format texte 0.0.4 de Prometheus. Le domaine porte le
catalogue des métriques, compteurs `NodeCounter` et jauges `NodeGauge`, chacun avec sa description
et sa classe de labels (`ChannelLabels`, `ClientLabels`, `DecisionLabels`, `SourceAlertLabels`, ou
aucune) : un `CounterIncrement` ne prend qu'un compteur, un `GaugeSetting` qu'une jauge, et des
labels d'une autre classe que celle de la métrique lèvent une erreur à la construction. Chaque
classe écrit ses paires (nom, texte), que le store garde telles quelles pour l'exposition. Rien ne
scrape `/metrics` par défaut : pointez-y votre propre Prometheus si vous voulez des tableaux de
bord.

**Discipline de frontière** : les échecs d'appel au démon, et les envois que refuse une
destination de notification ou qui dépassent `notification_timeout_seconds`, sont **absorbés**
(dégradation), écrits en une ligne ; toute autre exception du notifieur est un bug, écrit avec sa
trace (§10.3) ; un échec dans un composant in-process testé à 100 % (par exemple
`InMemoryNodeMetricStore`) est un bug, pas un transitoire : il fait échouer son itération, écrit
avec sa trace, et l'itération suivante de son job attend au moins 60 s (§3).

### 10.1 La santé du nœud

Le nœud surveille ce qui l'empêcherait de chercher, de télécharger ou de prévenir l'opérateur : ce
dont il dépend sans le contrôler, ses propres jobs, le progrès de ses activités, le thread de sa
webui et sa boucle d'événements. Chaque ligne est un chemin de détection, de la vérification à ce
qui s'ensuit :

| Ce qui est détecté | Par quoi | Après | Fin après | Ce qui s'ensuit |
|---|---|---|---|---|
| amuled ne répond pas | la lecture d'état (`StatusWatcher`) | 3 lectures d'affilée | 3 lectures d'affilée qui répondent | l'alerte `amuled unreachable for 2 min` |
| amuled refuse notre mot de passe | la lecture d'état | 1 lecture | 1 lecture qui répond | l'alerte `amuled refuses the password: check the configuration` |
| un canal hors de son réseau | la lecture d'état | 6 lectures d'affilée | 6 lectures d'affilée sur son réseau | l'alerte `amuled kad: off its network for 5 min` |
| le réseau refuse les recherches d'un canal | chaque recherche (`KeywordSearch`) | 3 recherches d'affilée | 3 recherches d'affilée qu'il accepte | l'alerte `amuled ed2k: the network refuses our searches` |
| le disque des téléchargements sous son plancher | la décision de téléchargement (`DownloadDecider`), à chaque mesure | 1 mesure | 1 mesure à son plancher ou au-dessus | l'alerte `amuled download disk low: under the 10.0 GiB floor` |
| une destination de notification ne prend pas nos envois | le job du notifieur de la destination (`NotificationSender`), à chaque envoi | 3 envois d'affilée | 3 envois d'affilée qu'elle prend | l'alerte `discord community does not take our notifications`, par les autres destinations des opérations |
| un job rencontre un bug | le `Supervisor`, à chaque itération | 3 itérations d'affilée | 3 itérations d'affilée sans bug | l'alerte `search 'keroro' amuled ed2k: a bug at each of its latest 3 iterations` |
| une activité surveillée ne progresse plus | `StallWatch` | 15 minutes sans progrès | son premier progrès | l'alerte `search stalled on amuled kad for 15 min` |
| le thread de la webui terminé | `WebuiThreadWatch`, chaque minute | 1 regard | | le thread relancé, un bug de la surveillance : l'alerte de ses bugs au troisième regard d'affilée qui le trouve terminé |
| la boucle d'événements gelée | `FaulthandlerExitTimer` (§13) | 5 minutes sans un tour de boucle | | la pile de chaque thread sur stderr, la sortie 1, et Docker relance le crawler ; aucune alerte |
| un arrêt que quelque chose retient | `FaulthandlerExitTimer`, armé dès que l'arrêt est décidé (§13) | le délai d'arrêt plus 5 s après la décision | | la pile de chaque thread sur stderr et la sortie 1, que Docker relance quand l'arrêt venait du redémarrage de la webui ; aucune alerte |
| une alerte ouverte, ou une webui qui ne répond plus | le healthcheck de Docker, sur `/health` (§13) | 3 sondes, 30 s d'écart | 1 sonde | `unhealthy` dans `docker compose ps`, rien n'est relancé |

La lecture d'état et `StallWatch` passent toutes les
[`health.client_status_interval_seconds`](../settings.md#la-fréquence-de-lecture-du-statut-damule),
une minute par défaut, et une activité ne progresse plus après
[`health.no_progress_alert_after_seconds`](../settings.md#le-délai-de-lalerte-sans-progrès), 15
minutes par défaut : les durées du tableau et des textes sont celles des réglages par défaut.
Chaque alerte a sa fin, qui dit le retour (`amuled reachable again`).

**Les règles.** Ce dont le nœud dépend sans le contrôler est une dépendance externe
(`ExternalDependency`) : le client aMule, chacun de ses canaux,
son disque des téléchargements, chaque destination de notification. Chaque dépendance a ses règles
(`HealthRule`), chacune avec son nombre d'affilée (`in_a_row`). À chaque vérification, le code
enregistre dans `NodeHealth` si la règle a détecté son cas,
`record(on=..., rule=..., detected=...)`. Détecté `in_a_row` fois d'affilée, la dépendance est en
échec sous cette règle ; non détecté autant de fois d'affilée, elle redevient saine
(`HealthState`). Chaque dépendance démarre saine,
si bien qu'un nœud sain dès son démarrage n'écrit et n'envoie rien de sa santé. Une vérification
qui ne peut rien dire n'enregistre rien : un champ qu'aMule n'a pas donné, une recherche qui n'a pas
atteint le réseau, un envoi qui a rencontré un bug. `NodeHealth` journalise chaque changement
(`client amuled, unreachable: healthy to failing`) et ouvre ou finit l'alerte de la règle. Le
`Supervisor` juge les bugs de chaque job sous une règle du même type, `BUGS`, qui n'est celle
d'aucune dépendance : un bug n'est pas une panne (§10.3).

**Les alertes.** Toute alerte s'ouvre et finit par `NodeHealth` (`open_alert`, `end_alert`), qui
envoie son événement par le dispatcher et garde les ouvertes : en ouvrir une déjà ouverte, ou en
finir une qui ne l'est pas, ne fait rien. Une alerte (`HealthAlert`) est sa propre clé, une valeur
faite des champs de ses deux événements, qui ne portent que ce qui nomme son sujet et les
constantes du run : deux alertes ne sont égales que pour le même sujet. Ses deux événements se
nomment d'après leur sujet et leur règle (`ClientUnreachableAlert`) ou d'après leur seule règle
(`DiskSpaceLowAlert`, `SendsFailedAlert`), celui de la fin suffixé `Ended`. Chaque
règle d'une dépendance porte la sienne, que le type exige : mypy refuse une règle sans alerte comme
une alerte sans fin. `NodeHealth` publie les ouvertes, chacune avec l'instant de son ouverture, dans
`InMemoryOpenAlertStore`, que les threads de la webui lisent sans verrou : la page Node les liste en
leurs deux lignes, et `/health` répond 503 tant qu'une est ouverte, chacune nommée par sa première
ligne (§13). Elles ne survivent pas à un redémarrage : « node online » a pour seconde ligne
`alerts reset`, qui dit de lire comme finies celles d'avant. Une panne envoie plusieurs alertes :
amuled injoignable envoie la sienne, puis une par activité surveillée, qui ne progresse plus.

### 10.2 Les dépendances externes

**amuled et ses canaux.** La lecture d'état lit le statut de chaque client, une fois l'intervalle
passé depuis la fin de la précédente. Une lecture sans réponse détecte `unreachable` ; un champ
qu'aMule n'a pas donné n'enregistre rien, si bien que pendant qu'aMule ne répond pas, les canaux
gardent leur état. Les durées des alertes se déduisent du nombre de lectures : la troisième lecture
sans réponse vient deux intervalles après la première. Un canal en Low-ID n'alerte pas : c'est
l'état par défaut, que montrent le `Connectable` du tableau de bord et la jauge
`p2pwatch_channel_connectable`.

**Le mot de passe.** La lecture d'état enregistre si amuled a refusé notre mot de passe
(`ClientAuthError`) ; une lecture sans réponse n'enregistre rien. L'itération qui a vu le refus lève
toujours cette erreur attendue, écrite par le `Supervisor` à chaque lecture, et le nœud tourne. Le
client tolère un mot de passe refusé à sa connexion, au démarrage du nœud, comme il tolère un
amuled qui n'écoute pas encore. Après une connexion refusée, chaque appel lève `ClientAuthError`
aussitôt, sans joindre amuleapi, jusqu'à la connexion suivante : 1 minute plus tard, puis deux fois
plus tard à chaque refus, 30 minutes au plus. Le limiteur d'amuleapi bloque une IP 300 s après 5
connexions refusées en 60 s, et 30 minutes bornent l'attente d'un mot de passe corrigé.

**Les recherches refusées.** Chaque recherche enregistre sur son canal si le réseau l'a refusée
(`SearchFailedError`). Un client injoignable ou un mot de passe refusé n'enregistre rien, si bien
qu'une panne d'aMule ne guérit pas le canal.

**Le disque des téléchargements.** Une dépendance par client (`download disk amuled`) : à chaque
mesure de l'espace libre, la décision de téléchargement enregistre s'il est sous son plancher, sous
lequel aucun téléchargement ne démarre. Un nœud sans `download:` n'a pas cette dépendance.

**Les destinations de notification.** Chaque URL configurée est une destination
(`NotificationDestination`), nommée par le schéma de son URL et son audience, jamais par l'URL, qui
porte le jeton d'un webhook : `discord community`, `discord community 2` pour une seconde pareille,
sa dépendance `notifier discord community`. Après chaque envoi sans bug, le job du notifieur de la
destination enregistre s'il a échoué : refusé par la destination (`NotificationRefusedError`, une
URL qu'apprise ne sait pas charger comprise, écrite à chaque envoi) ou au-delà de
`notification_timeout_seconds`. Son alerte part par chaque destination des opérations sauf la
sienne, qui ne peut porter ses propres refus : le plan de l'alerte nomme la destination que le
dispatcher saute. La seule destination des opérations en échec n'alerte que le journal.

### 10.3 Les bugs d'un job, la webui relancée

Une propriété du composeur du crawl, `CrawlComposer.jobs`, construit chaque job une fois, chacun
par sa classe, dans l'ordre où le `Supervisor` les démarre : la surveillance de la webui d'abord,
puis les jobs sur le client aMule, puis le job du notifieur de chaque destination. Un bug
n'est pas une panne : c'est notre code qui l'a, jamais une dépendance, et aucune ligne ne dit qu'un
canal a des bugs. Le `Supervisor` juge chaque job sur ses propres itérations, comptées dans sa tâche
sous `BUGS` : une itération qui lève autre chose qu'une erreur attendue, ou qui dépasse sa limite de
temps, a rencontré un bug. Les itérations saines d'un job rapide ne cachent pas ainsi les bugs d'un
lent. L'alerte porte le nom du job dans le journal, qui le distingue des autres : la
configuration refuse un mot-clé listé deux fois, la seule façon pour deux jobs de partager un
nom. Une ouverture ou une fin qui lève est un bug de cette itération, écrit avec sa trace, et rien
d'autre. Aucun objet n'est reconstruit et le crawler ne redémarre jamais de lui-même : les autres
jobs tournent toujours, chaque bug garde sa ligne et sa trace, et l'opérateur redémarre le nœud ou
signale le bug.

La composition connecte le client aMule une fois, au démarrage, et le déconnecte au déroulé de
l'arrêt, une fois chaque job arrêté, avant d'arrêter la webui et de fermer les bases. Les
dépendances des destinations de notification sont construites sur les destinations du notifieur des
jobs ; sans destination configurée, rien n'est laissé à envoyer, et le notifieur n'a pas de job.

La webui n'est pas reconstruite : la composition la sert dès le démarrage sur un thread neuf, par
l'adapter `UvicornWebuiThread` du port `WebuiThread` (`adapters/driven/uvicorn_webui/`), qui garde
le dernier, que l'arrêt du nœud arrête ; un démarrage coupé pendant que le thread se lie arrête ce
thread. Chaque thread ouvre son app par `ProcessComposer.open_app` (l'`AppScope` de l'adapter), qui
n'ouvre aucune connexion : chaque page lit, dans le pool de threads de Starlette, sur deux connexions
qu'elle ouvre par `ProcessComposer.open_reads` (le `WebuiReadsScope` de l'adapter) et ferme avec sa
requête, si bien qu'une page lente ne retient ni `/health`, ni `/metrics`, ni une autre page. Sa
surveillance (`WebuiThreadWatch`, `webui thread watch` dans le journal) regarde chaque minute si le
thread tourne encore : un thread terminé est relancé (le dernier arrêté, un thread neuf et une app
neuve), puis compte comme un bug de la surveillance. Un port
pris ailleurs ne fait pas lever la relance : le thread neuf se termine, relancé chaque minute, et
l'alerte de la surveillance s'ouvre au troisième. Une webui dont le thread vit mais qui ne répond
plus, seul le healthcheck de Docker la voit (§13).

### 10.4 Les activités qui ne progressent plus

Une règle n'attrape que les pannes que quelqu'un a listées ; le nœud surveille aussi le symptôme, le
progrès de chaque activité surveillée (`WatchedActivity`) : le crawl sur chaque canal d'un client
(`WatchedCrawl`) et, sur un nœud qui télécharge, les téléchargements d'un client
(`WatchedDownloads`). Une recherche fait progresser le crawl sur son canal dès qu'un fichier de sa
réponse est enregistré, ou quand sa réponse ne contient aucun résultat, si bien qu'un nœud qui ne
trouve rien n'alerte pas ; une réponse dont chaque résultat est illisible, une dérive du protocole
du client, ne le fait pas progresser. Une itération de téléchargement fait progresser les
téléchargements quand chacune de ses étapes est faite : la liste du client lue, chaque écriture du
suivi passée, l'espace libre mesuré et les candidats écrits, les téléchargements démarrés. Un
candidat sauté pour une cible complète, ou différé faute d'espace, laisse l'itération faite.
`ActivityProgress`, construit une fois par client à côté de ses dépendances, garde le dernier
progrès de chacune sur l'horloge monotone. `StallWatch`, un job par client (`stall watch amuled`),
ouvre l'alerte d'une activité sans progrès depuis le délai, compté depuis son dernier progrès ou
depuis son premier regard, et la finit au premier progrès. La configuration refuse un délai sous
deux fois l'attente la plus longue du backoff (2 x 390 s avec celui livré), si bien qu'un canal
refusé deux fois de suite n'alerte pas, et un intervalle des itérations de téléchargement à partir
du tiers du délai, si bien que des itérations saines n'alertent pas.

## 11. Invariants de conception (récapitulatif)

- **Le catalogue enregistre des fichiers et, là où un protocole en publie un, l'identifiant
  pseudonyme de la source qui les partageait** ; il ne stocke jamais l'adresse réseau d'un pair
  (IP, port, pays), et ne relie jamais des identifiants d'un réseau à l'autre.
- **Le crawler PROD ne lit jamais les octets et ne touche jamais au répertoire de sortie** ; la
  complétion est un signal positif.
- **Frontières de paquets** : `p2pwatch_amule` et `p2pwatch` ne s'importent jamais ;
  `pytest_settings`, `vex_checks`, `template_checks`, `coverage_checks` et `amule_bump` ne sont
  jamais importés par du code livré.
- **Deux modes d'exécution** pilotés par la config (téléchargement / catalogue seul), une seule
  topologie compose par variante.
- **Politique de matching 100 % en YAML** ; le moteur reste fixe et minimal.
- **`domain/` est pur** ; toutes les I/O vivent dans `adapters/` ; le graphe de dépendances est un
  DAG.
- **`catalog.db` est append-only, chaque table, et fusionnable ; `local.db` n'est jamais
  fusionnée.**
- **Discipline de frontière** : absorber les échecs d'I/O externes attendus ; un bug du code
  interne fait échouer son itération seule, écrite avec sa trace.

## 12. Repères dans le code

| Sous-système | Emplacement (sous `packages/crawler/src/p2pwatch/` sauf mention) |
|---|---|
| Câblage | `composition/main.py` (`main`, la sous-commande lue, ses seuls objets construits), `composition/crawler_composition.py` (`CrawlerComposition`), `composition/job_time_limits.py` (`AmuleJobTimeLimits`, la limite de temps de chaque job), `composition/process_composer.py` (`ProcessComposer`, ce qui vit autant que le processus), `composition/crawl_composer.py` (`CrawlComposer`, ce qui vit tant que les ressources du crawl sont ouvertes, chaque job du `Supervisor` compris), `composition/reading_composer.py` (`ReadingComposer`, ce qui vit autant que la requête d'une page de la webui, ses lectures sur ses deux connexions), `composition/locked_cached_property.py` (`LockedCachedProperty`, la propriété des composeurs, construite une fois même lue d'abord par deux threads) |
| Démarrage et supervision | `application/crawler_lifecycle.py` (`CrawlerLifecycle`), `adapters/driven/faulthandler_exit_timer.py` (`FaulthandlerExitTimer`, le chien de garde de sa boucle et le dernier recours de l'arrêt), `application/steps/supervisor.py` (`Supervisor`), `application/steps/job.py` (`Job`, `SupervisedJob`) |
| Ligne de commande | `__main__.py`, `adapters/driving/cli/` (`crawl`, `validate-config`, `merge`, `health` : chaque sous-commande lue, son issue en lignes et en code de sortie) |
| Les jobs | `application/steps/` : `keyword_search.py` (`KeywordSearch`, un job, sur les `SearchWorker` de `search_worker.py`, leur `BackoffRegistry` de `backoff_registry.py` et leur `BackoffSaver` de `backoff_saver.py`), `status_watcher.py` (`StatusWatcher`, un job), `download_cycle.py` (`DownloadCycle`, un job, et ses étapes `download_action_applier.py`, `download_tracker.py`, `download_decider.py`, `download_starter.py`), `source_watcher.py` (`SourceWatcher`, un job), `webui_thread_watch.py` (`WebuiThreadWatch`, un job), `stall_watch.py` (`StallWatch`, un job), `download_labeler.py` (qui nomme un téléchargement dans les notifications des deux) |
| Services | `application/services/` : les pages (`summarize_crawl_service.py`, `describe_*_service.py`, `list_*_service.py`, `run_console_query_service.py`), le contrôle de redémarrage (`request_shutdown_service.py`), ceux d'un téléchargement (`retry_download_service.py`, `abandon_download_service.py`, `resume_download_service.py`), le healthcheck (`check_health_service.py`), `validate_config_service.py`, `merge_catalogs_service.py` ; leurs cas d'usage sous `application/ports/driving/` |
| Config | `adapters/driven/config/` (lit les trois fichiers, résout `${VAR}`, les contrôle par leurs schémas pydantic et construit les objets du domaine), `domain/crawler_config.py` (les objets de `crawler.yml` et ses règles entre valeurs) |
| Recherche (pure) | `domain/search/` (`backoff`, `answer`, `latest_search_start`) |
| Matching | `domain/matching/` (moteur + politique `deploy/matcher.yml`) |
| Frontière amuleapi | `adapters/driven/amule_api/` (client / mapping / erreurs) ; ports `application/ports/driven/search_client.py`, `download_client.py`, `source_client.py` |
| Persistance | `adapters/driven/persistence_sqlite/` (migrations `.sql`, magasins et lecteurs) |
| Observabilité | `domain/observability/`, `application/ports/driven/event_dispatcher.py`, `application/steps/notification_sender.py`, `adapters/driven/asyncio_pending_notification_store.py` (la boîte d'envoi), `adapters/driven/observability/` (`ObservabilityEventDispatcher`, `AppriseNotifier`) |
| Santé | `domain/health/` (dépendances externes, règles, alertes, transitions, alertes ouvertes), `domain/status_reading.py` (les dépendances du client et de ses canaux, leurs règles), `domain/download/disk_space.py` (la dépendance du disque des téléchargements, sa règle), `domain/observability/notification_sends.py` (la dépendance de chaque destination de notification de `notification_destination.py`, leur règle « sends failed », `NotificationRefusedError`), `application/steps/node_health.py` (chaque vérification enregistrée, chaque changement journalisé, chaque alerte ouverte ou finie), `application/steps/activity_progress.py` et `application/steps/stall_watch.py` (le dernier progrès de chaque activité surveillée, son alerte après le délai sans), `application/steps/supervisor.py` (les itérations de chaque job, l'alerte de ses bugs ; `BUGS`, leur règle), `application/steps/webui_thread_watch.py` et `adapters/driven/uvicorn_webui/uvicorn_webui_thread.py` (la webui relancée sur un thread neuf) |
| WebUI | `adapters/driving/webui/` (in-process, ses pages), `adapters/driven/uvicorn_webui/` (`UvicornWebuiThread`, la webui servie sur son dernier thread, relancée sur un thread neuf ; `UvicornServerThread`, un thread qui la sert) |
| Conteneur d'aMule | `packages/amule/src/p2pwatch_amule/` (câblage : `composition/main.py` (`main`, la sous-commande lue, ses seuls objets construits) ; le one-shot : `main` construit le service `application/services/boot_container_service.py`, que la ligne de commande appelle sur les variables qu'elle a lues ; le port-sync : `main` lance la composition `composition/port_sync_composition.py` (`PortSyncComposition`), qui lit ses variables puis assemble `application/port_sync_lifecycle.py`, dans le bloc où la ligne de commande change un refus en ligne et en code de sortie) ; image `packages/amule/Dockerfile`, services s6 sous `packages/amule/docker/services.d/` |
| Déploiement | `deploy/compose.yml` (le cœur et un `include:`), `deploy/ed2k/` (`service`, `direct` et `vpn.compose.yml`) |

## 13. Les healthchecks ; un service mort arrête le conteneur

Le healthcheck d'`ed2k` lance `python -m p2pwatch_amule health`, sain quand
`GET http://127.0.0.1:4711/api/v1/health` répond `200` avec `ec_connected` vrai : quand le crawler
peut piloter aMule. Avant sa connexion EC à amuled, amuleapi n'écoute pas : un refus est l'état
normal du démarrage, que couvre `start_period`.

Celui du cœur lance `python -m p2pwatch health`, sain quand le `/health` de sa webui répond `200`
en 2 s, sous les 3 s de son `timeout` : `503` tant qu'une alerte est ouverte (§10.1), quelle
qu'elle soit, comme la page Node dit la santé du nœud. Une webui qui ne répond plus le fait
échouer aussi, rien d'autre ne la voyant. La webui ne sert qu'une fois
les deux bases ouvertes : le `start_period` de 30 minutes couvre le premier démarrage sur un
catalogue v4, dont la copie et les migrations ont pris 10 minutes sur celui de l'opérateur
(mesuré le 2026-11-04). Un premier succès y met fin, et les sondes y passent toutes les 30 s
(`start_interval`).

**Une boucle gelée arrête le crawler.** Une boucle d'événements qui ne tourne plus est la seule
panne que rien sur elle ne voit, le `Supervisor` et les alertes compris, quand le thread de la
webui répond toujours. `FaulthandlerExitTimer` (`adapters/driven/faulthandler_exit_timer.py`)
règle le minuteur de `faulthandler` à 5 minutes, la marge des limites de temps, et le règle de
nouveau toutes les 10 s par un rappel de la boucle elle-même : une boucle gelée le laisse partir,
et `faulthandler`, depuis un thread à lui, écrit la pile de chaque thread sur stderr, dans le
journal, puis sort en 1 ; `restart: unless-stopped` relance le crawler. Le `CrawlerLifecycle`
l'arme pour son run seul, donc après la copie et les migrations du démarrage, qui tiennent la
boucle des minutes, et le désarme à sa fin, une levée comprise. Sa sortie n'envoie aucune alerte,
le notifieur étant gelé lui aussi : « node online », puis `alerts reset`, suit le redémarrage.

**Un signal est traité à sa réception.** `PosixProcess` (`adapters/driving/process/posix_process.py`)
pose pour tout le run un seul gestionnaire simple de SIGINT et de SIGTERM, que CPython exécute à la
prochaine instruction du thread principal, quoi que tienne la boucle ; une requête SQLite le retarde
jusqu'à son prochain contrôle ou sa fin. Le premier signal écrit sa ligne et demande l'arrêt dans le
gestionnaire même : le dernier recours est armé, puis la demande d'arrêt posée, que l'ouverture des
bases lit aussitôt ; son attente suit au tour suivant de la boucle. Le second écrit `Forced shutdown.` et programme la sortie 1 sur la boucle. Le
gestionnaire ne lève rien, sa ligne perdue quand stderr n'a plus de lecteur : `sqlite3` avale une
exception levée dans un gestionnaire de progression, et une levée à n'importe quelle instruction
couperait une fonction synchrone en pleine écriture.

**Un arrêt retenu sort en 1.** `faulthandler` ne garde qu'un minuteur par processus, et le même
`FaulthandlerExitTimer` en tient le dernier recours de l'arrêt. Dès que l'arrêt est décidé, à sa
demande par un signal ou le redémarrage de la webui (`RequestShutdownService`), ou quand le run finit sur
une erreur, à la sortie du dernier élément de son `async with`, le minuteur est réglé une dernière
fois au délai d'arrêt plus 5 s (`exit_after`) : le premier réglage l'emporte, les battements ne le
repoussent plus, et seule la fin du processus l'annule, celles d'`asyncio` et de l'interpréteur
comprises. Le délai d'arrêt est armé à la demande, au tour suivant de la boucle (`AsyncioShutdownDeadline`) :
il coupe aussi une étape du démarrage, la connexion à amuled surtout, `Shutdown deadline elapsed`,
sortie 0. Ce qui retient encore le processus et que le délai ne coupe pas, une fermeture synchrone,
une seconde fermeture après la coupure ou un thread que la sortie de l'interpréteur attend, tel un
envoi d'apprise, le termine alors en 1, la pile de chaque thread sur stderr ; la sortie du processus
ferme les bases. Le délai livré, 10 s, laisse 15 s de la grâce de Docker, 30 s ; au plus long que
la configuration accepte, 25 s, le kill de Docker peut venir le premier, sans les piles.

**Un service qui sort sans que s6 l'ait demandé arrête le conteneur.** Le `finish` de chaque
service (`packages/amule/docker/services.d/<service>/finish`) journalise sa sortie
(`finish amuled: exit 256 signal 9 wantedup true`) et, si s6 veut encore le service levé, lance
`s6-svscanctl -t` : s6 arrête l'autre service proprement et sort en 0, puis
`restart: unless-stopped` relance le conteneur, tous ses processus ensemble. `docker stop` et
`s6-svc -d` laissent `wantedup` à `false` et n'arrêtent que ce qu'ils visent. Une sonde autour de
`s6-svstat` teste ce qu'il imprime, jamais son code de retour, qui vaut 0 pour un service arrêté.

**Ce que `unhealthy` signifie, et ne signifie pas.** Docker ne relance pas un conteneur
`unhealthy` : l'état est pour le `docker compose ps` de l'opérateur. amuleapi n'est pas un service
s6 mais l'enfant d'amuled : tombé seul, il fait passer `ed2k` `unhealthy`, et rien ne le relance ;
`docker compose restart ed2k` le ramène. Le cœur `unhealthy` tient une alerte ouverte, que
`/health` nomme, ou une webui qui ne répond plus, que `docker compose restart p2pwatch` renouvelle.

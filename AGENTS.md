# AGENTS.md — BrickSeeker auto-hébergé

Conventions et contexte durement acquis. À lire avant de modifier ce dépôt.

## Ce que c'est

Portage web de l'app iOS SwiftUI [`brickseeker-app`](../brickseeker-app) : FastAPI + SQLite d'un
côté, React + Tailwind + Vite de l'autre, le tout servi par **un seul conteneur**. Mêmes
fonctionnalités, mêmes règles métier, mêmes textes français.

L'app iOS reste la référence. Son [`AGENTS.md`](../brickseeker-app/AGENTS.md) documente des dizaines
de comportements non évidents avec les preuves qui les justifient (réponses d'API vérifiées en
direct, bugs trouvés uniquement sur appareil réel). **Ce sont des exigences, pas des anecdotes** —
avant de « simplifier » quelque chose ici, cherche si la question a déjà été tranchée là-bas.

## Le contrat

La surface REST, c'est le schéma OpenAPI généré par le backend (`/api/openapi.json`, consultable sur
`/api/docs`). `frontend/src/api/types.ts` en est la copie écrite à la main et rien ne vérifie leur
accord : tout changement de forme se fait **en même temps** des deux côtés de la frontière.

## Build

```bash
docker compose up -d --build          # l'ensemble
cd backend && .venv/bin/uvicorn app.main:app --reload    # API seule
cd frontend && npm run dev            # UI seule (proxy /api vers :8000)
```

Le build Vite écrit dans `backend/app/static/` — c'est ce que `main.py` sert avec un fallback SPA.
Ce dossier est ignoré par git : il est généré.

Vérifie toujours que ça compile avant de considérer un changement terminé :
`cd frontend && npx tsc -b --noEmit && npm run build`, et `python -c "from app.main import app"`
côté backend.

## Le noyau des prix est unique, et doit le rester

`backend/app/services/pricing.py` est **pur** : pas de base, pas de réseau, pas de session. Il
contient les quatre chaînes de résolution et rien d'autre ne calcule un prix. C'est ce qui garantit
que la ligne d'une liste, le total des statistiques, l'export CSV et l'évaluateur d'alertes ne
peuvent pas être en désaccord sur ce que vaut un set — la dérive que l'issue #194 de l'app iOS a dû
corriger.

Les quatre chaînes ne sont **pas** interchangeables :

- `resolve_new_price` (Historique) : lego.com → le **moins cher** d'Amazon/Cdiscount → BrickLink neuf.
- `resolve_collection_price` (ligne Collection **et** total Statistiques) : piloté par la condition
  de la liste, avec repli croisé en dernier recours, et le **plus cher** d'Amazon/Cdiscount — la
  valeur de la collection ne doit pas baisser parce qu'une marketplace était moins chère ce jour-là.
- `resolve_wishlist_price` (Liste cadeaux) : Amazon/Cdiscount **avant** lego.com, volontairement
  inversé par rapport à l'Historique.
- `resolve_minifig_price` : BrickLink uniquement — une minifig n'est jamais vendue au détail.

Une disponibilité `retired` écarte le prix lego.com des chaînes de **valeur** : le site continue de
servir un prix résiduel pour un set qu'il ne vend plus. Elle n'écarte jamais la **référence** de
croissance : mesurer l'écart du marché face au prix catalogue est précisément l'intérêt de ce
pourcentage.

Écart assumé avec l'app iOS : pour un set `retired`, les chaînes de **valeur** passent BrickLink neuf
**avant** les marchands. Il ne reste alors que des revendeurs : sur une vraie collection de 506 sets,
les 77 sets valorisés par un marchand l'étaient à une médiane de 2,1 fois BrickLink neuf.

## Un prix n'est cru qu'après examen

Les sites sont interrogés sur le seul numéro : un prix peut être la boîte de toute la série, un
porte-clés ou l'annonce d'un revendeur. `services/quote_assessment.py`, pur comme `pricing.py`, donne
à chaque prix un verdict et une raison, à la lecture du cache. Rien n'est supprimé.

- `rejected`, jamais lu : marchand sur une variante (`71049-5`, jamais le suffixe `-0`, vrai sachet),
  ou sous 35 % du marché (Cultura à 0,99 € pour un set à 160 €).
- `suspect`, lu seulement si aucun prix `trusted` de même état n'existe, et la valeur est alors
  signalée comme incertaine : marchand à plus de 3 fois le marché, BrickLink adossé à moins de 3 lots
  et à plus de 3 fois les autres prix, saut de prix du simple au double contre son propre historique,
  jusqu'à ce qu'un second relevé confirme.
- Le marché est la médiane des ventes BrickLink neuves si au moins 3 existent, sinon la moyenne si
  au moins 3 lots la soutiennent, sinon la médiane d'au moins 3 marchands, sinon le prix occasion,
  qui ne sert alors que de plancher.

`cached_prices` et `all_cached_prices` ne rendent que ce que les chaînes peuvent lire. `amount` n'est
jamais modifié (#213). Un prix d'occasion ne remplace pas un prix neuf douteux : il
sous-évaluerait un set scellé sans le dire. Les variantes n'interrogent plus du tout les marchands.

Une variante sans prix BrickLink, ou cotée à plus de 3 fois la seule minifig qu'elle contient, prend
le prix de cette minifig (`bricklink.fetch_prices`). La fiche l'indique et son lien mène à la minifig.
Une série complète, qui contient plusieurs minifigs, n'a pas ce recours. Ce contrôle existe parce que
le numéro ment : sur BrickLink, `S=71034-3` est la boîte de 36 alors que Rebrickable y met le Snowman.
La cross-référence par pièces ne peut pas non plus renvoyer un autre set numéroté : elle reliait
`71037-10` à Assembly Square. Seul un identifiant à lettres (`col24-3`) est accepté.

Le titre du marchand, conservé à part (`CachedQuoteTitle`, vidé avec le cache), rejette une offre sur
des mots négatifs seulement (porte-clés, « boîte de 36 »…) : les noms de sets sont en anglais et les
titres en français, une comparaison positive est impossible.

La fiche d'un set montre les prix écartés (`setAsideQuotes`) avec leur raison. « Bon prix » et
le petit drapeau « mauvais produit » priment sur tout le reste (`QuoteDecision`) et survivent à `clear_cache()`. Une
décision porte sur le montant jugé et tombe dès que l'offre change du simple au double. Statistiques
et l'accueil affichent la part de la valeur qui repose sur un prix à confirmer. Écart assumé avec
l'app iOS, qui n'a ni ces lignes ni ces boutons.

## Leboncoin et Vinted : des annonces, pas des boutiques

Une recherche par numéro y ramène des dizaines d'annonces qui ne sont pas le set : pièces détachées,
notice seule, boîte vide, MOC « compatible », lots, minifigs, « recherche … », copies. La première
annonce lue n'est jamais le prix. `services/listing_filter.py`, pur comme `pricing.py`, ne garde que
les annonces dont le titre porte le numéro **en mot isolé** (ni `2019 ans`, ni `1000 pièces`, ni
`71049-5`) *et* dit LEGO ou nomme le set, écarte les mots négatifs (les mots du nom du set sont
neutralisés d'abord), dédoublonne, élague une fois les extrêmes, et ne rend un prix qu'à partir de
**3 annonces** : la médiane, avec `lot_count`/min/max pour montrer la dispersion. Les scrapers
(`scraping/leboncoin.py`, `vinted.py`) se bornent à lire les cartes ; le jugement ne se fait jamais
dans le JS.

Elles sont **hors `RETAIL_SOURCES`** (`PEER_SOURCES`) : un prix demandé d'occasion ne dit pas ce que
coûte un neuf. Elles ne nourrissent que `resolve_used_price` (BrickLink occasion d'abord, sinon la
plus basse des deux médianes), la comparaison « prix vu » et la fiche. Elles n'entrent jamais dans
`_reference` de `quote_assessment`, et un particulier de confiance ne remplace pas un neuf douteux.
Alertes et passe de fond restent BrickLink seul : aucun Chromium en boucle sur ces deux sites.

**Les deux sont vérifiés en direct** (déc. 2026), et les deux ont contredit le balisage supposé.
Vinted : `--description-title` est la *marque* ; le titre est dans l'attribut `title` de l'élément
interne du lien de la carte ; `--price-text` est le prix du vendeur (le « frais inclus » voisin n'est
pas lu). Leboncoin : la carte est `article[aria-label]` (titre = cet `aria-label`), le
`div[data-qa-id=aditem_container]` n'est pas un lien ; le prix du vendeur est le `<p>` « Prix: 800 € »
(le « dès 801,99 € » ajoute les frais acheteur). Un titre qui dit « complet, avec boîte et notice » ou
« sur-carton » décrit un set complet : `notice`/`carton` ne rejettent que seuls (« notice seule »).

**Leboncoin ne se lit qu'après un CAPTCHA humain.** DataDome sert à Chromium headless une page
terminale sans slider : l'app l'affiche comme `InteractiveChallengeUnavailable` (« refuse cette session
interactive ») et le parcours « CAPTCHA en attente » renvoie alors à `returnTo`, donc à l'accueil. C'est
le comportement voulu, pas un bug ; seul le Browserless headful du conteneur peut le passer.

**Ces deux sources sont « occasion » : seules les annonces d'occasion comptent.** Mesuré en direct sur
le 75192 : la médiane de toutes les annonces donnait 699 € (Vinted) et 745 € (Leboncoin), au niveau de
BrickLink *neuf* (654 €), alors que BrickLink occasion vaut 426 €. Les annonces « neuf » tirent tout
vers le haut. `listing_filter.listing_condition` classe chaque annonce : le champ d'état de Vinted
l'emporte (« New with tags », « Neuf sans étiquette » = neuf ; « Very good », « Très bon état » =
occasion — l'interface suit la langue du navigateur, donc les deux langues), sinon le titre (« monté »,
« complet avec notice », « neuf non scellé » = occasion ; « scellé », « blister » = neuf). **Un titre
qui n'en dit rien est `UNKNOWN` et n'est jamais compté comme occasion** : sur une vraie recherche
Leboncoin, 14 annonces sur 30 se taisaient et valaient 650–780 €, des sets scellés pour l'essentiel.
Un état d'occasion ne l'emporte pas sur un titre « scellé ». Résultat réel : Vinted 550 € (8 annonces),
Leboncoin 610 € (4 annonces) ; en dessous de 3 annonces d'occasion, pas de prix.

## Ce qui est saisi à la main survit aux caches

`clear_cache()` supprime `CachedSet`, `CachedSetList`, `CachedSetPrice`, `SoldListing`,
`SetRetirement` (date de retrait lego.com, relue chez Brickset), `CollectionSyncState`, et efface les positions de scan. Il **conserve** `ScanEvent`,
`SetPurchaseRecord`, `PriceAlert`, `PriceHistoryEntry`, `CollectionValueSnapshot`.

La règle : « vider le cache » purge ce qui se re-télécharge, pas ce qui ne se retrouve nulle part.
Un seuil d'alerte, un prix payé, la valeur qu'avait la collection en mars — rien de tout ça n'est
récupérable auprès d'une API. C'est aussi pourquoi ces données sont des tables séparées plutôt que
des colonnes de `CachedSet`, qui est détruit par deux chemins de routine.

## `was_scanned` dit pourquoi la ligne existe

`True` = l'utilisateur a scanné ce set (alimente l'Historique) ; `False` = la ligne ne vient que
d'une synchronisation de collection (alimente la Collection). Un set peut être les deux. Scanner un
set possédé ne l'efface pas, et `sync_collection` ne le repasse jamais à `False` sur une ligne
existante.

Corollaire : supprimer un set de l'Historique ne le supprime pas de la Collection s'il y est encore
— il perd seulement `was_scanned`.

## Ce que le rafraîchissement de fond a le droit de faire

Le périmètre surveillé, c'est **uniquement les sets portant une alerte activée**. Pas la collection,
pas la liste cadeaux. Cette restriction est toute la réponse à l'objection « ça ne passe pas à
l'échelle » ; l'élargir rouvre la décision.

La passe de fond n'interroge **que BrickLink** : les prix lego.com/Amazon/Cdiscount viennent d'un
navigateur headless, et faire tourner Chromium en boucle sur toute une collection est exactement ce
qui fait blacklister une IP. Conséquence à assumer et à dire dans l'UI plutôt que de la laisser
paraître capricieuse : une alerte « occasion » est entièrement servie par la passe de fond, une
alerte « neuf » seulement jusqu'à BrickLink neuf.

Elle ne pose **pas** `prices_fetched_at` : elle n'a interrogé qu'une source, et estampiller
« tout a été essayé » ferait sortir le set de « Compléter les prix manquants » sans que lego.com ou
Amazon aient jamais été interrogés.

Exception décidée par l'utilisateur : chaque lundi, juste avant le résumé « Tendances »
(`services/trends.py`), tous les sets de la **liste cadeaux** sont rafraîchis une fois, toutes sources,
strictement en série, sans fenêtre CAPTCHA. La passe est sautée si un lot manuel tourne : deux boucles
Chromium sur les mêmes sites, c'est ce qu'on évite. Elle ne touche pas au périmètre de la surveillance
des alertes ci-dessus.

Un troisième mécanisme, distinct de celui-ci et du lot manuel, existe : ouvrir la fiche d'un set ou
d'une minifig planifie une actualisation en tâche de fond si `prices_fetched_at` a plus de 7 jours
(`routers/sets.py`, `services/prices.is_price_stale`). Contrairement à la passe de fond ci-dessus,
elle **pose** `prices_fetched_at` — c'est un vrai `refresh_set_prices`, toutes sources pour un set,
BrickLink seul pour une minifig — et son périmètre est « ce que l'utilisateur a réellement ouvert »,
pas une liste entière : aucun risque de boucle Chromium sur toute une collection.

## Désactiver une source l'empêche d'être interrogée, rien d'autre

Réglages porte un interrupteur par source (`pricing.PRICE_SOURCES`, préférence `priceSources.disabled`,
une liste de sources *désactivées* pour qu'une source ajoutée plus tard soit active d'office).
`BrickLink` est **un seul** interrupteur pour le neuf et l'occasion. La garde vit uniquement dans
`services/prices.py`, au point de collecte : les chaînes de `pricing.py` restent pures et ne la
connaissent pas. Désactiver ne supprime **jamais** `PriceHistoryEntry` ; les prix courants en cache
ne partent qu'à la prochaine réconciliation du set (et le prix lego.com, jamais réconcilié, reste).
Le badge « valide » de BrickLink vient d'un vrai appel signé (`POST /settings/credentials/bricklink/verify`),
car « enregistré » ne dit pas que BrickLink accepte les quatre valeurs.

## Le scraping est lent exprès

`price_updater` traite les sets **strictement en série**, avec un délai entre chacun. Ce n'est pas
une limite technique à optimiser : lancer des dizaines de navigateurs headless en parallèle sur les
mêmes sites est ce qui fait passer pour du trafic abusif. Si quelqu'un demande « pourquoi c'est si
lent », la réponse est celle-là, pas un bug.

## CAPTCHA : la page et le cookie restent côté serveur

Un CAPTCHA de retailer ne devient interactif que lors d'un rafraîchissement explicitement lancé
depuis la fiche d'un set. `InteractivePriceManager` ouvre la page concernée dans le BrowserContext
Playwright partagé ; le frontend ne reçoit qu'un viewer same-origin (captures JPEG et événements
souris/clavier), jamais l'URL CDP ni les cookies. Après validation, seule la source bloquée est
rejouée et les cookies du domaine sont conservés chiffrés via `Credential`.

Un lot manuel, une actualisation automatique de fiche et la passe de surveillance n'ouvrent jamais
de fenêtre : ils marquent la source `captchaRequired`, conservent son ancien prix éventuel et
continuent. Ne transforme pas un job sans utilisateur en session interactive, et ne tente pas de
lire les cookies d'un onglet retailer ouvert directement dans le navigateur : la politique
same-origin l'interdit et contournerait précisément l'isolation recherchée.

Le Browserless distant doit rester **headful avec son fingerprint natif** sur l'affichage virtuel :
pas de plugin stealth ni d'UA Windows forgé. DataDome sait afficher le slider en headless mais
rejette ensuite le fingerprint quand l'utilisateur le termine — le symptôme est exactement le
passage à « You have been blocked » après un slider réussi. Le fallback Playwright local reste
headless faute de display garanti ; ne généralise pas ce fallback au sidecar. Une page DataDome sans
slider, audio ni Retry est terminale pour cette session : ne la présente jamais comme résolvable.

## Différences assumées avec l'app iOS

Elles sont peu nombreuses et chacune a une raison :

- **Keychain → chiffrement Fernet en base.** L'app iOS gérait trois états de lecture
  (présent/absent/indéterminé) parce qu'iOS peut refuser une lecture appareil verrouillé. Côté
  serveur ce cas n'existe pas : « ligne absente » signifie vraiment « non configuré », donc le
  message « non configuré » est sûr ici.
- **Vision → saisie au clavier.** Le scan caméra/OCR et l'import de photo ont été retirés : ils
  marchaient mal en conditions réelles. Le numéro du set se tape à la main depuis l'accueil.
- **WKWebView → Playwright/Chromium.** Même mécanique : charger la page, attendre que le défi JS
  soit passé, extraire du DOM. Les sélecteurs et regex sont portés quasi tels quels — chacun encode
  un bug trouvé uniquement en testant contre les vrais sites.
- **`UNUserNotificationCenter` → Web Push + centre de notifications intégré.** La ligne en base est
  écrite d'abord, le push ensuite en best-effort : la fonctionnalité doit marcher pour quelqu'un qui
  n'a jamais accordé la permission push.
- **Pas de pagination `SetDetailPagerView` par `TabView`** : la version web utilise une route et un
  swipe horizontal, avec des boutons précédent/suivant qui ne sont pas décoratifs — un geste seul
  n'est pas une affordance, et les lecteurs d'écran mangent les swipes horizontaux.

## Navigation : onglets, pas un hub

Écart assumé avec l'app iOS : barre d'onglets en bas sur téléphone, barre latérale sur ordinateur
(`components/AppNav.tsx`). Les racines d'onglet (`ROOT_PATHS`) n'ont pas de bouton retour ; la fiche
d'un set masque la barre. Tout contrôle `fixed` en bas d'écran doit dégager la barre
(`bottom-24 lg:bottom-8`) ; la barre de sélection passe au-dessus (`z-[35]`).

## L'écran de liste est unique

Collection, Historique, Liste cadeaux et Nouveaux sets sont **le même écran** avec des données
différentes ; la galerie de minifigs est le même écran avec une grille à la place de la liste.
`components/SetListScreen.tsx` est cet écran. Avant d'en construire un nouveau, pars de celui-là :
recherche, filtres, tri, sélection multiple, menu contextuel et états vides y sont déjà, chacun pour
une raison payée une fois.

L'état de filtre survit à la navigation (magasin module-level, pas du `useState`) et ne se
réinitialise qu'au rechargement complet — un filtre qui se perd chaque fois qu'on ferme un set est
insupportable à l'usage.

## Les boutons de commande d'un écran restent flottants au scroll

Filtre, actualiser, fermer, retour : ces contrôles ne doivent jamais disparaître pendant que le
contenu défile. Rien ne l'impose par construction — il n'existe pas de composant « barre de
commandes » unique — donc chaque écran reprend `sticky`/`fixed` à la main, et tout nouvel écran doit
faire pareil plutôt que redécouvrir la règle au cas par cas :

- `NavBar` (`components/ui.tsx`) porte le bouton retour (sauf sur une racine d'onglet) et les `actions` de `SetListScreen`, donc
  Collection, Historique, Liste cadeaux, Nouveaux sets, Alertes et Paramètres en héritent. `sticky`
  seul ne suffit pas : voir la note sur `env(safe-area-inset-top)` juste au-dessus.
- L'en-tête du pager de `SetDetailPage` (chevrons + « Fermer ») reprend le même traitement.
- La barre de sélection multiple (`components/SelectionBar.tsx`) : `fixed inset-x-0 bottom-0`.
- Le bouton flottant « Sélectionner » (`SetListScreen.tsx`) : `fixed bottom-24 right-5 lg:bottom-8`.
- L'en-tête « Fermer » d'un `Sheet` : placé hors de la zone `overflow-y-auto` qui scrolle, donc
  visible par construction, sans classe de positionnement à part.
- Sur le scanner, « Fermer le scanner » est en `absolute inset-x-0 top-0` — correct seulement parce
  que cet écran plein cadre n'a aucune zone qui défile sous ce bandeau.

Sous `lg`, **le document ne défile pas, c'est `#root` qui défile** (`index.css`). Sur un vrai iPhone,
WebKit emportait les éléments `fixed` et `sticky` avec le document : la barre d'onglets finissait au
milieu de l'écran. Donc pas de `window.scrollY`/`scrollTo` : voir `lib/scroll-restoration.ts`.

`sticky` combiné à un fond flouté (`backdrop-blur`) et une marge négative (`-mx-4`, pour que la
barre morde jusqu'au bord de l'écran) est un déclencheur connu de bug moteur sur WebKit — l'élément
peut se dé-« sticky » ou clignoter pendant l'inertie du scroll, un comportement qui ne se reproduit
pas forcément dans les devtools en mode responsive. C'est pour ça que ces en-têtes n'ont plus de
fond flouté du tout, pas seulement un fond opaque : à vérifier sur un vrai iPhone avant de
réintroduire l'un ou l'autre.

## L'ordre de déclaration des routes est une règle, pas un détail

Starlette teste les routes **dans l'ordre de déclaration**, sans préférence pour les chemins
littéraux. `POST /collection/bulk` déclaré après `POST /collection/{set_num}` part donc dans
`add_to_collection(set_num="bulk")` : 200, aucune erreur levée, et chaque action groupée fait
silencieusement autre chose que ce qu'elle annonce. Ni l'UI, ni les types, ni le build ne peuvent
attraper ça.

Toute route littérale se déclare **avant** les routes paramétrées de son préfixe.
`backend/tests/test_routes.py` le vérifie sur toute la surface, lue depuis le schéma OpenAPI — et
non depuis `app.routes` : FastAPI enveloppe les routeurs inclus dans un objet dont les enfants ne
sont pas exposés et dont les chemins n'ont pas le préfixe `/api`.

## Ce qui vit en mémoire doit savoir se relire au démarrage

`price_updater` garde l'état du lot en mémoire et n'écrit en base que la date de fin. Rien ne la
relisait au démarrage : chaque redémarrage du conteneur affirmait donc que les prix n'avaient jamais
été actualisés, alors que la base le savait. `PriceUpdater.restore()` est appelé dans le `lifespan`
de `main.py` et `backend/tests/test_price_updater_state.py` le garde.

Règle générale : un singleton en mémoire qui persiste quelque chose doit aussi savoir le relire,
sinon la persistance n'est qu'une écriture.

## Vérifie la forme d'une réponse avant d'écrire le code qui la lit

Rebrickable et BrickLink renvoient des formes qui ne correspondent pas toujours à leur
documentation, et un champ absent se lit `None` sans bruit jusqu'à l'écran. Les compétences
`check-rebrickable-endpoint` et `check-bricklink-endpoint` donnent la sonde à lancer avant
d'ajouter un décodage. Une seule requête suffit — ce sont des API tierces, pas un banc d'essai.

## Un écran ne prétend jamais montrer plus qu'il n'a reçu

La galerie de minifigs demandait 200 lignes à un endpoint plafonné à 200, puis affichait
« 200 minifigs » : elle en montrait un tiers en prétendant les montrer toutes, pendant que l'accueil
— qui lit le `count` du même endpoint — en annonçait 601.

Quand une réponse est paginée, l'écran affiche le total (`count`, calculé **avant** la découpe) et
dit explicitement combien de lignes sont affichées. `results.length` n'est pas un total, c'est la
taille d'une page.

## Ce qui n'est volontairement pas construit

- **Pas de conformité App Store.** L'app iOS a une compétence entière là-dessus (revue Apple, log de
  rejets, divulgation de confidentialité) ; ici il n'y a pas de magasin, et le scraping headless —
  qu'Apple interdit — est précisément ce qui fait marcher les prix. Ne porte pas ces règles.
- **Pas de compte, pas de multi-utilisateur.** Un mot de passe facultatif garde le LAN, rien de plus.
- **Pas de reconciliation des champs catalogue sur un cache chaud** : seul le statut de collection
  est re-vérifié en direct. Un nom ou un nombre de pièces ne bouge plus après la sortie du set.
- **Pas de reprise d'un lot de prix interrompu** : l'app iOS sait reprendre une file mise en pause,
  la version web relance. Le sujet est ouvert, pas tranché.

## Vérifier avant de dire que c'est fini

La compétence `web-build-test` donne la boucle exacte (TypeScript, build Vite, ruff, pytest) et
rappelle le piège du conteneur : l'image embarque le bundle, donc un changement de frontend reste
invisible sur `:8000` tant que l'image n'est pas reconstruite.

Pour un changement visible à l'écran, `ui-parity-check` explique comment piloter l'app en Playwright
et la comparer aux captures iOS de `docs/ui-parity/`, dossier non versionné à régénérer d'abord. Le volet Browser intégré suffit pour regarder,
mais ses captures peuvent rester en retard sur le DOM après une mise à jour sans navigation : lis le
DOM pour affirmer, prends les images avec Playwright.

## Portée d'un changement

Si tu repères un problème adjacent en travaillant sur autre chose : signale-le, ne le corrige pas
au passage. Un changement doit faire la seule chose qu'il annonce.

# Veckans finans

Statisk sida som sammanfattar veckans finansnyheter per sektor och kopplar dem till noterade aktier.
Inga betaltjänster eller betal-API:er. **Inget investeringsråd.**

Sidan är bara för eget bruk och läses lokalt på localhost (se [Läsa veckan lokalt](#läsa-veckan-lokalt)).
Den publiceras inte. Veckorna och kurserna ligger bara på den här datorn.

## Dataflöde

| Steg | Skriver | Committas |
|---|---|---|
| `scripts/fetch.py` (RSS: MFN, Cision; API: Riksbankens styrränta) | `data/raw/<vecka>/` | nej, rådatan ligger i det privata repot `veckans-finans-raw` |
| `/sammanfatta-veckan` (Claude Code, manuellt en gång i veckan) | `data/weeks/<vecka>.json` | nej, git-ignorerad, bara lokalt |
| `scripts/prices.py` (yfinance, valfritt, körs lokalt) | `data/prices/<vecka>.json` | nej, git-ignorerad, bara lokalt |
| `scripts/validate.py` | – | – |

Veckor anges som ISO-vecka, t.ex. `2026-W40` (mån–sön, Europe/Stockholm).

### Hämtning (`scripts/fetch.py`)

Körs varannan timme i GitHub Actions i det privata repot `veckans-finans-raw`.
Workflow-mallen ligger i [`deploy/raw-repo/`](deploy/raw-repo/). Lokalt klonas det privata repot in som `data/raw/`.

| Källa | Adress (kontrollerad 2026-10-02) | Text |
|---|---|---|
| MFN | `https://mfn.se/all/s/nordic.rss?limit=200` (odokumenterad, men flödet anger själv adressen); morgonflödet använder `limit=500` (`--mfn-limit`), fortfarande ett anrop | fulltext |
| Cision | `https://news.cision.com/se/ListItems?format=rss` | utdrag, ca 600 tecken |
| Cision, bolagets eget flöde | `https://news.cision.com/<cision_slug>/ListItems?format=rss`, ett anrop per bolag med `cision_slug` i `instruments.csv` (i dag Gentoo Media) | utdrag, poster högst 14 dagar gamla |

Bolag som bara publicerar i Cisions internationella nyhetsrum syns inte i den svenska listan. Gentoo Media publicerar
till exempel under `news.cision.com/gentoo-media-inc`, utan `/se/`. Fyll då i `cision_slug`, bolagets del av adressen
till nyhetsrummet på Cision. Flödets adress är den som RSS-ikonen på bolagets Cision-sida öppnar (kontrollerat för
Gentoo 2026-11-05).

Cision har inga särskilda användarvillkor för news.cision.com, bara innehålls-, integritets- och cookiepolicy.
Om-sidan (`news.cision.com/_editorial/about`) erbjuder prenumeration på ett visst bolags nyheter "by email and RSS",
och robots.txt spärrar ingenting (läst 2026-11-05).
| Riksbanken | `https://api.riksbank.se/swea/v1/Observations/SECBREPOEFF/<från>/<till>`, fem år bakåt i ett anrop (ingen nyckel krävs) | nyckeltal |
| Riksbankens räntebeslut | `https://www.riksbank.se/sv/rss/pressmeddelanden/` (Riksbankens egen RSS, kontrollerad 2026-11-05); för ett nytt beslut också pressmeddelandet, en gång, för dagen beslutet tillämpas | beslut |

Ett pressmeddelande som bara finns på bolagets egen webbplats, till exempel ABB:s 5/11 (ABB lägger bara ut en del
via Cision), kan läggas in för hand med `scripts/add_raw_item.py`:
- Posten får källan "bolag" och märks "manuellt tillagd".
- **Standard är rubrik, tid, länk och en kort sammanfattning med egna ord** (`--summary`, högst 60 ord). Ingen text ur
  pressmeddelandet sparas. Det är det enda tillåtna när källans villkor inte tillåter återgivning. ABB:s "Terms of
  Use" tillåter återgivning bara för journalister och medier och förbjuder scraping (läst 2026-11-05).
- Ordagrann text och ett citat (`--text-file`, `--quote`) kräver `--atergivning-tillaten`, alltså att källans villkor
  uttryckligen tillåter återgivning. Citatet kontrolleras mot texten.
- Posten skrivs till både morgonens och veckans rådata och pushas till det privata repot.
- Morgonrapporten visar sammanfattningen (eller citatet) under rubriken, märkt "manuellt tillagd".
  Veckosammanfattningen behandlar posten som bolagets eget pressmeddelande, men skriver inget utöver sammanfattningen.

- Varje körning gör ett anrop per källa, med en timeout på 30 s och User-Agent `veckans-finans-fetch/0.1 (+repo-URL)`.
- MFN filtreras till svenska eller engelska. `scope SE` sparas alltid, andra scope (CA, DK, FI, IS …) bara när
  avsändaren är ett bolag i `instruments.csv`. Det avgörs av `mfn_slug`, eller av namnet eller ett alias som slug,
  med samma regel som rapportkalendern. Utan filtret föll till exempel Lundin Gold och Lundin Mining (scope CA) och
  Arctic Paper (PL) bort, kontrollerat 2026-11-05. Insynshandel (`sub:ci:insider`) sparas inte.
  Rutinmeddelanden sparas men får `routine: true`. De känns igen på MFN-taggar eller rubrik.
- Varje post hamnar i veckan för sin egen publiceringstid i svensk tid.
- Om samma pressmeddelande finns hos både MFN och Cision behålls MFN-versionen, och Cision-länken sparas i `also_in`.
- En källa som fallerar loggas i `index.json` → `runs`, och de övriga sparas ändå. Det ger exit-kod 0 och en
  `::warning::` i Actions-loggen. Bara om alla källor fallerar blir exit-koden 1 och körningen röd.

## Datamodell

- [`schema/week.schema.json`](schema/week.schema.json): sektorer → nyheter → bolag och indirekt sektorpåverkan.
  Varje nyhet har `evidence`, ordagranna citat ur källtexten (max 25 ord, visas inte på sidan).
  Alla siffror i rubrik och sammanfattning måste finnas exakt i något citat. Jämförelsen sker efter normalisering
  (decimalkomma/punkt, mellanslag och hårt mellanslag som tusentalsavgränsare, %/procent, typografiskt minus),
  så avrundade eller omräknade siffror underkänns. I ett belopp eller värde per aktie (valutaenhet efter talet, eller
  fjolårsvärdet inom parentes efter ett sådant) läses också punkt som tusentalsavgränsare, "2.500 MSEK" = 2 500, och
  kolon som decimaltecken, "0:21 SEK" = 0,21; annars är "08:00" ett klockslag. Rapportutfallens validering använder
  samma funktion (`extract_numbers` i `scripts/validate.py`).
  Valideringen kontrollerar också riktningen. Ett ökningsord (ökade, steg, höjdes, växte, stärktes) får inte stå
  framför ett tal som är negativt i citatet, och ett minskningsord (minskade, sjönk, föll, sänktes, försvagades)
  får inte stå framför ett positivt. Citatets egna riktningsord räknas, så "minskade med 3,2 procent" räknas som negativt.
  Står "till" direkt före talet ("sänktes till 1,75") är det en nivå, och då kontrolleras inte riktningen. "med" kontrolleras.
  **Ordlistan fångar inte allt.** Den matchar på ordstam inom fyra ord före talet i samma mening. Den missar synonymer
  (backade, rasade, lyfte, tappade), riktningsord efter talet ("en ökning på 3 procent" fångas, "3 procents ökning"
  gör det inte) och negationer ("ökade inte"). Undantaget för "till" gör också att en felaktig riktning framför
  en nivå inte fångas. Kontrollen är ett skyddsnät och ersätter inte en egen läsning.
- **Ton per nyhet:** `sentiment` har `label` (positiv, negativ eller neutral), `rationale` och `basis`, där `basis`
  är index till de citat bedömningen bygger på. Tonen gäller nyheten för bolaget, inte aktien. Valideringen kontrollerar
  spårbarheten men inte om bedömningen är riktig:
  - motiveringens siffror och riktningsord finns i just de refererade citaten
  - minst ett innehållsord är gemensamt med citaten
  - motiveringen innehåller inga ord om kurs eller råd
  - rutinmeddelanden är neutrala

  Sidan visar tonen och markerar "avviker mot index" på aktiekortet när tonen och kursrörelsen *relativt index* går åt
  olika håll, utan att påstå något samband. Utan jämförelse mot index markeras inget.
- **Nyckeltal:** `key_figures.policy_rate` innehåller Riksbankens styrränta, alltså senaste observationen i veckan,
  värdet före senaste ändringen och ändringsdatumet, med länk till
  [Riksbankens sida om styrräntan](https://www.riksbank.se/sv/statistik/rantor-och-valutakurser/styrranta-in--och-utlaningsranta/).
  Den visas överst på sidan. Valideringen jämför värdena med rådatans index och kräver att det är veckans senaste
  observation. Makrosammanfattningen får hänvisa till värdena, men styrräntan är aldrig en nyhet.
  Serien har en observation per bankdag, så "föregående värde" betyder värdet före senaste *ändringen*,
  inte gårdagens observation.
  - **Beslut som ännu inte gäller:** serien visar bara gällande ränta. Därför hämtas Riksbankens senaste räntebeslut ur
    RSS-flödet för pressmeddelanden, med dagen det tillämpas ur själva pressmeddelandet ("Beslutet om styrräntan
    tillämpas från den 11 november 2026"). Morgonrapporten för in beslutet (`policy_decision`).
  - På den senaste veckans sida står då "Beslutad: 2,00 % från 11 nov" bredvid gällande ränta, med länk till
    pressmeddelandet, så länge beslutet inte gällde den dag nyckeltalet avser. Ett beslut om oförändrad ränta visas
    inte.
- [`schema/prices.schema.json`](schema/prices.schema.json): kursförändring per `yahoo_ticker`. Sidan fungerar utan filen.
- [`data/instruments.csv`](data/instruments.csv): `namn,alias,ticker,yahoo_ticker,börs,sektor,isin,mfn_slug`, plus de
  valfria kolumnerna `typ`, `placera_tagg`, `afv_aktie`, `cision_slug`, `avnoterad` och `avnoterad_kalla`. `cision_slug` är bolagets eget nyhetsrum
  hos Cision (`news.cision.com/<slug>`) och hämtas som ett eget flöde.
  Avnoterade bolag har `avnoterad` (sista handelsdag, ÅÅÅÅ-MM-DD) och `avnoterad_kalla` (https-adress till källan),
  båda eller ingen. Bolaget ligger kvar i listan, så att äldre data om det matchar och validerar, men hoppas över i
  kurs- och swingberäkningarna (morgonrapportens kurser, kurssignaler, Kurs mot vinst, Bollingerkontrollen, Swing och
  dess historik) efter sista handelsdagen. I dag: Humana (sista handelsdag 2026-10-27, Ambeas uppköp).
  `isin` innehåller alla bolagets aktieslag, åtskilda med `|`. Värdena kommer från samma Nasdaq-hämtning (2026-10-05)
  och används för att koppla FI:s insynsregister (och tidigare blankningsregistret) till listan. Flera alias
  separeras med `|`. Underhålls manuellt. `sektor` är ett id ur `sectors.json` och kan vara tom. Den styr var en
  nyhet placeras och vilka bolag som får kopplas *indirekt*: ett indirekt bolag måste tillhöra nyhetens sektor eller
  en sektor i dess `sector_impacts`, vilket valideringen kontrollerar.
  Sektorn kommer från Nasdaqs sektor (ICB) enligt följande mappning:
  Energy, Basic Materials och Utilities blir `energi-ravaror`, Industrials blir `industri`,
  Consumer Discretionary och Consumer Staples blir `konsument`, Health Care blir `halsovard`,
  Financials blir `banker-finans`, Real Estate blir `fastigheter`, Technology blir `teknik`
  och Telecommunications blir `telekom`. `mfn_slug` är valfri och anger bolagets slug i MFN:s URL:er (`mfn.se/a/<slug>/…`).
  Poster från de bolagen prioriteras när veckan sammanfattas. Fyll bara i slugs du sett i en faktisk MFN-URL.

  **Källa (2026-10-05):** Nasdaqs lista över aktier, *Large Cap* och *Mid Cap* på Nasdaq Stockholm
  ([nasdaq.com/european-market-activity/shares](https://www.nasdaq.com/european-market-activity/shares)).
  Listan hämtades via samma anrop som sidan själv gör,
  `api.nasdaq.com/api/nordic/screener/shares?category=MAIN_MARKET&market=STO&segment=LARGE_CAP|MID_CAP`.
  Det gav 163 + 140 aktieslag och 265 bolag.
  - **En rad per bolag.** Preferens- och D-aktier tas inte med. Bolag med flera stamaktieslag får slaget med högst
    omsättning enligt samma källa, till exempel `SEB A`, `SHB A`, `ATCO A`, `EPI A`, `INDU C`, `STE R` och `VOLV B`.
  - **`yahoo_ticker`** följer Yahoos format för Stockholm (`SBB B` blir `SBB-B.ST`). Varje ticker verifierades mot
    Yahoo: att den finns, att börsen är `STO`, att valutan stämmer med Nasdaqs och att bolagsnamnet stämmer.
    Ingen ticker underkändes.
  - **`namn`** är Nasdaqs namn utan aktieslag. Nasdaq förkortar ibland ("Fast. Balder", "Sv. Handelsbanken"), så lägg
    gärna till fullständiga namn som alias.
  - **Alias** läggs till maskinellt med [`scripts/add_aliases.py`](scripts/add_aliases.py). Skriptet tar bort ändelser
    som Holding, Group, AB, Bank, Ltd och Oyj, så att "Avanza Bank Holding" ger "Avanza Bank" och "Avanza". Ett alias
    läggs bara till om det är unikt i listan och har minst tre tecken. Krockar skrivs ut för manuell bedömning.
    Kör skriptet igen efter att nya rader lagts till. Valideringen underkänner ett namn eller alias som finns på två rader.
  - **`mfn_slug`** är ifylld för 20 bolag, de vars slug förekom i den hämtade rådatan och exakt motsvarar bolagsnamnet.
    2026-11-05 lades 13 till, där MFN:s slug avviker från namnet:
    - 11 kontrollerade mot avsändarna i rådatan: `byggmastare-anders-j-ahlstrom-holding`, `fagerhultgroup`,
      `emilshus`, `flatcapital`, `viscaria`, `jm`, `linjemontage`, `mtg`, `neobofastigheter`, `stenhus-fastigheter`
      och `tangen`.
    - 2 ur bolagens MFN-adresser: `arion-bank` och `fenix-outdoor`.
  - Novo Nordisk och Salesforce ligger kvar från den ursprungliga listan.
- [`data/sectors.json`](data/sectors.json): fast sektorlista som styr flikarna.
- `data/mock/`: exempeldata (`"mock": true`) med **påhittade bolag och källor** och en egen
  [`instruments.csv`](data/mock/instruments.csv). Valideringen underkänner mockfiler utanför `data/mock/`.

### Kurser (`scripts/prices.py`)

Körs lokalt efter `/sammanfatta-veckan`:

```bash
.venv/Scripts/python -m pip install -r requirements-prices.txt
.venv/Scripts/python scripts/prices.py 2026-W40
```

- Skriptet läser `yahoo_ticker` för matchade bolag i `data/weeks/<vecka>.json` och skriver `data/prices/<vecka>.json`.
- Förändringen räknas från föregående veckas sista stängning till veckans sista stängning, på justerad stängning.
- **Jämförelse mot index:** samma förändring hämtas för **OMX Stockholm PI (`^OMXSPI`)**. Tickern är hittad med
  yfinance Search och kontrollerad 2026-10-12: börs STO, valuta SEK, typ INDEX. `^OMX` (OMXS30) kontrollerades också,
  men ett brett index passar listan bättre. Varje aktie i SEK får `relative_pp`, alltså förändring minus indexets
  förändring i procentenheter. Aktier i andra valutor jämförs inte. Indexet är ett prisindex, medan aktiernas
  förändring räknas på justerad stängning, så veckor med utdelning skiljer de sig något.
- Fail-soft: en ticker som inte går att hämta hamnar i `errors`. Om ingen ticker går att hämta skrivs ingen fil,
  och en befintlig fil lämnas orörd. Sidan fungerar i båda fallen.
- `--mock --out <fil>` läser mockveckan. Den kurerade mockkursfilen skrivs aldrig över.

### Insyn (`scripts/fi_fetch.py`, `scripts/registers.py`)

`fi_fetch.py` körs en gång per dygn (06:37 svensk tid) i det privata repots Actions, mallen ligger i
[`deploy/raw-repo/.github/workflows/fi.yml`](deploy/raw-repo/.github/workflows/fi.yml), och i morgonkörningen. Varje
körning gör ett anrop till Finansinspektionens insynsregister:

| Fil | Adress | Innehåll |
|---|---|---|
| `<vecka>/fi/insyn-<datum>.json` | `https://marknadssok.fi.se/Publiceringsklient/sv-SE/Search/Search?…&button=export` (CSV, UTF-16) | Insynstransaktioner publicerade det datumet |

Data dateras till gårdagen, så att lördagsmorgonens bild hamnar i fredagens vecka. Misslyckas hämtningen blir
Actions-körningen röd med `::error::`, och morgonrapporten listar felet under "Fel vid hämtningen".

**Blankning ingår inte (borttaget 2026-11-11).** FI avvisar sedan 2026-10-29 skriptade nedladdningar av
blankningsregistret, och FI tillåter inte automatisk hämtning. Den manuella vägen via `data/fi_manual/` är också
borttagen. Ingen ny blankning räknas: inte i morgonrapporten, veckoanalysen, signalerna, Swing eller
Handelsbanken-sammanfattningarna, och morgonrapporten varnar inte längre för saknade FI-filer.
- Äldre filer har kvar sin blankning: `short` i morgonrapporter, `short_positions` och `short_aggregate` i
  analysfiler, `short_*` och signalen "blankning" i signalfiler, och `short_pct` i swingfiler.
- Gamla veckor visar blankningen som den var, i fliken Insyn och i signaltabellen, och valideringen kontrollerar
  den där den finns.
- "Starka signaler" räknas utan blankning, också för gamla veckor.
- Blankningsfilerna i rådatarepot (`<vecka>/fi/blankning-*.json`, `fi-historik/`) ligger kvar.
- Actions-jobbet skickar fortfarande `--utan-blankning`, som inte gör något längre.

`registers.py <vecka>` räknar deterministiskt fram `data/analysis/<vecka>.json` (git-ignorerad) för bolagen i
`instruments.csv`, kopplade via `isin`:
- **Insyn:** förvärv och avyttring av aktier i SEK för mer än 100 000 kr, utom transaktioner kopplade till
  aktieprogram och reviderade poster. Bolag där minst två insynspersoner köpt, respektive sålt, markeras.
  Om ett bolag är målbolag för ett uppköpsbud eller en avnotering, med `bid_target` i veckofilen, visas dess
  försäljningar som "under pågående uppköpsbud". Det kan till exempel vara anslutning till budet och inget fristående
  säljbeslut.

Valideringen kontrollerar att siffrorna hänger ihop: netto = köp − sälj, värde = volym × pris, tröskeln och
markeringarna (och för äldre filers blankning: förändring = slut − start).

### Rapportkalender (`scripts/report_calendar.py`)

`report_calendar.py <vecka>` skriver `data/calendar/<vecka>.json` (git-ignorerad). Filen innehåller rapportdatum och
stämmor för bolagen i `instruments.csv`. Veckans sida visar den under fliken **Kommande vecka**, med veckan efter
sidans vecka. Veckokörningen skapar den efter sammanfattningen.

- **Yahoo är grunden** (yfinance `Ticker.calendar`, ett anrop per bolag). Datumet kan vara uppskattat tills bolaget
  har meddelat det.
- **MFN och Cision:** inbjudningar till rapportpresentationer och kallelser till stämmor från de senaste sex veckornas
  rådata. Datumet tas ur texten:
  - bara datum efter publiceringsdagen räknas
  - datum i en rapportperiod ("1 januari – 30 september") räknas inte
  - ett datum i rubriken går först, därefter ett datum i samma mening som "rapport"/"publicerar"
  - kapitalmarknadsdagar räknas inte som rapporter
- **Status:**
  - *bekräftat* när Yahoo och MFN anger samma datum
  - *olika datum* när de skiljer sig; båda visas
  - *enligt Yahoo* respektive *enligt MFN* när bara en källa har datumet
  - stämmor kommer bara från MFN
- Valideringen kontrollerar att datumen ligger i veckan, att statusen stämmer med datumen, att bolagen finns i listan
  och att MFN-länkarna finns i rådatan.
- Kalendern säkerhetskopieras inte till det privata repot. Den gäller framåt och skapas om varje gång.

### Konsensus (`scripts/consensus.py`)

`consensus.py` sparar Yahoos konsensus för alla bolag i listan i `data/consensus/<datum>.json` (git-ignorerad,
säkerhetskopieras med `--backup`). Filen innehåller:
- vinst per aktie och omsättning för innevarande kvartal: snitt, lägsta, högsta, antal analytiker, samma kvartal förra
  året och valuta
- nästa rapportdatum, senaste kvartal och redovisningsvaluta

Morgonkörningen sparar en ny fil varje handelsdag. Bolag vars siffror redan var kända när bilden togs märks med
`after_report`, och visas som "konsensus efter rapport" och används aldrig. Det gäller rapporter samma dag före bilden,
och preliminära siffror de senaste 45 dagarna som ännu inte följts av rapporten. En befintlig bild märks om utan ny
hämtning med `consensus.py --markera <datum>`. Det behövs eftersom Yahoos prognos för innevarande kvartal byter
till nästa kvartal när bolaget rapporterat, så förväntan måste sparas före rapporten. "Kommande vecka" visar den senaste
filen med varningar:
- vid färre än 3 analytiker för vinst per aktie
- när bolaget redovisar i annan valuta än kronor
- för fastighetsbolag, där vinst per aktie styrs av värdeförändringar

Sektorernas nyckeltal att bevaka finns under `kpis` i `data/sectors.json` och läses med
`validate.load_sector_kpis()`.

### Rapportutfall (`/rapportutfall`, `scripts/results.py`)

Veckokörningen tar fram nyckeltal ur veckans rapporter med `scripts/run_results.ps1`. Veckans sida visar dem under
fliken **Rapporterade bolag**.

1. `report_list.py <vecka>` listar veckans rapporter för bolag i listan, en per bolag. Den läser både Actions- och
   morgonrådatan. Ett meddelande räknas som rapport om något av följande gäller:
   - Rubriken säger det: "delårsrapport", "Q3-rapport", "resultat för tredje kvartalet" och liknande.
     Engelska rubriker räknas också: "interim report", "quarterly report", "half-year report" och "nine-month
     report". Arctic Papers "consolidated quarterly report for Q3 2026" missades före 2026-11-05.
   - Kalenderregeln uppfylls, för rubriker som bara är en rubrikmening ("Saabs resultat Kv3 2026: …"). Bolaget står i
     kalendern samma dag, enligt dagens morgonrapport eller veckans kalender. Meddelandet kommer från bolaget självt
     (MFN- eller Cision-avsändaren, aldrig en analytiker). Texten nämner minst två rapportnyckeltal och
     rapportperioden.

   En post med rapportrubrik går före en kalenderträff samma dag. Inbjudningar, datumbesked ("…publicerar rapport den
   21 oktober"), preliminära siffror och resultatvarningar räknas aldrig. Rapporterna delas in i omgångar om 20, med
   sektorns nyckeltal plus nettoomsättning och resultat per aktie.
2. `/rapportutfall <vecka> <omgång>` körs med Claude Code (`--model sonnet`) i läget `dontAsk`. Det får bara läsa,
   skriva i `data/results/` och köra `report_list.py` och `validate.py`. Resultatet hamnar i
   `data/results/<vecka>/omgang-<N>.json`. En godkänd omgång körs inte om. Omgången valideras per rapport: underkänns
   enskilda rapporter körs bara de om en gång direkt (`/rapportutfall <läge> <N> endast <tickrar>`), och är filen
   oanvändbar körs hela omgången om. Det som fortfarande är underkänt tas inte med men listas med orsaken under
   "Underkända av valideringen" (`rejected` i resultatfilen); omgångens godkända rapporter tas med ändå.
   Saknar morgonens resultatfil fortfarande en omgång eller rapport, görs steget om vid nästa utlösare.
3. Valideringen (`scripts/validate_results.py`) kontrollerar:
   - att citatet finns ordagrant i rapporten och har högst 25 ord
   - att årets och föregående års tal, och en eventuell procentsats, står i citatet
   - att procentsatsen stämmer med värdena
   - att enheten passar nyckeltalet
   - att perioden stämmer: närmaste periodangivelse före värdet, även inne i citatet, avgör om det är kvartal,
     året hittills eller helår
**Morgonkörningen** gör samma sak varje handelsdag för rapporter sedan förra morgonen (läge `<datum>`):
- tidsfönstret sparas i `data/results/morning/<datum>/window.json`
- rapporterna läses ur både `data/raw/` och `data/morning/raw/`
- utfallen visas överst i morgonrapporten
- om Claude-steget fallerar byggs morgonrapporten ändå

Måndagens körning (läge `<vecka>`) tar bara de bolag som morgnarna missat och slår sedan ihop allt i veckans fil.

4. `results.py <vecka|datum>` slår ihop omgångarna och räknar förändringen mot föregående år. Den jämför resultat per aktie
   och omsättning för kvartalet med Yahoos konsensus från dagen före rapporten (aldrig samma dag eller efter), om valutan stämmer och prognosen
   gäller samma rapport. Inom ±2 % räknas som "i linje". Har konsensus varningen "stor förändring, få analytiker"
   (över ±50 % mot fjol från färre än 3 analytiker) blir bedömningen "osäker konsensus" i stället för över/under.
   Procent mot förväntan visas inte heller i följande fall, i den här ordningen:
   - **Bolagshändelse:** bolaget har en känd bolagshändelse under året (`investigated` eller en justerad händelse
     under `actions` i `data/corporate_actions.json`). Sidan visar "bolagshändelse påverkar jämförelsen".
   - **Teckenbyte eller nära noll:** utfall och förväntan har olika tecken, eller det ena värdet är mindre än en
     tiondel av det andra. Båda värdena visas.
   - **Kontrollera:** avvikelsen är över ±50 % utan någon av förklaringarna. Båda värdena visas.

   Per aktie i eurocent eller öre räknas om till euro eller kronor före jämförelsen.

   Anger rapporten ett justerat resultat per aktie för kvartalet ("justerat", "underliggande", "exklusive
   jämförelsestörande poster" o.d.) tas det fram som ett eget nyckeltal, med ett citat som innehåller ordet. Det är
   det som jämförs med förväntan, eftersom Yahoos förväntan oftast gäller justerat resultat. Annars jämförs det
   redovisade. Sidan visar vilket som användes ("Justerat resultat per aktie mot förväntan"). Förändringen mot
   fjolåret för resultat per aktie gäller alltid det redovisade.
   Filen säkerhetskopieras med `backup_week.py`.

Provkörning W42 (11 rapporter, en omgång): 1,4 minuter, motsvarande 0,29 USD till API-pris med Sonnet.

### Kurs mot vinst (`scripts/valuation.py`)

`valuation.py <vecka>` skriver `data/valuation/<vecka>.json`. Veckans sida visar den under fliken **Kurs mot vinst**,
från årets början till veckans slut:
- kurs i år, och mot OMX Stockholm PI
- vinst per aktie rullande 12 månader vid årets början och nu
- P/E vid båda tidpunkterna och förändringen
- en tolkning: P/E upp mer än 10 % = "kursen före vinsten", ned mer än 10 % = "vinsten före kursen", annars "i takt"

Underlaget:
- **Vinsten** är summan av de fyra senaste rapporterna i Yahoos `earnings_dates`. De måste hänga ihop, med 45–135
  dagar mellan, och den senaste får vara högst 135 dagar gammal. Det kan vara justerad vinst, men samma definition
  används vid båda tidpunkterna.
- **P/E visas inte för:** fastighetsbolag, investmentbolag (kolumnen `typ` i `instruments.csv`), bolag med förlust,
  bolag som redovisar i annan valuta och bolag med för kort vinsthistorik. P/E över 100 visas som "över 100".

**Bolagshändelser:** en enskild dag i år med kursrörelse över ±40 % kräver en verifierad post i
`data/corporate_actions.json`. En post förklarar rörelsen bara om den ligger exakt på bolagets ex-dag; då justeras
kurserna före med faktorn. Tills dess visas varken kurs i år eller P/E, bara "kontrollera bolagshändelse".

En post med faktor 1,0 betyder att rörelsen är verklig och verifierad, till exempel efter en rapport. Den justeras inte
men flaggas inte heller.

**Verifierade** (`actions`):
- **Cyncly:** extrautdelning 13,50 kr per aktie, första dag utan rätt 14 september. Justeras.
- **Nelly:** Q1-rapporten 28 april. Verklig rörelse.
- **Net Insight:** vinstvarning 6 juli kl. 19:10. Verklig rörelse.

**Kända men inte justerbara** (`investigated`). En post med `label` och `yahoo_dates` visar etiketten i stället för
"kontrollera bolagshändelse", men varken kurs i år eller P/E:
- **Electrolux:** företrädesemission, ex-dag 28 maj, men Yahoos fall ligger 19 maj.
- **Volati:** avknoppning av Salix, ex-dag 10 juni, men Yahoos fall ligger 8 juni.
- **Intrum:** företrädesemission. Fallet ligger 1 juni, före stämmans beslut.
- **Morrow Bank:** omnotering från Oslo 9 januari. Det finns inga handelskurser i Stockholm före den dagen.

**Noterade under året** (`listings`, med verifierad första handelsdag) visas som "noterad under året (dag)" i
stället för "kurs saknas". Det gäller Linjemontage (25 sep), Tången Industrikapital (12 juni), Silex (7 maj), Public Property Invest (20 maj), Octave
(25 maj), Stockholm Nordtech (10 juni) och Salix (15 juni). Sampo räknas inte dit, eftersom bolaget handlats som
depåbevis sedan 2022. Yahoos serie för A-aktien börjar först 31 mars, så det står "kurs saknas".

**Nya försök mot Yahoo:** alla hämtningar från Yahoo görs upp till tre gånger med 2 sekunders paus, via
`scripts/retry.py`. Det gäller vinsthistorik, konsensus, rapportdatum och kurser. Varje misslyckat försök loggas på
stderr, till exempel `[försök 1/3] VICO.ST (vinsthistorik): KeyError – nytt försök om 2 s`. Batchhämtningen av kurser
hämtar om de tickers som saknas i svaret.

Veckokörningen kör `valuation.py` före `signals.py`, eftersom signalen "P/E +30 % i år" bygger på den.

### Signaler (`scripts/signals.py`)

`signals.py <vecka>` skriver `data/signals/<vecka>.json` (git-ignorerad) för alla bolag i `instruments.csv`.
Veckans sida visar den under fliken **Signaler**, en sorterbar tabell där filtret "bara bolag med signal denna vecka"
är förvalt. Kursdatan hämtas i ett enda batchanrop till Yahoo (yfinance) för hela listan och jämförelseindexet. Ton
kommer ur veckofilen och insyn ur analysfilen. Veckokörningen skapar filen efter sammanfattningen och
säkerhetskopierar den med `backup_week.py`. Om du kör `/sammanfatta-veckan` manuellt kör du `signals.py` efteråt.

| Signal | Villkor |
|---|---|
| Insyn | insynstransaktioner över 100 000 kr under veckan (från `registers.py`) |
| Blankning | bara äldre veckor (till 2026-11-11): ändrad sammanlagd blankning minst 0,5 procentenheter; räknas inte som stark |
| Avviker mot index | nyhetens ton och kursen mot index går åt olika håll (samma regel som på aktiekorten) |
| Stor rörelse mot index | veckans kurs skiljer sig mer än ±5 % från index (bara aktier i kronor) |
| P/E +30 % i år | P/E har stigit minst 30 % sedan årets början (ur Kurs mot vinst) |
| Hög omsättning | veckans snittomsättning minst 2 gånger snittet för de 20 handelsdagarna före |
| Nära 52 v högsta/lägsta | fredagens stängning högst 2 % från 52-veckorshögsta respektive -lägsta |

Hög omsättning räknas på veckans snitt, inte på största dagen. I W42 gav största dagen 74 av 266 bolag och
veckosnittet 20. Trösklarna sparas i filen, och valideringen räknar om signalerna från värdena. Jämförelsen mot index
görs bara för `.ST`-tickers, som antas vara i kronor. "Starka signaler" är minst två signaler, eller minst en av insyn,
avviker mot index, nära 52 v högsta/lägsta och P/E +30 % i år; blankning räknas inte (sedan 2026-11-11, också i gamla
veckor).

### Handelsbanken: rapporter som laddas ner för hand (`scripts/hb_manual.py`, `scripts/run_hb.ps1`)

Handelsbankens Morgonrapport (PowerPoint) och Fastighetsrapport (PDF) har ingen dokumenterad väg för automatisk
hämtning. Villkoren säger att rapporterna inte får mångfaldigas eller spridas utan skriftligt tillstånd
(Handelsbanken Research, Disclaimers, Macro). Därför gäller följande:
1. **Du laddar ner rapporten** och lägger filen i arbetskopians `data\hb_manual\` (`.pptx` eller `.pdf`).
   - Morgonrapporten finns på `handelsbanken.researchonline.se/macro/publications/mgmote`.
   - Fastighetsrapporten finns på `handelsbanken.se/sv/foretag/placera/fastighetsrapporten`.
2. **Var mappen läses:** vid morgonkörningen (varje utlösare, också när morgonen redan är klar), vid
   Bollingerkontrollerna 09:20 och 13:20 och vid "Uppdatera nu".
3. **Sammanfattningen:** en ny fil (känd på innehållets SHA-256) sammanfattas en gång.
   - Texten tas ut med `python-pptx` respektive `pypdf` till `data\hb\work\` och tas bort efteråt.
   - Claude Code (Sonnet, `/hb-sammanfatta`, läget `dontAsk`, skriver bara i `data/hb/`) skriver sammanfattningen
     med egna ord.
   - Fastighetsrapporten ska ha huvudbudskap, synen på räntor och på värderingar, delsegment och bolag ur
     `instruments.csv`.
4. **Kontrollen** (`hb_manual.check`) innan något sparas:
   - inga citattecken och ingen följd om 8 ord ur rapporten
   - märkningen "manuellt tillagd" och länken till källsidan
   - rapporttyp och datum, för Morgonrapporten datumet i filnamnet ("261111 Final.pptx")
   - bolagen finns i `instruments.csv`
   - inga ord som köp, sälj eller kursmål

   Högst två Claude-försök per körning och tre körningar per fil.
5. **Bara sammanfattningen sparas**, i rådatarepot (`data/raw/hb/<id>.json`). Filen, den utdragna texten och citat
   hamnar aldrig i något repo. `data/hb_manual/` och `data/hb/` är git-ignorerade, och `data\hb` är en riktig mapp i
   driftkopian eftersom Claude skriver där.
6. **Startsidan** visar sammanfattningarna överst med rapportens datum (`src/lib/hb.ts`): Morgonrapporten i 3
   dagar, Fastighetsrapporten i 200. Under varje sammanfattning finns märkningen och länken.

Loggar i `logs\hb\`.

**Podden** Morgonrapporten: morgonrapporten har en fast länk till Handelsbankens sida för podden
(`handelsbanken.se/sv/foretag/kund-hos-oss/nyhetsbrev/morgonrapport`), utan dagens titel. Poddens flöde och ljud
hämtas inte: flödet ligger hos Spreaker, vars villkor förbjuder automatisk hämtning, nedladdning, bearbetning och
användning av innehållet med AI. Ljudfilerna på `api.spreaker.com` är dessutom spärrade i robots.txt. Den automatiska
hämtningen av flödet (`scripts/podcast.py`, 2026-11-11) är borttagen.

### Morgonrapport (`scripts/morning.py`)

`morning.py` skriver `data/morning/<datum>.json` (git-ignorerad) varje handelsdag, utan Claude. Startsidan visar den
senaste morgonrapporten överst, med veckan och flikarna under. Om den inte är dagens rapport, till exempel på helgen
eller före 08:10, står det så under rubriken med datum. Varje dags rapport finns också på `/morgon/` och
`/morgon/<datum>/`. Rapporten innehåller:

**Kvällens bygge** (sedan 2026-11-18, `morning.py --kvall`, `scripts/run_evening.ps1`): efter eftermiddagskörningen
17:45 (anropas från `run_update.ps1`), med ett nytt försök 21:00 (uppgiften VeckansFinansKvall), byggs nästa
handelsdags kursdel (kurser och kurssignaler, `data/morning/kvall/<datum>.json`), swinglistan och utvärderingens
uppföljning med dagens stängning, med ett batchanrop. En försenad 21:00-uppgift (som tas igen nästa morgon) avslutar tyst,
utan rad i loggen, liksom på börsens stängda dagar. Swinglistan skrivs bara när dagens kurser finns för minst 90 %
av bolagen. Morgonen tar sedan nyheter, insyn, rapportkalendern, konsensus, rapportutfall och det som saknas från
kvällen: kursdelen hämtas bara om kvällens fil saknas eller är ofullständig, och swinglistan byggs bara om den inte
redan finns med förra handelsdagens stängning.

- **Rapporter i dag** ur rapportkalendern. Kalendern för innevarande vecka skrivs om varje morgon.
- **Pressmeddelanden** för bolag i listan sedan förra handelsdagen kl. 17:30, utan rutinmeddelanden. Bolag som
  rapporterar i dag står först.
- **Insyn** publicerad sedan förra handelsdagen, med samma filter som veckoanalysen.
- **Kurser** (dagsdatans datum): bolag med minst 2 gånger snittomsättningen eller högst 2 % från
  52-veckorshögsta/-lägsta.

**Kursdatumet kommer alltid ur datan** (`signals.data_day`). Datumet är den senaste dagen som minst 90 % av bolagen
har en kursrad för, inte det senaste datumet hos något bolag. Det gäller både morgonrapportens kursdel och fliken
Swing, som räknar alla bolag på den dagen.
- Bakgrund: Yahoo har ofta inte gårdagens rader för svenska aktier kl. 08:10, bara för ett fåtal bolag och index.
  Tidigare togs datumet från de bolagen. Kursdelen visade då gårdagens datum men bara 1–2 bolag med kurssignal, och
  Swing visade dagen före under gårdagens datum.
- Felet fanns alla vardagar utom måndagar från 20/10 till 5/11 2026 (på måndagar fanns fredagens kurser). Kursdelen i
  de morgonrapporterna och swingfilerna 30/10, 3/11 och 5/11 byggdes om 2026-11-05 med rader före respektive dag.
- Filerna har `expected_day` (förra handelsdagen) och `coverage`: antal bolag med kursrad för datans dag respektive
  förra handelsdagen.
- Saknas gårdagens kurser hämtar `run_morning.ps1` bara kurserna igen (`morning.py --bara-kurser`) var tionde minut
  till 09:10, och bygger sidan efter varje försök. Sidan visar under tiden datans datum och en varning ("Kurserna
  gäller tisdag 3 nov, inte förra handelsdagen …").
- Kursreaktionen räknar varje bolags kurs på reaktionsdagen och flaggar bolag som saknas. Den har inte haft felet.
  Veckans signalöversikt byggs på måndagar, när fredagens kurser finns.

MFN, Cision, Riksbanken och FI hämtas lokalt till `data/morning/raw/`, med en hämtning per källa och körning. De
hämtas aldrig till `data/raw/`, som är klonen av det privata repot. GitHub Actions schemalagda jobb kan komma timmar
för sent: FI-jobbet "06:37" har committats 10:45–11:15, så morgonrapporten kan inte vänta på dem. Avsändaren av ett
pressmeddelande avgörs av MFN:s eller Cisions bolagsslug, inte av namn i rubriken. Annars skulle till exempel
"Catena Media" räknas som Catena.

### Swing (`scripts/swing.py`, `scripts/swing_history.py`)

Fliken **Swing** är ett informationsverktyg. Den uppdateras varje morgon av `morning.py` med morgonrapportens
dagsdata, utan extra hämtning, och skrivs till `data/swing/<datum>.json`, som är git-ignorerad.

**Lägesmått per bolag**, vid förra handelsdagens stängning:
- kurs mot 20- och 50-dagars glidande medelvärde
- RSI(2) och RSI(14)
- ATR(14) i procent av kursen
- omsättning mot snittet för de 20 dagarna före
- handelsdagar sedan senaste rapporten, med utfall mot förväntan

**Etiketterna** beskriver vad som hänt, och valideringen underkänner ord som uppmanar till köp eller försäljning:
- utbrott över 20-dagarshögsta, med eller utan hög omsättning (≥ 2×)
- RSI(2) under 10 eller över 90
- trend upp eller ned (kurs, 20- och 50-dagars MA i ordning)
- vid övre Bollingerband: gårdagens stängning vid eller över snittet av de 20 senaste stängningarna plus
  2 standardavvikelser (`bb_upper_pct`)
- golden cross / death cross: 50 dagars MA har korsat upp över (ned under) 200 dagars MA någon av de 10 senaste
  handelsdagarna, med antal dagar sedan korsningen (`ma_cross`, `ma_cross_days`). I historiken 24 okt 2025 – 27 okt
  2026 gick bolag med golden cross bättre än index efter 5 dagar i 45,9 % av fallen (± 2,2, n = 1 926) och med death
  cross i 49,3 % (± 2,3, n = 1 805), mot 47,1 % för alla dagar.
- efter rapport, över eller under förväntan, inom fem handelsdagar

Tabellen kan sorteras och filtreras per etikett och har fast rubrikrad.

Bolag utan rad i tabellen står i en rad ovanför den, i stället för att bara saknas: "Yahoo saknar kursdata"
(`missing`, `no_data`), för kort kurshistorik med antalet handelsdagar (`short_history`), och avnoterade bolag med sista
handelsdag och länk till källan (`delisted`, ur `instruments.csv`).

**Historiken** under tabellen kommer från `scripts/swing_history.py` (`data/swing/history.json`). Den räknas med samma
mått och etiketter på det senaste årets dagsdata, ett batchanrop till Yahoo, och visar hur ofta aktien gått bättre än
index efter 2 och 5 handelsdagar, med antal fall och jämfört med alla aktie-dagar.

Testet 20 okt 2025 – 21 okt 2026 gav ingen etikett som klart slår alla dagar: utbrott med hög omsättning 49,3 % mot
47,3 % efter 5 dagar, ± 3,6 procentenheter. Rapportetiketterna har för få fall, eftersom utfall mot förväntan bara
finns sedan oktober 2026. Historiken räknas om i måndagens veckokörning (`run_weekly.ps1`), så rapportetiketterna
får fler fall efter hand.

#### Stöd och motstånd (`scripts/levels.py`)

Fliken visar för alla bolag närmaste stöd under och närmaste motstånd över gårdagens stängning. Kurserna är justerade
som övriga mått.
1. **Vändpunkter:** de senaste 120 handelsdagarna. En botten är en dag vars low är lägst bland de 3 dagarna före och
   de 3 efter; en topp är en dag vars high är högst bland samma dagar. De 3 sista dagarna kan inte bli vändpunkter.
2. **Zoner:** alla vändpunkter, bottnar och toppar, sorteras efter pris. En zon börjar vid den lägsta, och nästa
   punkt tas med så länge den ligger högst 1 ATR(14) över zonens nedre kant. Antalet vändningar är antalet punkter i
   zonen.
3. **Stöd och motstånd:**
   - En zon under stängningen är stöd och en zon över är motstånd. Ligger stängningen i zonen avgör zonens mitt.
     En bruten topp blir alltså stöd och en bruten botten motstånd.
   - 20 EMA, 50 MA och 200 MA räknas som stöd under kursen och motstånd över.
4. **Per bolag:** närmaste stöd (avstånd till dess övre kant) och motstånd (till dess nedre kant), i procent och i
   ATR.
5. **I strategikolumnerna för Pullback i trend:**
   - Fliken har ett enda R, strategins: referensen (triggernivån vid vändsignal, annars gårdagens stängning) minus
     strategins stopp. Stoppet, 2R, 3R, Bollingerbandet, motståndet och rangkriterierna räknas med det.
   - Alternativt stopp under stöd: stödets nedre kant minus 0,1 ATR, visat med avståndet från referensen i procent
     ("alt. stopp under stöd 97,35 (0,8 %)"). Det har inget eget R.
   - Motstånd i R: (motståndets nedre kant − referensen) / R, samma mått som rangkriteriet (`room_r`). Ligger
     stängningen inne i motståndszonen räknas det i stället till zonens övre kant, där zonen tar slut.
   - Före 2026-11-09 räknades motståndet i R på kolumnen med stoppet under stödet (triggernivån minus det stoppet),
     så att sidan kunde visa "Motstånd 3,2 R" medan rangkriteriet hade 1,4 R. Äldre swingfiler har kvar det
     måttet (`sr.resistance_r`); det kontrolleras där det finns men visas inte.
   - Ligger stängningen inne i en zon (`inside` i filen) står "inne i motståndszon X–Y" eller "inne i stödzon X–Y"
     i stället för bara zonens kant.

Valideringen kontrollerar:
- att stödets övre kant inte ligger över motståndets nedre kant
- att stoppet ligger under stödet
- att motståndet i R stämmer, till rätt kant (rangordningens `room_r`; i äldre filer också `sr.resistance_r`)
- att "inne i zonen" bara gäller zoner med avståndet 0

Ett medelvärde inne i en zon räknas inte som egen nivå.

Historiktestet nedan räknar som förut med motståndets nedre kant ("motstånd minst 2R bort"). Ligger kursen inne i
motståndszonen klarar fallet alltså aldrig filtret.

**Test i historiken:** Pullback-fall med en stödzon högst 1 ATR under stängningen och närmaste motstånd minst 2R över
referensen, mot övriga fall. Strategins egen R och 2R-nivå används. Stödet räknas bara med zoner, eftersom rekylen
till 20 EMA eller 50 MA annars alltid ger ett stöd nära. Resultatet 27 okt 2025 – 28 okt 2026, utan courtage, omräknat
2026-11-05 efter rättningen av medelvärden inne i en zon (se fliken Swing, "Stöd och motstånd"):

| | Avgjorda fall | 2R före stoppet | Snitt per fall |
|---|---|---|---|
| Stöd nära och motstånd minst 2R bort | 237 | 31,2 % (± 5,9) | +0,13 R |
| Övriga | 1 463 | 33,9 % (± 2,4) | +0,01 R |

Kombinationen nådde alltså inte 2R oftare, och skillnaden ligger väl inom osäkerheten. Snittet per fall är högre,
men på 237 fall.

Före rättningen (24 okt 2025 – 27 okt 2026) var siffrorna 30,9 % (230 fall, +0,04 R) mot 33,4 % (1 457 fall, −0,00 R).
Då kunde ett medelvärde inne i en zon räknas som egen nivå, så att stödet hamnade över motståndet (Beijer Alma
2026-11-05: stöd 303,21 och motstånd 302,49). Valideringen underkänner nu ett stöd vars övre kant ligger över
motståndets nedre kant.

**Rang (flest kriterier, `scripts/ranking.py`):** kandidaterna får en poäng per uppfyllt kriterium, räknat på
gårdagens stängning:
1. vändsignal
2. närmaste motstånd minst 2R bort, eller inget inom 120 dagar
3. kursen i eller högst 1 ATR över en stödzon
4. minst 1R kvar till övre Bollingerbandet
5. stoppet högst 1,5 ATR bort
6. 50 MA stigande senaste 20 dagarna

Vid lika poäng kommer mest utrymme till motståndet i R först. Kolumnen "Rang" visar 1–5 för de fem med flest kriterier,
antalet kriterier under, och de uppfyllda kriterierna som tooltip. Med strategin vald sorteras tabellen på rang. Sidan
kallar det "flest kriterier", aldrig "bäst", och valideringen räknar om kriterier, poäng och rangordning.

Historiken (29 okt 2025 – 30 okt 2026, utan courtage) rangordnar fallen som startar samma dag på samma sätt. 165 av
250 dagar hade fler än fem fall:

| | Avgjorda fall | 2R före stoppet | Snitt per fall |
|---|---|---|---|
| De fem med flest kriterier per dag | 1 034 | 32,7 % | +0,04 R |
| Övriga | 664 | 35,1 % | −0,02 R |

De fem med flest kriterier nådde alltså inte 2R oftare. Andelen steg inte heller med antalet kriterier: 2 kriterier
gav 40,7 % (302 fall), 4 kriterier 31,1 % (608) och 5 kriterier 31,6 % (237). Rangen är ett sätt att ordna listan,
inget belägg för bättre utfall.

#### Bollinger under dagen (`scripts/bollinger.py`, `scripts/run_bollinger.ps1`)

Uppgiften **VeckansFinansBollinger** kör vardagar 09:20 och 13:20, utan Claude.
- Varje kontroll gör ett batchanrop till Yahoo för alla bolag i listan. Kurserna är fördröjda ca 15 minuter, och
  det står i notisen och på sidan.
- Övre bandet: snittet av de 20 senaste stängningskurserna plus 2 standardavvikelser (populationens), med den
  aktuella kursen som den tjugonde.
- Windows-notisen gäller bara kandidaterna i strategierna Pullback i trend, Rekyl efter Bollingerutbrott och
  Momentum-utbrott (VCP):
  ändringarna i "Status i dag" sedan föregående kontroll, och de som ligger vid eller över övre bandet med
  avståndet i R ("3,4 R över", "vid bandet"). Ett klick öppnar sidan.
- **Pullback-kandidaterna** är bolagen med en etikett ur strategin Pullback i trend i dagens swingfil. För dem räknas
  båda banden med dagens kurs. Resultatet blir kolumnen "Bollinger" i fliken Swing när strategin är vald, med
  kontrollens tid. Kolumnen visar:
  - %B, kursens läge mellan banden: (kurs − undre) / (övre − undre), där 0 är undre bandet och 1 övre
  - övre bandets nivå
  - avståndet till övre bandet i R: (övre − kurs) / R, med R = referens − stopp ur swingfilen
  - ⚠ när kursen är vid eller över övre bandet

  Före dagens första kontroll visar kolumnen gårdagens stängning, ur swingfilen (`pullback.bollinger`).
- **Status i dag** (kolumnen i fliken Swing, `pullback.rows[].today` i kontrollfilen) räknas ur samma hämtning:
  dagens high, low och senaste kurs mot triggernivån (gårdagens high), strategins stopp och R, och 50 dagars MA.
  I prioritetsordning:
  - "Ogiltig: under stopp": dagens low under stoppet
  - "Ogiltig: under 50 MA": senaste kursen under 50 MA
  - "Sen: mer än 1R över trigger": senaste kursen över triggernivån + 1 R
  - "Trigger bruten": dagens high över triggernivån, med tiden för kontrollen där det syntes första gången (den
    exakta tiden är okänd)
  - "Väntar på trigger": dagens high högst triggernivån

  Ogiltiga kandidater sorteras sist i tabellen, oavsett kolumn. Notisen listar ändringarna sedan föregående kontroll
  samma dag (vid 09:20 sedan morgonen, då alla räknas som väntande). Valideringen räknar om statusen ur de sparade
  kurserna. Före 09:20 står "–".
- Kontrollen sparas i `data/bollinger/<datum>-<hhmm>.json` (git-ignorerad) och uppdaterar fliken Swing. Listorna
  över alla bolag vid eller nära övre bandet (`over`, `near`) finns kvar i filen. Avsnittet "Bollinger under dagen"
  på startsidan och listorna i notisen togs bort 2026-11-11; ⚠ vid varje kandidat i Swing finns kvar.
- Inget körs på börsens stängda dagar eller utanför 09:00–17:30. En missad kontroll tas inte igen senare.
- Logg i `logs/bollinger/`.

Etiketten "Vid övre Bollingerband" ovan räknas på samma sätt men på gårdagens stängning. I historiken gick den
bättre än index efter 5 dagar i 48,3 % av fallen, mot 47,1 % för alla dagar.

#### Strategin "Pullback i trend" (`scripts/pullback.py`)

Strategin är ett val under "Strategi" i flikens rullista. Den visar bolagen med någon av strategins två etiketter och
strategins kolumner. Mått som strategin inte använder (RSI, omsättning) döljs då, så att tabellen ryms.
Reglerna gäller förra handelsdagen, med kurser justerade som övriga mått. Öppningskursen hämtas i samma batchanrop som
resten av dagsdatan.

1. **Trend:** stängningen över 50 och 200 dagars MA, och 50 dagars MA över 200 dagars MA. Kräver 200 handelsdagar.
2. **Rekyl i trend:** dagens low högst 1 % från 20 dagars EMA eller 50 dagars MA, och stängningen över samma nivå.
   Når rekylen båda nivåerna används den lägre.
3. **Rekyl med vändsignal:** dessutom en hammer eller bullish engulfing. Triggernivån är dagens high.
   - Hammer: nedre skuggan minst 2 × kroppen, och övre skuggan högst 25 % av dagens spann.
   - Bullish engulfing: förra dagen röd och dagen grön, och dagens kropp omsluter förra dagens.
4. **Nivåer per bolag:**
   - Referens: triggernivån vid vändsignal, annars stängningen.
   - Stopp: lägsta low sedan den högsta toppen de senaste 10 dagarna, eller MA-nivån om den ligger lägre.
   - Avstånd till stoppet (1 R) i procent och i ATR(14).
   - Föregående topp: högsta high på 60 dagar.
   - 2R och 3R: referensen plus två respektive tre R.
5. **Historik** (`history.json` → `pullback`): varje dag med etiketten det senaste året, ett fall i taget per bolag.
   - Start: nästa dags öppning. Vid vändsignal i stället när triggernivån nås inom 3 dagar, annars räknas fallet som
     ej utlöst.
   - Avgjort när 2R eller stoppet nås. Nås båda samma dag räknas stoppet först.
   - Utan avgörande efter 60 dagar räknas fallet som öppet.
   - Courtage, spread och glidning ingår inte.
   - Samma fall räknas också med marknadsfilter: bara när OMX Stockholm PI ligger över sitt 50- och 200-dagars MA.

Etiketterna och strategins namn valideras som övriga etiketter, utan uppmanande ord. Nivåerna kontrolleras inbördes:
stoppet ligger under referensen och högst på MA-nivån, 2R och 3R stämmer, och triggernivån är dagens high.

Testet 24 okt 2025 – 27 okt 2026, utan courtage. Med 2R måste mer än 33,3 % av fallen nå 2R först för att gå jämnt ut.

| | Avgjorda fall | 2R före stoppet | Snitt per fall |
|---|---|---|---|
| Rekyl i trend | 1 497 | 32,7 % (± 2,4) | −0,03 R |
| Rekyl med vändsignal | 189 | 36,5 % (± 6,9) | +0,17 R |
| Båda | 1 686 | 33,1 % | +0,00 R |
| Båda, med marknadsfilter | 1 383 | 31,3 % | −0,05 R |
| Rekyl med vändsignal, med marknadsfilter | 157 | 33,8 % (± 7,4) | +0,09 R |

Marknadsfiltret gjorde utfallet sämre. Indexet låg över båda medelvärdena 187 av 252 dagar, så filtret tog bara bort
ungefär en fjärdedel av fallen, och de fallen gick bättre än genomsnittet. Vändsignalen ligger över jämviktsnivån, men
osäkerheten är för stor för att skilja den från rekyler utan vändsignal. Fallen är dessutom inte oberoende, eftersom
många infaller samma dagar.

**A-läge** (`pullback.a_level`, `a_level` per kandidat i swingfilen): nivån överst i strategin, för kandidater som
uppfyller alla fem kraven:

1. Kursen (justerad stängning) upp 15–50 % mot för 126 handelsdagar (6 månader) sedan.
2. Minst 8 % under både 52v-högsta och rekordnivån (högsta stängningen de 52 veckorna respektive någonsin, dagen
   inräknad; rekordnivån ur `data/peaks/records.json`, annars den högsta stängningen i den hämtade kurshistoriken).
3. Stängningen 2–5 % under den högsta stängningen de 5 handelsdagarna före ("senaste toppen"), toppen 1–5 dagar bort.
4. Lägre snittomsättning under nedgången (dagarna efter toppen) än de 20 handelsdagarna fram till toppen.
5. Ingen rapport enligt rapportkalendern de 5 närmaste handelsdagarna (dagen sidan gäller och 4 till; saknas
   kalendern för en vecka i fönstret räknas kravet som ej uppfyllt).

Med strategin vald visas A-lägena överst och övriga kandidater hopfällda under ("Visa övriga kandidater"); utan
A-läge visas alla. Muspekaren över "A-läge" visar kraven med ✓/✗ och mätvärdena. A-läget påverkar inte rangen.
Historiken (`a_level` under `pullback` i `history.json`) delar upp samma fall på A-läge och övriga, med 2R eller
stoppet först och rörelsen mot index efter 5 och 20 dagar; rapportkravet prövas inte där (historiken saknar
kalendern). Utvärderingen (`pullback_a` i sammanställningen) jämför andel lyckade och dåliga och snittet mot index
efter 5 dagar; ögonblicksbilder från före A-läget fylls i efterhand med samma regler (`a_level_filled`).
Körningen 2026-12-01 (historiken t.o.m. 2026-11-23, ett år): 44 fall i A-läge mot 1 784 övriga; 2R före stoppet i
43 % av de avgjorda mot 35 %, snitt +1,2 % mot +0,1 % per avgjort fall; bättre än index efter 5 dagar 61 % (snitt
+1,0 pe) mot 51 % (0,0 pe), efter 20 dagar 70 % (+2,6 pe, 40 fall) mot 51 % (+0,2 pe). Utvärderingen (Pullback-
uppgångar sedan 2026-10-28, A-läget ifyllt i efterhand): 2 av 10 lyckade i A-läge mot 27 av 174 (16 %), för få fall.

#### RSI och Stoch RSI i strategivyerna (`scripts/momentum.py`)

I båda strategierna visar kolumnen Ingång RSI(14) och Stoch RSI (3, 3, 14, 14) som %K/%D. ⚠ visas när RSI(14) är
över 70 eller Stoch RSI %K över 80.
- RSI(14) räknas med Wilders utjämning, som swingfilens `rsi14`.
- Stoch RSI är (RSI − lägsta RSI) / (högsta − lägsta) över 14 dagar. %K är 3 dagars medel av det, och %D 3 dagars
  medel av %K.
- Morgonens swingfil räknar på gårdagens stängning (`momentum` per kandidat).
- Bollingerkontrollerna 09:20 och 13:20 räknar om med dagens kurs som sista värde (`momentum` per rad i kontrollfilen),
  och cellen visar kontrollens tid.
- Kontrollen hämtar därför 400 dagars dagsdata i stället för 45, i samma batchanrop.
- Värdena påverkar inte rang, krav eller status.

#### Strategin "Rekyl efter Bollingerutbrott" (`scripts/bbrekyl.py`)

Det andra valet under "Strategi" i flikens rullista, på samma dagsdata och med samma justerade kurser.
1. **Utbrottsdag:** en av de 7 handelsdagarna före gårdagen där stängningen låg över övre Bollingerbandet (20 dagar,
   2 standardavvikelser), omsättningen var minst 1,5 gånger snittet för de 20 dagarna före och stängningen låg över
   50 MA. Finns flera gäller den senaste. Var utbrottsdagen reaktionsdag för en rapport står "rapportdag" med utfallet
   mot förväntan.
2. **Rekyl:** gårdagens low ligger högst 1 % från mittbandet (20 dagars MA) eller 20 EMA, eller mellan dem. Ingen
   stängning sedan utbrottet under utbrottsdagens low eller under mittbandet.
   **Volymvillkor**, visade med ✓/✗ och siffrorna i kolumnen "Utbrott och rekyl". r2 är krav, de andra är
   rangkriterier (`required_rules` i trösklarna):
   - r1 (rangkriterium): utbrottsdagens omsättning minst 2× 20-dagarssnittet
   - r2 (krav): ingen röd dag i rekylen (stängning under öppningen) med omsättning över 1,5× den dagens
     20-dagarssnitt
   - r3 (rangkriterium): snittomsättningen under rekyldagarna under 20-dagarssnittet före utbrottsdagen
   - r4 (rangkriterium): omsättningen på uppdagar i rekylen (stängning över föregående dags) minst lika stor som på
     neddagar (oförändrade dagar räknas inte)

   En kort stund 2026-11-10 var alla fyra krav, med utbrott minst 2×. Det gav för få fall (se historiken nedan).
3. **Vändsignal** som i Pullback (hammer, bullish engulfing). Triggernivån är gårdagens high, annars är gårdagens
   stängning referens.
4. **Nivåer:** stopp vid rekylens lägsta low, mål vid utbrottets högsta high (med avståndet i R), 2R, 3R och övre
   bandet. R = referens − stopp, samma R överallt.
5. **Rang:** en poäng per kriterium (8): vändsignal, r1, r3, r4, utbrottets high minst 2R bort, minst 1R kvar till
   övre bandet, stoppet högst 1,5 ATR bort, 50 MA stigande. Vid lika poäng mest utrymme till utbrottets high.
6. **Status i dag** vid Bollingerkontrollerna 09:20 och 13:20 (`bbrekyl` i kontrollfilen), med samma statusar som
   Pullback, och notisen tar med ändringarna. Under statusen står dagens omsättning hittills mot normalt vid samma
   tid: summan av dagens 15-minutersstaplar mot snittet för de 20 senaste handelsdagarna fram till samma klockslag
   (ett extra batchanrop med strategins kandidater; dagens sista stapel kan vara ofullständig). Är det normala fram
   till klockslaget under 1 000 aktier jämförs inte omsättningen, och det står "för låg omsättning för jämförelse"
   (2026-11-12 föll kontrollen 09:20 på K-Fast Holding, som nästan inte handlats så tidigt).
7. **Historik:** hur ofta 2R nåddes före stoppet, på samma sätt som för Pullback (`bbrekyl` i `history.json`), och
   för volymvillkoren var för sig (`bbrekyl.rules`).

Swingfilen sparar per bolag fönstret med de senaste nio dagarnas kurser, omsättning, band och 50 MA
(`bbrekyl.state`), och valideringen räknar om etiketten, nivåerna och rangen ur det.

Historiken 30 okt 2025 – 2 nov 2026, båda etiketterna, varje rad med sina egna fall (körd 2026-11-10):

| | Fall | Avgjorda | 2R före stoppet | Snitt per fall |
|---|---|---|---|---|
| Grundregeln (utbrott 1,5×, inga övriga volymvillkor) | 256 | 220 | 29,1 % | +0,01 R |
| + r1 utbrott minst 2× | 167 | 138 | 24,6 % | −0,21 R |
| + r2 ingen tung röd dag i rekylen (strategin) | 170 | 148 | 31,8 % | +0,14 R |
| + r3 lägre snittomsättning i rekylen | 126 | 113 | 25,7 % | −0,20 R |
| + r4 mer omsättning på uppdagar | 88 | 73 | 34,2 % | −0,03 R |
| Alla fyra volymvillkoren | 23 | 20 | 20,0 % | −0,15 R |

Strategin (grundregeln + r2) per etikett: utan vändsignal 115 avgjorda fall, 31,3 % 2R först, +0,19 R; med
vändsignal 33 fall, 33,3 %, +0,06 R.

Med 2R som mål är jämviktsnivån utan courtage en tredjedel. Ingen variant låg tydligt över den: r2 och r4 låg något
högre än grundregeln, r1 och r3 lägre, och med alla fyra villkor återstår bara 20 avgjorda fall, för få för att säga
något. Fallen är dessutom inte oberoende.

#### Strategin "Momentum-utbrott (VCP)" (`scripts/vcp.py`)

Det tredje valet under "Strategi" i flikens rullista, på samma dagsdata och med samma justerade kurser. Måtten gäller
gårdagens stängning. Krav (alla måste vara uppfyllda för en etikett):
1. **Relativ styrka (RS):** viktad utveckling, 40 % de senaste 63 handelsdagarna (3 mån) och 20 % vardera 126, 189
   och 252 dagar, rangordnad som percentil 0–99 mot alla bolag i bevakningslistan samma dag (andelen bolag med lägre
   värde). Jämförelsen gäller listan, inte hela börsen. Minst 70. Kräver 253 handelsdagar.
2. **Trendmall:** stängning > 50 MA > 150 MA > 200 MA, 200 MA högre än för 21 handelsdagar sedan, stängningen minst
   30 % över 52-veckorslägsta (low) och högst 25 % under 52-veckorshögsta (high).
3. **Bas:** den tidigare toppen är det högsta high de 60 handelsdagarna före gårdagen; basen är dagarna sedan dess
   och ska vara 15–60 handelsdagar (3–12 veckor). **Pivot** = basens högsta high, alltså toppen.
4. **Rekyler i basen:** från toppen följs varje lokal topp (högst bland 2 dagar på var sida) till lägsta low före
   nästa topp. Djupet = (topp − botten) / topp. Minst två rekyler, och varje rekyl grundare än den förra
   ("15 % → 8 % → 4 %" i kolumnen).
5. **Stopp** under sista rekylens lägsta low, och det får ligga högst 8 % under pivoten.

Etikett (sedan 2026-11-25 bara **Nära pivot**; `breakout_label: false` i trösklarna):
- **Nära pivot:** stängningen högst 5 % under pivoten, och dagens high har inte passerat den. Triggernivån och
  referensen är pivoten. Att pivoten passeras syns i statusen "Pivot bruten" vid 09:20 och 13:20.
- En stängning över pivoten ger ingen etikett.
- **Utbrott** (bara i swingfiler 2026-11-11 – 11-24, som valideras med den regeln): dagens high passerade pivoten med
  minst 1,5× 50-dagarssnittets omsättning (före 2026-11-11 krävdes stängning över pivoten). Referensen var priset där
  pivoten bröts.
- **Basen bruten nedåt:** gick dagens low under sista rekylens low enligt föregående dags bas (`prev_stop`, gårdagens
  stopp) utan att pivoten brutits, blir det ingen "Nära pivot" nästa morgon (`base_break` i trösklarna, sedan
  2026-11-11). En ny etikett kräver att basen på nytt uppfyller kraven, med den nya botten som sista rekyl.

Mål 3R, R = referens − stopp. Avtagande volym och ATR visas och ingår i rangen: snittet de senaste 10 dagarna mot
50-dagarssnittet.

**Rang** efter antal uppfyllda kriterier (6), visade med ✓/✗: volymen avtar, ATR avtar, minst tre krympande
rekyler, sista rekylen högst 10 %, RS-percentil minst 80, stängningen inom 2 % från pivoten eller över den. Vid lika
poäng högre RS-percentil.

**Status i dag** vid Bollingerkontrollerna 09:20 och 13:20 (`vcp` i kontrollfilen) som i de andra strategierna, med
pivoten som triggernivå. När dagens high passerat pivoten jämförs dagens omsättning hittills med det normala vid samma
tid på dagen (snittet för de 20 senaste handelsdagarna fram till samma klockslag): "Pivot bruten" vid minst 1,5×,
"Pivot bruten, låg volym" under det och "Pivot bruten, volym saknas" utan 15-minutersdata. Under stoppet, under 50 MA
och mer än 1R över pivoten har företräde. Under stoppet innan pivoten brutits (etiketten Nära pivot och dagens high
högst pivoten) står "Basen bruten nedåt"; "Ogiltig: under stopp" gäller bara efter att pivoten brutits (Utbrott, eller
dagens high över pivoten). Båda sorteras sist.

Swingfilen sparar måtten per bolag (`vcp.state`) och valideringen räknar om etiketten, nivåerna, rekyldjupen och
rangkriterierna ur dem. RS-percentilen räknas inte om (den kräver hela listans dagsdata).

**Historik** (`vcp` i `history.json`; hämtningen är därför cirka fyra år): de senaste tre åren, varje dag med
etiketten Nära pivot, ett fall i taget per bolag. Hur ofta 3R nåddes före stoppet, med 95 % konfidensintervall
(Wilson): fallet startar när kursen når pivoten inom 3 handelsdagar (vid pivoten eller öppningen om den är högre);
högst 60 dagar, och når en dag både stoppet och målet räknas stoppet. Dessutom utvecklingen mot index (^OMXSPI) efter 5, 20
och 60 handelsdagar från signaldagens stängning. Dagens bevakningslista används, så bolag som avnoterats saknas
(överlevnadsbias), och RS jämförs bara mot listan. Utan courtage, spread och glidning.

#### Mitt mål (`src/lib/swing.ts` goalInfo)

En inställning "Mitt mål … %" i Swing (syns när en strategi är vald, standard 2 %, sparas i webbläsaren). Kolumnen
"Mitt mål" visar för varje kandidat i den valda strategin, räknat från strategins referens och stopp:
- kursnivån för målet (referensen × (1 + mål %)) och om den ligger före eller efter närmaste motstånd (motståndets
  nedre kant, eller övre när kursen ligger inne i zonen, som i rangen);
- målet mot avståndet till stoppet, t.ex. "2 % mål mot 5,8 % stopp = 0,34";
- stoppet som skulle ge 1:1 (referensen × (1 − mål %)) och om det ligger under närmaste stöd (stödets nedre kant).
Räknas i webbläsaren när inställningen ändras; sorteras på förhållandet. Information, påverkar inte rangen.

#### Bekräftelsen "Stigande stängningar med ökande volym" (`scripts/rising.py`)

Uppfylld när minst 2 av de 3 senaste stängningarna (justerade) är högre än dagen före, och omsättningen var och en av de
dagarna är högre än snittet under fallet (dagarna efter toppen till fallets botten, den lägsta stängningen) och minst
lika med snittet för de 20 handelsdagarna före de tre senaste. Toppen: Pullback i trend = högsta high de 10 dagarna
(som stoppet), Rekyl efter Bollingerutbrott = högsta high sedan utbrottsdagen, Översåld med bekräftelse = fallets
topp. Visas med ✓/✗ under rangen i Pullback och Bollingerrekyl (information, ingår inte i rangen) och bland
bekräftelserna i Översåld, där den räknas som en av de övriga bekräftelserna (vändning och minst en övrig). VCP har
inget fall att jämföra med och visar den inte. Utvärderingen: kännetecknet "bekraftelse:stigande-volym" i mönstren,
`rising_volume` i sammanställningen (andel lyckade och dåliga och snittet mot index efter 5 dagar, med och utan,
sedan 2026-12-02) och grupperna med och utan i Översålds egen uppföljning. Historiken för Översåld har gruppen
"Vändning och stigande stängningar med ökande volym": körningen 2026-12-02 gav 709 perioder, 50,8 % och 50,9 % bättre
än index efter 3 och 5 dagar (±4, snitt +0,2 och +0,3 pe), mot 47,7 % och 47,8 % för alla bekräftade och 49,9 % och
49,8 % för alla översålda. Med bekräftelsen blev 82,2 % av perioderna bekräftade (82 % utan).

#### Strategin "Översåld med bekräftelse" (`scripts/oversald.py`)

Ett val under Strategi i rullistan i Swing, med egna kolumner (Bekräftelser, Status i dag, Fallet, Stopp, Mål).
Beskriver ett läge, inga uppmaningar.

1. **Steg 1, "Översåld, väntar på bekräftelse":** RSI(2) under 10 eller RSI(14) under 30 någon av de 5 senaste
   handelsdagarna, och stängningen över 200 dagars MA. Fallet räknas från den högsta toppen (high) de 20 dagarna
   fram till den första översålda dagen.
2. **Steg 2, "Översåld, bekräftad"** (skärpt 2026-12-02): vändning är krav, alltså en stängning över föregående dags
   high, eller en hammer/bullish engulfing, någon dag efter den översålda dagen. Därutöver minst en av:
   - kursen nuddade en stödzon (tidigare vändpunkter fram till toppen), 50 MA eller 200 MA och stängde över den;
   - omsättningen efter fallets botten (lägsta low) under 20-dagarssnittet fram till botten;
   - positiv divergens i RSI(14) senaste 20 dagarna (lägre stängning de 5 senaste dagarna än dagarna 6–20 bakåt, med
     högre RSI).
   Visas med ✓/✗.
3. **Nyhetskontrollen** (`scripts/oversald_news.py`, `data/oversald/news.json`): bolagets egna pressmeddelanden sedan
   fallet började (toppens dag). Utan pressmeddelanden behövs ingen bedömning. Annars bedömer Claude (Sonnet,
   `/oversald-nyheter` via `run_oversald_news.ps1` från `run_evening.ps1` och `run_morning.ps1`, läget dontAsk,
   skriver bara i `data/oversald/`) "ingen negativ nyhet" eller "negativ nyhet" med en menings motivering, märkt
   "Claudes tolkning", med samma kontroll som i Insynsförsäljning. Kommer nya pressmeddelanden görs bedömningen om.
   Ett negativt pressmeddelande utesluter bolaget: det räknas inte i rullistan, döljs i tabellen (listas som
   uteslutet ovanför) och tas inte med i notisen.
   **Föll med kollega** (`peer_fall`, `swing.peer_falls`): bolaget föll med en kollega i Händelser i sektorn (en
   negativ händelse där bolaget var kollega och "föll med", utan egen nyhet) sedan fallet började. Markeras under
   namnet och i bekräftelsekolumnen, och sorteras först i strategin. Kvällsbygget skriver därför händelserna före
   Swing (och morgonens reserv likaså). Utvärderingen följer dem separat (`oversald/<signaldag>.json` i rådatarepot,
   `oversald_peer` i sammanställningen): rörelsen mot index efter 1, 3 och 5 dagar för de som föll med en kollega mot
   övriga kandidater, för alla och för de bekräftade (uteslutna bolag räknas inte).
4. **Status i dag** vid Bollingerkontrollerna 09:20 och 13:20 (`oversald` i kontrollfilen): när kursen passerat
   gårdagens high (en vändning) "Bekräftad under dagen" om minst en av de övriga bekräftelserna redan finns, annars
   "Vändning under dagen, väntar på stöd, volym eller divergens"; "Under gårdagens high" annars, och "Ogiltig: under
   stopp" under fallets lägsta low.
5. **Nivåer:** trigger och referens = gårdagens high, stopp = fallets lägsta low (R = referens − stopp); mål vid 20
   dagars MA, 2R och närmaste motstånd (zoner och medelvärden, i R).
6. **Historik** (`oversald` i `history.json`): de senaste tre åren, ett fall per översåld period och bolag: alla
   perioder från första dagen, bekräftade från den första dagen som bekräftad, aldrig bekräftade, vändning ensam, och
   vändning med var och en av de övriga. Andelen bättre än index efter 3 och 5 dagar. Claudes nyhetskontroll saknas
   bakåt.
   Körningen 2026-12-02 (2023-11-22 – 2026-12-01): 5 246 översålda perioder, varav 4 280 (82 %) blev bekräftade
   (med de tidigare, lösare reglerna 87 %). Bättre än index efter 3 och 5 dagar: alla 49,9 % och 49,8 % (+0,1 och
   +0,2 pe); bekräftade, från bekräftelsedagen, 47,9 % och 47,8 % (0,0 och −0,1 pe); aldrig bekräftade 31,5 % och
   32,6 % (−1,3 och −1,5 pe); vändning med stöd 48 %, med lägre omsättning 48 %, med divergens 51 % och 47 % (234
   perioder, ±6). De bekräftade skiljer sig alltså inte från alla översålda; de aldrig bekräftade gick sämre, men
   "aldrig" avgörs av hur perioden fortsatte (ingen vändning kom), så den jämförelsen bygger delvis på efterhand.

#### Strategin "Insynsförsäljning utan dålig nyhet" (`scripts/insider_sell.py`, `data/insider/cases.json`)

Ett val under Strategi i rullistan i Swing (bolagen markeras och en lista över fallen visas), ett larm i notisen 09:20
och en historik. Beskriver vad som hänt, inga uppmaningar.

a) **Fall:** en insynsperson har avyttrat aktier för minst 2 Mkr (per person och publiceringsdag, ur FI:s
   insynsregister), och kursen gick minst 2 procentenheter sämre än OMX Stockholm PI från publiceringen till dagen
   efter (stängningen närmast före publiceringen, samma dag om den skedde efter 17:30, till stängningen första
   handelsdagen efter publiceringsdagen). Uteslutna: aktieprogram, korrigeringar, status annan än Aktuell, annat än
   aktier i SEK, och bolag med ett pågående uppköpsbud (målbolag i veckosammanfattningarna de senaste 12 veckorna).
   Byggs i kvällsbygget (och på morgonen, för sena FI-publiceringar) med Swings kurshämtning.
b) **Claudes bedömning** (`run_insider.ps1` från `run_evening.ps1` och `run_morning.ps1`; `/insynsforsaljning`,
   Sonnet, läget dontAsk, skriver bara i `data/insider/`): bolagets pressmeddelanden från 5 dagar före till 3 dagar
   efter publiceringen läses och fallet bedöms som "ingen negativ nyhet" eller "negativ nyhet", med en menings
   motivering, märkt "Claudes tolkning". Före fönstrets slut är bedömningen preliminär; den görs om när fönstret är
   komplett eller nya pressmeddelanden kommit. Strategins fall = "ingen negativ nyhet". `insider_sell.py
   --kontrollera` kräver en bedömning per fall som behöver det, giltig klass, en mening och inga uppmaningar; `--klar`
   för in den.
c) **Larm** i notisen vid Bollingerkontrollen 09:20 (inte 13:20) för fall som hittades i gårdagens kvällsbygge eller
   i dag, utom de som Claude bedömt som negativ nyhet; titeln säger LARM.
d) **Historik** (`insider` i `history.json`): insynsregistret de senaste tre åren hämtades en gång från FI
   (`fi_fetch.py --historik 2023-11-01 2026-11-29`, ett anrop per vecka med 15 sekunders paus; exporten ger högst
   1 000 rader, så en vecka som når taket hämtas dag för dag) till rådatarepot (`fi_historik/`), och de dagliga
   hämtningarna fyller på. Samma regler utan uppköpsbuden (saknas bakåt); kursen mot index efter 1, 3, 5 och 20
   handelsdagar från fallets dag, uppdelat på med och utan ett stort fall (minst 3 ATR mot index en handelsdag i
   nyhetsfönstret, utom dagarna för fallets egen rörelse) som grov ersättning för nyhetskontrollen.
   Körningen 2026-12-01 (52 185 rader, 161 veckor, inga veckor nådde exportens tak): 122 fall i 65 bolag. Mot index
   efter 1, 3, 5 och 20 dagar: +0,1, −0,2, +0,3 och +1,4 pe, bättre än index i 52 %, 51 %, 57 % och 58 % (95 %:
   49–66 % efter 20 dagar). Bara ett fall hade ett stort fall i fönstret utöver sin egen rörelse, så uppdelningen
   säger inget; ersättningen för nyhetskontrollen fungerar dåligt på kursdata.

#### Daglig utvärdering (`scripts/swing_eval.py`)

Överst i fliken Swing. Underlaget finns bara i rådatarepot (`data/raw/swing_eval/`), aldrig i det här repot.
1. **Varje morgon** (`morning.py`, efter swingfilen, samma hämtning, utan Claude): en ögonblicksbild
   (`<signaldag>.json`) med ALLA gårdagens kandidater i Pullback i trend, Rekyl efter Bollingerutbrott och
   Momentum-utbrott (VCP) och ALLA bolag med starka signaler (samma regel som fliken Signaler, ur senaste veckans
   signalfil före swingfilens datum). Inget urval efter utfall. Kännetecken: strategier, etiketter, uppfyllda
   rangkriterier, omsättning mot snitt, RSI(14), Stoch RSI, avstånd till stöd och motstånd i R, sektor, rapport de
   senaste 5 handelsdagarna och veckans signaler. R är strategins (referens − stopp); bolag med bara starka signaler
   saknar R.
2. **Marknadsläget** samma dag sparas med varje ögonblicksbild, och läget med varje fall, och visas överst:
   OMX Stockholm PI mot 50 och 200 dagars MA, 20 dagars volatilitet (per år), andelen bolag över sitt 50 dagars MA
   (och en vecka tidigare), antal bolag på 52 veckors högsta och lägsta, och sektorernas utveckling mot index de
   senaste 20 dagarna med omsättning mot snitt. **Läget** = trend (upptrend: index över båda MA, nedtrend: under
   båda, annars blandad) och svängningar (lugna under 20 % volatilitet, annars stora).
3. **Uppföljning** efter 1–5 handelsdagar: rörelse (justerad stängning), rörelse mot index i procentenheter, högsta
   high i R från signaldagens stängning och snittomsättningen mot de 20 dagarna före signaldagen.
4. **Gårdagens bästa rörelser**: topp 10 mot index efter 1 dag, med kännetecken.
   **Underlaget för mönster och lyckade fall** (sedan 2026-11-12): bara signaldagar med full femdagarsuppföljning
   (annars avgörs lyckade fall tidigare än övriga), och ett fall per uppgång: samma bolag på signaldagar inom 5
   handelsdagar från uppgångens första signaldag räknas en gång, med den första dagens kännetecken; uppgången är
   lyckad om någon av dagarna blev det.
5. **Mönster**: för varje kännetecken med minst 10 fall, andelen bland de 20 % med störst rörelse mot index jämfört
   med övriga, efter 3 och 5 dagar, med antal och 95 % konfidensintervall (Wilson). Först de senaste 2 och 6 veckorna
   och dagar med samma läge som nu; hela perioden som bakgrund (väljs i rullistan). ✓ när mönstret hållit 4 veckor i
   rad (andelen bland de 20 % högre än bland övriga i varje veckas fall).
6. **Lyckade fall**: fall som vid någon stängning inom 5 handelsdagar låg minst 5 procentenheter över index, oavsett
   R (sedan 2026-11-11; tidigare räckte också 2R, men ett litet R gjorde det för lätt). Högsta high i R visas som
   information. Med kännetecken och marknadsläge, filtrerbara på strategi, sektor och läge. Alla avgjorda fall sparas
   (`cases_index`), så filtret visar också andelen lyckade av alla.
7. **Larm i notisen 09:20 och 13:20** (`bollinger.py` `eval_alerts`, ur morgonens sammanställning, alltså gårdagens
   stängning; samma larm vid båda kontrollerna):
   - *Liknar nyligen lyckade fall*: dagens kandidater som delar strategi och har kännetecken med Jaccardlikhet minst
     0,6 med lyckade fall i minst tre olika bolag de senaste 4 veckorna, med hur många av alla liknande fall som
     lyckades. Sedan 2026-11-19 bara när andelen lyckade bland de liknande fallen är högre än genomsnittet för alla
     avgjorda uppgångar samma period.
   - *Marknadstecken*: andelen bolag över 50 MA ändrad mer än 10 procentenheter på en vecka, en sektors omsättning
     minst 2× snittet, eller ett nytt marknadsläge mot dagen före.
   - *Sektor i rörelse* (bland marknadstecknen): minst 25 % av sektorns bolag, och minst tre, minst 3
     procentenheter bättre än index samma dag, eller sektorns relativa styrka de senaste 5 dagarna (snittet av
     bolagens utveckling mot index) vänder från negativ dagen före till minst 1 procentenhet över index. Högst de två
     sektorer som rörde sig mest mot index samma dag, med bolagen.
   - *Kortsiktigt översåld i upptrend*: bolag i listan med RSI(2) under 10 och kursen över 200 dagars MA, med
     marknadsläget nu och de lägen där RSI(2) under 10 hittills prövats i underlaget (andel lyckade uppgångar). Slår
     fler än 10 % av listan till blir det i stället marknadstecknet "Bred kortsiktig nedgång: X bolag", och bara de
     fem med högst relativ styrka (RS-percentilen) visas (2026-11-18 var det 32 bolag).
   - *Varningsmarkering "RSI(14) högst 30"* (sedan 2026-11-18): vid kandidaterna i Swing (under bolagsnamnet) och i
     larmet "Liknar nyligen lyckade fall", på sidan och i notisen. I utvärderingen 28 okt – 10 nov var 9 av 16 sådana
     uppgångar dåliga (minst 5 procentenheter under index inom 5 dagar), båda veckorna. Utesluter inget.
   - *Sektorns utfall*: andel lyckade och dåliga uppgångar i kandidatens sektor senaste 4 veckorna, under
     bolagsnamnet för kandidaterna i de tre strategierna. Information, påverkar inte rangen.
   - *Kandidaternas utfall vecka för vecka*: andel lyckade och dåliga per signaldagens vecka med pil mot veckan före
     (↑ eller ↓ vid mer än 2 procentenheters ändring, annars →), i marknadsläget överst i Swing och i måndagens text.
   Vaknar datorn sent kör Bollingerkontrollen först morgonflödet klart (`run_morning.ps1` har ett lås mot en
   samtidig morgonkörning), så att en försenad kontroll alltid har dagens swingfil.
8. **Måndagar** (veckans första handelsdag): `run_swing_note.ps1` (från `run_morning.ps1`) låter Claude
   (`/swing-utvardering`, Sonnet, läget dontAsk, skriver bara i `data/swing_eval/`) skriva 5–8 meningar märkta
   "Claudes tolkning" om marknadsläget, vilka lägen och fall som lyckats de senaste veckorna och vad som ändrats.
   `swing_eval.py --kontrollera` godkänner bara texten när antalet meningar stämmer, inga uppmaningar finns och varje
   tal finns i `summary.json`; `--klar` flyttar den till `notes/<vecka>.json` i rådatarepot. Högst två försök.

9. **Händelser i sektorn** (punkt d nedan): kollegornas rörelse efter 1, 3 och 5 dagar, per Claudes klass, i
   `events/<händelsedag>.json` och `events_outcomes` i `summary.json`.

#### Händelser i sektorn (`scripts/events.py`, `data/events/<datum>.json`)

Ett filter i rullistan i Swing (händelsebolagen och kollegorna som följde med, med en lista över händelserna) och en
rad i notisen 09:20 och 13:20. Byggs i kvällsbygget efter Rotationer (som reserv på morgonen), med Swings hämtning.

a) **Händelse:** ett bolag i listan vars dagsrörelse mot OMX Stockholm PI är minst 3× dess ATR (14 dagar, dagen
   före), samma dag som ett eget pressmeddelande (MFN, Cision eller bolagets webbplats; rutinmeddelanden räknas inte)
   eller en rapport enligt rapportkalendern. "Samma dag" = efter förra handelsdagens stängning 17:30, senast 17:30.
b) **Claudes bedömning** (`run_events.ps1` från `run_evening.ps1`, och från `run_morning.ps1` om kvällen inte hann;
   `/handelser`, Sonnet, läget dontAsk, skriver bara i `data/events/`): "bolagsspecifik" eller "gemensam för
   branschen" med en menings motivering, märkt "Claudes tolkning". För negativa händelser också typen av nyhet:
   vinstvarning, sänkt prognos, förlorad order, rapport under förväntan eller annat (`news_type`, bara för händelser
   nedåt). `events.py --kontrollera` kräver en bedömning per händelse, giltig klass och typ, en mening och inga
   uppmaningar; `--klar` för in den. Högst två försök.
   **Negativa händelser först:** i filen, i listan på sidan och i notisen står händelserna nedåt först, sedan störst
   rörelse. Kollegorna "föll med" i stället för "följde med".
c) **Kollegor:** bolag i listan vars dagsavkastning korrelerat med händelsebolagets det senaste året (252
   handelsdagar, minst 200 gemensamma) med minst 0,4 i samma sektor eller minst 0,55 oavsett sektor; högst 5, högst
   korrelation först. Uppfyller inget bolag kraven står det "inga tydliga kollegor i listan" (sidan och notisen).
   Före 2026-11-25 var kollegorna de 5 med högst korrelation oavsett nivå och sektor. "Följde med" = minst 2 procentenheter mot index åt samma håll
   samma dag, utan eget pressmeddelande.
d) **Uppföljning** i utvärderingen (`scripts/swing_eval.py`): kollegornas rörelse mot index efter 1, 3 och 5 dagar
   från händelsedagens stängning, räknad åt händelsebolagets håll, per klass, för alla kollegor utan eget
   pressmeddelande och för dem som följde med. Visas i utvärderingen överst i Swing.
e) **Historik på kursdata** (`events` i `history.json`, `events.history`): de senaste tre åren, alla rörelser på minst
   3 ATR mot index (ett fall per bolag inom 5 dagar) och deras kollegor enligt c. Utan nyhetsdata blir det en grov
   jämförelse: marknads- och branschdagar räknas också, och kollegornas egna nyheter kan inte uteslutas. Körningen
   2026-11-25 med det skärpta urvalet (t.o.m. 2026-11-24): 1 257 rörelser, varav 772 utan tydliga kollegor, och
   1 619 kollegor; de 346 som följde med samma dag gick i snitt −1,4 procentenheter åt händelsens håll efter 5 dagar
   (34 % åt samma håll), övriga −0,3 (48 %). Med det gamla urvalet (de 5 mest korrelerade): 6 015 kollegor, de 863
   som följde med −0,7 (41 %), övriga −0,1 (49 %).
   **Bara negativa händelser** (`negative` i `events`, rörelsen mot index utan teckenvändning), körningen 2026-11-25
   (t.o.m. 2026-11-24): 559 fall nedåt, varav 329 utan tydliga kollegor, och 764 kollegor. De 139 som föll med samma
   dag steg i snitt +1,5 procentenheter mer än index efter 1 dag, +1,6 efter 3 och +1,6 efter 5 dagar (median +0,7,
   +1,1, +1,2); 66 %, 67 % och 65 % steg mer än index (95 %: 56–74 %). Övriga kollegor: −0,1, +0,1 och +0,3 (49–52 %).
   Kollegorna som föll med tog alltså oftast igen en del av fallet; grov jämförelse, se begränsningarna ovan.
f) **Under dagen (negativa händelser):** Bollingerkontrollerna 09:20 och 13:20 (`events.intraday` från
   `bollinger.py`, `intraday_events` i kontrollfilen) letar efter bolag som med dagens kurs (fördröjd ca 15 minuter)
   fallit minst 3 ATR mot index och har ett eget pressmeddelande (eller rapport) sedan förra handelsdagens stängning,
   och kollegor (samma urval som c) som fallit minst 2 procentenheter mot index utan egen nyhet. Larmet står först i
   notisen, med titeln "LARM", och händelserna visas överst i listan på sidan. Pressmeddelandena: morgonens lokala
   hämtning och rådatarepot, som `run_bollinger.ps1` hämtar med `git pull` före kontrollen (GitHub Actions hämtar MFN
   var fjärde timme och Cision varannan, med förseningar). Inga egna anrop till MFN eller Cision; notisen och sidan
   anger senaste hämtningen per källa, och ett pressmeddelande som publicerats senare kommer inte med. Claude bedömer
   inte händelserna under dagen; kvällsbygget gör det om de står kvar vid stängningen.
g) **Läget mot toppnivåer** vid händelsebolagen och kollegorna (⚠, se nästa avsnitt). I utvärderingen jämförs
   kollegorna som följde med och låg nära eller över 52v-högsta eller rekordnivån med övriga som följde med: hur många
   som gick tillbaka (rörde sig mot index åt motsatt håll mot händelsen) efter 1, 3 och 5 dagar
   (`followed_by_top` i `events_outcomes`). Kollegor från före 2026-11-25 saknar flaggorna och räknas inte.

#### Läget mot toppnivåer (`scripts/peaks.py`)

Information vid kandidaterna i Swing (under namnet) och vid händelsebolagen och kollegorna i Händelser i sektorn, som
⚠ med avståndet i procent. Påverkar ingen rang, inget krav och ingen kandidat.

- **Nära 52v-högsta / Ny 52v-högsta:** stängningen ligger högst 3 % under den högsta stängningen de 52 veckorna före
  dagen (364 kalenderdagar, dagen ingår inte), respektive över den. Kräver kurser från minst 350 dagar före.
- **Nära rekordnivå / Ny rekordnivå:** samma sak mot den högsta stängningen någonsin före dagen, i Yahoos historik.
  Rekordnivån per bolag räknas en gång i veckan i veckokörningen (`run_weekly.ps1` → `scripts/peaks.py`, full
  kurshistorik i ett batchanrop) och sparas i `data/peaks/records.json` (rekordet, dess dag, rekordet före den dagen
  och senaste hämtade stängningen). Mellan veckokörningarna läggs dagsdatans stängningar till. Ändras stängningen för
  den senaste hämtade dagen (en split efter hämtningen) skalas rekordnivån om med samma faktor.
- **Avståndet:** (stängningen / toppnivån − 1) × 100. Stängningen är Yahoos "Close" (justerad för splitar, inte för
  utdelningar). Är både rekordnivån och 52v-högsta "ny" (eller båda "nära") visas bara rekordnivån.
- **Begränsningar:** "någonsin" betyder sedan Yahoos första kurs för bolaget (`first_day` i filen); felaktiga
  enstaka kurser i den gamla historiken kan ge en för hög rekordnivå (rekorddagen syns när man håller muspekaren över
  flaggan).

Ögonblicksbilderna från 2026-10-28 skapades i efterhand ur de sparade swingfilerna (`swing_eval.py --efterhand`, en
hämtning). Begränsningar: dagens bevakningslista (överlevnadsbias), fallen överlappar i tid och är inte oberoende,
utan courtage. Mönstren och de lyckade fallen beskriver vad som hänt, inte vad som kommer att hända.

## Sidan (Astro)

Kräver Node 22 eller senare.

**Vyer** (sedan 2026-11-18): en rullista "Vy" ersätter flikraden. Rotationer (förvald), Swing, Signaler och Rapporter
(Rapporterade bolag), och under rubrikerna "Nyheter per sektor" och "Mer" sektorernas nyheter, Kurs mot vinst,
Kommande vecka och Insyn. Bara vald vy visas; senast valda vy sparas i webbläsaren och står i adressfältet
(`#sektor-<id>`). Varje tabell i vyerna visar högst 10 rader med "Visa alla (N)", också efter sortering och filter.
Startsidans tabeller (kurssignaler, kursreaktion, Handelsbanken) är ihopfällda under "Visa tabellen". Globala drivare
och en ny vy Rapporter (avvikelse mot förväntan) byggs efter 2026-11-23.

**Rotationer** (`scripts/rotation.py`, `data/rotation/<datum>.json`, i kvällsbygget och som reserv på morgonen):
svenska sektorers relativa styrka mot OMX Stockholm PI och omsättning mot snitt (5 och 20 dagar, samma kursdata som
swinglistan), de amerikanska sektor-ETF:erna (XLK, XLF, XLE, XLV, XLI, XLY, XLP, XLU, XLB, XLRE, XLC) mot SPY,
svensk och amerikansk 10-årsränta och USD/SEK ur Riksbankens öppna API (SEGVB10YC, USGVB10Y, SEKUSDPMI) och Brent
(BZ=F) och koppar (HG=F) ur Yahoo. Rangordnat efter hur ovanlig 5-dagarsförändringen är (z mot det senaste årets
5-dagarsförändringar); de 10 första visas. Ett batchanrop till Yahoo och ett anrop per Riksbanksserie.

```bash
npm install
npm run dev:mock      # utveckling mot data/mock/ – http://localhost:4321/veckans-finans/
npm run dev           # utveckling mot riktiga data/weeks/
npm run build         # statisk export till dist/ (läser bara data/weeks/ och data/prices/)
npm run preview       # visa dist/ lokalt
```

- `--mode mock` (i `dev:mock`/`build:mock`) är det enda sättet att läsa `data/mock/`. Det vanliga bygget kastar fel
  om en fil i `data/weeks/` är markerad som mock.
- Sidan läser aldrig `evidence` eller `data/raw/`.
- Kursrader visas bara om `data/prices/<vecka>.json` finns. Saknas en ticker i filen står det "Kurs saknas".
- Bolag som inte finns i `instruments.csv` (`"match": "ej i listan"`) listas under "Ej i bevakningslistan" med namn
  och motivering, men utan aktiekort. De kan ändå vara noterade, till exempel på First North.
- Utan JavaScript visas alla sektorer under varandra. Med JavaScript blir de flikar, och `#sektor-<id>` i adressen
  väljer flik.

## Läsa veckan lokalt

### Automatiskt (schemalagda uppgifter)

**Driftkopian.** Alla schemalagda uppgifter och genvägen "Uppdatera nu" kör från en separat kopia av repot,
`veckans-finans-drift` bredvid arbetskopian. Det är en git worktree med `origin/main`, och arbetskopian används aldrig
av dem. Bakgrund: 6 och 9/11 2026 körde morgonen halvfärdig kod ur arbetskopian.
- **Före varje körning** hämtar `scripts\drift.ps1` senaste main från GitHub och checkar ut den i driftkopian. Bara
  det som är committat och pushat körs. Ett lås hindrar att två uppgifter uppdaterar samtidigt. Går GitHub inte att
  nå körs befintlig version, med en varning i `logs\drift.log`. Loggen visar vilken commit varje körning använde.
- **Delad data:** katalogkopplingar (junctions) från driftkopian till arbetskopian, så att sidan och körningarna ser
  samma data. Det gäller datamapparna som inte ligger i git (`data\raw`, `morning`, `swing` med flera) samt `logs`,
  `.venv` och `node_modules`.
- **Undantag, mapparna som Claude skriver i** (`data\results` och `data\weeks`): de riktiga mapparna ligger i
  driftkopian och arbetskopian har kopplingar dit. Claude Code nekar skrivningar genom en katalogkoppling ut ur
  arbetsmappen, även med en tillåtande regel. 2026-11-10 underkändes rapportutfallen därför med "Write nekades".
  `setup_drift.ps1` flyttar en äldre uppsättning åt rätt håll.
- **Spårad data** (`instruments.csv`, `sectors.json` med flera) kommer från main och gäller för körningarna först när
  den pushats.
- **Sidan:** servern (VeckansFinansServer) serverar driftkopians `dist\`. Ett bygge i arbetskopian påverkar inte
  sidan.
- **Uppsättning:** kör `powershell -NoProfile -File scripts\setup_drift.ps1` och sedan `scripts\install_tasks.ps1`,
  båda från arbetskopian. De går att köra om.

Uppgifterna skapas med `powershell -NoProfile -File scripts\install_tasks.ps1`:

- **VeckansFinansServer** startar `scripts/serve.ps1` dolt vid inloggning. Sidan finns på
  http://localhost:4321/veckans-finans/. Utskrifterna hamnar i `logs/server.log`. Om Node kraschar startar
  `serve.ps1` om servern efter en minut, högst tre gånger i följd. Omstarten ligger i skriptet eftersom
  `conhost --headless` alltid ger Schemaläggaren felkod 0.
- **VeckansFinansVeckosammanfattning** kör `scripts/run_weekly.ps1` måndagar 08:30 lokal tid och väcker datorn om
  den är ansluten till ström. 08:30 ligger efter att Claudes veckokvot återställts kl. 08:00 och efter
  morgonrapporten. Uppgiften startar också fem minuter efter inloggning och upplåsning, så att en missad måndag tas
  igen, till exempel när datorn låg i viloläge till disk. Varje vecka får högst två automatiska försök. Fler försök
  kör du manuellt med `-Week`. Om senaste veckan saknas visar sidan en varning överst.

  Skriptet väntar först, högst 90 minuter, tills dagens morgonhämtning är klar ("morning.py: exit" i dagens
  morgonlogg), vilken utlösare som än startade det. Inloggning och upplåsning startar annars morgonflödet och
  veckokörningen samtidigt. Sedan kompletterar det veckans rådata med morgonflödets lokala hämtning
  (`scripts/merge_morning_raw.py`).
  Actions-hämtningen har haft luckor: vecka 43 saknades 46 av 68 Large Cap-rapporter.
  - Rubrik och publiceringsminut räknas bara som dubblett för samma avsändare. Tidigare jämfördes de utan bolag, så
    olika bolags "Delårsrapport januari-september 2026" kl. 07:30 togs för dubbletter. ANOD B, BEIA B, BUFAB (23/10),
    INTEA B och NORION (22/10) kom därför aldrig till rådatarepot.
  - Morgonrådatan sparas i tre veckor. Innan en vecka rensas kopieras det som bara finns lokalt till rådatarepot.
    Misslyckas det står veckan kvar, och felet visas i morgonrapporten.
  - Texterna för ANOD B, BEIA B och BUFAB hämtades igen från MFN:s pressmeddelandesidor 2026-11-09, ett anrop per bolag,
    sedan vecka 43 rensats. INTEA B och NORION saknas fortfarande.

  Därefter kör det
  `/sammanfatta-veckan` för förra veckan med den fristående Claude Code-CLI:n, med Opus (`-Model`), i läget `dontAsk`
  och med en uttömmande lista över tillåtna verktyg. Rapportutfallen körs med Sonnet.

  Indexöversiktens första sida listar veckans Large Cap-rapporter (`data/large_cap.json`, från Nasdaqs Large
  Cap-lista). Valideringen underkänner en tom sektor där ett Large Cap-bolag har rapporterat.

  **Claudes användningsgräns:** stoppas ett Claude-steg av `usage_limit_reached` räknas det inte som försök. Det
  gäller veckosammanfattningen och rapportutfallen.
  - Återställningstiden loggas, och sidans varning säger "Claudes användningsgräns nådd – försöker igen efter
    <tid>" (`data/status/claude-limit.json`).
  - En engångsuppgift (`VeckansFinansOmforsok…`) kör steget igen fem minuter efter återställningen och tas sedan bort
    automatiskt.
  - `python scripts/health_check.py` visar kvotens status tillsammans med uppgifterna. Därefter bygger det om sidan. Finns veckofilen redan
  avbryts körningen. Loggarna och slutrapporten (`<vecka>-slutrapport.md`) hamnar i `logs/weekly/`.
- **VeckansFinansMorgonrapport** kör `scripts/run_morning.ps1` vardagar 08:10, så att rapporter som släpps
  07:00–08:00 kommer med före börsöppning. Den väcks och tas igen vid inloggning och upplåsning på samma sätt som
  veckouppgiften, men aldrig före 08:10: en inloggning eller upplåsning tidigare på morgonen gör ingenting, så att
  dagens rapportfönster inte låses innan morgonens rapporter släppts. Claude används inte i själva morgonrapporten,
  så den drar ingenting av abonnemanget. Se [Morgonrapport](#morgonrapport-scriptsmorningpy).
  Loggarna hamnar i `logs/morning/`.
- **VeckansFinansEftermiddag** kör `scripts/run_update.ps1 -Scheduled` vardagar 17:45:
  1. Lokal hämtning till `data/morning/raw/`.
  2. Rapportutfall för rapporterna sedan förra körningens fönster, i läget `<datum>T<hhmm>` under
     `data/results/updates/`. Claude körs bara om fönstret innehåller rapporter.
  3. Dagens kursreaktion för de rapporterande bolagen med `scripts/afternoon.py`, i `data/afternoon/<datum>.json`.
  4. Bygget av sidan.

  **Kurser och nätverk som saknas** räknas som fel, loggas med "FEL:" och görs om:
  - Ingen källa svarar i hämtningen (nätverket saknas): uppdateringen avbryts innan rapportutfallen, så att inget
    tidsfönster låses över rapporter som inte hämtats. Morgonrapporten skrivs, men konsensus och rapportutfall väntar.
  - Kurser saknas (dagens för eftermiddagen, förra handelsdagens för morgonrapporten): filen skrivs med felet och
    `retry` (`afternoon.py`/`morning.py` exit 2).
  - Nästa inloggning eller upplåsning försöker igen. Eftermiddagsuppgiften startas också vid inloggning och
    upplåsning efter 17:45 och kör bara om dagens kursreaktion saknas, togs fram före stängning eller är
    ofullständig (`afternoon.py --klar`), högst fyra gånger per dag. Det som fortfarande saknas nästa morgon tar
    morgonflödet (`afternoon.py --forra-om-saknas`), också då högst fyra försök.

  Tabellen "Kursreaktion" har kolumnerna kurs, dagens förändring, "Vinst/aktie mot förväntan", "Omsättning mot
  förväntan", vinst per aktie mot samma kvartal i fjol ("Mot fjol"), "Nyckeltal mot fjol", "Ton i rapporten" och
  "Analytiker".
  - Mot förväntan visas alltid i procent (aldrig "i linje"), med källan och antalet analytiker under ("Yahoo,
    3 analytiker"). Övriga etiketter (kontrollera, osäker konsensus, teckenbyte, nära noll, bolagshändelse) är
    desamma som i rapportutfallen. En text ovanför tabellen säger att Yahoos konsensus kan skilja sig från den
    konsensus marknaden jämför med (Modular Finance, Bloomberg, FactSet).
  - ▼ markerar en svag punkt: vinst per aktie eller omsättning mer än 5 % under förväntan (inte vid
    bolagshändelse), sektorns nyckeltal sämre än fjol (för belåningsgrad och kreditförluster är högre sämre) eller
    negativ ton. Skälen syns när du håller över markeringen. ⚑ (kursen gick mot utfallet) finns kvar.
  - "Ton i rapporten" visar tonen (positiv, blandad, neutral eller negativ, `highlight.tone`) före raden "I
    rapporten". Tonen sätts av `/rapportutfall`; valideringen kräver den från vecka 44 och att raden delar
    innehållsord med citaten, men kan inte avgöra om tonen är rätt bedömd.
  - "Analytiker" länkar till Placeras taggsida och Affärsvärldens bolagssida, ur kolumnerna `placera_tagg` och
    `afv_aktie` i `instruments.csv`. Sidan hämtar ingenting från sajterna (Placeras villkor förbjuder robotar).
    Adresserna kontrollerades en gång innan de lades in: Placeras taggsida finns i Placeras egen tagg-sitemap,
    och Affärsvärldens bolagssida svarar och innehåller bolagets ISIN. Saknas en kontrollerad adress står "–".
    Nya adresser ska kontrolleras på samma sätt, aldrig gissas.
  - "Nyckeltal mot fjol" är sektorns huvudnyckeltal ur rapportutfallen: det första av sektorns egna nyckeltal
    (`data/sectors.json`, t.ex. orderingång för industri) som rapporten anger för kvartalet, utom det som redan står
    under "Mot fjol". Procenttal (marginaler) visas med fjolårsvärdet: "19,9 % (16,9)".
  - Raden "I rapporten" är en hel mening på högst 15 ord om det rapporten själv lyfter fram, inklusive utsikter, som
    `/rapportutfall` skriver (`highlight`). Den har ordagranna citat som valideras som nyheternas (citatet finns i
    rapporten, varje tal belagt exakt, riktningsord stämmer, inga ord om aktien eller råd). Citaten visas inte. Raden
    krävs från och med vecka 44 2026 för rapporter med nyckeltal. Valideringen underkänner en rad som inte börjar
    med stor bokstav, inte slutar med punkt, slutar på ett ord som kräver fortsättning ("och", "inom", "bland
    annat" …) eller lämnar en parentes öppen. Att meningen är grammatiskt fullständig i övrigt kan den inte avgöra.

  "Mot fjol" har följande regler:
  - Bara kvartalsvärden visas. Valideringen kräver en kvartalsangivelse ("juli–september", "tredje kvartalet" o.d.)
    före citatet för värden per aktie.
  - Fastighetsbolag visar förvaltningsresultat per aktie när rapporten anger det.
  - Vid över ±200 %, nära noll eller teckenbyte visas båda värdena i stället för procent, som i "Kommande vecka".
  - Perioden ("Q3 2026 mot Q3 2025") och nyckeltalet syns som tooltip. Förväntan visas med samma regler och texter som i rapportutfallen, och visar om det
  justerade resultatet jämfördes. Utfallen hämtas när sidan byggs, ur körningens rapportutfall och annars ur veckans
  fil. Indexets utveckling står i texten ovanför. Rader där utfallet var över förväntan men kursen föll, eller under
  förväntan men kursen steg, markeras med ⚑. Tabellen visas som "Kursreaktion i dag" i eftermiddagen. Morgonrapporten
  visar förra handelsdagens tabell med stängningskurser. Missades eftermiddagen, eller saknade den kurser, tar
  morgonflödet fram den med `afternoon.py --forra-om-saknas`.

  Uppdateringen visas som **Eftermiddag** överst på startsidan, ovanför morgonrapporten, tills nästa morgonrapport
  finns. Varje fönster börjar där det senast slutande fönstret slutade, morgon eller uppdatering, så att ingen rapport
  räknas två gånger. Ett bolag som redan fått ett utfall i en annan körning samma eller förra handelsdagen hoppas
  också över, eftersom bolag ibland skickar ut samma rapport igen. Uppgiften väcker datorn och tas igen samma kväll.
  Före 17:45 och när börsen är stängd gör den ingenting. Den har ingen inloggningsutlösare, eftersom morgonflödet tar
  upp det som missats. Loggarna hamnar i `logs/updates/`.
- Skrivbordsgenvägen **Uppdatera nu** kör samma flöde direkt, i ett synligt fönster, och öppnar sidan när den är
  klar. Den kan köras när som helst och hur ofta som helst, och varje körning får ett eget fönster. Ett lås i
  `run_results.ps1` gör att två körningar aldrig tar fram rapportutfall samtidigt.
- Skrivbordsgenvägen **Veckans finans** kör `scripts/open_site.ps1`. Den startar servern om den inte svarar och
  öppnar sidan.

### Manuellt

Arbetsgång varje vecka, efter att veckan är slut. Kör kommandona i repots rot.

1. Hämta rådatan: `git -C data/raw pull`. `/sammanfatta-veckan` gör det också själv.
2. Kör `/sammanfatta-veckan` i Claude Code. Kommandot gör följande:
   - skriver och validerar `data/weeks/<vecka>.json`
   - hämtar kurser till `data/prices/<vecka>.json`
   - räknar fram insyn till `data/analysis/<vecka>.json` med `registers.py`
   - **säkerhetskopierar** de tre filerna till det privata repot, under `weeks/`, `prices/` och `analysis/` i
     `veckans-finans-raw`, med pull, commit och push
3. Om du vill hämta kurserna igen senare:
   ```bash
   .venv/Scripts/python scripts/prices.py 2026-W42
   ```
   Kopiera då också den nya filen till `data/raw/prices/` och committa och pusha den där.
4. Starta sidan:
   ```bash
   npm run dev
   ```
   Öppna http://localhost:4321/veckans-finans/. Startsidan visar senaste veckan, och äldre veckor finns i
   veckoväljaren eller på `http://localhost:4321/veckans-finans/vecka/<vecka>/`. Stoppa med Ctrl+C.

   Alternativt en byggd version som inte laddar om vid ändringar:
   ```bash
   npm run build
   ```
   ```bash
   npm run preview
   ```
   Den finns på samma adress.

Ingenting committas i det publika repot. `data/weeks/` och `data/prices/` är git-ignorerade, så veckorna kan inte
hamna där av misstag. Säkerhetskopian ligger i det privata repot. För att återställa på en ny dator: klona
`veckans-finans-raw` till `data/raw/` och kopiera `data/raw/weeks/*` till `data/weeks/` och `data/raw/prices/*` till
`data/prices/`.

GitHub Pages är avstängt. [`.github/workflows/pages.yml`](.github/workflows/pages.yml) ligger kvar men är
inaktiverad på github.com. Med git-ignorerade veckor skulle den ändå bara bygga en tom sida.

## Validering

Ett bolag som inte klarar valideringen stoppar aldrig en hel fil: i Bollingerkontrollen, morgonrapporten,
konsensusfilen, swingfilen och eftermiddagen tas det bort och sparas i `skipped` med orsaken (`validate.prune_invalid`), och filen
skrivs för övriga (i swingfilen räknas rangordningen om). Bolaget står i loggen, och vid Bollingerkontrollen i notisen.
Bara fel som inte gäller ett enskilt bolag stoppar filen.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python scripts/validate.py
.venv/Scripts/python -m pytest -q
```

`validate.py` underkänner bland annat tickers som saknas i `instruments.csv`, bolag som markerats "ej i listan" trots att de finns där,
datum utanför veckan, siffror utan citat och citat som inte står i källtexten.

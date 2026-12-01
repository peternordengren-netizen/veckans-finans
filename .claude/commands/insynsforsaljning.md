---
description: Bedöm fallen i Insynsförsäljning utan dålig nyhet ("ingen negativ nyhet" eller "negativ nyhet") ur bolagens pressmeddelanden, med en menings motivering, märkt som tolkning
---

Du ska bedöma fallen i strategin "Insynsförsäljning utan dålig nyhet" i vyn Swing för Veckans finans.

## Schemalagd körning

Kommandot körs utan att någon tittar på, med behörighetsläget `dontAsk`. Bara de verktyg och kommandon som står här
är tillåtna; allt annat nekas automatiskt. Försök aldrig ta dig runt ett nekande. Ditt sista svar sparas som logg.

## Arbetsgång

1. Läs `data/insider/cases.json` (beskrivs i `scripts/insider_sell.py`). Varje post i `cases` är ett fall: en
   insynsperson har avyttrat aktier för minst 2 Mkr (`persons`, `value_sek`) och kursen gick minst 2 procentenheter
   sämre än index från publiceringen till dagen efter (`vs_index_pp`).
2. Bedöm de fall som behöver det: fall utan `judgement`, fall där `window_complete` är `true` men bedömningens
   `window_complete` är `false`, och fall där `news` innehåller andra pressmeddelanden (`url`) än bedömningens
   `news_urls`. Kör `.venv/Scripts/python scripts/insider_sell.py --kontrollera` om du är osäker: den listar vilka
   fall som saknar bedömning.
3. För varje sådant fall: läs bolagets pressmeddelanden i `news` (filen i `raw_file`, annars bara rubriken `title`).
   De är publicerade från 5 dagar före till 3 dagar efter insynspersonens publicering (`news_window`). Bedöm:
   - `negativ nyhet`: något av meddelandena beskriver något negativt för bolaget, t.ex. en vinstvarning, en sänkt
     prognos, en förlorad order eller kund, en rapport som meddelandet självt beskriver som svagare, ett avbrutet
     projekt, en nyemission till rabatt, en utredning eller en ledning som lämnar i oordning;
   - `ingen negativ nyhet`: inga meddelanden, eller bara neutrala eller positiva (rutinmeddelanden, kallelser,
     ordinarie rapporter utan negativ beskrivning, andra insynsaffärer).
   Saknas `news` helt: `ingen negativ nyhet`, och säg i motiveringen att inga egna pressmeddelanden fanns i fönstret.
   Bedöm bara utifrån texterna, inte utifrån kursen eller insynsaffären själv.
4. Skriv filen `data/insider/cases.claude.json`:
   ```json
   {"judgements": [
     {"id": "<fallets id>", "class": "ingen negativ nyhet", "label": "Claudes tolkning", "reason": "<en mening>"}
   ]}
   ```
   En bedömning per fall som behöver det, med samma `id` som i `cases.json`, och inga andra.
5. Kör `.venv/Scripts/python scripts/insider_sell.py --kontrollera`. Rätta och kör igen tills den säger att
   bedömningarna är godkända (högst tre försök).

## Regler (kontrolleras)

- `class` är `ingen negativ nyhet` eller `negativ nyhet`. `reason` är en mening (högst 300 tecken) som säger vilket
  meddelande, eller att inget fanns, bedömningen grundar sig på.
- Bedömningen är din tolkning, märkt så (`label`), och beskrivande. Använd inte orden köp, sälj, kursmål eller
  rekommendation i någon böjning, och ingen uppmaning. Säg inget om framtida kurser.
- Hitta inte på uppgifter som inte står i meddelandena.
- Ändra inte `cases.json`; skriv inget annat än filen ovan.

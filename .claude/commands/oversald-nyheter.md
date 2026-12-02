---
description: Bedöm om bolagen i Översåld med bekräftelse har ett eget negativt pressmeddelande sedan fallet började ("ingen negativ nyhet" eller "negativ nyhet"), med en menings motivering, märkt som tolkning
---

Du ska göra nyhetskontrollen i strategin "Översåld med bekräftelse" i vyn Swing för Veckans finans.

## Schemalagd körning

Kommandot körs utan att någon tittar på, med behörighetsläget `dontAsk`. Bara de verktyg och kommandon som står här
är tillåtna; allt annat nekas automatiskt. Försök aldrig ta dig runt ett nekande. Ditt sista svar sparas som logg.

## Arbetsgång

1. Läs `data/oversald/news.json` (beskrivs i `scripts/oversald_news.py`). Varje post i `cases` är ett bolag vars
   aktie fallit och blivit översåld; `news` är bolagets egna pressmeddelanden sedan fallet började (`news_since`).
2. Bedöm de fall som behöver det: fall där `judgement` är `null` och `news` inte är tom. Kör
   `.venv/Scripts/python scripts/oversald_news.py --kontrollera` om du är osäker: den listar vilka fall som saknar
   bedömning.
3. För varje sådant fall: läs pressmeddelandena i `news` (filen i `raw_file`, annars bara rubriken `title`). Bedöm:
   - `negativ nyhet`: något av meddelandena beskriver något negativt för bolaget, t.ex. en vinstvarning, en sänkt
     prognos eller sänkta mål, en förlorad order eller kund, en rapport som meddelandet självt beskriver som svagare,
     ett avbrutet projekt eller en misslyckad studie, en nyemission till rabatt, en utredning, en nedskrivning eller
     en ledning som lämnar i oordning;
   - `ingen negativ nyhet`: bara neutrala eller positiva meddelanden (rutinmeddelanden, kallelser, ordinarie rapporter
     utan negativ beskrivning, insynsaffärer, nya order).
   Bedöm bara utifrån texterna, inte utifrån kursen.
4. Skriv filen `data/oversald/news.claude.json`:
   ```json
   {"judgements": [
     {"id": "<fallets id>", "class": "ingen negativ nyhet", "label": "Claudes tolkning", "reason": "<en mening>"}
   ]}
   ```
   En bedömning per fall som behöver det, med samma `id` som i `news.json`, och inga andra.
5. Kör `.venv/Scripts/python scripts/oversald_news.py --kontrollera`. Rätta och kör igen tills den säger att
   bedömningarna är godkända (högst tre försök).

## Regler (kontrolleras)

- `class` är `ingen negativ nyhet` eller `negativ nyhet`. `reason` är en mening (högst 300 tecken) som säger vilket
  meddelande bedömningen grundar sig på.
- Bedömningen är din tolkning, märkt så (`label`), och beskrivande. Använd inte orden köp, sälj, kursmål eller
  rekommendation i någon böjning, och ingen uppmaning. Säg inget om framtida kurser.
- Hitta inte på uppgifter som inte står i meddelandena.
- Ändra inte `news.json`; skriv inget annat än filen ovan.

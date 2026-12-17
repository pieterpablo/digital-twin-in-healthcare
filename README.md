# Digital twin voor longkanker

Dit onderzoeksprototype toont CT-metingen en voorspellingen van het huidige tumorverloop. De MPC kan expliciet aangeleverde behandelscenario’s vergelijken; zonder onderbouwde scenariomodellen geeft hij geen beste behandeling. Zonder eigen data worden fictieve patiënten getoond. De uitkomsten zijn geen gevalideerd behandeladvies.

## Website starten

Open een terminal in deze repository:

```powershell
cd "C:\Users\20241772\OneDrive - TU Eindhoven\Documents\digital-twin-in-healthcare-1"
```

Installeer bij het eerste gebruik de omgeving met Pixi:

```powershell
pixi install
```

Start daarna de backend en website samen:

```powershell
pixi run backend
```

Open http://127.0.0.1:8000 in de browser. Laat de terminal open; stoppen kan met Ctrl+C. Een aparte frontendserver is hiervoor niet nodig.

## Eigen patiëntgegevens

Patiëntgegevens horen nooit in deze repository.

1. Maak in je gebruikersmap de map `digital-twin-data` (bijvoorbeeld `C:\Users\<naam>\digital-twin-data`). Een andere map kies je met de omgevingsvariabele `DIGITAL_TWIN_DATA`.
2. Zet daarin `patientkenmerken.xlsx` en `scans.xlsx` (andere namen: pas ze aan bovenaan `data_inlezen.py`).
3. Controleer het inlezen: `pixi run python backend/Algoritme_met_model/data_inlezen.py` (met `--details` zie je de patiëntnummers bij meldingen).

Alleen adenocarcinomen worden meegenomen. Dag 0 is de eerste scan van een patiënt. Staan er geen Excel-bestanden in de map, dan zie je de fictieve patiënten.

## Gebruik

- Zoek een patiënt op naam, een uniek deel van de naam of patiënt-ID. De fictieve patiënten zijn Noor, Milan, Sara en Daan.
- Kies scan 1, 2, 3 of 4. Dit zijn de posities in de lijst `ct_scans`; de dagen staan in het patiëntbestand en kunnen per patiënt verschillen.
- De voorspelling gebruikt alleen metingen tot en met de gekozen scan.
- Bekijk de gemeten tumorgrootte, de nieuwste voorspelling en eerdere voorspellingen. De maat is SLD in millimeters: de som van de gemeten diameters.
- Onder de grafiek staan een onderzoeksscenario met score, of de reden waarom geen behandelvergelijking mogelijk is.
- Bij opslaan geldt de keuze om oude uitvoer te verwijderen alleen voor de geselecteerde patiënt.

Bij verwijderen wordt het bestaande uitvoerbestand van die patiënt vervangen door de nieuwe berekening. Bij behouden komen oudere berekeningen in `run_history`. Een nieuwe berekening kan zelf ook eerdere scans en voorspellingen bevatten; die horen bij de nieuwe uitvoer en verdwijnen daardoor niet met de oude opslaghistorie.

De uitvoer wordt aangemaakt in de map `voorspellingen_output` in de datamap (buiten de repository), met een bestand per naam en patiënt-ID, bijvoorbeeld `voorspellingen_output_Noor_DEMO-001.json`.

## Welke bestanden doen wat?

| Bestand of map | Functie |
| --- | --- |
| `frontend/index.html` en `Style.css` | Inhoud en vormgeving van de website. |
| `frontend/Script.js` | Patiënt zoeken en resultaten ophalen. |
| `frontend/Graph.js` | Grafiek tekenen. |
| `frontend/Integration.js` | Scanselectie, behandelresultaten en opslaan koppelen aan de pagina. |
| `backend/app/main.py` | FastAPI starten, API-routes registreren en de frontend aanbieden. Dit gebruikt `pixi run backend`. |
| `backend/app/api/predictions.py` | HTTP-aanvragen voor patiënten, voorspellingen en opslaan afhandelen. |
| `backend/app/models/prediction.py` | Structuur en validatie van API-invoer. |
| `backend/app/services/predictions.py` | De API verbinden met het voorspel- en behandelmodel. |
| `backend/Algoritme_met_model/fake_patients.json` | Fictieve patiëntgegevens, CT-metingen en behandelgeschiedenis. |
| `backend/Algoritme_met_model/run_voorspelling.py` | Patiënt en scan selecteren, berekeningen aanroepen en uitvoer opslaan; ook via de terminal te gebruiken. |
| `backend/Algoritme_met_model/data_inlezen.py` | De Excel-bestanden uit de datamap inlezen en omzetten voor het model. |
| `backend/Algoritme_met_model/twinning.py` | Bi-exponentieel voorspelmodel voor SLD met onzekerheid. Dit is momenteel geen Gompertz-model. |
| `backend/Algoritme_met_model/MPC.py` | CT-metingen per behandellijn verwerken, scenario’s controleren en vergelijken met de onderzoeks-MPC. |
| `backend/Algoritme_met_model/adaptive_curve.py` | De behandelcurve over opeenvolgende scans opbouwen. |
| `backend/tests/` | Automatische tests voor de backend. |
| `pixi.toml` en `pixi.lock` | Omgeving, dependencies en startcommando's. |

De website roept de Pythonbestanden niet rechtstreeks aan. De volgorde is:

```text
Browser -> FastAPI -> predictions-service -> run_voorspelling / MPC
                                                    -> twinning.predict
                                                    -> scenariovergelijking binnen MPC.py
                    <- JSON-resultaten <- berekening
Browser toont grafiek en behandelresultaten
```

Je hoeft deze bestanden dus niet afzonderlijk na elkaar te starten.

## Model en kostenfunctie

`twinning.py` blijft het bi-exponentiële model van het huidige verloop. De oude
fictieve krimpfactoren en het verzonnen toxiciteitsherstel zijn uit de actieve MPC
verwijderd. Zonder passende behandelresponscurves blijven de
voorspelling en target-RECIST-signalen beschikbaar, met `forecast_only` of
`review_required` in plaats van een ongefundeerde behandelkeuze.

Bij aangeleverde, expliciet toegestane scenario’s vergelijkt `MPC.py`
tijdsgenormaliseerde SLD en onzekerheid. De gewichten zijn onderzoekskeuzes:
standaard tumor 1 en onzekerheid 0,25. Toxiciteit is niet opgenomen in de
kostenfunctie en is geen verplichte scenario-invoer. De score houdt dus geen
rekening met bijwerkingen. Lokale therapie valt buiten deze MPC.
De standaard voorspelstap is 42 dagen; de driepunts-horizon is een ontwerpkeuze.

De bestaande `richtlijnen_regels.py` is niet aangepast en verleent geen automatische
toelating tot een nieuwe behandellijn. Een scenario vereist afzonderlijke beoordeling.

## Voorspellen vanuit de terminal

Vanuit de hoofdmap, bijvoorbeeld voor Noor bij scan 2:

```powershell
pixi run python backend/Algoritme_met_model/run_voorspelling.py Noor 2
```

Op patiënt-ID kan ook:

```powershell
pixi run python backend/Algoritme_met_model/run_voorspelling.py DEMO-001 2
```

Dit gebruikt dezelfde berekenfuncties als de website. De terminal vraagt of oude uitvoer van die patiënt mag worden vervangen.

## API en tests

Bij de FastAPI-server staat interactieve API-documentatie op http://127.0.0.1:8000/docs.

Belangrijke routes:

- `GET /api/tumor/patients`: patiënten ophalen.
- `GET /api/tumor/predict/DEMO-001?scan=2`: voorspelling voor een patiënt en scan.
- `POST /api/predict`: voorspelling via een JSON-aanvraag.
- `POST /api/save`: uitvoer voor de geselecteerde patiënt opslaan.

Tests uitvoeren:

```powershell
pixi run test
```

## Frontendontwikkeling

Voor afzonderlijke frontendontwikkeling kan naast de FastAPI-server een Vite-server worden gestart:

```powershell
pixi run frontend-install
pixi run frontend
```

Open dan het adres dat Vite in de terminal toont. `frontend/vite.config.ts` stuurt `/api`-aanvragen door naar de backend op poort 8000. Dit is optioneel voor het normale gebruik van de website.

## Overgebleven dependency uit het oorspronkelijke template

**Lit** staat nog als dependency in `frontend/package.json` en het npm-lockbestand. Het is een JavaScriptbibliotheek voor webcomponenten. De huidige frontend gebruikt gewone HTML en JavaScript en gebruikt Lit niet meer.

De alternatieve `backend/server.py` en de oude BMI-route, BMI-code en BMI-tests zijn verwijderd. De toepassing gebruikt de oorspronkelijke startmethode: `pixi run backend` start FastAPI via `backend/app/main.py` en biedt de website en voorspel-API aan.

## Automatische controle tegen echte CT-metingen

Bij iedere scan na de eerste van een bekende behandellijn berekent `MPC.py`
een voorspelling op de datum van die scan met uitsluitend eerdere scans.
De gemeten waarde wordt alleen achteraf gebruikt om de fout te berekenen.
Daarna mag de scan worden toegevoegd voor toekomstige voorspellingen.

`python backend/Algoritme_met_model/run_voorspelling.py Noor 4` toont de
voorspelde en gemeten tumorsom en absolute fout in mm per scan. Ook worden
de gemiddelde absolute fout (MAE), RMSE en het aandeel metingen binnen de
puntgewijze 80%-voorspellingsband getoond. De frontend toont de vergelijking
in de scantabel. De patiëntuitvoer bevat `validation_summary` en per scan
`progress.validation`. Zonder vergelijkingen blijven de samenvattende maten null.

Dit is een terugtest van het huidige verloop, geen bewijs voor een optimale
behandeling. Een bekende nieuwe behandellijn start de vergelijking opnieuw.
Bij onbekende behandelwissels moet de tijdlijn eerst worden gecontroleerd.
Modelparameters afstemmen op deze scans en ze daarna als onafhankelijke test
gebruiken geeft een te optimistisch resultaat: houd patiënten apart voor evaluatie.

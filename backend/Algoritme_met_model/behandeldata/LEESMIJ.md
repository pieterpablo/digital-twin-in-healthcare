# Behandeldata: eerste analyse met echte tumormetingen

Deze map bevat een reproduceerbaar onderzoek naar het huidige Stein-model met
docetaxel en atezolizumab. De bestaande website, twinning.py en MPC zijn niet gewijzigd.
De parameters zijn verkennende schattingen uit echte data, geen gevalideerde behandelingseffecten.

## Wat staat waar?

- `analyse_behandeldata.py`: brondata controleren, patiënten splitsen, parameters schatten en voorspellingen evalueren.
- `voorspel_behandeling.py`: één doellaesiediameter voorspellen onder het expliciet opgegeven huidige middel.
- `toxiciteit_bronnen.json`: OAK-studiecijfers over behandelingsgerelateerde bijwerkingen, met aantallen en definities.
- `data/bron_s1_data.xlsx`: ongewijzigde openbare bron; alleen tabblad Study4 wordt geanalyseerd.
- `data/bron_metadata.json`: downloadadres, SHA256, licentie, auteurs en herkomst van de armlabels.
- `resultaten/SAMENVATTING.md`: leesbare uitkomsten en beperkingen.
- `resultaten/parameters_en_evaluatie.json`: geschatte logparameterverdelingen, splitsing en testresultaten.
- `resultaten/trainingsfits.csv` en `testvoorspellingen.csv`: controleerbare berekeningen op patiëntniveau.

## Uitvoeren

Vanuit de hoofdmap van de repository, met een Pythonomgeving met NumPy en openpyxl:

```powershell
python -m pip install -r backend/Algoritme_met_model/behandeldata/requirements.txt
python backend/Algoritme_met_model/behandeldata/analyse_behandeldata.py
python backend/Algoritme_met_model/behandeldata/voorspel_behandeling.py
```

De laatste opdracht gebruikt een fictieve meetreeks om de interface te demonstreren.
Dit analyseonderdeel gebruikt openpyxl; het is geen extra dependency van de bestaande website.

Vanuit Python in deze map:

```python
from voorspel_behandeling import voorspel_huidige_behandeling, toxiciteit_referentie

voorspelling = voorspel_huidige_behandeling(
    scan_days=[0, 42, 84], diameter_mm=[30, 28, 27], t_future=126,
    current_treatment="docetaxel",
)
referentie = toxiciteit_referentie("docetaxel")
```

Alle metingen moeten onder hetzelfde benoemde middel vallen. Dit is geen functie
om het resultaat van een behandelwissel te voorspellen. Gebruik de populatieprior
voor atezolizumab niet als bewijs dat een individuele patiënt beter af zou zijn
na overstappen. Algemene labels zoals chemo, bestraling en doelgericht worden
bewust niet naar deze twee middelen vertaald.

## Wat is daadwerkelijk geschat?

- De bron bevat 701 patiënten in Study4, verdeeld over arm 1 (docetaxel) en arm 2 (atezolizumab).
- Dit zijn diameters van één doellaesie, geen SLD van alle laesies. De kolomnaam is leidend; geen omzetting naar volume.
- Niet-evalueerbare en niet-numerieke metingen worden verwijderd, niet op nul gezet. Nulmetingen blijven behouden.
- Dagen worden per patiënt vanaf de eerste scan uitgedrukt; de oorspronkelijke dagen blijven tijdens inlezen bewaard.
- Alleen patiënten met minstens drie bruikbare metingen en een positieve baseline worden geïncludeerd.
- Binnen iedere arm gaan 70% van de patiënten naar training, 30% naar test; vaste seed 42. Eén patiënt komt nooit in beide sets.
- Op alle trainingsmetingen worden individuele maximum-likelihood-roosterfits gemaakt voor log10(ks) en log10(kg).
- Uit die puntschattingen worden een gemiddelde en covariantie per arm geschat. Deze eenvoudige plug-in methode
  modelleert de onzekerheid van de afzonderlijke fits niet volledig.
- De logparameters liggen tussen -6 en -0,5 (per dag vóór logtransformatie). Deze rekenlimieten en de lichte
  covariantieregularisatie zijn aannames; fits nabij de grenzen worden gerapporteerd.
- Testvoorspellingen gebruiken alleen eerdere scans van testpatiënten, nooit de nog te voorspellen scan.
- Er wordt vergeleken met één gepoolde trainingsprior, de bestaande handprior en de laatste meting als voorspelling.
- Na een laatste meting van nul wordt geen relatieve ankerprognose gemaakt; het aantal overgeslagen gevallen staat in de uitvoer.

De behandelingseffecten zijn al impliciet aanwezig in de geschatte curveparameters.
Vermenigvuldig deze voorspelling niet opnieuw met de fictieve 0,90/0,92-factoren uit MPC;
dat zou behandelingswerking dubbel tellen.

## Toxiciteit: echte cijfers, ander soort maat

In de primaire OAK-publicatie hadden 90/609 atezolizumabpatiënten en 247/578
docetaxelpatiënten een behandelingsgerelateerd ongewenst voorval van graad 3 of 4.
De JSON bewaart deze aantallen en een zelf berekend 95%-Wilson-interval.
Het eindpunt omvat niet graad 5 en niet alle bijwerkingen ongeacht oorzaak.

Dit zijn geobserveerde studiepercentages bij ongelijke behandelduur. De mediane
follow-up van 21 maanden is geen vaste individuele blootstellingsperiode. Er is
geen kans per 21 dagen of accumulatie-/herstelparameter uit te berekenen zonder
aanvullende tijdsgegevens en aannames. Daarom zijn die velden `null` en wordt
de huidige fictieve MPC-toxiciteit niet automatisch vervangen.

De voorkeurgewichten in de kostenfunctie zijn bovendien geen meetbare
behandelingseffecten. Ze moeten afzonderlijk worden onderbouwd en met
gevoeligheidsanalyses worden onderzocht.

## Beperkingen voor jullie project

Histologie, ECOG, PD-L1, genetische afwijkingen en bijwerkingen per patiënt ontbreken.
De data betreffen gemengd, eerder behandeld NSCLC. Er is dus geen aantoonbare validatie
specifiek voor longadenocarcinoom of voor eerstelijnsbehandeling. De huidige
richtlijnenbeslisboom en deze dataset hebben verschillende toepassingsgebieden.

De schattingen blijken in deze test niet beter te voorspellen dan de handprior.
De eenvoudige referentie met de laatste meting heeft een lagere gemiddelde fout.
De parameters daarom niet automatisch in de bestaande MPC zetten.

Voor klinisch onderbouwde MPC zijn aanvullende data over geschikte patiëntgroepen,
werkelijk gegeven behandelingen, wisselmomenten en bijwerkingen nodig. Voor deze
gegevens kan een begeleider een onderzoeksaanvraag via Vivli ondersteunen.

## Bronnen en licentie

1. Ghaffari Laleh et al. (2022), *Classical mathematical models for prediction of response to chemotherapy and immunotherapy*.
   https://doi.org/10.1371/journal.pcbi.1009822
2. Openbare S1 Data (CC BY 4.0): https://doi.org/10.1371/journal.pcbi.1009822.s006
   De auteurs behouden het auteursrecht. De oorspronkelijke XLSX is ongewijzigd;
   de analyse en resultaten in deze map zijn eigen afgeleide berekeningen.
3. Mercier en Sabanés Bové, TGI-OS Training, armlabels Study4:
   https://rconis.github.io/tgi-os-training/session-os/0_setup.html
4. Rittmeyer et al. (2017), OAK: https://doi.org/10.1016/S0140-6736(16)32517-X
   https://pubmed.ncbi.nlm.nih.gov/27979383/
5. Toegang uitgebreide Roche-studiedata: https://vivli.org/ourmember/roche/

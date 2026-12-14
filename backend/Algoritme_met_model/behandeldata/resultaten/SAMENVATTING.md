# Resultaten openbare OAK-subset

Verkennende analyse, niet klinisch gevalideerd en niet aangesloten op MPC.

Bron: 701 patiënten; na opschoning 696 patiënten.
Training: 486; test: 210 patiënten.
Uitkomst: diameter van één doellaesie in mm, geen totale SLD.

| Behandeling | Aantal testvoorspellingen | MAE behandelprior | MAE handprior | MAE laatste meting | Dekking 80%-interval |
| --- | ---: | ---: | ---: | ---: | ---: |
| docetaxel | 284 | 5.02 mm | 5.02 mm | 4.36 mm | 79.6% |
| atezolizumab | 496 | 4.06 mm | 4.05 mm | 3.39 mm | 83.1% |

MAE = gemiddelde absolute fout; lager is beter. De handprior is hier met dezelfde
verankering, grenzen en foutaannames geëvalueerd en is dus geen exacte herhaling van de oude app.
De test bevat meerdere voorspellingen per patiënt; dit zijn geen onafhankelijke patiënten.

De behandelprior is in deze test niet beter qua MAE dan de handprior. De laatste meting
als voorspelling scoort beter dan beide. Daarom geen automatische vervanging in MPC.

## Grenzen van de schatting

- docetaxel: 226 trainingspatiënten; 8.8% van de fits nabij een numerieke grens.
- atezolizumab: 260 trainingspatiënten; 18.8% van de fits nabij een numerieke grens.

- Geen histologie: geen adenocarcinoom-specifieke validatie mogelijk.
- Eerder behandelde NSCLC-populatie, niet automatisch geldig in eerste lijn.
- Selectie op beschikbare scans; vroege uitval is ondervertegenwoordigd.
- NOT EVALUABLE, TOO SMALL TO MEASURE en ontbrekende waarden verwijderd, niet nul gemaakt.
- Point-estimate priors onderschatten mogelijk schattingsonzekerheid; grensfits en identificeerbaarheid beoordelen.
- Foutmodel 2 mm + 10% en logparametergrenzen zijn aannames, niet hier gevalideerd.
- Verankering op gemeten laatste LD behandelt die waarde niet als latent onzeker.
- Geen bewijs voor individuele behandelwissels of gecombineerde schema-effecten.
- 80%-interval is pointwise; model gebruikt vaste samplegroottes en reproduceerbare seed.
- Tijd herleid naar eerste meetdag; deze is niet noodzakelijk de startdag van de therapie.

Geen statistische significantieclaim of bewijs voor het beste geneesmiddel.
Toxiciteit staat apart in toxiciteit_bronnen.json; studiepercentages zijn geen intervalkosten.

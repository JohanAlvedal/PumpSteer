# PumpSteer – Thermal Learning v2

**Teknisk granskning och implementationsplan, 13 december 2026**

| Kontroll | Resultat vid granskningen |
|---|---|
| Repository | `JohanAlvedal/PumpSteer` |
| Projektmapp | `/home/johan-lvedal/PumpSteer` |
| Branch | `feature/thermal-learning-validation` |
| Granskad revision | `5630f54` |
| Jämförelse efter `git fetch origin` | 0 commits före och 0 efter `origin/main` |
| Arbetskatalog före dokumentet | Ren |
| Status | Utredning klar. Ingen implementation, commit eller push. |

Branchen fanns redan. Inget branchbyte eller återställning behövdes. Granskningen omfattade implementation, persistens, tester, tidigare ändringar, [arkitektur](docs/ARCHITECTURE.md), [roadmap](docs/ROADMAP.md) och [designbeslut](docs/DECISIONS.md). Någon `AGENTS.md` hittades inte. Även [.github/copilot.yaml](.github/copilot.yaml) kontrollerades. Delar av den beskriver en äldre arkitektur.

Små experiment genomfördes i minnet mot befintlig Python-kod. Den ordinarie testsviten kunde inte köras eftersom `pytest` saknades i Python-miljön. Inga beroenden installerades. Produktionsbedömningen bygger på den rapporterade diagnostiken. Enskilda tidsserier från installationen var inte tillgängliga.

## 1. Sammanfattning

**ThermalModel har en användbar grund, men dagens diagnostik räcker inte för att avgöra hur länge huset kan bromsas med bibehållen komfort.**

Modellen lär sig från korta, kraftigt överlappande temperaturförändringar. Valideringen omfattar ett urval av bromssessionerna och använder delvis information som blev tillgänglig efter prognostillfället. En, två och tre timmar har ännu inte verifierats var för sig. Dessutom kan ett reservvärde som aldrig lärts in bli giltigt efter en omstart.

Behåll den matematiska grundmodellen. Prioritera mätning, validering och persistens innan mer avancerad fysik övervägs. Högre confidence är inget självständigt kvalitetsmål.

| Prioritet | Fynd | Bedömning |
|---|---|---|
| P0 | Reservvärdet för `thermal_k` kan bli giltigt efter omstart | Reproducerat fel |
| P0 | Valideringen använder faktiskt framtida utomhustemperatur | Bekräftad begränsning |
| P0 | Separat prognosvalidering för 1, 2 och 3 timmar saknas | Bekräftad brist |
| P1 | Korta, överlappande mätfönster påverkar skattningen | Bekräftad metodbrist |
| P1 | Valideringsurvalet påverkas av utfallet och flyttalsavrundning | Bekräftad metodbrist |
| P1 | Omträning kan utebli trots mycket högt relativt fel | Bekräftat beteende |
| P1 | Inlärningsdata kan förloras vid omstart | Bekräftad risk |
| P2 | Olika bromsstyrkor och lagrad värme blandas | Sannolik felkälla |
| P2 | Solinstrålning, internvärme och kvarvarande värmeproduktion | Hypoteser som behöver mätas |

P0 avser tillförlitligheten hos framtida modellvalidering. Granskningen hittade ingen direkt påverkan från ThermalModel på dagens aktiva reglering.

## 2. Analys av produktionsvärdena

| Diagnostik | Värde | Tolkning |
|---|---:|---|
| Thermal confidence | 52,8 % | Heuristiskt kvalitetsmått |
| Learning sessions | 134 | Ackumulerade godkända inlärningssessioner |
| Validated sessions | 37 | Valideringar för nuvarande modell |
| Thermal samples | 240 | Maximal mängd observationer i senaste anpassningen |
| Prediction MAE | 0,14 °C | Genomsnittligt absolut prognosfel |
| Relative prediction error | 94 % | Felet är nästan lika stort som medelfallet |
| Fit RMSE | 0,18 °C/h | Anpassningsfel för temperaturhastighet |
| Mean validated drop | 0,15 °C | Liten observerad förändring |

### 2.1 Confidence fungerar ungefär som avsett

[Beräkningen av confidence](custom_components/pumpsteer/thermal_model.py#L224) väger samman antal samples (35 %), anpassningskvalitet (35 %), antal sessioner (15 %) och relativ prognosnoggrannhet (15 %). En ogiltig modell ger noll. Utan validering begränsas värdet till 50 %. Med validering bestäms taket av det relativa felet.

```text
Sample score      = min(1, 240 / 60)              = 1,00
Fit score         = max(0, 1 − 0,18 / 1,0)        = 0,82
Session score     = min(1, 134 / 5)               = 1,00
Validation score  = max(0, 1 − 0,94)               = 0,06
Viktat värde      = 0,35 + 0,287 + 0,15 + 0,009   = 79,6 %
Valideringstak    = 50 % + 50 % × 0,06             = 53 %
```

Avrundade indata förklarar sannolikt skillnaden mot 52,8 %. Det relativa felet beräknas som MAE delat med det största av medelfallet och 0,1 °C. Det är en kvot mellan medelvärden. Confidence är ingen statistisk sannolikhet för bibehållen komfort. Behåll principen att många samples inte ensamma får ge hög tilltro.

### 2.2 Hur bra är 0,14 °C?

Nuvarande validering begränsar uppmätt fall till minst noll. En prognos om oförändrad temperatur skulle därför på exakt samma validerade observationer få MAE lika med medelfallet.

| Modell | MAE |
|---|---:|
| Oförändrad inomhustemperatur | 0,15 °C |
| Nuvarande ThermalModel | 0,14 °C |

Förbättringen är omkring **0,01 °C**, eller 6–7 % med rapporterad avrundning. Det är okänt om den är statistiskt stabil, praktiskt betydelsefull eller generaliserbar. Urvalet har dessutom delvis gjorts utifrån modellens egna prognoser. Se jämförelsen som en första indikation. Första målet för v2 är att påvisa prognosvärde mot en enkel referens på framtida, jämförbara observationer.

## 3. Rotorsaksanalys av skattningen

### 3.1 Hur thermal_k beräknas

[fit()](custom_components/pumpsteer/thermal_model.py#L431) använder sambandet

```text
ΔT = T_inne − T_ute
dT_inne/dt = −k × ΔT
k = −Σ(rᵢ × ΔTᵢ) / Σ(ΔTᵢ²)
```

Här är r observerad temperaturhastighet i °C/h och k en effektiv avkylningskoefficient i h⁻¹. Regressionen går genom origo. Den är lokal, begriplig och kräver inga externa bibliotek. Minst 20 godkända samples krävs. Bufferten rymmer 240. Endast ändliga värden strikt mellan 0,001 och 0,5 accepteras. Misslyckad anpassning bevarar tidigare giltigt k och dess kvalitet. Vid ett k utanför intervallet töms dock den väntande samplebufferten.

Modellen antar samma effektiva samband under alla observerade förhållanden. Om golvvärmen levererar mycket värme första timmen och mindre senare blir k ett genomsnitt. Verifiera först om det räcker.

### 3.2 För korta mätfönster

[_compute_rate()](custom_components/pumpsteer/thermal_model.py#L408) använder den äldsta och senaste observationen i en buffert med tio värden. Minsta tidsfönster är tre minuter och största tillåtna observationsglapp fem minuter. Vid minutvis polling täcker en fylld buffert ungefär nio minuter. Mellanliggande temperaturer ingår inte direkt i lutningsberäkningen.

| Fönster | Ett steg | Skattad hastighet |
|---:|---:|---:|
| 3 minuter | −0,1 °C | −2,00 °C/h |
| 5 minuter | −0,1 °C | −1,20 °C/h |
| 9 minuter | −0,1 °C | −0,67 °C/h |
| 15 minuter | −0,1 °C | −0,40 °C/h |
| 30 minuter | −0,1 °C | −0,20 °C/h |
| 60 minuter | −0,1 °C | −0,10 °C/h |

Vid jämn verklig avkylning kan en givare visa 21,0 flera gånger och sedan 20,9 flera gånger. Modellen ser omväxlande stillastående temperatur och snabb avkylning. Det kan höja RMSE och ge instabil skattning. Den faktiska påverkan i installationen kräver tidsserier.

Utvärdera tidsbaserade fönster på 30, 45 och 60 minuter samt hela sessioner. Börja med 30 minuter utan överlappning och välj slutlig längd efter jämförande validering.

### 3.3 Överlappande samples ger en missvisande bild av datamängden

[collect_braking_sample()](custom_components/pumpsteer/thermal_model.py#L372) anropas under varje kvalificerad reglercykel. Fönstren 10.00–10.09, 10.01–10.10, 10.02–10.11 och 10.03–10.12 innehåller nästan samma information. Ett temperatursteg kan bidra många gånger.

240 samples kan vid kontinuerlig minutpolling motsvara omkring fyra timmars kvalificerad bromsning. En lång period kan dominera inlärningen. Pollingfrekvensen påverkar antalet samples och därmed confidence. Skilj på antal mätningar, godkända inlärningsfönster, separata bromssessioner och total kvalificerad observationstid. Använd främst separata sessioner och observationstid för att beskriva täckningen.

### 3.4 Flat temperatur, kvantisering och asymmetri

Commit `987ffef` tillåter redan flata observationer. [Befintliga regressionstester](tests/test_thermal_learning_bias_and_refit.py) skyddar beteendet. Att välja enbart fallande temperatur skulle överskatta avkylningen.

Nuvarande hastighetsgränser är −5,0 respektive +1,0 °C/h. Följande reproducerades i befintlig kod.

| Observation under tre minuter | Hastighet | Accepteras |
|---|---:|---|
| 21,0 → 20,9 °C | −2,0 °C/h | Ja |
| 21,0 → 21,1 °C | +2,0 °C/h | Nej |

Symmetriskt brus kan ge asymmetriskt urval. Effekten i produktion är okänd. Behåll flata och rimliga positiva förändringar, använd längre fönster, pröva symmetriska plausibilitetsgränser och registrera avvisningsorsaker. Vid k nära noll bör diagnostiken visa att avkylning inte kunnat påvisas. Bevara tidigare giltigt k och markera att det inte kunnat bekräftas.

### 3.5 Urval av bromssituationer

[Prisgrenen i sensor.py](custom_components/pumpsteer/sensor.py#L1494) kräver dyr el och följande villkor.

```python
learning_active = (
    brake_requested
    and factor >= 0.75
    and outdoor <= summer_threshold - 2.0
    and indoor - outdoor >= 2.0
)
```

Det avgränsar inlärningen från normal PI, preheating, pre-brake, precooling, summer mode, safe mode, tidig ramp-in och komfortfrisläppning. Temperaturhistoriken återställs vid början av en ny kvalificerad period. Bevara dessa skydd.

Vid faktor 0,75 kan rampen fortfarande stiga mot 1,0. Bromsdjup, PI-behov, förfluten bromstid, tidigare förvärmning, värmepumpens egen reglering och lagrad energi kan ge olika avkylning vid samma temperaturer. Regressionen ger stora temperaturskillnader större vikt genom ΔT². Om k varierar kan mildväder därför bli sämre representerat.

Behåll kvalificeringsvillkoren initialt. Registrera bromsfaktor vid start och i genomsnitt, konfigurerat bromsdjup, inne–ute-differens, tid sedan faktisk prisbromsning började och eventuell föregående preheat. Undersök fel per grupp innan gränsen exempelvis höjs till 0,95. En skärpning kan minska underlaget utan bevisad nytta.

## 4. Inlärning och validering

### 4.1 Sessionslivscykel

[_update_thermal_learning()](custom_components/pumpsteer/sensor.py#L907) och [sessionshanteringen](custom_components/pumpsteer/thermal_model.py#L502) startar en session när villkoren uppfylls. Starttid, innetemperatur, k och dess giltighet vid start, summa och antal utetemperaturer samt sista godkända innetemperatur och tid sparas.

| Händelse | Gräns |
|---|---:|
| Minsta fönster för hastighetsskattning | 3 minuter |
| Maximalt observationsglapp | 5 minuter |
| Minsta räknade inlärningssession | 10 minuter |
| Minsta valideringssession | 60 minuter |

När kvalificeringen upphör avslutas sessionen med den sista kvalificerade observationen. Efterföljande PI-drift blandas därmed inte in. Vid tidsfel, för långa glapp, safe mode eller uppdateringsfel avbryts valideringen. Startvärdet på k fryses redan, vilket motverkar efterhandsvalidering med ett senare anpassat k.

Samples kan samlas redan efter tre minuter även om sessionen sedan understiger tio minuter eller avbryts. Tidigare accepterade samples kan finnas kvar. En period kan därför bidra till regressionen utan att räknas som inlärningssession eller validering. Dokumentera reglerna och skilj avslutade godkända fönster från ofullständiga perioder.

### 4.2 Är 60 minuters validering tillräckligt?

Commit `88b0620` införde längre validering och fel relativt temperaturfallet. Behåll förbättringen. 60 minuter är dock en minimigräns. Sessioner på 61, 85, 120 och 190 minuter kan alla bidra till samma MAE. Det ger inget separat mått för en bestämd horisont.

Långa sessioner är också selekterade. Situationer där komfortgolvet nås tidigt kan bli underrepresenterade i två- och tretimmarsstatistiken. Redovisa därför avbrott och tidiga komfortfrisläppningar.

### 4.3 Framtida utomhustemperatur används i efterhand

[end_validation_session()](custom_components/pumpsteer/thermal_model.py#L544) beräknar ett aritmetiskt medelvärde av uppmätta utetemperaturer under sessionen. Därefter beräknas temperaturfallet med startvärdet på k, starttemperaturen, detta medelvärde och den slutliga verkliga längden. Oregelbunden polling kan dessutom vikta utetemperaturen ojämnt över tid.

Metoden är användbar för att beskriva avkylning under observerade förhållanden. Vid start är varken verkligt framtida väder eller slutlig bromslängd kända. Behåll efterhandsanalysen separat och komplettera med förhandsprognoser där alla indata fryses. Då kan modellens förmåga under observerat väder skiljas från PumpSteers faktiska prognosförmåga.

### 4.4 Valideringsurvalet påverkas av utfallet

Utöver giltigt k vid start och minst 60 minuter krävs `actual_drop >= 0.1 or predicted_drop >= 0.3`. Avsikten är att små förändringar inte ska ge överdriven tilltro. Urvalet kan samtidigt utesluta bra prognoser och dölja överskattningar.

| Prognos | Verkligt fall | Valideras |
|---:|---:|---|
| 0,05 °C | 0,00 °C | Nej |
| 0,20 °C | 0,00 °C | Nej |
| 0,29 °C | 0,00 °C | Nej |
| 0,30 °C | 0,00 °C | Ja |
| 0,05 °C | 0,20 °C | Ja |

Två nominellt lika stora fall reproducerades med en timmes session och prognos under 0,3 °C.

| Temperaturförändring | Python-resultat | Valideras |
|---|---:|---|
| 21,0 → 20,9 °C | 0,10000000000000142 | Ja |
| 20,9 → 20,8 °C | 0,09999999999999787 | Nej |

Använd numeriskt stabil jämförelse vid befintliga trösklar. I ny förhandsvalidering ska alla fullständiga, på förhand kvalificerade observationer räknas. Redovisa separat förändringar över givarens förväntade upplösning, flata observationer och ofullständiga eller avbrutna prognoser.

### 4.5 Temperaturökningar försvinner ur dagens prognosfel

Nuvarande beräkning är `max(0.0, start_indoor - last_indoor)`. Det är begripligt för ett ensidigt komfortmått men förlorar information vid modellutvärdering.

| Start | Slut | Prognostiserat fall | Nuvarande absolutfel | Verkligt temperaturfel |
|---:|---:|---:|---:|---:|
| 21,0 | 21,0 | 0,2 | 0,2 | 0,2 |
| 21,0 | 21,2 | 0,2 | 0,2 | 0,4 |

Behåll äldre mått för kompatibilitet. Använd i den nya valideringen signerat fall D = T_start − T_slut och fel e = D_verkligt − D_prognos. Positivt fel betyder snabbare avkylning än väntat. Löpande MAE beräknas korrekt för det nuvarande urvalet, men beskriver därmed ett begränsat utfall. Senaste sessionsuppgifter kan bytas även när senaste valideringsfelet ligger kvar. Märk vilket tillfälle varje värde gäller.

## 5. Omträning och persistens

### 5.1 Modellen kan fastna trots stort relativt fel

[should_refit()](custom_components/pumpsteer/thermal_model.py#L269) kräver minst 20 väntande samples. En ogiltig modell får då anpassas. En giltig modell kräver dessutom minst tre validerade sessioner och MAE över 0,3 °C. Med 37 valideringar och MAE 0,14 °C utlöses ingen omträning trots 94 % relativt fel. De 240 rapporterade samples avser senaste anpassning, inte antalet väntande samples.

Behåll skyddet mot ständig omträning. Utvärdera absolut och relativt fel, systematisk avvikelse, mängd ny oberoende data och kandidatens resultat på senare sessioner. Högt relativt fel kan motivera en kandidat men bör inte ensamt ersätta nuvarande k.

### 5.2 Tidpunkt och historisk statistik

Anropen efter avslutad bromsfas, vid avslutad ramp och övergång till preheat ligger i linje med arkitekturen. Se [sensor.py](custom_components/pumpsteer/sensor.py#L1536), [preheat-övergången](custom_components/pumpsteer/sensor.py#L1704) och [avslutad ramp](custom_components/pumpsteer/sensor.py#L1820). Återanvänd tidpunkterna.

Lyckad anpassning avbryter aktiv validering och nollställer modellberoende felstatistik. Det är korrekt eftersom felen tillhör föregående k. Commit `3c686c4` och tester skyddar delar av logiken. Bevara också en kompakt sammanfattning av föregående modell och separat ackumulerad inlärningshistorik. Blanda inte gamla och nya prognosfel.

### 5.3 Reproducerat återställningsfel för thermal_k

En ny modell har `_FALLBACK_K = 0.05` och `_valid = False`. Sensorn publicerar både `thermal_k` och `thermal_k_valid`. [Återställningen i sensor.py](custom_components/pumpsteer/sensor.py#L384) skickar ett numeriskt k till [restore_k()](custom_components/pumpsteer/thermal_model.py#L288) utan att först kontrollera flaggan. Reservvärdet ligger inom godkänt intervall.

| Tillstånd | k | is_valid |
|---|---:|---|
| Ny modell | 0,05 | False |
| Efter simulerad befintlig återställning | 0,05 | True |

En aldrig anpassad modell kan därmed behandlas som inlärd, även i `should_refit()`.

| Sparat tillstånd | Rekommenderat beteende |
|---|---|
| Giltighetsflagga sann och giltigt k | Återställ modellen |
| Giltighetsflagga falsk | Behåll modellen som ogiltig |
| Äldre format utan flagga med trovärdig anpassningshistorik | Kompatibel återställning |
| Äldre format med enbart k | Bevara värdet som obekräftat tills ursprunget kan fastställas |
| Ogiltigt eller icke ändligt k | Avvisa |

Ett faktiskt inlärt k på exakt 0,05 ska kunna återställas. Värdet ensamt räcker inte för att avgöra ursprunget.

### 5.4 Inlärningsdata är sårbara vid omstart

Nuvarande modell återställer k, sampleantal för senaste anpassning, RMSE, sessionsräknare, MAE, medelfall och senaste sessionsdiagnostik. Publicerade värden är avrundade, bland annat k till fyra decimaler. Väntande samples, pågående temperaturhistorik, aktiv session och tidigare rådata återställs inte. Det är korrekt att bryta den pågående mätningen vid ett okänt driftavbrott.

[_enter_safe_mode()](custom_components/pumpsteer/sensor.py#L940) och vissa felvägar ersätter attributen med begränsad statusinformation utan termisk modell. Återläsning av attribut förutsätter dessutom numeriskt sensortillstånd. Vid omstart kan den senaste återställningsbara informationen därför sakna inlärningen.

Utöka sensorns befintliga [extra återställningsdata](custom_components/pumpsteer/sensor.py#L292) med en separat versionsmärkt termisk del. Spara k med full precision, giltighetsflagga, kompakt statistik och begränsat antal avslutade godkända fönster som väntar på anpassning. Låt detta fungera även med safe mode som publicerat läge. Bevara bromstillståndets befintliga nycklar och beteende. Använd äldre attribut som migreringskälla. Ingen ny databas eller obegränsad råhistorik behövs.

## 6. Fysikalisk tolkning

### 6.1 Effektiv avkylning under bromsning

PumpSteer ändrar den utomhustemperatur som värmepumpen uppfattar. Pumpen kan fortsätta producera värme, cirkulera varmt vatten, utnyttja lagrad energi och följa sin egen värmekurva. En förenklad energibalans är

```text
C × dT/dt = −H × (T_inne − T_ute) + Q_pump + Q_lagrad + Q_sol + Q_intern
```

Här beskriver C värmekapacitet, H värmeförlust per grad och Q-termerna värmebidragen. Nuvarande k fångar den samlade observerade effekten under bromsning. Beskriv det som **effektiv avkylningskoefficient under PumpSteer-bromsning**. Det räcker inte för slutsatser om husets passiva avkylning eller isolering. För planering är den observerade responsen relevant så länge framtida drift liknar de inlärda förhållandena.

### 6.2 Möjliga felkällor

| Faktor | Möjlig påverkan | Rekommenderad hantering |
|---|---|---|
| Golvvärme | Fördröjd avkylning | Jämför fel per horisont |
| Lagrad värme efter preheat | Mindre avkylning i början | Registrera föregående driftläge |
| Kvarvarande värmepumpseffekt | Lägre effektiv avkylning | Registrera bromsstyrka |
| Fallande utetemperatur | Snabbare avkylning | Använd redan tillgänglig väderprofil |
| Solinstrålning | Stabil eller stigande temperatur | Analysera fel per tid på dygnet |
| Matlagning och personer | Tillfällig internvärme | Behåll observationer och analysera avvikelser |
| Givarupplösning | Trappsteg i temperaturserien | Längre mätfönster |
| Givarplacering | Lokal temperatur avviker från huset | Beskriv modellens representativitet |
| Olika bromsdjup | Olika kvarvarande värmeproduktion | Registrera bromskontext |

Avvakta med tvånodsmodeller för golv och luft, separat skattning av värmekapacitet, Kalmanfilter, neurala nätverk, automatisk hustyp och krav på nya givare. Om data senare visar god entimmesprognos men systematisk underskattning efter tre timmar kan en enkel tidsberoende korrigering prövas.

## 7. Prognosförmåga efter 1–3 timmar

### 7.1 Befintliga funktioner

[predict_drop()](custom_components/pumpsteer/thermal_model.py#L631) beräknar ett linjärt fall som k × max(0, T_inne − T_ute) × tid i timmar, begränsat till minst noll. Det är en snabb och begriplig referens. Utetemperatur och temperaturskillnad hålls fasta. Osäkerhet saknas. Funktionen kan använda reservvärdet även när modellen är ogiltig.

[predict_drop_profile()](custom_components/pumpsteer/thermal_model.py#L645) uppdaterar innetemperaturen stegvis. Standardsteget är 60 minuter. Första steget använder aktuell utetemperatur. Sista tillgängliga temperatur hålls om profilen tar slut. Återanvänd funktionen för flera timmar. Anpassa tidsstämplade väderpunkter till steglängden och markera brister i täckningen. Om saknade punkter bara filtreras bort förskjuts tidsaxeln. Funktionen anger inte hur stor del som bygger på reservvärden. Vid små k och korta horisonter kan skillnaden mellan linjär och stegvis beräkning vara mindre viktig än datakvaliteten. Verifiera innan matematiken ändras.

[brake_is_safe()](custom_components/pumpsteer/thermal_model.py#L680) jämför beräknad sluttemperatur med komfortgolvet. Den kontrollerar varken modellgiltighet, antal valideringar, historisk underskattning, osäkerhet, representativitet eller framtida väderprofil. Den används inte för aktiva bromsbeslut i granskad kod. Behåll funktionen för kompatibilitet och beskriv svaret som en deterministisk jämförelse. Det saknas underlag för operativ säkerhetsbedömning.

### 7.2 Bedömning per horisont

| Horisont | Kan beräknas | Separat validerad | Bedömning |
|---|---|---|---|
| 1 timme | Ja | Nej | Lovande men otillräckligt verifierad |
| 2 timmar | Ja | Nej | Osäker |
| 3 timmar | Ja | Nej | Mycket osäker |

Dagens MAE på 0,14 °C kan inte extrapoleras direkt till någon av horisonterna. Golvvärme kan hålla temperaturen nästan konstant första timmen och bidra mindre tredje timmen. Ett gemensamt felmått döljer sådana förlopp.

## 8. Rekommenderad lösning – diagnostiska skuggprognoser

### 8.1 Princip

Gör tre prognoser vid början av en kvalificerad bromssession. Följ upp dem mot observationer som kommer senare. Utöka befintlig ThermalModel och dess sessionshantering. Ingen ny regulator behövs.

```text
             Kvalificerad bromsning börjar
                          │
               Frys modell och indata
                          │
            ┌─────────────┼─────────────┐
            ▼             ▼             ▼
        Prognos 1 h   Prognos 2 h   Prognos 3 h
            │             │             │
        Utfall 1 h    Utfall 2 h    Utfall 3 h
            └─────────────┼─────────────┘
                          ▼
                Diagnostisk statistik
                          ▼
                    Home Assistant

           Ingen återkoppling till styrningen
```

### 8.2 Frys förutsättningarna

Spara starttid, innetemperatur, aktuell utetemperatur, giltigt k, modellversion, tillgängliga framtida utetemperaturer, bromsfaktor, bromsdjup, aktuellt komfortgolv och kvalificeringsstatus. Beräkna och spara resultaten för samtliga horisonter direkt. Senare väderuppdateringar, observationer och omträning får inte skriva om utfärdade prognoser.

### 8.3 Återanvänd väderprognosen

[forecast.py](custom_components/pumpsteer/forecast.py) har redan tidsstämplade `ForecastPoint`. [sensor.py](custom_components/pumpsteer/sensor.py#L1310) bygger en prognos för ThermalOutlook. Återanvänd informationen lokalt när den finns. Ingen ytterligare extern tjänst, väntan eller ändring av ThermalOutlook och dess preheat-beslut behövs.

| Information | Prognosmetod |
|---|---|
| Komplett väderprofil | `predict_drop_profile()` |
| Giltig modell men väderprognos saknas | `predict_drop()` med konstant utetemperatur |
| Ofullständig profil | Tydligt markerad begränsad prognos eller separat reservmetod |
| Ogiltig modell | Otillgänglig |
| Saknad inne- eller utetemperatur | Otillgänglig |

Registrera metod och täckning för jämförelse. Använd aldrig senare hämtat väder som om det varit känt vid start.

### 8.4 Registrera utfallet

Använd första godkända observation vid eller strax efter respektive mål inom en fördefinierad liten tolerans. Registrera verklig förfluten tid och hantera sommar- och vintertid. Vid utebliven observation inom toleransen markeras utfallet som ofullständigt.

| Tid | Händelse |
|---|---|
| 16.00 | Skapa prognoser för 1, 2 och 3 timmar |
| 17.00 | Utvärdera 1 timme |
| 18.00 | Utvärdera 2 timmar |
| 18.25 | Bromsningen avslutas |
| 19.00 | Tretimmarsutfallet saknas eftersom bromsningen avbröts |

De två första utfallen förblir giltiga. Den tredje prognosen kan avbrottsmarkeras redan 18.25. Temperaturen efter övergång till annan drift får inte räknas som utfall under fortsatt bromsning.

### 8.5 Undvik överlappande prognoser

Skapa initialt högst en prognosuppsättning per sammanhängande faktisk bromsepisod. Det begränsar minnesbehovet och hindrar att en lång period dominerar genom nya prognoser varje minut. Horisonterna från samma start är statistiskt relaterade och ska redovisas separat. Korta växlingar i kvalificering får inte skapa upprepade prognoser för samma episod.

### 8.6 Avbrott och tidig komfortfrisläppning

Registrera avslutad prisperiod, nått komfortgolv, för låg bromsfaktor, saknade observationer, safe mode, omstart eller ändrade modellförutsättningar. Skilj slutförda horisonter från avbrutna. Om avbrott vid komfortgolvet bara försvinner kan långtidsprognoserna se för bra ut.

Redovisa tid till komfortgolv, observerad temperatur, prognostiserad temperatur vid motsvarande tid utifrån frysta startdata och om modellen indikerat tillräcklig marginal. Använd samma frysta prognosmetod för den faktiska avbrottstiden. Det säger något om risken för tidigare komfortförlust även när hela horisonten inte kan observeras.

### 8.7 Stabil respektive planerad bromsning

Första versionen prognostiserar återstående tid under fortsatt kvalificerad bromsning. En senare separat diagnostik kan, enligt [roadmap](docs/ROADMAP.md), göra en prognos redan före planerad bromsning. Den måste också hantera ramp-in, tidigare preheat och tid till faktiskt ingrepp. Håll prognostyperna åtskilda. En verifierad prognos under stabil bromsning bevisar inte att hela prisperioden kan förutsägas i förväg.

## 9. Kvalitetsmått

### 9.1 Redovisa varje tidshorisont separat

| Mått | Vad det visar |
|---|---|
| Antal fullständiga prognoser | Datamängd |
| Antal avbrutna prognoser | Representativitet |
| MAE | Genomsnittlig absolut felstorlek |
| Signerat medelfel | Systematisk över- eller underskattning |
| RMSE | Känslighet för större fel |
| Genomsnittligt faktiskt fall | Typisk förändring |
| Referens-MAE | Fel vid antagande om oförändrad temperatur |
| Relativ förbättring, skill | Prognosvärde mot referensen |
| P90 för underskattning | Större komfortrelevanta fel |
| Tidiga komfortfrisläppningar | Fall där fortsatt bromsning inte kunde observeras |

Börja med antal, MAE, signerat medelfel, referensfel och avbrott. Alla mått behöver inte publiceras som egna attribut från början.

### 9.2 Jämför med oförändrad temperatur

```text
Skill = 1 − MAE_modell / MAE_referens
```

Jämför på samma framtida observationer. Vid signerade utfall är referensfelet medelvärdet av den absoluta temperaturförändringen.

| Skill | Tolkning |
|---:|---|
| 1,0 | Perfekt prognos |
| 0,5 | Halverat fel |
| 0,2 | 20 % lägre fel |
| 0,0 | Samma fel som referensen |
| Negativt | Sämre än oförändrad temperatur |

När referensfelet är noll eller för litet för meningsfull jämförelse ska måttet vara otillgängligt.

### 9.3 Följ särskilt underskattning

| Prognostiserat fall | Verkligt fall | Konsekvens |
|---:|---:|---|
| 0,4 °C | 0,1 °C | Bromsningen kan ha bedömts onödigt försiktigt |
| 0,1 °C | 0,4 °C | Komfortmarginalen kan ha överskattats |

Båda ger absolutfel 0,3 °C. För framtida komfortskydd är det andra fallet viktigare. Följ systematisk underskattning och stora positiva fel separat. En liten begränsad historik av signerade fel kan stödja percentiler. Markera percentiler som preliminära eller otillgängliga vid litet underlag.

## 10. Förbättrad inlärning

### 10.1 Behåll befintligt k som jämförelse

Ersätt inte produktionsvärdet direkt. Jämför befintligt k, kandidat-k från längre fönster och oförändrad temperatur på samma framtida sessioner. Ett extra kandidatvärde med begränsad statistik i ThermalModel räcker. Ingen ny modellklass eller styrkomponent behövs.

### 10.2 Skatta k med tidsbaserade fönster

För varje fullständigt, godkänt fönster med tid mätt i timmar beräknas

```text
X = ∫ från t₀ till t₁ av (T_inne(t) − T_ute(t)) dt
Y = T_inne(t₀) − T_inne(t₁)
k = Σ(X × Y) / Σ(X²)
```

Detta behåller minsta kvadratmetoden, tar hänsyn till förändrat väder och minskar påverkan från enskilda steg och upprepade överlappande fönster. Använd verkliga tidsintervall. Med lika långa fönster liknar skattningen dagens regression men använder temperaturskillnaden över hela förloppet. Beräkningen kan göras lokalt med begränsat minne.

Ändpunkterna är fortfarande känsliga för kvantisering. Jämför vid behov med korta medelvärden i början och slutet. Lägg bara till utjämning om testerna visar tydlig förbättring.

### 10.3 Begränsa enskilda sessioners vikt

Även separata fönster från samma långa period kan vara starkt relaterade. Kräv både tillräckligt många godkända fönster och separata bromssessioner. Överväg begränsad vikt per session. Fastställ gränser genom jämförande tester. Dagens 20 samples är inte jämförbara med 20 halvtimmesfönster.

### 10.4 Separera träning och framtida validering

Exempel på tidsordnad jämförelse:

1. Samla inlärningsdata under session 1–20.
2. Beräkna kandidat-k efter avslutad bromsfas.
3. Från session 21 fryses befintligt k och kandidat-k vid start.
4. Skapa båda prognoserna och jämför dem med samma senare utfall.

Antalet sessioner i exemplet är illustrativt. En färdigvaliderad session får användas för en senare modellgeneration. Den nya modellens resultat på samma träningssession får aldrig presenteras som en förhandsprognos.

## 11. Confidence och prognosernas tillgänglighet

### 11.1 Bakåtkompatibilitet

Behåll `thermal_confidence`, `thermal_confidence_percent`, `thermal_relative_prediction_error`, `thermal_prediction_mae_c` och `thermal_fit_rmse_c_per_hour`. Dokumentera att det globala värdet ger en överblick över modellkvaliteten. Varje horisont behöver egen bedömning.

### 11.2 Föreslagen status per horisont

| Status | Betydelse |
|---|---|
| `unavailable` | Ingen giltig modell eller nödvändiga indata saknas |
| `learning` | Prognosen kan beräknas men för få verifierade observationer finns |
| `uncertain` | Svag träffsäkerhet eller otillräcklig representativitet |
| `validated` | Dokumenterade diagnostiska kvalitetskrav är uppfyllda |

Exempelvis kan 1 timme vara validerad, 2 timmar osäker och 3 timmar under inlärning. Validering gäller endast diagnostiskt bruk under specificerade förhållanden. Automatisk styrning kräver separat beslut.

### 11.3 När tilltron bör begränsas

För få observationer, en ny modellversion, många avbrott, svag förbättring mot referensen, systematisk underskattning, avvikande bromsstyrka, temperaturer utanför träningsområdet, bristande vädertäckning och förväntade fall nära givarupplösningen begränsar tilltron. En beräkningsbar men osäker prognos kan visas med tydlig status.

## 12. Förväntad praktisk nytta

### 12.1 Bedöma bromslängd

Anta 21,0 °C inne, komfortgolv 20,5 °C och därmed 0,5 °C marginal. Följande siffror är illustrativa.

| Horisont | Prognostiserat fall | Prognostiserad temperatur |
|---|---:|---:|
| 1 timme | 0,12 °C | 20,88 °C |
| 2 timmar | 0,25 °C | 20,75 °C |
| 3 timmar | 0,42 °C | 20,58 °C |

Punktprognosen ligger över komfortgolvet även efter tre timmar. Om den empiriska ensidiga osäkerheten då är 0,20 °C räcker marginalen på 0,08 °C inte för att täcka den.

```text
Marginal = T_inne − T_komfortgolv − D_prognos − U
```

U måste bygga på validerade underskattningsfel. Underlag för en säker marginal och aktiv användning saknas idag.

### 12.2 Undvika onödig preheating

Om befintlig temperaturmarginal räcker genom en dyr period kan behovet av extra uppvärmning vara litet. Det kan minska temperaturhöjning, värmeförluster, förbrukning före prisperioden och övertemperatur. Det kräver en verifierad prognos före bromsstart som tar hänsyn till lagrad energi.

### 12.3 Släppa bromsen innan komforten försämras

Om huset kyls snabbare än väntat kan en framtida modell ge tidigare information inför avveckling. Uppmätt temperatur och befintligt komfortgolv ska alltid ha företräde.

### 12.4 Planera runt dyra perioder

På sikt kan modellen bedöma hur stor del av en dyr period som kan täckas, om förvärmning behövs, om marginalen räcker till nästa billigare period och om den bör sparas till periodens dyraste del. Det ligger i linje med roadmap.

## 13. Ekonomisk nytta och begränsningar

En bättre temperaturprognos garanterar inte lägre elkostnad. Ekonomin beror på hur värmepumpens elanvändning förändras under hela förloppet.

### 13.1 Ytterligare information

| Information | Syfte |
|---|---|
| Verklig elförbrukning för värmepumpen | Mäta flyttad energi |
| Tim- eller kvartspriser | Beräkna faktisk kostnad |
| Rörliga nätavgifter och andra tidsberoende kostnader | Bedöma verklig prisskillnad |
| COP eller uppskattad verkningsgrad | Fånga ändrat elbehov vid olika temperaturer |
| Energi för preheating | Mäta merkostnad före bromsning |
| Återhämtningsenergi | Upptäcka återstuds efter bromsning |
| Elpatrondrift | Identifiera extra dyr återhämtning |
| Jämförbar referensförbrukning | Uppskatta drift utan optimering |
| Inomhustemperatur och komfortutfall | Jämföra vid likvärdig komfort |
| Effekttariff | Fånga kostsamma effekttoppar |

### 13.2 Illustrativt exempel

| Händelse | Elenergi | Pris | Bidrag till besparing |
|---|---:|---:|---:|
| Extra preheating | 3 kWh | 1,00 kr/kWh | −3,00 kr |
| Undviken drift under dyr period | 3 kWh | 3,00 kr/kWh | +9,00 kr |
| Extra återhämtning | 1 kWh | 1,50 kr/kWh | −1,50 kr |
| **Nettobesparing** | | | **4,50 kr** |

Här ökar energianvändningen med 1 kWh medan kostnaden sjunker. Med mindre prisskillnad kan samma strategi bli olönsam. Jämför hela perioden före, under och efter bromsning med rimlig referens vid jämförbar komfort. Håll ekonomisk validering som ett separat framtida arbete i linje med roadmap för Estimated Savings.

## 14. Rekommenderad implementationsplan

Varje etapp ska kunna granskas och testas separat. Samtliga etapper är diagnostiska.

### Etapp A – Korrigera mätning och persistens

- Respektera `thermal_k_valid` vid återställning.
- Bevara modellen även när senaste publicerade läget är safe mode.
- Spara modellvärden med full precision och kompakt inlärningshistorik.
- Hantera äldre återställda tillstånd och korrigera numerisk jämförelse vid 0,1 °C.
- Skilj senaste session från senaste validerade session.

Behåll aktiv styrning och befintlig regressionsmetod oförändrade.

### Etapp B – Inför skuggprognoser

- Skapa förhandsprognoser för 60, 120 och 180 minuter.
- Frys prognos och modellversion vid start.
- Återanvänd prognosfunktioner och befintliga väderdata.
- Registrera verkligt utfall, MAE, signerat fel, referensfel och avbrottsorsaker.
- Exponera sammanfattad diagnostik med befintlig modell som jämförelsegrund.

### Etapp C – Utvärdera förbättrad skattning

- Inför längre, icke överlappande inlärningsfönster.
- Beräkna diagnostiskt kandidat-k.
- Jämför kandidat och befintlig modell under samma framtida sessioner.
- Utvärdera bromsstyrka och tidigare preheat.
- Behåll befintlig modell om kandidatens förbättring inte kan påvisas.

### Etapp D – Kalibrera modellval och confidence

Efter tillräcklig produktionsvalidering kan fönsterlängd, omträningskriterier och kvalitetsstatus per horisont bestämmas. Utvärdera systematisk underskattning och om kandidaten bör ersätta befintlig skattning. Överväg diagnostisk komfortmarginal. Aktiv användning i styrningen kräver ett separat designbeslut och godkännande.

## 15. Fil-för-fil-plan

### Produktionsfiler

| Fil | Föreslagen ändring | Etapp |
|---|---|---|
| [thermal_model.py](custom_components/pumpsteer/thermal_model.py) | Modellversioner, kompakt återställning, skuggprognoser, horisontstatistik och senare kandidatmodell | A–D |
| [sensor.py](custom_components/pumpsteer/sensor.py) | Återställning, befintlig persistens, leverans av prognosdata och diagnostiska attribut | A–C |
| [settings.py](custom_components/pumpsteer/settings.py) | Centralisera termiska konstanter och nya avancerade trösklar | A–D |
| [forecast.py](custom_components/pumpsteer/forecast.py) | Återanvänd befintliga strukturer utan att ändra hämtning eller ThermalOutlook | Ingen initial ändring |

I `forecast.py` kan en återanvändbar hjälpfunktion för tidsanpassning senare motiveras om behov uppstår. Den får inte ändra prognosbesluten.

### thermal_model.py

Behåll ThermalModel som huvudklass. Återanvänd och utöka följande funktioner efter behov.

- Mätning och anpassning med `record_temp()`, `reset_temp_history()`, `collect_braking_sample()`, `fit()` och `should_refit()`.
- Sessionshantering med `start_validation_session()`, `update_validation_session()`, `end_validation_session()` och `cancel_validation_session()`.
- Prognoser med `predict_drop()` och `predict_drop_profile()`.
- Återställning med `restore_k()` och `restore_diagnostics()`.

Mindre interna datastrukturer för en fryst prognos och sammanfattad statistik är motiverade. Ingen ny regulator, bakgrundstjänst eller generell modellplattform behövs.

### sensor.py

Begränsa ändringarna till termisk återställning, befintliga extra återställningsdata, diagnostisk inlärning, vidarebefordran av tillgängliga ForecastPoint och publicering av attribut. Isolera interna diagnostikfel från reglercykeln. Ingen ny nätverksförfrågan eller väntan i kontrollvägen.

### settings.py

Samla avancerade konstanter som idag huvudsakligen ligger i thermal_model.py i en tydlig sektion. Namnen nedan är förslag.

| Konstant | Initialt värde eller princip |
|---|---|
| `THERMAL_PREDICTION_HORIZONS_MINUTES` | `(60, 120, 180)` |
| `THERMAL_MAX_OBSERVATION_GAP_MINUTES` | 5 enligt befintligt beteende |
| `THERMAL_SENSOR_RESOLUTION_C` | 0,1 enligt befintligt antagande |
| `THERMAL_LEARNING_WINDOW_MINUTES` | 30 som experimentell kandidat |
| `THERMAL_MAX_LEARNING_SAMPLES` | 240 för befintlig modell |
| `THERMAL_MIN_VALIDATION_MINUTES` | 60 för befintlig sessionsvalidering |
| `THERMAL_PREDICTION_TOLERANCE_MINUTES` | Fastställs utifrån polling och verifiering |
| `THERMAL_STATE_VERSION` | Versionsnummer för persistensformatet |

Håll isär lagringsformatets version och den anpassade modellens generation. Inga nya normala användarinställningar eller förändringar av config_flow behövs. Framtida kodkommentarer och docstrings ska vara på engelska.

### Tester

| Fil | Föreslagen ändring |
|---|---|
| [test_thermal_measurement_hygiene.py](tests/test_thermal_measurement_hygiene.py) | Kvantisering, brus, tidsluckor och omstart |
| [test_thermal_learning_bias_and_refit.py](tests/test_thermal_learning_bias_and_refit.py) | Längre fönster, asymmetri och kandidatanpassning |
| [test_thermal_learning_confidence.py](tests/test_thermal_learning_confidence.py) | Persistens, räknare och modellversioner |
| [test_thermal_confidence_scale.py](tests/test_thermal_confidence_scale.py) | Stabila trösklar, referensmodell och osäkerhet |
| `tests/test_thermal_shadow_predictions.py` | Ny testfil för förhandsprognoser och separata tidshorisonter |
| `tests/test_thermal_restore.py` | Ny testfil för integrationens återställning och migrering |

### Dokumentation

| Fil | Föreslagen ändring |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Diagnostiska skuggprognoser och avgränsning |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Frysta prognoser och bevarad kontrollarkitektur |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Uppdatera valideringsetapper när de faktiskt är implementerade |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | Korrigeringar och nya attribut vid release |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Tolkning av modellkvalitet och osäkerhet |

## 16. Home Assistant-diagnostik

Behåll `sensor.pumpsteer` som primär plats för diagnostiken. Undvik en stor mängd nya sensorer. Följande föreslagna attribut har enbart illustrativa värden.

| Attribut | Exempel |
|---|---|
| `thermal_model_version` | `2` |
| `thermal_model_status` | `learning` |
| `thermal_prediction_source` | `weather_profile` |
| `thermal_prediction_1h_c` | `0.12` |
| `thermal_prediction_2h_c` | `0.25` |
| `thermal_prediction_3h_c` | `0.39` |
| `thermal_prediction_1h_status` | `validated` |
| `thermal_prediction_2h_status` | `uncertain` |
| `thermal_prediction_3h_status` | `learning` |
| `thermal_validation_1h_count` | `28` |
| `thermal_validation_2h_count` | `12` |
| `thermal_validation_3h_count` | `5` |
| `thermal_mae_1h_c` | `0.08` |
| `thermal_mae_2h_c` | `0.14` |
| `thermal_mae_3h_c` | `0.22` |
| `thermal_bias_1h_c` | `0.02` |
| `thermal_skill_1h` | `0.31` |
| `thermal_last_interruption_reason` | `comfort_floor` |

Publicera begränsade sammanfattningar. Stora, ständigt föränderliga statistikobjekt eller historiska observationer skulle belasta Home Assistants Recorder. Behåll befintliga attributnamn för användarnas dashboards och automationer.

## 17. Kompatibilitet och migrering

### 17.1 Bevara befintlig inlärning

| Befintliga data | Hantering |
|---|---|
| Giltigt inlärt k | Bevaras |
| Learning sessions | Bevaras |
| Sampleantal från senaste fit | Bevaras med ursprunglig betydelse |
| Fit RMSE | Bevaras |
| Befintligt antal valideringar och MAE | Bevaras som äldre sessionsstatistik |
| Mean validated drop | Bevaras |
| Senaste valideringsfel och sessionsdiagnostik | Bevaras |
| Nya 1h/2h/3h-fält | Börjar utan observationer |
| Pågående session vid omstart | Avbryts |
| Rå temperaturhistorik | Återställs inte |
| Avslutade väntande inlärningsfönster | Bevaras från och med nya formatet |

De nuvarande 37 valideringarna får inte automatiskt tolkas som 37 validerade entimmesprognoser. Deras horisonter och informationsunderlag är annorlunda.

### 17.2 Versionsmärkt återställning

1. Läs nytt sparat termiskt format om det finns och är giltigt.
2. Använd annars befintliga attribut som migreringskälla.
3. Kontrollera giltighetsflagga, räknare och numeriska gränser.
4. Bevara kompatibel historik.
5. Initiera nya statistiska mått som tomma.
6. Starta en ny sammanhängande observationsperiod.

Korrupta eller ofullständiga termiska data får inte hindra start av PumpSteer. Redan förlorade värden, exempelvis osparade väntande samples från en äldre omstart, går inte att återskapa. Användare ska inte behöva träna om en giltig modell vid uppgradering.

## 18. Testplan och acceptanskriterier

### 18.1 Mätning och inlärning

| Test | Acceptanskriterium |
|---|---|
| Bromsning under 3 minuter | Ingen ogiltig hastighetsskattning |
| Kort bromsning på 5–10 minuter | Ingen fullständig långtidsprognos registreras |
| Bromsning på 30 minuter | Högst ett fullständigt 30-minutersfönster i kandidaten |
| Bromsning på 60 minuter | Korrekt entimmesutfall om tidsgränserna uppfylls |
| Bromsning på 180 minuter | Ett separat utfall per horisont |
| Konstant inomhustemperatur | Flata observationer bevaras |
| Symmetriskt temperaturbrus | Ingen systematisk artificiell avkylning från urvalsgränser |
| Kvantisering på 0,1 °C | Motsvarande temperatursteg behandlas lika |
| Växlande pollingintervall | Faktiskt förfluten tid används |
| Stabil och varierande utetemperatur | Korrekt hantering av temperaturskillnaden |
| Lång enskild session | Begränsad påverkan på uppskattad oberoende datamängd |

### 18.2 Prognosvalidering

| Test | Acceptanskriterium |
|---|---|
| Senare väderprognos ändras | Redan skapad prognos förblir oförändrad |
| Senare k ändras | Tidigare prognos ändras inte |
| Faktisk framtida väderdata blir tillgänglig | Förhandsprognosen skrivs inte om |
| Flat temperatur och liten prognos | Fullständig observation ingår i nya MAE |
| Stigande temperatur | Signerat temperaturutfall bevaras |
| Prognos utan giltigt k | `unavailable` |
| Ofullständig väderprofil | Ingen dold förskjutning av tidsaxeln |
| Avslut efter 90 minuter | 1h bevaras, 2h och 3h avbryts |
| Komfortgolv efter 100 minuter | Tidig komfortfrisläppning registreras separat |
| Upprepade uppdateringar | Samma horisont valideras högst en gång |

### 18.3 Avbrott och omstart

| Test | Acceptanskriterium |
|---|---|
| Saknad inomhustemperatur | Ingen konstruerad temperatur eller ny validering |
| Saknad utomhustemperatur | Session avbryts korrekt |
| Glapp över fem minuter | Ingen sammanhängande mätning över glappet |
| Bakåtgående tidsstämpel | Historiken bryts |
| Duplicerad tidsstämpel | Ingen dubbelräkning |
| Övergång till sommartid | Korrekt verklig förfluten tid |
| Övergång till vintertid | Korrekt verklig förfluten tid |
| Omstart med giltigt k, även 0,05 | Samma värde och giltighet återställs |
| Omstart med ogiltigt reservvärde | Modellen förblir ogiltig |
| Omstart i safe mode | Sparad inlärd modell bevaras |
| Omstart mitt i session | Ingen prognos valideras över driftavbrottet |
| Skadat återställningstillstånd | PumpSteer startar med diagnostisk reservhantering |

### 18.4 Omträning och confidence

| Test | Acceptanskriterium |
|---|---|
| För få samples | Ingen anpassning |
| För få separata sessioner | Kandidaten markeras som otillräckligt underbyggd |
| Misslyckad anpassning | Tidigare giltig modell och statistik bevaras |
| Lyckad anpassning | Ny modellversion får separat validering |
| Litet MAE men stort relativt fel | Ingen missvisande hög tilltro |
| Många överlappande observationer | Datatäckningen övervärderas inte |
| Referensprognos lika bra som modellen | Skill blir nära noll |
| Referensfel nära noll | Ingen division med noll eller missvisande skill |
| Stora systematiska underskattningar | Prognosen markeras som osäker |

### 18.5 Syntetisk verifiering av skattningen

Skapa deterministiska temperaturserier med känt k. Jämför dagens skattning och längre icke överlappande fönster på samma data. Testa kvantisering, måttligt symmetriskt brus, konstant och varierande utetemperatur samt fördröjd avkylning efter simulerad lagrad värme. Variera startpunkten i givarens kvantiseringsintervall.

För brusfria data ska skattningen återge det kända sambandet inom metodens numeriska noggrannhet. För kvantiserade data krävs jämförelse över många fördefinierade förlopp. En enskild gynnsam simulering räcker inte.

### 18.6 Regressionstester för styrningen

Kör identiska kontrollsekvenser med ogiltig modell, lågt och högt giltigt k, hög och låg confidence, aktiv skuggprognos och misslyckad diagnostisk beräkning.

**Kravet är identiska kontrollresultat** för PI-utgång, integral och frysning av integral, prisidentifiering, bromsbegäran, ramp, brake hold, pre-brake, preheat, komfortgolv, aggressiveness, precooling, summer mode, safe mode, virtuell utetemperatur samt Ohmigo- och Modbus-utgångar.

Återanvänd följande tester.

- [test_thermal_measurement_hygiene.py](tests/test_thermal_measurement_hygiene.py)
- [test_brake_provenance.py](tests/test_brake_provenance.py)
- [test_preheat_brake_transition.py](tests/test_preheat_brake_transition.py)
- [test_prebrake_comfort.py](tests/test_prebrake_comfort.py)
- [test_precool_pi_clock.py](tests/test_precool_pi_clock.py)
- [test_safe_mode_controller_hold.py](tests/test_safe_mode_controller_hold.py)

Utöka befintligt test som verifierar att inlärt k förblir diagnostiskt under verkliga kontrollcykler. Undvik dubblering. Vid implementation ska hela testsviten köras tillsammans med Ruff och [projektets CI-matris](.github/workflows/test.yml) för Python 3.12, 3.13 och 3.14.

## 19. Acceptanskriterier för verklig produktionsvalidering

Enhetstester verifierar beräkningar. De avgör inte om huset är tillräckligt förutsägbart. Följande är preliminära utvärderingsmål som behöver kalibreras mot verkliga installationer.

| Kriterium | Föreslagen första målsättning |
|---|---|
| Separata fullständiga prognoser | Minst 30 per horisont för en första bedömning |
| Prognosvärde mot oförändrad temperatur | Minst 20 % förbättring som initialt mål |
| Systematiskt fel | Litet relativt temperaturmarginal och givarupplösning |
| Komfortrelaterad underskattning | Redovisas och analyseras separat |
| Avbrutna sessioner | Antal och orsaker tillgängliga |
| Olika utomhustemperaturer | Representerade i underlaget |
| Modellgenerationer | Statistik hålls åtskild |
| Styrningspåverkan | Exakt noll |

Trettiotalet observationer är endast en första kontrollpunkt. Sällsynta komfortproblem och stora fel kräver betydligt större underlag. Följ resultaten över en uppvärmningssäsong enligt roadmap innan aktiv användning övervägs. Det är acceptabelt att entimmesprognosen visar sig användbar medan tretimmarsprognosen förblir osäker.

## 20. Risker

| Risk | Konsekvens | Motåtgärd |
|---|---|---|
| Längre mätfönster | Långsammare inlärning | Bevara nuvarande modell under jämförelsen |
| För strikta villkor | För lite valideringsdata | Registrera avvisningsorsaker före skärpning |
| Många närliggande observationer | Överskattad statistisk säkerhet | Icke överlappande fönster och separata sessioner |
| Avbrutna bromsperioder | För optimistiska långtidsresultat | Separat avbrotts- och komfortstatistik |
| För tät omträning | Instabil modell | Modellversioner och ny validering |
| Säsongsförändringar | Äldre k blir mindre representativt | Följ senare prognosfel och temperaturintervall |
| Väderprognosfel | Modellfelet överskattas | Separera väderprofil och faktisk efterhandsanalys |
| Fler HA-attribut | Ökad Recorder-belastning | Begränsa publicerade sammanfattningar |
| Ändrat persistensformat | Förlorad historik | Versionshantering och migreringstester |
| Feltolkad confidence | För stor tilltro | Separat status per horisont |
| För avancerad modell | Ökad underhållskostnad | Behåll enkel regression tills data motiverar mer |

## 21. Befintliga förbättringar som ska bevaras

| Commit | Befintlig förbättring |
|---|---|
| `61bc26b` | Bryter temperaturhistorik vid ogiltiga värden och tidsluckor |
| `d4b1653` | Inför confidence och sessionsvalidering |
| `3c686c4` | Förhindrar att gammal modellvalidering följer med efter omträning |
| `987ffef` | Bevarar flata temperaturvärden och ger redan anpassade modeller tid att valideras |
| `88b0620` | Bedömer fel relativt temperaturfallet och kräver längre valideringssessioner |

Bevara även begränsad samplehistorik, fryst k vid sessionsstart, filtrering av olämpliga driftlägen, återställning av kvalitetssammanfattningar, väderprofilprognos, deterministisk jämförelse mot komfortgolvet, separation mellan ThermalModel och ThermalOutlook samt regressionstester som skyddar styrningen. Bygg vidare på dessa delar. Ingen total omskrivning eller borttagning av funktionalitet föreslås.

## 22. Utanför omfattningen

Följande ska lämnas oförändrat under Thermal Learning v2.

- PI-regulatorns beteende och integralhantering.
- Prisgränser och prisklassificering.
- Brake ramp-in, ramp-out, bromsbeslut och brake hold.
- Pre-brake, preheating och dess prognosvillkor.
- Komfortgolv, aggressiveness, summer mode, safe mode och precooling.
- Ohmigo, Modbus och Relay Guard.
- Befintlig kostnadsberäkning och Estimated Savings.

Inför inte automatisk optimering av bromsdjup, förlängning av bromsperioder, justering av preheating eller klassificering av husets termiska massa. Undvik också nya obligatoriska givare, nya användarinställningar, externa molntjänster, maskininlärningsbaserad reglering och parallella regulatorer.

## 23. Slutlig rekommendation

**Begränsa nästa implementation till etapp A och B.**

1. Korrigera återställningen av k och dess giltighet.
2. Säkerställ att inlärda data överlever Home Assistant-omstarter.
3. Inför förhandsprognoser för 1, 2 och 3 timmar.
4. Jämför med framtida temperaturmätningar.
5. Mät prognosvärdet mot oförändrad inomhustemperatur.
6. Synliggör osäkerhet och avbrottsorsaker i Home Assistant.
7. Verifiera att styrningen är helt oförändrad.

Utvärdera därefter förbättrad skattning av k parallellt med befintlig modell. Den avgörande frågan är om PumpSteer kan förutsäga temperaturfallet under fortsatt bromsning tillräckligt mycket bättre än antagandet om oförändrad temperatur, med tillräckligt liten risk att underskatta avkylningen.

**Stoppunkt.** Dokumentet är ett gransknings- och planeringsunderlag. Implementation inväntar uttryckligt godkännande.

## Bilaga A – Testbaslinje inför etapp A, 2026-12-13

Denna uppföljning genomfördes efter den ursprungliga granskningen på `feature/thermal-learning-validation`, revision `5630f54`. Projektet saknar separat beroendefil för tester. Den isolerade virtuella miljön använde Python 3.14.4, pytest 9.2.0 och Ruff 0.15.8 enligt verktygsvalet i [.github/workflows/test.yml](.github/workflows/test.yml). Endast Python 3.14 kördes.

| Körning | Godkända | Misslyckade | Totalt | Ruff check | Ruff format --check |
|---|---:|---:|---:|---|---|
| Före nytt test | 782 | 6 | 788 | Godkänd | 57 filer godkända |
| Med nytt regressionstest | 782 | 7 | 789 | Godkänd | 58 filer godkända |

Körkommandon i aktiverad virtuell miljö:

```bash
pytest -p no:cacheprovider -q tests/
ruff check --no-cache
ruff format --check --no-cache
```

Befintliga fel före det nya testet:

- [test_ohmigo_watchdog_safety.py](tests/test_ohmigo_watchdog_safety.py) – `test_safe_mode_authentic_outdoor_keeps_active`.
- [test_safe_mode_output.py](tests/test_safe_mode_output.py) – fyra fall av `test_safe_mode_forwards_valid_outdoor` med −3,3, True, ohmigo/both och indoor/prices samt `test_safe_mode_preserves_independent_output_intervals`.

Samma sex fall misslyckades efter tillägget. Det enda tillkommande felet var [test_restart_keeps_unfitted_thermal_k_invalid](tests/test_thermal_restore.py). Det misslyckades också isolerat. En ny sensor publicerar k = 0,05 med giltighetsflagga False. Efter simulerad HA-start genom `async_added_to_hass()` är modellens `is_valid` felaktigt True.

Minsta föreslagna korrigering är att hoppa över enbart `restore_k()` när den sparade giltighetsflaggan uttryckligen är False. Behåll återställning av diagnostikhistorik och befintligt beteende för äldre tillstånd utan flagga i denna avgränsade rättning. Ingen produktionskod eller befintliga tester ändrades. Korrigeringen inväntar godkännande.

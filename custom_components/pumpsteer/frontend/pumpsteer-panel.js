/*
 * PumpSteer sidebar panel.
 *
 * Display only: reads PumpSteer entities, calls the normal number/switch
 * services for settings, and reads long-term statistics for the savings
 * chart. No build step, no external dependencies, fully local.
 */

// Mirrors settings.py (COMFORT_FLOOR_BY_AGGRESSIVENESS, PREHEAT_HEADROOM_BY_AGGRESSIVENESS,
// RAMP_SCALE, RAMP_MIN/MAX_MINUTES, RAMP_OUT_FACTOR, HOLIDAY_TEMP). Help text only.
const COMFORT_DROP = [0, 0.5, 1.0, 1.5, 2.0, 3.0];
const PREHEAT_HEADROOM = [0, 0.3, 0.5, 0.7, 1.0, 1.5];
const RAMP = { scale: 6, min: 15, max: 60, outFactor: 0.5 };
const HOLIDAY_TEMP = 17;
const HW_HISTORY_REFRESH_MS = 5 * 60 * 1000;
const SETTINGS_VIEWS = ["sources", "hot_water_settings", "debug"];
// WaterSteer's own form: saved with pumpsteer/hot_water/config/save, never
// together with the PumpSteer settings, so the two saves cannot overwrite or
// block each other.
const HW_FIELDS = [
  "hot_water_enabled", "hot_water_control_mode", "hot_water_temperature_entity",
  "hot_water_production_entity", "hot_water_production_change_driven", "hot_water_hygiene_entity",
];
const ENTITY_ID_RE = /^[a-z0-9_]+\.[a-z0-9_]+$/;
const REQUIRED_SOURCES = ["indoor_temp_entity", "real_outdoor_entity", "electricity_price_entity", "price_tomorrow_entity"];
const PICKER_LIMIT = 50;
const OUTDOOR_MODES = ["sensor", "weather", "weighted"];
const OUTDOOR_WEIGHT_KEYS = ["outdoor_sensor_weight", "outdoor_weather_weight"];
const HW_CONTROL_MODES = ["block_only", "block_and_extra", "direct_on_off"];
const THEME_KEY = "pumpsteer.theme";
const THEME_PREFS = ["auto", "light", "dark"];

const TEXT = {
  sv: {
    title: "PumpSteer",
    toPump: "Till värmepumpen",
    realOut: "Verklig ute",
    indoor: "Inomhus",
    weightedIndoor: "Viktad inomhus",
    inactiveSensor: "bortfallen",
    target: "Mål",
    priceNow: "Elpris nu",
    outlook: "Väderutsikt",
    nightMin: "Natt min",
    next24: "Närmaste dygnet",
    cheap: "Billigt",
    normal: "Normalt",
    expensive: "Dyrt",
    plan: "Förväntad åtgärd",
    planBrake: "broms",
    planPreheat: "förvärmning möjlig",
    planNormal: "normal",
    noPlan: "Ingen prisplan ännu – väntar på nästa uppdatering.",
    why: "Varför?",
    savings: "Uppskattad besparing (beta)",
    savingsSub: "Uppskattning av värdet av att flytta värme från dyra till billiga timmar, jämfört med dagens snittpris. Påverkar inte styrningen.",
    savedIn: "Sparat",
    perDay: "Snitt per dag",
    total: "Totalt sedan start",
    shifted: "Bromsad energi",
    d7: "7 d",
    d30: "30 d",
    year: "År",
    rangeName: { 7: "senaste 7 dagarna", 30: "senaste 30 dagarna", 365: "senaste året" },
    noStats: "Ingen statistik ännu. Home Assistant sammanställer den en gång i timmen.",
    collecting: "Samlar data – staplarna fylls på dag för dag. Besparing uppstår bara när PumpSteer bromsar eller förvärmer.",
    estimateNote: "Uppskattning, inte mätning. Justera kWh per °C och timme under integrationens alternativ.",
    settings: "Inställningar",
    mainMenu: "Huvudmeny",
    theme: { label: "Tema", auto: "Auto – följer Home Assistant", light: "Ljust", dark: "Mörkt", short: { auto: "Auto", light: "Ljust", dark: "Mörkt" } },
    debugSubTab: "Debug",
    sources: "Sensorer och anslutningar",
    hotWater: {
      title: "WaterSteer", enabled: "Aktivera WaterSteer",
      settingsOpen: "WaterSteer-inställningar", settingsOff: "WaterSteer är avstängt. Slå på det under Inställningar → WaterSteer.",
      settingsSaved: "WaterSteer-inställningarna har sparats.",
      intro: "WaterSteer optimerar varmvattnet separat från husets värme. Styrsignalerna är rådgivande och utför inga fysiska åtgärder.",
      temperature: "Varmvattentemperatur", production: "Varmvattenproduktion (valfri)", hygiene: "Hygienprogram (valfri skyddssignal)",
      temperatureHelp: "Välj en givare i °C. Utan giltig givare begär WaterSteer aldrig blockering.",
      productionHelp: "Valfri signal som visar om värmepumpen redan producerar varmvatten.",
      controlMode: "Styrläge",
      controlModeHelp: "Bestämmer vilka rådgivande signaler WaterSteer publicerar. Standardläget är dagens beteende.",
      controlModes: { block_only: "Värmepump – endast blockering", block_and_extra: "Värmepump – blockering och extra varmvatten", direct_on_off: "Direkt ON/OFF-styrning (elektrisk varmvattenberedare)" },
      controlModeDirect: "Direktstyrning: WaterSteer planerar när beredaren ska värma och publicerar signalen ”WaterSteer begär uppvärmning”. Signalen är rådgivande och säkert läge är PÅ: vid fel, avbrott eller om signalen är otillgänglig ska beredaren få ström så att dess egen termostat styr. Det kräver en oberoende watchdog som fungerar utan Home Assistant. Beredarens termostat, överhettningsskydd och hygienfunktioner har alltid företräde. Välj gärna beredarens effektsensor som produktionssignal. Blockering och extra varmvatten är alltid av i detta läge.",
      heatingOn: "Uppvärmning begärs", heatingOff: "Ingen uppvärmning begärs",
      advisoryDirect: "Rådgivande läge: signalen är endast en begäran. Otillgänglig signal ska tolkas som PÅ.",
      controlModeWarning: "Varning: WaterSteer kan nu begära extra varmvatten även för planerade billiga laddningar. På många värmepumpar startar extra varmvatten elpatronen, vilket kan kosta mer än det sparar.",
      productionChangeDriven: "Produktionssignalen rapporterar bara vid ändring",
      productionChangeDrivenHelp: "Av (standard): signalen måste rapportera minst varannan timme. På: ett oförändrat värde godtas utan åldersgräns. Slå bara på om källintegrationen pålitligt gör entiteten otillgänglig vid kommunikationsfel. Tillgänglighet ensam garanterar inte kommunikationshälsa: en källa som tappar kontakten utan att bli otillgänglig behåller sitt senaste värde, och ett fastnat ”ingen produktion” kan då tillåta blockering medan värmepumpen värmer.",
      hygieneHelp: "Välj en signal som är på när värmepumpens hygienprogram körs. Okänd signal stoppar blockeringsbegäran.",
      hygieneStates: { active: "Aktivt – blockering stoppad", inactive: "Inaktivt", unknown: "Okänt – blockering stoppad", unverified: "Ingen signal vald – hygienstatus kan inte verifieras" },
      allowed: "Normal produktion tillåts", blocked: "Blockering begärs", extra: "Extra varmvatten föreslås",
      noExtra: "Ingen extra begäran", next: "Nästa planerade uppvärmning",
      remaining: "Beräknad återstående tid", confidence: "Modellens konfidens",
      learning: "Inlärning", safety: "Säkerhetsvarning", price: "Prisplan",
      unknown: "Inte tillgängligt än", noSensor: "Ingen temperaturgivare vald. Normal varmvattenproduktion tillåts.",
      advisory: "Rådgivande läge: en ON-signal är endast en begäran, inte bekräftad fysisk blockering.",
      safetyTitle: "Säkerhet och ansvar",
      safetyIntro: "WaterSteer är en experimentell funktion för varmvattenoptimering. Den används på eget ansvar och är inget självständigt säkerhetssystem.",
      safetyPoints: [
        "Fel i mjukvara, hårdvara, temperaturgivare, kommunikation och externa automationer kan orsaka oväntade driftförhållanden.",
        "Kontrollera regelbundet varmvattentemperaturen, värmepumpens funktion och ansluten styrutrustning.",
        "WaterSteer ersätter inte värmepumpens ordinarie säkerhetsfunktioner, hygienprogram eller tillverkarens drift- och säkerhetsanvisningar.",
        "Rådgivande läge (Ghost Mode): WaterSteer styr ingenting fysiskt själv. Externa Home Assistant-automationer kan ändå agera på signalerna och därmed påverka värmepumpen fysiskt.",
      ],
      reason: "Beslutsskäl", reasonFallback: "Normal produktion tillåts för säkerhets skull.",
      simulation: "Planeringsvärden är uppskattningar, inte uppmätta besparingar.",
      planTitle: "WaterSteer – plan", planSub: "Validerade elpriser, temperaturgränser och planerad uppvärmning framåt.",
      historyTitle: "WaterSteer – historik", historySub: "Uppmätt tanktemperatur, varmvattenproduktion och tidigare rådgivande begäranden.",
      planError: "Kunde inte hämta WaterSteers plan.", historyError: "Kunde inte hämta historik från Home Assistant.",
      chartDisabled: "WaterSteer är avstängt.",
      planWaiting: "Väntar på WaterSteers första beräkning.",
      planFallback: "Optimeringen är pausad och normal produktion tillåts. Ingen plan visas",
      forecastLearning: "Temperaturprognosen visas när modellens konfidens når {min} % (nu {now} %). Fram till dess visas bara uppmätta värden, gränser och elpriser.",
      forecastReasons: {
        model_not_learned: "Tankens uppvärmnings- och förlusttakt är inte inlärda än. Ingen temperaturprognos visas.",
        temperature_unavailable: "Ingen giltig tanktemperatur. Ingen temperaturprognos visas.",
        prices_unavailable: "Inga validerade framtida elpriser. Ingen temperaturprognos visas.",
        stale: "Senaste beräkningen är äldre än fem minuter. Prognosen döljs tills en ny beräkning finns.",
      },
      noPrices: "Inga validerade framtida elpriser finns.", priceCoverage: "Validerade elpriser finns till {time}.",
      priceLane: "Elpris", tankLane: "Tanktemperatur", productionLane: "Varmvattenproduktion", advisoryLane: "Rådgivande begäranden",
      thAbsolute: "Absolut min", thComfort: "Komfortmin", thNormal: "Normalt mål", thPrecharge: "Förladdning",
      measured: "Uppmätt", measuredNow: "Uppmätt nu", forecast: "Prognos (simulering)", baseline: "Utan optimering (simulering)",
      predictedHeating: "Simulerad uppvärmning", plannedHeating: "Föreslaget uppvärmningsfönster", plannedShort: "Uppvärmning",
      holdRequested: "Aktuell blockeringsbegäran (rådgivande)", holdShort: "Blockering begärs",
      currentRequest: "Aktuell begäran", requestBlock: "Blockering (rådgivande)", requestExtra: "Extra varmvatten (rådgivande)", requestNone: "Ingen",
      none: "Ingen planerad", now: "Nu", noValue: "inget värde",
      planFootnote: "Prognos och fönster är simuleringar med samma antaganden som planeraren. Blockering är en begäran, inte en bekräftad fysisk åtgärd.",
      historyFootnote: "Uppmätta värden från Home Assistants historik. Luckor betyder att värden saknades. Begäranden är rådgivande, inte reläets status.",
      noTankHistory: "Ingen historik för tanktemperaturen i perioden.", noTankSensor: "Ingen temperaturgivare vald.",
      noProductionHistory: "Ingen historik för produktionssignalen i perioden.",
      productionActive: "Produktion aktiv", activeThreshold: "Aktiv-gräns",
      blockHistory: "Blockering begärd", extraHistory: "Extra varmvatten begärt", hygieneHistory: "Hygienprogram",
      lastProduction: "Senaste produktionsstart", riseRate: "Uppvärmning", coolRate: "Avsvalning efteråt",
      blockPrice: "Snittpris under blockering", avgPrice: "Snittpris i perioden",
      states: { off: "Av", fallback: "Säkert normalläge", protecting: "Komfortskydd", holding: "Väntar på lägre pris", preheating: "Förvärmning föreslås", heating: "Uppvärmning tillåts", learning: "Lär sig", allowing: "Normal drift" },
      reasons: {
        invalid_temperature: "Temperaturgivaren saknas eller ger inget tillförlitligt värde.",
        fail_open_missing_temperature: "Temperaturgivaren saknas eller ger inget tillförlitligt värde.",
        invalid_price_data: "Elprislistan är otillgänglig eller ogiltig.",
        insufficient_confidence: "Tankens värmeförluster behöver mer inlärningsdata.",
        production_signal_unavailable: "Produktionssignalen saknas eller är otillförlitlig.",
        production_active: "Värmepumpen producerar redan varmvatten.",
        safe_to_hold_for_price_plan: "Temperaturen och prognosen tillåter väntan till ett billigare pris.",
        selected_price_window_active: "En planerad period med lägre elpris pågår.",
        planned_precharge_window_active: "Förvärmning föreslås inför en dyr period.",
        absolute_hold_duration_reached: "Den absoluta tidsgränsen för blockering har nåtts.",
        max_hold_duration_reached: "Tidsgränsen för blockering har nåtts.",
        comfort_recovery_requires_heat: "Temperaturen är under komfortgränsen.",
        normal_target_satisfied: "Varmvattnet ligger vid normal måltemperatur.",
        coordinator_error: "WaterSteer fick ett fel och tillåter normal produktion.",
        hygiene_program_active: "Värmepumpens hygienprogram har företräde. Ingen blockering begärs.",
        hygiene_signal_unavailable: "Hygienprogrammets skyddssignal är osäker. Ingen blockering begärs.",
      },
    },
    debugTab: "Diagnostik / Debug",
    debugIntro: "Aktuella värden och beslutsunderlag direkt från PumpSteer. Informationen är skrivskyddad och påverkar inte värmepumpen.",
    debugLive: "Driftstatus",
    debugInputs: "Mätvärden och optimering",
    debugThermal: "Termisk modell",
    debugAll: "Alla sensorattribut (felsökning)",
    debugNoData: "Inga aktuella diagnostikvärden finns. Kontrollera integrationens status och Home Assistants loggar.",
    debugDownload: "Download debug data",
    debugDownloadHelp: "Laddar ner en JSON-fil för felsökning eller GitHub-issues. Filen innehåller endast utvald diagnostik; sensornamn, tjänstemallar och hemligheter utelämnas. Granska filen innan du delar den.",
    debugDownloadError: "Kunde inte skapa felsökningsfilen.",
    hwDebug: {
      title: "WaterSteer – beslutsunderlag",
      intro: "Visar hur WaterSteers senast publicerade beslut togs. Endast avläsning; påverkar inte styrningen.",
      loading: "Hämtar WaterSteer-diagnostik …",
      error: "WaterSteer-diagnostiken kunde inte hämtas.",
      missing: "Ingen diagnostik för det aktuella beslutet",
      reasons: { no_data: "inget beslut har publicerats ännu", mismatch: "diagnostiken hör till ett annat beslut", stale: "diagnostiken är äldre än fem minuter" },
      decision: "Publicerat beslut",
      decisionStage: "Steg som avgjorde beslutet",
      intentStage: "Steg som satte avsikten",
      optimizing: {
        price_wait: "Optimering: WaterSteer begär att varmvattenproduktion väntar på billigare el.",
        economic_charge: "Optimering: beslutet är att ladda i ett valt billigt prisfönster. Om produktion faktiskt sker visas under Observerad produktion.",
        economic_preheat: "Optimering: beslutet är att förvärma inför en pristopp. Om produktion faktiskt sker visas under Observerad produktion.",
      },
      historical: "Tidigare beslut, styrbegäran gäller inte längre",
      requestNoValidity: "saknar giltighetstid – gäller inte",
      productionAllowed: "Tillåten produktion",
      productionRequested: "Begärd extra produktion",
      missingValue: "saknas",
      yes: "ja",
      no: "nej",
      diagnosticsAgeNow: "Diagnostikens ålder",
      requestState: "Styrbegäran",
      requestNone: "ingen begäran",
      requestValid: "giltig till",
      requestExpired: "har gått ut – gäller inte längre",
      calculated: "Beräknat beslut",
      published: "Publicerat beslut",
      price: "Pris",
      priceSource: "Priskälla",
      currentPrice: "Aktuellt pris",
      slots: "prisintervall",
      nextCharge: "Valt fönster",
      peak: "Pristopp",
      excludesPeak: "fönstret undviker toppen",
      heatingRate: "Uppvärmningshastighet",
      observations: "Observationer",
      passiveHours: "Passiva timmar",
      passiveRuns: "Passiva perioder",
      heatingCycles: "Uppvärmningscykler",
      lossConfidence: "Termisk confidence",
      minimum: "krav",
      learnedLoss: "Inlärd värmeförlust (°C/h)",
      effectiveLoss: "Effektiv värmeförlust nu (°C/h)",
      usageCoverage: "Datatäckning förbrukning",
      margin: "Säkerhetsmarginal",
      marginMinutes: "Marginal",
      marginConfidence: "Marginalens confidence",
      tank: "Tanktemperatur",
      changedAge: "Ålder sedan värdet ändrades (last_changed)",
      reportedAge: "Ålder sedan senaste rapport (last_reported)",
      production: "Produktion",
      hygiene: "Hygien",
      whyNot: "Varför optimering inte sker",
      noLimits: "Inga hinder rapporterades.",
      invalidPlan: "Ingen giltig plan: reservläge",
      discarded: "Beräkningen ersattes i sista steget",
      planner: "Prisplanerare",
      limitedBy: "Confidence begränsas av",
      inputProblem: "Indata",
      chain: "Beslutskedja",
      changed: "ändrade",
      stage: "Steg", intent: "Avsikt", reason: "Orsak",
      learning: "Inlärning",
      thermal: "Termisk modell",
      usage: "Förbrukningsmönster",
      inputs: "Indata och signalålder",
      limits: "Gränser",
      control: "Begärd styrning och utfall",
      requested: "Begärd styrning",
      command: "Skickat kommando",
      readback: "Återläst läge",
      observed: "Observerad produktion",
      physical: "Fysisk styrning",
      none: "inget (endast rådgivande)",
      notConfirmed: "ej bekräftad",
      validity: "Giltighet",
      requestValidity: "Styrbegäran gäller",
      diagnosticsAge: "Diagnostik visas högst",
      seconds: "s",
      safety: "Säkerhet och laddning",
      raw: "Rå WaterSteer-diagnostik (JSON)",
    },
    sourceIntro: "Här finns samtliga inställningar från PumpSteers integrationsdialog, samlade i tydliga grupper. Sensorlistorna visar bara kompatibla källor. Ändringar sker först när du sparar.",
    sourceHint: "Alla inställningar sparas i PumpSteers befintliga integrationsalternativ. Byte av sensorer kan tillfälligt aktivera säkert läge. GOS och Ohmigo påverkar fysiska utgångar; kontrollera dem noggrant.",
    sourceSave: "Spara inställningar",
    sourceReset: "Ångra ändringar",
    sourceSaved: "Sensorvalen har sparats.",
    sourceLoading: "Hämtar sensorinställningar…",
    sourceStale: "Inställningarna har ändrats från ett annat fönster. Ladda om sidan innan du sparar igen.",
    sourceFailed: "Kunde inte spara sensorinställningarna.",
    sourceNative: "Fler inställningar i Home Assistant",
    sourceSuggested: "Förslag",
    sourceCurrent: "Aktuellt värde",
    sourceNotFound: "Entiteten finns inte",
    sourceUnavailable: "Entiteten är inte tillgänglig",
    sourceNoChoice: "Ingen sensor vald",
    configSections: {
      temperature: "Inom- och utomhustemperatur",
      prices: "Elpris och väderprognos",
      notifications: "Notifieringar",
      ohmigo: "Ohmigo och Relay Guard",
      output: "Generell utgång (GOS)",
      other: "Övriga inställningar",
    },
    sourceValid: "Giltig källa",
    sourceWarning: "Kontrollera sensorvärdet",
    sourcePricePending: "Prislistan finns inte just nu. Kontrollera när den publiceras.",
    sourceNoEntity: "Ingen anslutning konfigurerad",
    sourcePendingCheck: "Ändrat – kontrolleras när du sparar",
    sourceFixErrors: "Inget har sparats. Rätta följande fält:",
    sourceRestored: "Dina osparade ändringar för den här instansen finns kvar.",
    pickerPlaceholder: "Sök på namn eller entity_id",
    pickerClear: "Rensa",
    pickerSuggestions: "Förslag",
    pickerNone: "Inga förslag matchar. Du kan skriva eller klistra in ett fullständigt entity_id; det kontrolleras när du sparar.",
    pickerMore: "Fler träffar finns. Skriv mer för att begränsa listan.",
    weight: {
      title: "Viktning av inomhusgivare",
      explain: "En högre vikt ger givaren större inflytande över den beräknade temperaturen. Om en givare har vikt 1 och en annan vikt 3 får de 25 respektive 75 procents inflytande. Vikterna behöver inte summera till 100.",
      redistribute: "Om en givare blir otillgänglig, saknar giltigt värde eller är för gammal räknas den bort, och de återstående givarnas vikter delas om i samma proportion. Exempel: med vikterna 1, 1 och 2 och den sista givaren otillgänglig får de två andra 50 % vardera.",
      sensor: "Givare", weight: "Vikt", share: "Inflytande", value: "Aktuellt värde",
      excluded: "räknas bort – inget giltigt värde",
      invalidWeight: "räknas bort – ogiltig vikt",
      single: "Bara en givare är vald. Den används med 100 % och vikten påverkar inte.",
      calculated: "Beräknad inomhustemperatur (förhandsvisning)",
      none: "Ingen av givarna har ett giltigt värde just nu.",
      note: "Förhandsvisningen räknas i webbläsaren från aktuella värden och dina osparade inställningar. Regleringen fortsätter med de sparade inställningarna tills du sparar och kontrollerar dessutom att mätvärdena är färska.",
    },
    outdoor: {
      modes: { sensor: "Egna givare", weather: "Endast väder", weighted: "Viktad kombination" },
      title: "Utomhustemperatur – förhandsvisning",
      explain: {
        weather: "Väderentitetens aktuella temperatur används som utomhustemperatur. Egna givare används som reserv om vädret saknas eller är äldre än 2 timmar.",
        weighted: "Egna givare (primär eller reserv) och väderentitetens aktuella temperatur vägs samman. En högre vikt ger källan större inflytande. Med vikt 1 och 3 får källorna 25 respektive 75 procents inflytande.",
      },
      redistribute: "Om en källa blir otillgänglig, saknar giltigt värde eller är för gammal räknas den bort och den andra källan får 100 %. Saknas båda går PumpSteer i säkert läge som i dag.",
      own: "Egna givare", weather: "Väder",
      fallback: "reserv – används om vädret saknas",
      unused: "används inte i detta läge",
      calculated: "Beräknad utomhustemperatur (förhandsvisning)",
      none: "Ingen källa har ett giltigt värde just nu.",
      diff: "Skillnad väder – egen givare",
      diffNote: "Den virtuella temperaturen till värmepumpen utgår från det valda värdet. Om vädret skiljer sig från husets egen givare förskjuts värmepumpens kurva med motsvarande skillnad, även när PumpSteer inte justerar.",
      noFallback: "Ingen egen utomhusgivare är vald som reserv. Om väderdata uteblir (till exempel vid internetavbrott) går PumpSteer i säkert läge. En egen givare som reserv rekommenderas.",
      noWeather: "Välj en väderentitet under Väderprognos för att använda vädret som utomhuskälla.",
      suggest: "Väderprognosen har en aktuell temperatur ({temp}). Du kan använda den som utomhuskälla.",
      suggestButton: "Använd väderprognosens temperatur",
      learning: "Inlärningen nollställs inte vid byte av källa. Den termiska modellen anpassar sig gradvis om vädret skiljer sig systematiskt från din egen givare.",
    },
    sourceTurnOffWarning: "Om du stänger av panelen försvinner PumpSteer från sidomenyn. Du kan aktivera den igen i integrationens inställningar.",
    sourceSavedHint: "Inställningar sparas för den valda PumpSteer-instansen. Övriga inställningar bevaras.",
    sourceControls: "Direktreglage",
    liveOn: "På",
    liveOff: "Av",
    liveUnavailable: "Ej tillgänglig",
    liveSending: "Ändrar…",
    liveWaiting: "Väntar på bekräftelse från Home Assistant…",
    liveConfirmed: "Ändringen är bekräftad",
    liveFailed: "Kunde inte ändra läget. Kontrollera Home Assistants loggar.",
    liveTimedOut: "Ändringen har inte bekräftats. Kontrollera brytarens verkliga status.",
    sourceLiveLabels: { notifications: "Prisnotiser aktiverade", ohmigo_push: "Ohmigo-utskick", relay_guard: "Ohmigo Relay Guard" },
    sourceGuardConfirm: "Är du säker på att Ohmigos relä, signalväg och watchdog är kontrollerade? Relay Guard får inte aktiveras med fel inkoppling.",
    sourcePriceNote: "Källans typ har verifierats. Full prislista och tidsintervall kontrolleras av PumpSteer vid drift.",
    sourceControlsHelp: "Dessa reglage sparas som vanliga Home Assistant-entiteter och styrs direkt. Relay Guard får endast aktiveras när du är säker på Ohmigos koppling och watchdog.",
    sourceLabelsExtra: {
      indoor_temp_entity_2: "Extra inomhusgivare 2 (valfri)",
      indoor_temp_entity_3: "Extra inomhusgivare 3 (valfri)",
      indoor_temp_weight_1: "Vikt – primär inomhusgivare",
      indoor_temp_weight_2: "Vikt – extra givare 2",
      indoor_temp_weight_3: "Vikt – extra givare 3",
      outdoor_source_mode: "Källa för utomhustemperatur",
      outdoor_sensor_weight: "Utomhusvikt – egna givare",
      outdoor_weather_weight: "Utomhusvikt – väder",
      notify_service: "Notifieringstjänst",
      notification_level: "Prisnotiser",
      notification_cooldown_minutes: "Upprepa notiser efter",
      ohmigo_entity: "Ohmigo temperaturutgång",
      ohmigo_relay_entity: "Ohmigo Active/Bypass-relä",
      ohmigo_interval_minutes: "Ohmigo sändintervall (min)",
      modbus_service: "GOS-tjänst (domän.tjänst)",
      modbus_payload_template: "GOS-datamall (YAML/Jinja)",
      modbus_interval_minutes: "GOS sändintervall (min)",
      savings_kwh_per_c_hour: "Beräknad elförbrukning per °C och timme (kWh)",
      show_panel: "Visa PumpSteer i sidomenyn",
    },
    sourceHelpExtra: {
      indoor_temp_entity_2: "En extra temperaturgivare som vägs samman med den primära. Om en givare försvinner fördelas vikterna mellan de kvarvarande.",
      indoor_temp_entity_3: "Ytterligare en frivillig inomhusgivare. Två extra givare kan användas samtidigt.",
      indoor_temp_weight_1: "En högre vikt ger givaren större inflytande över den beräknade temperaturen. Om en givare har vikt 1 och en annan vikt 3 får de 25 respektive 75 procents inflytande. Vikterna behöver inte summera till 100.",
      indoor_temp_weight_2: "Vikten används bara när extra givare 2 är vald. Standardvärdet är 1.",
      indoor_temp_weight_3: "Vikten används bara när extra givare 3 är vald. Standardvärdet är 1.",
      outdoor_source_mode: "Egna givare (standard) använder primär- och reservgivaren som tidigare. Endast väder använder väderentitetens aktuella temperatur, med egna givare som valfri reserv. Viktad kombination väger samman egna givare och vädret.",
      outdoor_sensor_weight: "Inflytande för egna utomhusgivare (primär eller reserv) i viktat läge. Standardvärdet är 1.",
      outdoor_weather_weight: "Inflytande för väderentitetens temperatur i viktat läge. Standardvärdet är 1.",
      notify_service: "Exempel: notify.mobile_app_min_telefon. Lämna tomt för Home Assistants permanenta notiser.",
      notification_level: "Välj om du vill få alla prisnotiser, endast bromsnotiser eller inga prisnotiser.",
      notification_cooldown_minutes: "Spärrtid mellan upprepade notiser av samma typ. 60 minuter rekommenderas.",
      ohmigo_entity: "Välj en number-entitet där PumpSteer skriver den virtuella utomhustemperaturen. Lämna tomt om Ohmigo inte används.",
      ohmigo_relay_entity: "Välj endast switch-entiteten för det fysiska Active/Bypass-reläet. Kontrollera reläets funktion innan Relay Guard aktiveras.",
      ohmigo_interval_minutes: "Minsta tid mellan utskick. Vid Relay Guard måste intervallet vara kortare än 15 minuter för den dokumenterade watchdoggränsen.",
      modbus_service: "Valfri Home Assistant-tjänst för generell utgång, till exempel mqtt.publish eller modbus.write_register.",
      modbus_payload_template: "Tjänstdata som YAML/Jinja. Variabeln fake_temp finns tillgänglig. Fel mall kan påverka en fysisk utgång – prova noga.",
      modbus_interval_minutes: "Minsta tid mellan utskick till den generella utgången.",
      savings_kwh_per_c_hour: "Antagande för visad uppskattad besparing. Påverkar inte regulatorn.",
      show_panel: "Visar eller döljer PumpSteers egen panel i Home Assistants sidomeny.",
    },
    sourceLabels: {
      indoor_temp_entity: "Inomhustemperatur",
      outdoor_temp_entity_2: "Reservgivare utomhus",
      real_outdoor_entity: "Utomhustemperatur",
      electricity_price_entity: "Elpris idag",
      price_tomorrow_entity: "Elpris imorgon",
      weather_entity: "Väderprognos (valfri)",
    },
    sourceHelp: {
      indoor_temp_entity: "Använd en representativ inomhusgivare i °C. Den avgör hur PI-regulatorn håller komforten och när prisbromsningen måste släppa.",
      outdoor_temp_entity_2: "Valfri givare i °C som används när ordinarie utegivare saknas.",
      real_outdoor_entity: "Det verkliga utomhusvärdet är grunden för den virtuella temperaturen som skickas till värmepumpen. Välj en tillförlitlig temperaturgivare i °C. I läget Endast väder är givaren en valfri reserv.",
      electricity_price_entity: "Välj en sensor som ger dagens prislista via today eller raw_today. PumpSteer kontrollerar tidsintervallen innan prisstyrning tillåts.",
      price_tomorrow_entity: "Välj sensorn med morgondagens prislista (tomorrow eller raw_tomorrow). Det kan vara samma sensor som används för idag.",
      weather_entity: "Väderintegrationen ger en prognos för kommande temperaturer och förvärmning. Dess aktuella temperatur kan också användas som utomhuskälla, se Källa för utomhustemperatur.",
    },
    sourceErrors: {
      required: "Välj en sensor.",
      invalid_domain: "Fel sorts entitet för detta fält.",
      entity_not_found: "Entiteten finns inte i Home Assistant.",
      entity_unavailable: "Entiteten är inte tillgänglig just nu.",
      unsupported_unit: "Temperaturgivaren måste använda °C, inte °F eller K.",
      invalid_temperature_source: "Entiteten är inte en temperaturgivare.",
      invalid_price_source: "Sensorn saknar identifierbara prisuppgifter.",
      duplicate_indoor_sensor: "Den här givaren används redan.",
      invalid_weight: "Vikten måste vara mellan 0,1 och 100.",
      invalid_interval: "Ange ett heltal mellan 1 och 60 minuter.",
      invalid_notification_setting: "Välj ett tillåtet värde.",
      unsafe_guard_interval: "Reläskyddet kräver ett Ohmigo-intervall under 15 minuter.",
      invalid_savings: "Värdet måste ligga mellan 0 och 1.",
      invalid_service: "Kontrollera tjänstens namn och format.",
      required_payload: "Ange datamall när GOS-tjänst används.",
      invalid_number: "Ange ett giltigt numeriskt värde.",
      invalid_boolean: "Ogiltigt ja/nej-värde.",
      invalid_fields: "Konfigurationen innehåller oväntade fält.",
      invalid_format: "Ogiltigt värde.",
      invalid_entity_id: "Ange ett entity_id i formatet domän.namn, till exempel sensor.inne.",
      invalid_outdoor_mode: "Välj en giltig källa för utomhustemperatur.",
      invalid_control_mode: "Välj ett giltigt styrläge för WaterSteer.",
      required_for_outdoor_mode: "Den valda källan för utomhustemperatur kräver en väderentitet.",
      backup_requires_primary: "En reservgivare kräver en primär utomhusgivare.",
    },
    aggressiveness: "Aggressivitet",
    aggrNames: ["Av – bara komfort", "Mycket försiktig", "Försiktig", "Balanserad", "Sparsam", "Max besparing"],
    preheat: "Förvärmning vid billig el",
    preheatSub: "Värm extra inför dyra perioder",
    holiday: "Semesterläge",
    holidaySub: "Lägre måltemperatur",
    targetTemp: "Måltemperatur",
    summer: "Sommargräns",
    cancel: "Avbryt",
    holidayOnTitle: "Slå på semesterläge?",
    holidayOnBtn: "Slå på",
    holidayOffTitle: "Stänga av semesterläge?",
    holidayOffBtn: "Stäng av",
    holidayOnText: `Måltemperaturen sänks till ${HOLIDAY_TEMP}° och huset blir kallare.`,
    holidayOnManual: "Inga datum är satta, så semesterläget gäller tills du stänger av det.",
    holidayOffText: "PumpSteer går tillbaka till din vanliga måltemperatur och värmer upp huset igen.",
    holidayPeriod: "Semesterperiod",
    holidayClears: "Semesterdatumen rensas också, så att läget inte slås på igen automatiskt.",
    holidayUntilOff: "Tills jag stänger av",
    holidayWithDates: "Välj datum",
    holidayStart: "Start",
    holidayEnd: "Slut",
    holidaySave: "Spara",
    holidayFuture: "Semesterläget slås på automatiskt vid start och av vid slut. Du får en notis båda gångerna.",
    errEnd: "Slutet måste vara efter starten och i framtiden.",
    errMissing: "Fyll i både start och slut.",
    summerSub: "Ute över detta = ingen styrning",
    helpLabel: "Förklaring",
    help: {
      aggressiveness: (n) =>
        n === 0
          ? "Nivå 0 stänger av all prisstyrning. PumpSteer håller bara innetemperaturen mot målet med PI-reglering."
          : `Hur hårt PumpSteer får spara. På nivå ${n} bromsar den vid dyr el men släpper bromsen om inne går under målet −${COMFORT_DROP[n].toLocaleString("sv")}°. Vid förvärmning får inne bli högst +${PREHEAT_HEADROOM[n].toLocaleString("sv")}° över målet. Högre nivå = större besparing men större temperatursvängningar.`,
      target_temperature: () =>
        "Innetemperaturen PumpSteer styr mot. PI-regulatorn justerar signalen till värmepumpen så att inne hamnar här, och både bromsens komfortgräns och förvärmningens tak räknas från detta värde.",
      preheat: () =>
        "När en dyr period närmar sig och väderprognosen visar kyla värmer PumpSteer huset lite extra medan elen är billigare. Huset lagrar värmen och klarar sedan bromsen bättre. Stängs av automatiskt om inne redan når taket för vald aggressivitet.",
      holiday: () =>
        `Sänker måltemperaturen till ${HOLIDAY_TEMP}° under semesterperioden (start och slut ställs in med PumpSteers datum-entiteter). Prislogiken fungerar som vanligt.`,
      house_inertia: (v) => {
        const rin = Math.max(RAMP.min, Math.min(RAMP.max, (v ?? 2) * RAMP.scale));
        const rout = Math.max(RAMP.min, rin * RAMP.outFactor);
        return `Hur mjukt bromsen går in och ut. Värde × ${RAMP.scale} = minuter för inrampning (${RAMP.min}–${RAMP.max} min). Nu: in på ${Math.round(rin)} min, ut på ${Math.round(rout)} min. Bromsen börjar också rampa in så långt före en dyr period. Tyngre hus (betong, golvvärme) tål ett högre värde.`;
      },
      summer_threshold: () =>
        "När den riktiga utetemperaturen är på eller över gränsen går PumpSteer i sommarläge och skickar den riktiga utetemperaturen vidare oförändrad. Ingen bromsning eller förvärmning sker.",
    },
    ramp: "Brake Ramp Time",
    rampSub: "Hur mjukt bromsen går in",
    status: "Status",
    updated: "Uppdaterad",
    learning: "Termisk inlärning",
    notFound: "Hittar inga PumpSteer-entiteter. Är integrationen laddad?",
    loading: "Laddar…",
    now: "Nu",
    history: "Komfort och styrning",
    historySub: "Innetemperatur mot mål – bakgrunden visar när PumpSteer bromsade eller förvärmde",
    braked: "Bromsade",
    preheated: "Förvärmde",
    lowestIndoor: "Lägsta inne",
    sIndoor: "Inne",
    sTarget: "Mål",
    sFake: "Till pumpen",
    sOutdoor: "Ute",
    noHist: "Ingen historik hittades för perioden.",
    modes: {
      normal: "Normal", braking: "Bromsar", pre_braking: "Förbromsar", brake_hold: "Håller broms",
      preheating: "Förvärmer", precool: "Förkyler", summer_mode: "Sommarläge", holiday: "Semester",
      starting: "Startar", safe_mode: "Säkert läge", error: "Fel",
    },
  },
  en: {
    title: "PumpSteer",
    toPump: "Sent to heat pump",
    realOut: "Real outdoor",
    indoor: "Indoor",
    weightedIndoor: "Weighted indoor",
    inactiveSensor: "unavailable",
    target: "Target",
    priceNow: "Price now",
    outlook: "Weather outlook",
    nightMin: "Night min",
    next24: "Next 24 hours",
    cheap: "Cheap",
    normal: "Normal",
    expensive: "Expensive",
    plan: "Expected action",
    planBrake: "brake",
    planPreheat: "preheat possible",
    planNormal: "normal",
    noPlan: "No price plan yet – waiting for the next update.",
    why: "Why?",
    savings: "Estimated savings (beta)",
    savingsSub: "Estimate of the value of moving heat from expensive to cheap hours, versus today's mean price. Does not affect control.",
    savedIn: "Saved",
    perDay: "Average per day",
    total: "Total since start",
    shifted: "Braked energy",
    d7: "7 d",
    d30: "30 d",
    year: "Year",
    rangeName: { 7: "last 7 days", 30: "last 30 days", 365: "last year" },
    noStats: "No statistics yet. Home Assistant compiles them once per hour.",
    collecting: "Collecting data – bars fill in day by day. Savings only accrue while PumpSteer brakes or preheats.",
    estimateNote: "An estimate, not a measurement. Tune kWh per °C and hour in the integration options.",
    settings: "Settings",
    mainMenu: "Main menu",
    theme: { label: "Theme", auto: "Auto – follows Home Assistant", light: "Light", dark: "Dark", short: { auto: "Auto", light: "Light", dark: "Dark" } },
    debugSubTab: "Debug",
    sources: "Sensors & Connections",
    hotWater: {
      title: "WaterSteer", enabled: "Enable WaterSteer",
      settingsOpen: "WaterSteer settings", settingsOff: "WaterSteer is off. Turn it on under Settings → WaterSteer.",
      settingsSaved: "WaterSteer settings were saved.",
      intro: "WaterSteer optimizes hot water independently of house heating. Requests are advisory and never operate physical outputs.",
      temperature: "Hot water temperature", production: "Hot water production (optional)", hygiene: "Hygiene program (optional protection signal)",
      temperatureHelp: "Select a sensor in °C. Without a valid sensor WaterSteer never requests blocking.",
      productionHelp: "Optional signal showing whether the heat pump is already producing hot water.",
      controlMode: "Control mode",
      controlModeHelp: "Decides which advisory signals WaterSteer publishes. The default is the existing behavior.",
      controlModes: { block_only: "Heat pump – block only", block_and_extra: "Heat pump – block and extra hot water", direct_on_off: "Direct ON/OFF control (electric water heater)" },
      controlModeDirect: "Direct control: WaterSteer plans when the water heater should heat and publishes the “WaterSteer requests heating” signal. The signal is advisory and its safe state is ON: on errors, outages or an unavailable signal the heater must get power so its own thermostat decides. This requires an independent watchdog that works without Home Assistant. The heater's thermostat, overheating protection and hygiene functions always take precedence. Preferably select the heater's power sensor as the production signal. Block and extra hot water are always off in this mode.",
      heatingOn: "Heating requested", heatingOff: "No heating requested",
      advisoryDirect: "Advisory mode: the signal is only a request. Treat an unavailable signal as ON.",
      controlModeWarning: "Warning: WaterSteer may now request extra hot water for planned cheap charges too. On many heat pumps extra hot water engages the immersion heater, which can cost more than it saves.",
      productionChangeDriven: "Production signal reports only on change",
      productionChangeDrivenHelp: "Off (default): the signal must report at least every two hours. On: an unchanged value is accepted without an age limit. Only turn on if the source integration reliably sets the entity unavailable when communication fails. Availability alone does not guarantee communication health: a source that loses contact without turning unavailable keeps its last value, and a stuck “not producing” value can then allow a block while the heat pump heats.",
      hygieneHelp: "Select a signal that is on while the heat pump's hygiene program runs. An unknown signal prevents a block request.",
      hygieneStates: { active: "Active – blocking stopped", inactive: "Inactive", unknown: "Unknown – blocking stopped", unverified: "No signal selected – hygiene status cannot be verified" },
      allowed: "Normal production allowed", blocked: "Blocking requested", extra: "Extra hot water suggested",
      noExtra: "No extra request", next: "Next planned heating",
      remaining: "Estimated time remaining", confidence: "Model confidence",
      learning: "Learning", safety: "Safety warning", price: "Price plan",
      unknown: "Not available yet", noSensor: "No temperature sensor selected. Normal hot water production is allowed.",
      advisory: "Advisory mode: ON is only a request, not confirmed physical blocking.",
      safetyTitle: "Safety and responsibility",
      safetyIntro: "WaterSteer is an experimental hot water optimization feature. You use it at your own risk, and it is not an independent safety system.",
      safetyPoints: [
        "Faults in software, hardware, temperature sensors, communication and external automations can cause unexpected operating conditions.",
        "Check the hot water temperature, the heat pump's operation and any connected control equipment regularly.",
        "WaterSteer does not replace the heat pump's own safety functions, hygiene program or the manufacturer's operating and safety instructions.",
        "Advisory mode (Ghost Mode): WaterSteer does not control anything physically itself. External Home Assistant automations can still act on its signals and so affect the heat pump physically.",
      ],
      reason: "Decision reason", reasonFallback: "Normal production is allowed for safety.",
      simulation: "Planning values are estimates, not measured savings.",
      planTitle: "WaterSteer Plan", planSub: "Validated electricity prices, temperature limits and planned heating ahead.",
      historyTitle: "WaterSteer History", historySub: "Measured tank temperature, hot water production and past advisory requests.",
      planError: "Could not load the WaterSteer plan.", historyError: "Could not load history from Home Assistant.",
      chartDisabled: "WaterSteer is disabled.",
      planWaiting: "Waiting for the first WaterSteer calculation.",
      planFallback: "Optimization is paused and normal production is allowed. No plan is shown",
      forecastLearning: "The temperature forecast appears when model confidence reaches {min} % (now {now} %). Until then only measured values, limits and prices are shown.",
      forecastReasons: {
        model_not_learned: "Tank heating and loss rates are not learned yet. No temperature forecast is shown.",
        temperature_unavailable: "No valid tank temperature. No temperature forecast is shown.",
        prices_unavailable: "No validated future prices. No temperature forecast is shown.",
        stale: "The latest calculation is older than five minutes. The forecast is hidden until a new one arrives.",
      },
      noPrices: "No validated future electricity prices are available.", priceCoverage: "Validated prices are available until {time}.",
      priceLane: "Price", tankLane: "Tank temperature", productionLane: "Hot water production", advisoryLane: "Advisory requests",
      thAbsolute: "Absolute min", thComfort: "Comfort min", thNormal: "Normal target", thPrecharge: "Precharge",
      measured: "Measured", measuredNow: "Measured now", forecast: "Forecast (simulation)", baseline: "Without optimization (simulation)",
      predictedHeating: "Simulated heating", plannedHeating: "Suggested heating window", plannedShort: "Heating",
      holdRequested: "Current block request (advisory)", holdShort: "Block requested",
      currentRequest: "Current request", requestBlock: "Block (advisory)", requestExtra: "Extra hot water (advisory)", requestNone: "None",
      none: "None planned", now: "Now", noValue: "no value",
      planFootnote: "Forecast and window are simulations using the planner's own assumptions. Blocking is a request, not a confirmed physical action.",
      historyFootnote: "Measured values from Home Assistant history. Gaps mean values were missing. Requests are advisory, not relay state.",
      noTankHistory: "No tank temperature history in this period.", noTankSensor: "No temperature sensor selected.",
      noProductionHistory: "No production signal history in this period.",
      productionActive: "Production active", activeThreshold: "Active limit",
      blockHistory: "Block requested", extraHistory: "Extra hot water requested", hygieneHistory: "Hygiene program",
      lastProduction: "Last production start", riseRate: "Heating", coolRate: "Cooling afterwards",
      blockPrice: "Average price while blocking", avgPrice: "Period average price",
      states: { off: "Off", fallback: "Safe fallback", protecting: "Comfort protection", holding: "Waiting for a lower price", preheating: "Preheating suggested", heating: "Heating allowed", learning: "Learning", allowing: "Normal operation" },
      reasons: {
        production_signal_unavailable: "The configured production signal is unavailable or unreliable.",
        hygiene_signal_unavailable: "The configured hygiene signal is unavailable or unreliable.",
        invalid_temperature: "The tank temperature is missing or unreliable.",
        invalid_price_data: "The current price list is missing or invalid.",
      },
    },
    debugTab: "Diagnostics / Debug",
    debugIntro: "Live status and decision inputs from PumpSteer. Read-only information that does not affect the heat pump.",
    debugLive: "Operating status",
    debugInputs: "Measurements and optimisation",
    debugThermal: "Thermal model",
    debugAll: "All sensor attributes (troubleshooting)",
    debugNoData: "No diagnostic data available. Check integration status and the Home Assistant logs.",
    debugDownload: "Download debug data",
    debugDownloadHelp: "Download a JSON file for troubleshooting or GitHub issues. Only selected diagnostics are included; entity names, service templates and secrets are excluded. Review the file before sharing.",
    debugDownloadError: "Could not create the debug file.",
    hwDebug: {
      title: "WaterSteer – decision details",
      intro: "Shows how WaterSteer made its latest published decision. Read-only; it does not affect control.",
      loading: "Loading WaterSteer diagnostics …",
      error: "WaterSteer diagnostics could not be loaded.",
      missing: "No diagnostics for the current decision",
      reasons: { no_data: "no decision has been published yet", mismatch: "the diagnostics belong to another decision", stale: "the diagnostics are older than five minutes" },
      decision: "Published decision",
      decisionStage: "Stage that decided",
      intentStage: "Stage that set the intent",
      optimizing: {
        price_wait: "Optimising: WaterSteer requests that hot water production waits for cheaper electricity.",
        economic_charge: "Optimising: the decision is to charge in a selected cheap price window. Whether production happens is shown under Observed production.",
        economic_preheat: "Optimising: the decision is to preheat ahead of a price peak. Whether production happens is shown under Observed production.",
      },
      historical: "Earlier decision, the control request is no longer valid",
      requestNoValidity: "has no valid validity time – not valid",
      productionAllowed: "Production allowed",
      productionRequested: "Extra production requested",
      missingValue: "missing",
      yes: "yes",
      no: "no",
      diagnosticsAgeNow: "Diagnostics age",
      requestState: "Control request",
      requestNone: "no request",
      requestValid: "valid until",
      requestExpired: "expired – no longer valid",
      calculated: "Calculated decision",
      published: "Published decision",
      price: "Price",
      priceSource: "Price source",
      currentPrice: "Current price",
      slots: "price slots",
      nextCharge: "Selected window",
      peak: "Price peak",
      excludesPeak: "window avoids the peak",
      heatingRate: "Heating rate",
      observations: "Observations",
      passiveHours: "Passive hours",
      passiveRuns: "Passive periods",
      heatingCycles: "Heating cycles",
      lossConfidence: "Thermal confidence",
      minimum: "required",
      learnedLoss: "Learned heat loss (°C/h)",
      effectiveLoss: "Effective heat loss now (°C/h)",
      usageCoverage: "Usage data coverage",
      margin: "Safety margin",
      marginMinutes: "Margin",
      marginConfidence: "Margin confidence",
      tank: "Tank temperature",
      changedAge: "Age since the value changed (last_changed)",
      reportedAge: "Age since the last report (last_reported)",
      production: "Production",
      hygiene: "Hygiene",
      whyNot: "Why optimisation is not happening",
      noLimits: "No obstacles were reported.",
      invalidPlan: "No valid plan: fallback",
      discarded: "The calculation was replaced in the last step",
      planner: "Price planner",
      limitedBy: "Confidence is limited by",
      inputProblem: "Inputs",
      chain: "Decision chain",
      changed: "changed",
      stage: "Stage", intent: "Intent", reason: "Reason",
      learning: "Learning",
      thermal: "Thermal model",
      usage: "Usage pattern",
      inputs: "Inputs and signal age",
      limits: "Limits",
      control: "Requested control and outcome",
      requested: "Requested control",
      command: "Command sent",
      readback: "Read-back state",
      observed: "Observed production",
      physical: "Physical control",
      none: "none (advisory only)",
      notConfirmed: "not confirmed",
      validity: "Validity",
      requestValidity: "Control request valid for",
      diagnosticsAge: "Diagnostics shown for at most",
      seconds: "s",
      safety: "Safety and charging",
      raw: "Raw WaterSteer diagnostics (JSON)",
    },
    sourceIntro: "All settings from PumpSteers integration options are grouped here. Sensor lists only show compatible sources. Changes take effect only after saving.",
    sourceHint: "Settings use the existing integration options. Changing sensors may temporarily enter safe mode. GOS and Ohmigo can affect physical outputs; verify them carefully.",
    sourceSave: "Save settings",
    sourceReset: "Discard changes",
    sourceSaved: "Sensor settings were saved.",
    sourceLoading: "Loading sensor settings…",
    sourceStale: "Settings were changed elsewhere. Reload the page before saving again.",
    sourceFailed: "Could not save sensor settings.",
    sourceNative: "More settings in Home Assistant",
    sourceSuggested: "Suggested",
    sourceCurrent: "Current value",
    sourceNotFound: "Entity not found",
    sourceUnavailable: "Entity unavailable",
    sourceNoChoice: "No sensor selected",
    configSections: {
      temperature: "Indoor & outdoor temperature",
      prices: "Prices & weather forecast",
      notifications: "Notifications",
      ohmigo: "Ohmigo & Relay Guard",
      output: "Generic Output System (GOS)",
      other: "Other settings",
    },
    sourceValid: "Valid source",
    sourceWarning: "Check sensor reading",
    sourcePricePending: "Price list is not available yet. Check after publication.",
    sourceNoEntity: "No connection configured",
    sourcePendingCheck: "Changed – checked when you save",
    sourceFixErrors: "Nothing was saved. Fix these fields:",
    sourceRestored: "Your unsaved changes for this instance were kept.",
    pickerPlaceholder: "Search by name or entity_id",
    pickerClear: "Clear",
    pickerSuggestions: "Suggestions",
    pickerNone: "No suggestions match. You can type or paste a full entity_id; it is checked when you save.",
    pickerMore: "More matches exist. Type more to narrow the list.",
    weight: {
      title: "Indoor sensor weighting",
      explain: "A higher weight gives the sensor more influence over the calculated temperature. If one sensor has a weight of 1 and another has a weight of 3, their influence is 25% and 75%, respectively. Weights do not need to add up to 100.",
      redistribute: "If a sensor becomes unavailable, has no valid reading or is too old, it is left out and the remaining sensors' weights are shared out in the same proportion. Example: with weights 1, 1 and 2 and the last sensor unavailable, the other two get 50% each.",
      sensor: "Sensor", weight: "Weight", share: "Influence", value: "Current reading",
      excluded: "left out – no valid reading",
      invalidWeight: "left out – invalid weight",
      single: "Only one sensor is selected. It is used at 100% and its weight has no effect.",
      calculated: "Calculated indoor temperature (preview)",
      none: "None of the sensors has a valid reading right now.",
      note: "The preview is calculated in the browser from current readings and your unsaved settings. Control keeps using the saved settings until you save, and also checks that readings are fresh.",
    },
    outdoor: {
      modes: { sensor: "Own sensors", weather: "Weather only", weighted: "Weighted combination" },
      title: "Outdoor temperature – preview",
      explain: {
        weather: "The weather entity's current temperature is used as the outdoor temperature. Own sensors are used as a fallback if the weather is missing or older than 2 hours.",
        weighted: "Own sensors (primary or backup) and the weather entity's current temperature are combined. A higher weight gives the source more influence. With weights 1 and 3 the sources get 25% and 75% influence.",
      },
      redistribute: "If a source becomes unavailable, has no valid reading or is too old, it is left out and the other source gets 100%. If both are missing, PumpSteer enters safe mode as today.",
      own: "Own sensors", weather: "Weather",
      fallback: "fallback – used if weather is missing",
      unused: "not used in this mode",
      calculated: "Calculated outdoor temperature (preview)",
      none: "No source has a valid reading right now.",
      diff: "Difference weather – own sensor",
      diffNote: "The virtual temperature sent to the heat pump is based on the selected value. If the weather differs from the house's own sensor, the heat pump curve shifts by that difference, even when PumpSteer is not adjusting.",
      noFallback: "No own outdoor sensor is selected as fallback. If weather data stops (for example during an internet outage), PumpSteer enters safe mode. An own sensor as fallback is recommended.",
      noWeather: "Select a weather entity under Weather forecast to use the weather as outdoor source.",
      suggest: "The weather forecast has a current temperature ({temp}). You can use it as the outdoor source.",
      suggestButton: "Use the weather forecast temperature",
      learning: "Learning is not reset when the source changes. The thermal model adapts gradually if the weather differs systematically from your own sensor.",
    },
    sourceTurnOffWarning: "Disabling the panel removes PumpSteer from the sidebar. You can enable it again from the integration options.",
    sourceSavedHint: "Settings are saved for this PumpSteer instance. Unrelated settings are preserved.",
    sourceControls: "Live controls",
    liveOn: "On",
    liveOff: "Off",
    liveUnavailable: "Unavailable",
    liveSending: "Changing…",
    liveWaiting: "Waiting for Home Assistant confirmation…",
    liveConfirmed: "Change confirmed",
    liveFailed: "Could not change the switch. Check the Home Assistant logs.",
    liveTimedOut: "Change was not confirmed. Check the actual switch state.",
    sourceLiveLabels: { notifications: "Price notifications enabled", ohmigo_push: "Ohmigo output", relay_guard: "Ohmigo Relay Guard" },
    sourceGuardConfirm: "Have you verified the physical Ohmigo relay, signal path and watchdog? Relay Guard must not be armed with incorrect wiring.",
    sourcePriceNote: "Source type verified. PumpSteer validates actual price slots and timestamps during control.",
    sourceControlsHelp: "These are normal Home Assistant entities and take effect immediately. Only enable Relay Guard after checking the Ohmigo wiring and watchdog.",
    sourceLabelsExtra: {
      indoor_temp_entity_2: "Additional indoor sensor 2 (optional)",
      indoor_temp_entity_3: "Additional indoor sensor 3 (optional)",
      indoor_temp_weight_1: "Primary indoor sensor weight",
      indoor_temp_weight_2: "Additional sensor 2 weight",
      indoor_temp_weight_3: "Additional sensor 3 weight",
      outdoor_source_mode: "Outdoor temperature source",
      outdoor_sensor_weight: "Outdoor weight – own sensors",
      outdoor_weather_weight: "Outdoor weight – weather",
      notify_service: "Notification service",
      notification_level: "Price alert level",
      notification_cooldown_minutes: "Repeat notification cooldown",
      ohmigo_entity: "Ohmigo temperature output",
      ohmigo_relay_entity: "Ohmigo Active/Bypass relay",
      ohmigo_interval_minutes: "Ohmigo send interval (minutes)",
      modbus_service: "GOS service (domain.service)",
      modbus_payload_template: "GOS payload template (YAML/Jinja)",
      modbus_interval_minutes: "GOS send interval (minutes)",
      savings_kwh_per_c_hour: "Estimated electricity per °C per hour (kWh)",
      show_panel: "Show PumpSteer sidebar panel",
    },
    sourceHelpExtra: {
      indoor_temp_entity_2: "An additional temperature sensor weighted with the primary. Weights redistribute automatically when a sensor becomes unavailable.",
      indoor_temp_entity_3: "An optional third indoor sensor; two extra sensors can be configured.",
      indoor_temp_weight_1: "A higher weight gives the sensor more influence over the calculated temperature. If one sensor has a weight of 1 and another has a weight of 3, their influence is 25% and 75%, respectively. Weights do not need to add up to 100.",
      indoor_temp_weight_2: "Used only when additional sensor 2 is configured. Default 1.",
      indoor_temp_weight_3: "Used only when additional sensor 3 is configured. Default 1.",
      outdoor_source_mode: "Own sensors (default) uses the primary and backup sensors as before. Weather only uses the weather entity's current temperature, with own sensors as an optional fallback. Weighted combination combines own sensors and the weather.",
      outdoor_sensor_weight: "Influence of the own outdoor sensors (primary or backup) in weighted mode. Default 1.",
      outdoor_weather_weight: "Influence of the weather entity's temperature in weighted mode. Default 1.",
      notify_service: "For example, notify.mobile_app_my_phone. Leave blank for Home Assistant persistent notifications.",
      notification_level: "Send all price alerts, braking-only alerts, or none.",
      notification_cooldown_minutes: "Minimum time between repeated alerts of the same kind; 60 minutes is recommended.",
      ohmigo_entity: "Select the number entity receiving the virtual outdoor temperature. Leave blank to disable.",
      ohmigo_relay_entity: "Select the physical Active/Bypass switch only. Check the relay before enabling Relay Guard.",
      ohmigo_interval_minutes: "Minimum minutes between sends. Relay Guard requires less than 15 minutes under the documented watchdog.",
      modbus_service: "Optional Home Assistant service, such as mqtt.publish or modbus.write_register.",
      modbus_payload_template: "YAML/Jinja service data. fake_temp is available. Invalid templates can affect physical outputs; test carefully.",
      modbus_interval_minutes: "Minimum minutes between generic output calls.",
      savings_kwh_per_c_hour: "Used only to estimate savings; never changes control decisions.",
      show_panel: "Show or hide the built-in PumpSteer sidebar page.",
    },
    sourceLabels: {
      indoor_temp_entity: "Indoor temperature",
      outdoor_temp_entity_2: "Backup outdoor temperature",
      real_outdoor_entity: "Outdoor temperature",
      electricity_price_entity: "Today's electricity price",
      price_tomorrow_entity: "Tomorrow's electricity price",
      weather_entity: "Weather forecast (optional)",
    },
    sourceHelp: {
      indoor_temp_entity: "Use a representative indoor sensor reporting °C. It determines comfort control and when price braking must be released.",
      outdoor_temp_entity_2: "Optional °C sensor used when the primary outdoor sensor is unavailable.",
      real_outdoor_entity: "The real outdoor reading is the reference for the virtual temperature sent to the heat pump. Choose a reliable °C sensor. In Weather only mode the sensor is an optional fallback.",
      electricity_price_entity: "Choose a sensor providing today's price list through today or raw_today. PumpSteer validates price slots before optimizing.",
      price_tomorrow_entity: "Choose a sensor with tomorrow or raw_tomorrow prices. It may be the same entity as today's price sensor.",
      weather_entity: "Weather forecasts support preheating decisions. The current temperature can also be used as the outdoor source, see Outdoor temperature source.",
    },
    sourceErrors: {
      required: "Select a sensor.",
      invalid_domain: "Wrong entity domain for this field.",
      entity_not_found: "Entity not found in Home Assistant.",
      entity_unavailable: "Entity is currently unavailable.",
      unsupported_unit: "Temperature sensors must report °C, not °F or K.",
      invalid_temperature_source: "Entity is not a temperature sensor.",
      invalid_price_source: "Sensor does not expose recognizable price data.",
      duplicate_indoor_sensor: "This sensor is already selected.",
      invalid_weight: "Weight must be between 0.1 and 100.",
      invalid_interval: "Enter a whole number between 1 and 60 minutes.",
      invalid_notification_setting: "Select an allowed value.",
      unsafe_guard_interval: "Relay Guard requires Ohmigo intervals under 15 minutes.",
      invalid_savings: "Value must be between 0 and 1.",
      invalid_service: "Check the service name and format.",
      required_payload: "Payload template is required when GOS service is set.",
      invalid_number: "Enter a valid number.",
      invalid_boolean: "Invalid yes/no value.",
      invalid_fields: "Unexpected configuration fields.",
      invalid_format: "Invalid value.",
      invalid_entity_id: "Enter an entity_id like domain.name, for example sensor.indoor.",
      invalid_outdoor_mode: "Choose a valid outdoor temperature source.",
      invalid_control_mode: "Choose a valid WaterSteer control mode.",
      required_for_outdoor_mode: "The selected outdoor temperature source requires a weather entity.",
      backup_requires_primary: "A backup sensor requires a primary outdoor sensor.",
    },
    aggressiveness: "Aggressiveness",
    aggrNames: ["Off – comfort only", "Very gentle", "Gentle", "Balanced", "Saving", "Max saving"],
    preheat: "Preheat on cheap power",
    preheatSub: "Heat extra before expensive periods",
    holiday: "Holiday mode",
    holidaySub: "Lower target temperature",
    targetTemp: "Target temperature",
    summer: "Summer threshold",
    cancel: "Cancel",
    holidayOnTitle: "Turn on holiday mode?",
    holidayOnBtn: "Turn on",
    holidayOffTitle: "Turn off holiday mode?",
    holidayOffBtn: "Turn off",
    holidayOnText: `The target temperature drops to ${HOLIDAY_TEMP}° and the house gets colder.`,
    holidayOnManual: "No dates are set, so holiday mode stays on until you turn it off.",
    holidayOffText: "PumpSteer returns to your normal target temperature and heats the house up again.",
    holidayPeriod: "Holiday period",
    holidayClears: "The holiday dates are cleared too, so the mode does not turn itself back on.",
    holidayUntilOff: "Until I turn it off",
    holidayWithDates: "Choose dates",
    holidayStart: "Start",
    holidayEnd: "End",
    holidaySave: "Save",
    holidayFuture: "Holiday mode turns on automatically at the start and off at the end. You get a notification both times.",
    errEnd: "The end must be after the start and in the future.",
    errMissing: "Fill in both start and end.",
    summerSub: "Outdoor above this = no control",
    helpLabel: "Explanation",
    help: {
      aggressiveness: (n) =>
        n === 0
          ? "Level 0 turns off all price control. PumpSteer only holds the indoor temperature at target with PI control."
          : `How hard PumpSteer may save. At level ${n} it brakes on expensive power but releases the brake if indoor drops below target −${COMFORT_DROP[n]}°. When preheating, indoor may rise at most +${PREHEAT_HEADROOM[n]}° above target. Higher level = more saving but larger temperature swings.`,
      target_temperature: () =>
        "The indoor temperature PumpSteer steers towards. The PI controller adjusts the signal to the heat pump so indoor ends up here; the brake's comfort floor and the preheat ceiling are both counted from this value.",
      preheat: () =>
        "When an expensive period is approaching and the forecast is cold, PumpSteer heats the house a little extra while power is cheaper. The house stores the heat and handles the brake better. Stops automatically when indoor reaches the ceiling for the chosen aggressiveness.",
      holiday: () =>
        `Lowers the target to ${HOLIDAY_TEMP}° during the holiday period (start and end are set with PumpSteer's date entities). Price logic works as usual.`,
      house_inertia: (v) => {
        const rin = Math.max(RAMP.min, Math.min(RAMP.max, (v ?? 2) * RAMP.scale));
        const rout = Math.max(RAMP.min, rin * RAMP.outFactor);
        return `How softly the brake engages and releases. Value × ${RAMP.scale} = ramp-in minutes (${RAMP.min}–${RAMP.max} min). Now: in over ${Math.round(rin)} min, out over ${Math.round(rout)} min. The brake also starts ramping in this long before an expensive period. Heavier houses (concrete, underfloor heating) tolerate a higher value.`;
      },
      summer_threshold: () =>
        "When the real outdoor temperature is at or above this threshold, PumpSteer enters summer mode and passes the real outdoor temperature through unchanged. No braking or preheating.",
    },
    ramp: "Brake Ramp Time",
    rampSub: "How softly the brake engages",
    status: "Status",
    updated: "Updated",
    learning: "Thermal learning",
    notFound: "No PumpSteer entities found. Is the integration loaded?",
    loading: "Loading…",
    now: "Now",
    history: "Comfort and control",
    historySub: "Indoor vs target – the background shows when PumpSteer braked or preheated",
    braked: "Braked",
    preheated: "Preheated",
    lowestIndoor: "Lowest indoor",
    sIndoor: "Indoor",
    sTarget: "Target",
    sFake: "Sent to pump",
    sOutdoor: "Outdoor",
    noHist: "No history found for this period.",
    modes: {
      normal: "Normal", braking: "Braking", pre_braking: "Pre-braking", brake_hold: "Holding brake",
      preheating: "Preheating", precool: "Precooling", summer_mode: "Summer mode", holiday: "Holiday",
      starting: "Starting", safe_mode: "Safe mode", error: "Error",
    },
  },
};

// Semantic colors resolve to theme-aware CSS variables defined in _style(),
// so the panel follows Home Assistant's light/dark mode and custom themes.
const CAT_COLOR = { cheap: "var(--ps-cheap)", normal: "var(--ps-neutral)", expensive: "var(--ps-expensive)" };
const MODE_COLOR = {
  braking: "var(--ps-warn)", pre_braking: "var(--ps-warn)", brake_hold: "var(--ps-warn)", precool: "var(--ps-warn)",
  preheating: "var(--ps-info)", normal: "var(--ps-ok)", holiday: "var(--ps-violet)",
  summer_mode: "var(--ps-neutral)", starting: "var(--ps-neutral)", safe_mode: "var(--ps-error)", error: "var(--ps-error)",
};
const SAVE_COLOR = "var(--ps-ok)";
// Readable text in a semantic color: darkened toward the theme's text color in
// light mode (see --ps-text-mix), unchanged in dark mode.
const textColor = (color) => `color-mix(in srgb, ${color} var(--ps-text-mix), var(--primary-text-color))`;

const PHASE = { braking: "braked", pre_braking: "braked", brake_hold: "braked", preheating: "preheated" };
const PHASE_COLOR = { braked: "color-mix(in srgb, var(--ps-warn) 22%, transparent)", preheated: "color-mix(in srgb, var(--ps-info) 22%, transparent)" };

const toLocalInput = (d) => {
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
};

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const num = (v) => {
  const n = typeof v === "number" ? v : parseFloat(v);
  return Number.isFinite(n) ? n : null;
};

class PumpSteerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    // Per-browser theme preference; it never changes Home Assistant itself.
    this._themePref = "auto";
    try {
      const stored = globalThis.localStorage?.getItem(THEME_KEY);
      if (THEME_PREFS.includes(stored)) this._themePref = stored;
    } catch (_err) {
      // Storage can be blocked; Auto is used then.
    }
    this._themeMenuOpen = false;
    this._entries = null;
    this._entryIndex = 0;
    this._view = "overview";
    this._sourceSnapshot = null;
    this._sourceDraft = null;
    this._sourceLoading = false;
    this._sourceSaving = false;
    this._sourceError = "";
    this._sourceFeedback = "";
    this._sourceMsgScope = null;
    this._sourceFieldErrors = {};
    this._liveControlPending = {};
    this._liveControlErrors = {};
    this._liveControlConfirmed = {};
    this._range = 30;
    this._stats = null;
    this._statsKey = null;
    this._statsLoading = false;
    this._lastSig = null;
    this._raf = null;
    this._histHours = 24;
    this._helpOpen = new Set();
    this._confirm = null;
    this._onKey = (ev) => {
      if (ev.key === "Escape" && this._confirm) {
        this._confirm = null;
        this._scheduleRender();
      }
    };
    this._hist = null;
    this._histKey = null;
    this._histLoading = false;
    // Hot water tab: read-only chart data and in-place live updates.
    this._hwPlan = null;
    this._hwPlanEntry = null;
    this._hwPlanTrigger = null;
    this._hwPlanFetchedAt = 0;
    this._hwPlanLoading = false;
    this._hwPlanError = false;
    this._hwPlanSeq = 0;
    this._hwPlanHours = 12;
    this._hwHist = null;
    this._hwHistKey = null;
    this._hwHistLoading = false;
    this._hwHistPendingKey = null;
    this._hwHistRequest = 0;
    this._hwHistFetchedAt = 0;
    this._hwHistSeq = 0;
    this._hwHistHours = 24;
    this._hwLive = {};
    this._hwModels = {};
    this._hwHoverChart = null;
    this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
    this.shadowRoot.addEventListener("pointermove", (ev) => this._onHover(ev));
    this.shadowRoot.addEventListener("input", (ev) => this._onInput(ev));
    this.shadowRoot.addEventListener("change", (ev) => this._onInput(ev));
    // Searchable sensor pickers are plain inputs with a managed suggestion list.
    this.shadowRoot.addEventListener("keydown", (ev) => this._onPickerKey(ev));
    this.shadowRoot.addEventListener("focusin", (ev) => this._onPickerFocus(ev, true));
    this.shadowRoot.addEventListener("focusout", (ev) => this._onPickerFocus(ev, false));
    // Keep focus in the input while an option or the clear button is pressed.
    this.shadowRoot.addEventListener("mousedown", (ev) => {
      if (ev.composedPath().some((n) => n.classList?.contains("picker-list") || n.classList?.contains("picker-clear"))) ev.preventDefault();
    });
    this._picker = null;
    this._sourceStash = {};
    // "toggle" does not bubble; capture it so the Debug view can keep the
    // sections the user opened or closed across automatic rebuilds.
    this.shadowRoot.addEventListener("toggle", (ev) => this._onDebugToggle(ev), true);
    this._debugOpen = {};
    this.addEventListener("pointerleave", () => this._onHover(null));
  }

  _onDebugToggle(ev) {
    const el = ev?.target;
    const key = el?.dataset?.debugSection;
    if (key) this._debugOpen[key] = el.open === true;
  }

  _debugDetails(key, defaultOpen) {
    // The user's own choice wins over the default after any rebuild.
    const open = Object.hasOwn(this._debugOpen, key) ? this._debugOpen[key] : defaultOpen;
    return `<details data-debug-section="${esc(key)}"${open ? " open" : ""}>`;
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this._applyTheme();
    this._reconcileLiveControls();
    if (first) this._loadEntities();
    this._scheduleRender();
  }

  get hass() {
    return this._hass;
  }

  _applyTheme() {
    // Follow Home Assistant's own light/dark decision (including "auto" and
    // custom themes) by setting a host attribute; CSS variables do the rest,
    // so switching theme never rebuilds the page or touches unsaved edits.
    // A forced Light/Dark preference that differs from Home Assistant's mode
    // swaps in that mode's base palette for this panel only.
    const dark = this._hass?.themes?.darkMode;
    const haMode = dark === true ? "dark" : dark === false ? "light"
      : (typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: light)")?.matches ? "light" : "dark");
    const mode = this._themePref === "auto" ? haMode : this._themePref;
    const override = mode !== haMode ? mode : null;
    if (typeof this.setAttribute !== "function") return;
    if (this.getAttribute?.("data-theme") !== mode) this.setAttribute("data-theme", mode);
    if (override) {
      if (this.getAttribute?.("data-theme-override") !== override) this.setAttribute("data-theme-override", override);
    } else {
      this.removeAttribute?.("data-theme-override");
    }
  }

  _setThemePref(pref) {
    if (!THEME_PREFS.includes(pref)) return;
    this._themePref = pref;
    try {
      globalThis.localStorage?.setItem(THEME_KEY, pref);
    } catch (_err) {
      // The choice still applies for this visit.
    }
    this._themeMenuOpen = false;
    this._applyTheme();
    this._paintThemeControl();
  }

  _themeControl() {
    const t = this._t.theme;
    const pref = this._themePref;
    const icon = `<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><circle cx="12" cy="12" r="8.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor"/></svg>`;
    const items = THEME_PREFS.map((key) =>
      `<button type="button" role="menuitemradio" aria-checked="${key === pref}" class="theme-item${key === pref ? " on" : ""}" data-action="theme-set" data-value="${key}"><span class="theme-check" aria-hidden="true">${key === pref ? "✓" : ""}</span>${esc(t[key])}</button>`
    ).join("");
    return `<button type="button" class="theme-btn" data-action="theme-menu" aria-haspopup="menu" aria-expanded="${this._themeMenuOpen}" aria-label="${esc(`${t.label}: ${t.short[pref]}`)}" title="${esc(`${t.label}: ${t.short[pref]}`)}">${icon}${pref === "auto" ? "" : `<span class="theme-badge">${esc(t.short[pref])}</span>`}</button>
      ${this._themeMenuOpen ? `<div class="theme-menu" role="menu" aria-label="${esc(t.label)}">${items}</div>` : ""}`;
  }

  _paintThemeControl() {
    // Patch only the header control so forms, dialogs and drafts stay intact.
    const el = this.shadowRoot.querySelector("[data-theme-control]");
    if (el) el.innerHTML = this._themeControl();
    if (this._themeMenuOpen) this.shadowRoot.querySelector('.theme-item[aria-checked="true"]')?.focus?.();
  }

  set narrow(v) {
    this._narrow = v;
    this._lastSig = null;
    this._scheduleRender();
  }

  set panel(v) {
    this._panel = v;
  }

  connectedCallback() {
    window.addEventListener("keydown", this._onKey);
    this._statsTimer = setInterval(() => {
      this._statsKey = null;
      this._histKey = null;
      this._scheduleRender();
    }, 5 * 60 * 1000);
    // Ages and request validity in the Debug view move with the clock, not
    // only with new sensor events.
    this._debugTimer = setInterval(() => {
      if (this._view === "debug") this._scheduleRender();
    }, 15 * 1000);
  }

  disconnectedCallback() {
    window.removeEventListener("keydown", this._onKey);
    clearInterval(this._statsTimer);
    clearInterval(this._debugTimer);
    this._resetLiveControls();
  }

  get _t() {
    const lang = (this._hass?.language || "en").toLowerCase();
    return lang.startsWith("sv") ? TEXT.sv : TEXT.en;
  }

  get _lang() {
    return this._hass?.locale?.language || this._hass?.language || "en";
  }

  async _loadEntities() {
    try {
      this._entries = await this._hass.callWS({ type: "pumpsteer/entities" });
    } catch (err) {
      console.error("PumpSteer: could not load entities", err);
      this._entries = [];
    }
    this._lastSig = null;
    this._scheduleRender();
  }

  get _ids() {
    return this._entries?.[this._entryIndex]?.entities || {};
  }


  _entryTabs() {
    if ((this._entries || []).length < 2) return "";
    return `<div class="segs">${this._entries.map((e, i) => `<button class="seg-btn ${i === this._entryIndex ? "on" : ""}" data-action="entry" data-value="${i}">${esc(e.title)}</button>`).join("")}</div>`;
  }

  _navigation() {
    const t = this._t;
    const admin = this._hass?.user?.is_admin;
    const tabs = [{ key: "overview", label: t.title }];
    if (this._entries?.[this._entryIndex]?.hot_water_enabled || admin) {
      tabs.push({ key: "hot_water", label: t.hotWater.title });
    }
    // Settings is always the right-most main tab. It groups the existing
    // "sources" (admin only) and "debug" views as sub-tabs; the view keys and
    // their permission checks are unchanged.
    const inSettings = SETTINGS_VIEWS.includes(this._view);
    tabs.push({ key: "settings", label: t.settings, on: inSettings });
    const main = `<nav class="segs nav-tabs" aria-label="${esc(t.mainMenu)}">${tabs.map((tab) => {
      const on = tab.on ?? this._view === tab.key;
      return `<button class="seg-btn ${on ? "on accent" : ""}" data-action="view" data-value="${tab.key}"${on ? ' aria-current="page"' : ""}>${esc(tab.label)}</button>`;
    }).join("")}</nav>`;
    if (!inSettings) return main;
    const subTabs = [];
    if (admin) subTabs.push({ key: "sources", label: t.sources });
    if (admin) subTabs.push({ key: "hot_water_settings", label: t.hotWater.title });
    subTabs.push({ key: "debug", label: t.debugSubTab });
    return `${main}<nav class="segs nav-tabs sub-tabs" aria-label="${esc(t.settings)}">${subTabs.map((tab) => {
      const on = this._view === tab.key;
      return `<button class="seg-btn ${on ? "on" : ""}" data-action="view" data-value="${tab.key}"${on ? ' aria-current="page"' : ""}>${esc(tab.label)}</button>`;
    }).join("")}</nav>`;
  }

  async _loadSourceConfig() {
    const entryId = this._entries?.[this._entryIndex]?.entry_id;
    if (!entryId || !this._hass?.user?.is_admin) return;
    this._sourceLoading = true;
    this._sourceSnapshot = null;
    this._sourceDraft = null;
    this._sourceError = "";
    this._sourceFeedback = "";
    this._sourceMsgScope = null;
    this._sourceFieldErrors = {};
    this._lastSig = null;
    this._scheduleRender();
    try {
      const result = await this._hass.callWS({ type: "pumpsteer/config/get", entry_id: entryId });
      if (this._entries?.[this._entryIndex]?.entry_id !== entryId) return;
      this._sourceSnapshot = { ...result.values };
      const stash = this._sourceStash[entryId];
      // Unsaved edits made before switching instance are re-applied on top of
      // the freshly loaded configuration; the save still checks for conflicts.
      this._sourceDraft = { ...result.values, ...(stash || {}) };
      if (stash) this._sourceFeedback = this._t.sourceRestored;
    } catch (err) {
      console.error("PumpSteer: sensor configuration load failed", err);
      this._sourceError = this._t.sourceFailed;
    } finally {
      if (this._entries?.[this._entryIndex]?.entry_id === entryId) {
        this._sourceLoading = false;
        this._lastSig = null;
        this._scheduleRender();
      }
    }
  }

  _sourceScope(key) {
    return HW_FIELDS.includes(key) ? "hot_water" : "pumpsteer";
  }

  _scopeKeys(scope, values = this._sourceDraft) {
    return Object.keys(values || {}).filter((key) => this._sourceScope(key) === scope);
  }

  _pick(values, keys) {
    return Object.fromEntries(keys.map((key) => [key, values?.[key]]));
  }

  _sourceMessages(scope) {
    // A save result belongs to the form that was saved; load messages to both.
    if (this._sourceMsgScope && this._sourceMsgScope !== scope) return "";
    return `${this._sourceError && this._sourceDraft ? `<p class="source-error" role="alert" data-source-message>${esc(this._sourceError)}</p>` : ""}
        ${this._sourceFeedback ? `<p class="source-success" role="status" data-source-message>${esc(this._sourceFeedback)}</p>` : ""}`;
  }

  async _saveSourceConfig(scope = "pumpsteer") {
    if (!this._sourceDraft || !this._sourceSnapshot || this._sourceSaving) return;
    const entryId = this._entries?.[this._entryIndex]?.entry_id;
    if (!entryId || !this._hass?.user?.is_admin) return;
    const keys = this._scopeKeys(scope, this._sourceSnapshot);
    const hotWater = scope === "hot_water";
    // Edits are free; every field of this form is checked only on save.
    const clientErrors = this._sourceClientErrors(scope);
    for (const key of keys) delete this._sourceFieldErrors[key];
    this._sourceMsgScope = scope;
    if (Object.keys(clientErrors).length) {
      Object.assign(this._sourceFieldErrors, clientErrors);
      this._sourceFeedback = "";
      this._sourceError = `${this._t.sourceFixErrors} ${Object.keys(clientErrors).map((key) => this._sourceLabel(key)).join(", ")}`;
      this._focusAfterRender = `ps-source-${Object.keys(clientErrors)[0]}`;
      this._lastSig = null;
      this._scheduleRender();
      return;
    }
    this._sourceSaving = true;
    this._sourceError = "";
    this._sourceFeedback = "";
    this._lastSig = null;
    this._scheduleRender();
    try {
      const result = await this._hass.callWS({
        type: hotWater ? "pumpsteer/hot_water/config/save" : "pumpsteer/config/save",
        entry_id: entryId,
        expected: this._pick(this._sourceSnapshot, keys),
        values: this._sourcePayload(scope),
      });
      if (this._entries?.[this._entryIndex]?.entry_id !== entryId) return;
      this._sourceMsgScope = scope;
      if (result.conflict) {
        this._sourceError = this._t.sourceStale;
      } else if (result.errors) {
        Object.assign(this._sourceFieldErrors, result.errors);
        this._sourceError = this._t.sourceFailed;
        const first = Object.keys(result.errors).find((key) => key !== "base");
        if (first) this._focusAfterRender = `ps-source-${first}`;
      } else if (result.success) {
        const stash = this._sourceStash[entryId];
        if (stash) {
          for (const key of keys) delete stash[key];
          if (!Object.keys(stash).length) delete this._sourceStash[entryId];
        }
        // Enabling WaterSteer or changing its mode adds or removes entities.
        const hotWaterChanged = hotWater && (
          this._sourceSnapshot.hot_water_enabled !== result.values.hot_water_enabled ||
          this._sourceSnapshot.hot_water_control_mode !== result.values.hot_water_control_mode);
        // Only this form's fields change; unsaved edits in the other form stay.
        for (const key of keys) {
          this._sourceSnapshot[key] = result.values[key];
          this._sourceDraft[key] = result.values[key];
        }
        if (hotWater && this._entries?.[this._entryIndex]) {
          this._entries[this._entryIndex].hot_water_enabled = result.values.hot_water_enabled === true;
        }
        if (hotWaterChanged) setTimeout(() => this._loadEntities(), 1000);
        this._sourceFeedback = hotWater ? this._t.hotWater.settingsSaved : this._t.sourceSaved;
      }
    } catch (err) {
      console.error("PumpSteer: configuration save failed", err);
      this._sourceError = this._t.sourceFailed;
    } finally {
      if (this._entries?.[this._entryIndex]?.entry_id === entryId) {
        this._sourceSaving = false;
        this._lastSig = null;
        this._scheduleRender();
      }
    }
  }

  _configGroups() {
    return [
      { id: "temperature", fields: [
        "indoor_temp_entity", "indoor_temp_weight_1",
        "indoor_temp_entity_2", "indoor_temp_weight_2",
        "indoor_temp_entity_3", "indoor_temp_weight_3",
        "outdoor_source_mode", "real_outdoor_entity", "outdoor_temp_entity_2",
        "outdoor_sensor_weight", "outdoor_weather_weight",
      ] },
      { id: "prices", fields: ["electricity_price_entity", "price_tomorrow_entity", "weather_entity"] },
      { id: "notifications", fields: ["notify_service", "notification_level", "notification_cooldown_minutes"] },
      { id: "ohmigo", fields: ["ohmigo_entity", "ohmigo_relay_entity", "ohmigo_interval_minutes"] },
      { id: "output", fields: ["modbus_service", "modbus_payload_template", "modbus_interval_minutes"] },
      { id: "other", fields: ["savings_kwh_per_c_hour", "show_panel"] },
    ];
  }

  _sourceKind(key) {
    if (key === "hot_water_temperature_entity") return "temperature";
    if (key === "hot_water_production_entity") return "production";
    if (key === "hot_water_hygiene_entity") return "hygiene";
    if (key === "weather_entity") return "weather";
    if (key === "ohmigo_entity") return "number";
    if (key === "ohmigo_relay_entity") return "switch";
    if (key.startsWith("indoor_temp_entity") || key === "real_outdoor_entity" || key === "outdoor_temp_entity_2") return "temperature";
    if (key === "electricity_price_entity" || key === "price_tomorrow_entity") return "price";
    return null;
  }

  _isSourceCandidate(key, state) {
    const kind = this._sourceKind(key);
    if (!kind || !state?.entity_id) return false;
    const entityDomain = state.entity_id.split(".")[0];
    const attrs = state.attributes || {};
    const unit = String(attrs.unit_of_measurement || "").toLowerCase();
    if (kind === "production") return ["binary_sensor", "switch", "input_boolean"].includes(entityDomain) ||
      (entityDomain === "sensor" && ["w", "kw"].includes(unit));
    if (kind === "hygiene") return ["binary_sensor", "switch", "input_boolean"].includes(entityDomain);
    if (kind === "weather" || kind === "number" || kind === "switch") return entityDomain === kind;
    if (entityDomain !== "sensor") return false;
    if (kind === "temperature") {
      if (key === "hot_water_temperature_entity") return entityDomain === "sensor" && attrs.unit_of_measurement === "°C";
      if (key === "outdoor_temp_entity_2" && attrs.unit_of_measurement != null && attrs.unit_of_measurement !== "°C") return false;
      const convertible = key.startsWith("indoor_temp_entity_");
      if (["°f", "f", "k", "°k"].includes(unit)) return convertible && attrs.device_class === "temperature";
      return (attrs.device_class === "temperature" || ["°c", "c"].includes(unit)) &&
        (!unit || ["°c", "c"].includes(unit));
    }
    const hasPriceSlots = ["today", "raw_today", "tomorrow", "raw_tomorrow"].some(
      (part) => Array.isArray(attrs[part])
    );
    return hasPriceSlots || unit.includes("/kwh") || unit.includes("/mwh");
  }

  _sourceCandidates(key) {
    return Object.values(this._hass?.states || {})
      .filter((state) => this._isSourceCandidate(key, state))
      .sort((a, b) => {
        const aName = a.attributes?.friendly_name || a.entity_id;
        const bName = b.attributes?.friendly_name || b.entity_id;
        return aName.localeCompare(bName, this._lang);
      });
  }

  _numericSourceKey(key) {
    return key.endsWith("interval_minutes") || key.startsWith("indoor_temp_weight") || OUTDOOR_WEIGHT_KEYS.includes(key) || key === "savings_kwh_per_c_hour";
  }

  _parseSourceNumber(value) {
    // Accept both "2.5" and the Swedish "2,5"; an empty or partial value is NaN.
    if (typeof value === "number") return value;
    const text = String(value ?? "").replace(/\s+/g, "");
    if (!/^[+-]?(\d+([.,]\d*)?|[.,]\d+)$/.test(text)) return NaN;
    return Number(text.replace(",", "."));
  }

  _sourceValueEqual(key, a, b) {
    if (typeof a === "boolean" || typeof b === "boolean") return a === b;
    if (this._numericSourceKey(key)) {
      const x = this._parseSourceNumber(a);
      const y = this._parseSourceNumber(b);
      if (Number.isFinite(x) && Number.isFinite(y)) return x === y;
    }
    if (this._sourceKind(key)) return String(a ?? "").trim() === String(b ?? "").trim();
    return String(a ?? "") === String(b ?? "");
  }

  _sourceEdited(key) {
    return !!(this._sourceSnapshot && this._sourceDraft) &&
      !this._sourceValueEqual(key, this._sourceDraft[key], this._sourceSnapshot[key]);
  }

  _sourceDirty(scope = null) {
    // Without a scope: any unsaved edit in either form.
    const keys = scope ? this._scopeKeys(scope) : Object.keys(this._sourceDraft || {});
    return !!(this._sourceSnapshot && this._sourceDraft) &&
      keys.some((key) => this._sourceEdited(key));
  }

  _sourcePayload(scope = "pumpsteer") {
    // Normalize free-form edits; the backend keeps the authoritative checks.
    const values = this._pick(this._sourceDraft, this._scopeKeys(scope));
    for (const [key, value] of Object.entries(values)) {
      if (typeof value !== "string") continue;
      if (this._numericSourceKey(key)) {
        const n = this._parseSourceNumber(value);
        values[key] = Number.isFinite(n) ? n : value.trim();
      } else if (this._sourceKind(key)) {
        values[key] = value.trim();
      }
    }
    return values;
  }

  _sourceClientErrors(scope = null) {
    const errors = this._allSourceClientErrors();
    if (!scope) return errors;
    return Object.fromEntries(Object.entries(errors).filter(([key]) => this._sourceScope(key) === scope));
  }

  _allSourceClientErrors() {
    // Mirrors the backend's format and range rules so obvious mistakes are
    // shown at the field before anything is sent. Existence, domain and
    // unit checks stay in the backend.
    const errors = {};
    const draft = this._sourceDraft || {};
    for (const [key, value] of Object.entries(draft)) {
      if (this._sourceKind(key)) {
        const id = String(value ?? "").trim();
        if (!id) {
          if (this._sourceRequired(key)) errors[key] = key === "weather_entity" ? "required_for_outdoor_mode" : "required";
        } else if (!ENTITY_ID_RE.test(id)) {
          errors[key] = "invalid_entity_id";
        }
        continue;
      }
      if (!this._numericSourceKey(key)) continue;
      const n = this._parseSourceNumber(value);
      if ((key.startsWith("indoor_temp_weight") || OUTDOOR_WEIGHT_KEYS.includes(key)) && !(Number.isFinite(n) && n >= 0.1 && n <= 100)) errors[key] = "invalid_weight";
      if (key.endsWith("interval_minutes") && !(Number.isInteger(n) && n >= 1 && n <= 60)) errors[key] = "invalid_interval";
      if (key === "savings_kwh_per_c_hour" && !(Number.isFinite(n) && n >= 0 && n <= 1)) errors[key] = "invalid_savings";
    }
    if (Object.hasOwn(draft, "outdoor_source_mode") && !OUTDOOR_MODES.includes(draft.outdoor_source_mode)) errors.outdoor_source_mode = "invalid_outdoor_mode";
    if (Object.hasOwn(draft, "hot_water_control_mode") && !HW_CONTROL_MODES.includes(draft.hot_water_control_mode)) errors.hot_water_control_mode = "invalid_control_mode";
    if (String(draft.outdoor_temp_entity_2 ?? "").trim() && !String(draft.real_outdoor_entity ?? "").trim() && !errors.outdoor_temp_entity_2) {
      errors.outdoor_temp_entity_2 = "backup_requires_primary";
    }
    const service = String(draft.modbus_service ?? "").trim();
    if (service) {
      if (!/^[a-z0-9_]+\.[a-z0-9_]+$/i.test(service)) errors.modbus_service = "invalid_service";
      if (!String(draft.modbus_payload_template ?? "").trim()) errors.modbus_payload_template = "required_payload";
    }
    return errors;
  }

  _weightPreview() {
    // Read-only mirror of indoor_temperature.read_indoor_temperature using the
    // unsaved draft and current states. It never reaches the controller; the
    // backend additionally rejects stale readings, which the browser cannot see.
    const draft = this._sourceDraft;
    if (!draft) return null;
    const pairs = [["indoor_temp_entity", "indoor_temp_weight_1"], ["indoor_temp_entity_2", "indoor_temp_weight_2"], ["indoor_temp_entity_3", "indoor_temp_weight_3"]];
    const multiple = pairs.slice(1).some(([entity]) => String(draft[entity] ?? "").trim());
    const seen = new Set();
    const rows = [];
    for (const [entityKey, weightKey] of pairs) {
      const entityId = String(draft[entityKey] ?? "").trim();
      if (!entityId || seen.has(entityId)) continue;
      seen.add(entityId);
      const weight = multiple ? this._parseSourceNumber(draft[weightKey]) : 1;
      const st = this._hass?.states?.[entityId];
      let temp = st && !["unknown", "unavailable", ""].includes(st.state) ? Number(st.state) : NaN;
      const unit = st?.attributes?.unit_of_measurement;
      if (multiple && Number.isFinite(temp)) {
        if (unit === "°F") temp = (temp - 32) * 5 / 9;
        else if (unit === "K") temp -= 273.15;
        else if (unit != null && unit !== "°C") temp = NaN;
      }
      const weightOk = Number.isFinite(weight) && weight > 0;
      rows.push({ entityId, name: st?.attributes?.friendly_name || entityId, weight, weightOk, temp: Number.isFinite(temp) ? temp : null });
    }
    const active = rows.filter((row) => row.weightOk && row.temp !== null);
    const total = active.reduce((sum, row) => sum + row.weight, 0);
    for (const row of rows) row.share = row.weightOk && row.temp !== null && total > 0 ? row.weight / total : null;
    const temperature = total > 0 ? active.reduce((sum, row) => sum + row.weight * row.temp, 0) / total : null;
    return { multiple, rows, temperature };
  }

  _weightPreviewHtml() {
    const t = this._t.weight;
    const preview = this._weightPreview();
    if (!preview || !preview.rows.length) return "";
    const pct = (share) => `${this._fmt(share * 100, 0)} %`;
    const rows = preview.rows.map((row) => {
      const status = row.share !== null ? pct(row.share) : row.weightOk ? t.excluded : t.invalidWeight;
      const weight = preview.multiple ? (Number.isFinite(row.weight) ? this._fmt(row.weight, row.weight % 1 ? 2 : 0) : "—") : "—";
      return `<div class="wp-row${row.share === null ? " off" : ""}">
        <span class="wp-name">${esc(row.name)}<small>${esc(row.entityId)}</small></span>
        <span><small>${esc(t.weight)}</small>${esc(weight)}</span>
        <span><small>${esc(t.share)}</small>${esc(status)}</span>
        <span><small>${esc(t.value)}</small>${row.temp !== null ? `${this._fmt(row.temp, 1)} °C` : "—"}</span>
      </div>`;
    }).join("");
    return `<h4>${esc(t.title)}</h4>
      <p class="small muted">${esc(t.explain)}</p>
      <p class="small muted">${esc(t.redistribute)}</p>
      ${preview.multiple ? "" : `<p class="small">${esc(t.single)}</p>`}
      <div class="wp-table">${rows}</div>
      <p class="wp-result">${preview.temperature !== null ? `${esc(t.calculated)}: <strong>${this._fmt(preview.temperature, 1)} °C</strong>` : esc(t.none)}</p>
      <p class="small muted">${esc(t.note)}</p>`;
  }

  _outdoorMode() {
    const mode = this._sourceDraft?.outdoor_source_mode;
    return OUTDOOR_MODES.includes(mode) ? mode : "sensor";
  }

  _sourceRequired(key) {
    // Mirrors sensor_config.validate_sensor_fields for the outdoor source mode.
    const mode = this._outdoorMode();
    if (key === "real_outdoor_entity") return mode !== "weather";
    if (key === "weather_entity") return mode !== "sensor";
    return REQUIRED_SOURCES.includes(key);
  }

  _weatherTemperature(entityId) {
    // Browser mirror of outdoor_temperature.read_weather_temperature, without
    // the report-age check (the backend rejects weather older than 2 hours).
    const st = this._hass?.states?.[String(entityId ?? "").trim()];
    if (!st || ["unknown", "unavailable", ""].includes(st.state) || st.attributes?.restored) return null;
    let temp = Number(st.attributes?.temperature);
    if (st.attributes?.temperature == null || !Number.isFinite(temp)) return null;
    const unit = st.attributes?.temperature_unit;
    if (unit === "°F" || unit === "F") temp = (temp - 32) * 5 / 9;
    else if (unit != null && !["", "°C", "C"].includes(unit)) return null;
    return temp >= -50 && temp <= 50 ? temp : null;
  }

  _ownOutdoorReading() {
    // Primary first, then backup, like the primary/backup failover.
    const draft = this._sourceDraft || {};
    for (const key of ["real_outdoor_entity", "outdoor_temp_entity_2"]) {
      const entityId = String(draft[key] ?? "").trim();
      if (!entityId) continue;
      const st = this._hass?.states?.[entityId];
      const unit = st?.attributes?.unit_of_measurement;
      const temp = st && !["unknown", "unavailable", ""].includes(st.state) && !st.attributes?.restored && (unit == null || unit === "°C") ? Number(st.state) : NaN;
      if (Number.isFinite(temp)) return { entityId, name: st.attributes?.friendly_name || entityId, temp };
    }
    const entityId = String(draft.real_outdoor_entity ?? "").trim();
    return entityId ? { entityId, name: this._hass?.states?.[entityId]?.attributes?.friendly_name || entityId, temp: null } : null;
  }

  _outdoorPreview() {
    // Read-only mirror of outdoor_temperature.combine_outdoor_temperature for
    // the unsaved draft. It never reaches the controller.
    const draft = this._sourceDraft;
    if (!draft) return null;
    const mode = this._outdoorMode();
    const own = this._ownOutdoorReading();
    const weatherId = String(draft.weather_entity ?? "").trim();
    const weatherState = weatherId ? this._hass?.states?.[weatherId] : null;
    const weather = weatherId ? { entityId: weatherId, name: weatherState?.attributes?.friendly_name || weatherId, temp: this._weatherTemperature(weatherId) } : null;
    const ownTemp = own?.temp ?? null;
    const weatherTemp = weather?.temp ?? null;
    let ownShare = null;
    let weatherShare = null;
    let ownWeight = null;
    let weatherWeight = null;
    if (mode === "weather") {
      if (weatherTemp !== null) weatherShare = 1;
      else if (ownTemp !== null) ownShare = 1;
    } else if (mode === "weighted") {
      ownWeight = this._parseSourceNumber(draft.outdoor_sensor_weight);
      weatherWeight = this._parseSourceNumber(draft.outdoor_weather_weight);
      const ownOk = ownTemp !== null && Number.isFinite(ownWeight) && ownWeight > 0;
      const weatherOk = weatherTemp !== null && Number.isFinite(weatherWeight) && weatherWeight > 0;
      if (ownOk && weatherOk) {
        ownShare = ownWeight / (ownWeight + weatherWeight);
        weatherShare = 1 - ownShare;
      } else if (ownOk) ownShare = 1;
      else if (weatherOk) weatherShare = 1;
    } else if (ownTemp !== null) ownShare = 1;
    const parts = [[ownShare, ownTemp], [weatherShare, weatherTemp]].filter(([share]) => share !== null);
    const temperature = parts.length ? parts.reduce((sum, [share, temp]) => sum + share * temp, 0) : null;
    const diff = ownTemp !== null && weatherTemp !== null ? weatherTemp - ownTemp : null;
    return { mode, own, weather, ownShare, weatherShare, ownWeight, weatherWeight, temperature, diff };
  }

  _outdoorPreviewBlock() {
    const html = this._outdoorPreviewHtml();
    return `<div class="weight-preview" data-outdoor-preview aria-live="polite"${html ? "" : " hidden"}>${html}</div>`;
  }

  _outdoorPreviewHtml() {
    const preview = this._outdoorPreview();
    if (!preview || preview.mode === "sensor") return "";
    const t = this._t.outdoor;
    const w = this._t.weight;
    const pct = (share) => `${this._fmt(share * 100, 0)} %`;
    const fmtWeight = (n) => (Number.isFinite(n) ? this._fmt(n, n % 1 ? 2 : 0) : "—");
    const row = (label, source, share, weight, idleText) => {
      const status = share !== null ? pct(share) : source?.temp == null ? w.excluded : idleText;
      return `<div class="wp-row${share === null ? " off" : ""}">
        <span class="wp-name">${esc(label)}<small>${esc(source ? `${source.name} · ${source.entityId}` : this._t.sourceNoEntity)}</small></span>
        <span><small>${esc(w.weight)}</small>${esc(preview.mode === "weighted" ? fmtWeight(weight) : "—")}</span>
        <span><small>${esc(w.share)}</small>${esc(status)}</span>
        <span><small>${esc(w.value)}</small>${source?.temp != null ? `${this._fmt(source.temp, 1)} °C` : "—"}</span>
      </div>`;
    };
    const ownIdle = preview.mode === "weather" ? t.fallback : w.invalidWeight;
    const weatherIdle = w.invalidWeight;
    const diff = preview.diff !== null
      ? `<p class="small"><strong>${esc(t.diff)}:</strong> ${preview.diff > 0 ? "+" : preview.diff < 0 ? "−" : "±"}${this._fmt(Math.abs(preview.diff), 1)} °C</p>
        <p class="small muted">${esc(t.diffNote)}</p>`
      : "";
    return `<h4>${esc(t.title)}</h4>
      <p class="small muted">${esc(t.explain[preview.mode])}</p>
      <p class="small muted">${esc(t.redistribute)}</p>
      ${preview.weather ? "" : `<p class="small source-status warning">⚠ ${esc(t.noWeather)}</p>`}
      ${preview.mode === "weather" && !preview.own ? `<p class="small source-status warning">⚠ ${esc(t.noFallback)}</p>` : ""}
      <div class="wp-table">${row(t.own, preview.own, preview.ownShare, preview.ownWeight, ownIdle)}${row(t.weather, preview.weather, preview.weatherShare, preview.weatherWeight, weatherIdle)}</div>
      <p class="wp-result">${preview.temperature !== null ? `${esc(t.calculated)}: <strong>${this._fmt(preview.temperature, 1)} °C</strong>` : esc(t.none)}</p>
      ${diff}
      <p class="small muted">${esc(t.learning)}</p>
      <p class="small muted">${esc(w.note)}</p>`;
  }

  _outdoorSuggestHtml() {
    // New configuration: a weather entity is chosen but no own outdoor sensor.
    // Nothing changes until the user picks the suggestion and saves.
    const draft = this._sourceDraft;
    if (!draft || this._outdoorMode() !== "sensor" || String(draft.real_outdoor_entity ?? "").trim()) return "";
    const temp = this._weatherTemperature(draft.weather_entity);
    if (temp === null) return "";
    const t = this._t.outdoor;
    return `<div class="outdoor-suggest">
      <p class="small">${esc(t.suggest.replace("{temp}", `${this._fmt(temp, 1)} °C`))}</p>
      <button type="button" class="btn" data-action="outdoor-use-weather" ${this._sourceSaving ? "disabled" : ""}>${esc(t.suggestButton)}</button>
    </div>`;
  }

  _sourceLabel(key) {
    const t = this._t;
    const hw = { hot_water_control_mode: t.hotWater.controlMode, hot_water_temperature_entity: t.hotWater.temperature, hot_water_production_entity: t.hotWater.production, hot_water_hygiene_entity: t.hotWater.hygiene };
    return hw[key] || t.sourceLabels[key] || t.sourceLabelsExtra[key] || key;
  }

  _sourceHealth(key) {
    const result = this._sourceHealthRaw(key);
    // An unsaved edit is not judged while the user is still typing; it is
    // checked on save. Saved values keep their operating status and warnings.
    if (result.state === "invalid" && !this._sourceFieldErrors[key] && this._sourceEdited(key)) {
      return { state: "neutral", text: this._t.sourcePendingCheck };
    }
    return result;
  }

  _sourceHealthRaw(key) {
    const t = this._t;
    const value = this._sourceDraft?.[key];
    const kind = this._sourceKind(key);
    const error = this._sourceFieldErrors[key];
    if (error) return { state: "invalid", text: t.sourceErrors[error] || error };
    if (kind) {
      if (!value) {
        const required = this._sourceRequired(key);
        const text = key === "weather_entity" ? t.sourceErrors.required_for_outdoor_mode : t.sourceErrors.required;
        return { state: required ? "invalid" : "neutral", text: required ? text : t.sourceNoEntity };
      }
      const st = this._hass?.states?.[String(value).trim()];
      if (!st) return { state: "invalid", text: t.sourceNotFound };
      if (!this._isSourceCandidate(key, st)) return { state: "invalid", text: t.sourceErrors.invalid_domain };
      if (["unknown", "unavailable"].includes(st.state)) return { state: "warning", text: t.sourceUnavailable };
      if (kind === "price") {
        const attrs = st.attributes || {};
        const names = key === "price_tomorrow_entity" ? ["raw_tomorrow", "tomorrow"] : ["raw_today", "today"];
        const slots = names.find((name) => Array.isArray(attrs[name]) && attrs[name].length > 0);
        return slots
          ? { state: "valid", text: t.sourcePriceNote }
          : { state: "warning", text: t.sourcePricePending };
      }
      if (kind === "temperature" && !Number.isFinite(Number(st.state))) return { state: "warning", text: t.sourceWarning };
      if (kind === "weather" && this._outdoorMode() !== "sensor") {
        const temp = this._weatherTemperature(st.entity_id);
        return temp === null
          ? { state: "warning", text: t.sourceWarning }
          : { state: "valid", text: `${t.sourceValid}: ${this._fmt(temp, 1)} °C` };
      }
      const unit = st.attributes?.unit_of_measurement || "";
      return { state: "valid", text: `${t.sourceValid}: ${st.state}${unit ? " " + unit : ""}` };
    }
    if (key.endsWith("interval_minutes")) {
      const n = this._parseSourceNumber(value);
      return Number.isInteger(n) && n >= 1 && n <= 60
        ? { state: "valid", text: `${t.sourceValid}: ${n} min` }
        : { state: "invalid", text: t.sourceErrors.invalid_interval };
    }
    if (key === "hot_water_control_mode") {
      return HW_CONTROL_MODES.includes(value)
        ? { state: "valid", text: t.hotWater.controlModes[value] }
        : { state: "invalid", text: t.sourceErrors.invalid_control_mode };
    }
    if (key === "outdoor_source_mode") {
      return OUTDOOR_MODES.includes(value)
        ? { state: "valid", text: t.outdoor.modes[value] }
        : { state: "invalid", text: t.sourceErrors.invalid_outdoor_mode };
    }
    if (key.startsWith("indoor_temp_weight") || OUTDOOR_WEIGHT_KEYS.includes(key)) {
      const n = this._parseSourceNumber(value);
      return Number.isFinite(n) && n >= 0.1 && n <= 100
        ? { state: "valid", text: t.sourceValid }
        : { state: "invalid", text: t.sourceErrors.invalid_weight };
    }
    if (key === "savings_kwh_per_c_hour") {
      const n = this._parseSourceNumber(value);
      return Number.isFinite(n) && n >= 0 && n <= 1
        ? { state: "valid", text: t.sourceValid }
        : { state: "invalid", text: t.sourceErrors.invalid_savings };
    }
    if (key === "modbus_service") {
      if (!value) return { state: "neutral", text: t.sourceNoEntity };
      return /^[a-z0-9_]+\.[a-z0-9_]+$/i.test(String(value))
        ? { state: "warning", text: t.sourceWarning }
        : { state: "invalid", text: t.sourceErrors.invalid_service };
    }
    if (key === "modbus_payload_template") {
      if (!this._sourceDraft?.modbus_service) return { state: "neutral", text: t.sourceNoEntity };
      return String(value || "").trim()
        ? { state: "warning", text: t.sourceWarning }
        : { state: "invalid", text: t.sourceErrors.required_payload };
    }
    if (key === "notification_level") {
      return ["all", "braking_only", "off"].includes(value)
        ? { state: "valid", text: t.sourceValid }
        : { state: "invalid", text: t.sourceErrors.invalid_notification_setting };
    }
    if (key === "notification_cooldown_minutes") {
      return ["0", "30", "60", "120"].includes(String(value))
        ? { state: "valid", text: t.sourceValid }
        : { state: "invalid", text: t.sourceErrors.invalid_notification_setting };
    }
    if (key === "show_panel" || key === "hot_water_enabled" || key === "hot_water_production_change_driven") return { state: "valid", text: t.sourceValid };
    if (!value) return { state: "neutral", text: t.sourceNoEntity };
    return { state: "warning", text: t.sourceWarning };
  }

  _sourceStatus(key) {
    const result = this._sourceHealth(key);
    const prefix = { valid: "✓", warning: "⚠", invalid: "✕", neutral: "—" }[result.state];
    return `<span class="source-status ${result.state}">${prefix} ${esc(result.text)}</span>`;
  }

  _configInput(key) {
    const value = this._sourceDraft?.[key];
    const disabled = this._sourceSaving ? "disabled" : "";
    const kind = this._sourceKind(key);
    const id = `ps-source-${key}`;
    if (kind) {
      // Searchable picker: free text (typing or pasting a full entity_id) with
      // filtered suggestions. A configured entity is shown as-is even when it
      // is missing or unavailable, so it is never cleared or replaced silently.
      const t = this._t;
      const optional = !this._sourceRequired(key);
      const invalid = this._sourceFieldErrors[key] ? ' aria-invalid="true"' : "";
      return `<div class="entity-picker">
        <input id="${id}" class="source-input picker-input" data-source="${key}" data-picker="${key}" type="text" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="ps-list-${key}" value="${esc(value ?? "")}" placeholder="${esc(t.pickerPlaceholder)}" autocomplete="off" autocapitalize="off" spellcheck="false"${invalid} ${disabled}>
        ${optional ? `<button type="button" class="picker-clear" data-action="picker-clear" data-key="${key}" aria-label="${esc(t.pickerClear)}" title="${esc(t.pickerClear)}" ${disabled}>×</button>` : ""}
        <ul id="ps-list-${key}" class="picker-list" role="listbox" aria-label="${esc(t.pickerSuggestions)}" hidden></ul>
      </div>`;
    }
    if (key === "show_panel" || key === "hot_water_enabled" || key === "hot_water_production_change_driven") {
      return `<input id="${id}" type="checkbox" data-source="${key}" ${value ? "checked" : ""} ${disabled}>`;
    }
    const choices = {
      notification_level: [
        ["all", "Alla / All"], ["braking_only", "Bara bromsning / Braking only"], ["off", "Av / Off"],
      ],
      notification_cooldown_minutes: [
        ["0", "Ingen begränsning / No limit"], ["30", "30 min"], ["60", "60 min"], ["120", "120 min"],
      ],
      outdoor_source_mode: OUTDOOR_MODES.map((mode) => [mode, this._t.outdoor.modes[mode]]),
      hot_water_control_mode: HW_CONTROL_MODES.map((mode) => [mode, this._t.hotWater.controlModes[mode]]),
    };
    if (choices[key]) return `<select id="${id}" data-source="${key}" class="source-input" ${disabled}>
      ${choices[key].map(([val, label]) => `<option value="${val}" ${String(value) === val ? "selected" : ""}>${esc(label)}</option>`).join("")}
    </select>`;
    if (key === "modbus_payload_template") {
      return `<textarea id="${id}" class="source-input source-template" data-source="${key}" rows="5" spellcheck="false" ${disabled}>${esc(value ?? "")}</textarea>`;
    }
    // Numbers use a text field so "2,5", an empty field and partial input are
    // never rejected or rewritten by the browser while typing.
    const attributes = this._numericSourceKey(key)
      ? `type="text" inputmode="${key.endsWith("interval_minutes") ? "numeric" : "decimal"}"`
      : 'type="text"';
    const invalid = this._sourceFieldErrors[key] ? ' aria-invalid="true"' : "";
    return `<input id="${id}" class="source-input" data-source="${key}" ${attributes} value="${esc(value ?? "")}" autocomplete="off" spellcheck="false"${invalid} ${disabled}>`;
  }

  _sourceRows() {
    const t = this._t;
    return this._configGroups().map(({ id, fields }) => `<section class="config-group">
      <h3>${esc(t.configSections[id])}</h3>
      ${fields.map((key) => {
        // Outdoor weights only matter in weighted mode; a save error keeps them visible.
        if (OUTDOOR_WEIGHT_KEYS.includes(key) && this._outdoorMode() !== "weighted" && !this._sourceFieldErrors[key]) {
          return key === "outdoor_weather_weight" ? this._outdoorPreviewBlock() : "";
        }
        const label = t.sourceLabels[key] || t.sourceLabelsExtra[key] || key;
        const help = t.sourceHelp[key] || t.sourceHelpExtra[key] || "";
        const error = this._sourceFieldErrors[key];
        return `<div class="source-row">
          <label for="ps-source-${key}"><strong>${esc(label)}</strong></label>
          <p class="small muted">${esc(help)}</p>
          ${this._configInput(key)}
          <div class="small" data-status-field="${key}">${this._sourceStatus(key)}</div>
          ${error ? `<div class="small source-error" role="alert" data-error-field="${key}">${esc(t.sourceErrors[error] || error)}</div>` : ""}
          ${key === "show_panel" && this._sourceDraft?.show_panel === false ? `<p class="small muted">${esc(t.sourceTurnOffWarning)}</p>` : ""}
          ${key === "outdoor_source_mode" ? `<div data-outdoor-suggest>${this._outdoorSuggestHtml()}</div>` : ""}
        </div>${key === "indoor_temp_weight_3" ? `<div class="weight-preview" data-weight-preview aria-live="polite">${this._weightPreviewHtml()}</div>` : ""}${key === "outdoor_weather_weight" ? this._outdoorPreviewBlock() : ""}`;
      }).join("")}
    </section>`).join("");
  }


  _liveControlSignature() {
    return ["notifications", "ohmigo_push", "relay_guard"].map((key) => {
      const entityId = this._ids[key];
      return [
        entityId || "", this._hass?.states?.[entityId]?.state || "",
        this._liveControlPending[key]?.phase || "",
        this._liveControlErrors[key] || "",
        this._liveControlConfirmed[key]?.state || "",
      ].join(":");
    }).join("|");
  }

  _resetLiveControls() {
    // Cancel UI-only timeouts; never send extra commands to physical outputs.
    for (const pending of Object.values(this._liveControlPending)) {
      if (pending.timer !== null) clearTimeout(pending.timer);
    }
    this._liveControlPending = {};
    this._liveControlErrors = {};
    this._liveControlConfirmed = {};
  }

  _completeLiveControl(key, pending, error = null) {
    if (this._liveControlPending[key] !== pending) return;
    if (pending.timer !== null) clearTimeout(pending.timer);
    delete this._liveControlPending[key];
    if (error) {
      this._liveControlErrors[key] = error;
      delete this._liveControlConfirmed[key];
    } else {
      delete this._liveControlErrors[key];
      this._liveControlConfirmed[key] = { entityId: pending.entityId, state: pending.target };
    }
    this._lastSig = null;
    this._scheduleRender();
  }

  _reconcileLiveControls() {
    // Show success only after Home Assistant reports the requested state.
    for (const key of ["notifications", "ohmigo_push", "relay_guard"]) {
      const pending = this._liveControlPending[key];
      if (pending && this._hass?.states?.[pending.entityId]?.state === pending.target) {
        this._completeLiveControl(key, pending);
      }
      const confirmed = this._liveControlConfirmed[key];
      if (confirmed && this._hass?.states?.[confirmed.entityId]?.state !== confirmed.state) {
        delete this._liveControlConfirmed[key];
        this._lastSig = null;
      }
    }
  }

  async _toggleLiveControl(key) {
    if (!this._hass?.user?.is_admin) return;
    if (!["notifications", "ohmigo_push", "relay_guard"].includes(key)) return;
    if (this._liveControlPending[key]) return;
    const entityId = this._ids[key];
    const current = entityId && this._hass?.states?.[entityId]?.state;
    if (current !== "on" && current !== "off") return;
    if (key === "relay_guard" && current === "off" &&
      !window.confirm(this._t.sourceGuardConfirm)) return;
    const target = current === "on" ? "off" : "on";
    const pending = { entityId, target, phase: "sending", timer: null };
    this._liveControlPending[key] = pending;
    delete this._liveControlErrors[key];
    delete this._liveControlConfirmed[key];
    this._lastSig = null;
    this._scheduleRender();
    pending.timer = setTimeout(() => {
      this._reconcileLiveControls();
      if (this._liveControlPending[key] === pending) {
        this._completeLiveControl(key, pending, "timeout");
      }
    }, 12000);
    try {
      await this._hass.callService(
        "switch", target === "on" ? "turn_on" : "turn_off", { entity_id: entityId }
      );
      if (this._liveControlPending[key] !== pending) return;
      this._reconcileLiveControls();
      if (this._liveControlPending[key] !== pending) return;
      pending.phase = "waiting";
      this._lastSig = null;
      this._scheduleRender();
    } catch (err) {
      console.error("PumpSteer: live switch command failed", key, err);
      this._completeLiveControl(key, pending, "failed");
    }
  }

  _liveControls() {
    const t = this._t;
    const keys = ["notifications", "ohmigo_push", "relay_guard"];
    const content = keys.map((key) => {
      const entityId = this._ids[key];
      const st = entityId && this._hass?.states?.[entityId];
      if (!st) return "";
      const on = st.state === "on";
      const available = st.state === "on" || st.state === "off";
      const pending = this._liveControlPending[key];
      const error = this._liveControlErrors[key];
      const confirmed = this._liveControlConfirmed[key];
      const message = error === "failed" ? t.liveFailed
        : error === "timeout" ? t.liveTimedOut
        : pending?.phase === "sending" ? t.liveSending
        : pending?.phase === "waiting" ? t.liveWaiting
        : confirmed ? t.liveConfirmed
        : !available ? t.liveUnavailable : "";
      const status = pending ? "pending" : error ? "error" : confirmed ? "success" : "";
      const label = t.sourceLiveLabels[key] || key;
      return `<div class="live-control-row">
        <span class="live-control-name">${esc(label)}</span>
        <div class="live-control-side">
          <button type="button" class="live-toggle ${on ? "on" : "off"} ${pending ? "pending" : ""}"
                  role="switch" aria-label="${esc(label)}" aria-checked="${on}"
                  aria-busy="${!!pending}" data-action="live-switch" data-key="${key}"
                  ${available && !pending ? "" : "disabled"}>
            <span class="live-toggle-track" aria-hidden="true"><span class="live-toggle-thumb"></span></span>
            <strong>${esc(available ? on ? t.liveOn : t.liveOff : t.liveUnavailable)}</strong>
          </button>
          ${message ? `<span class="live-message ${status}" role="${error ? "alert" : "status"}">${pending ? '<span class="live-spinner" aria-hidden="true"></span>' : ""}${esc(message)}</span>` : ""}
        </div>
      </div>`;
    }).join("");
    return content
      ? `<section class="config-group"><h3>${esc(t.sourceControls)}</h3>
          <p class="small muted">${esc(t.sourceControlsHelp)}</p>${content}</section>`
      : "";
  }

  _updateSourceHealth() {
    // Update only badges when Home Assistant reports new sensor states.
    // Avoid re-rendering an active form while its fields are being edited.
    if (!this._sourceDraft) return;
    for (const key of Object.keys(this._sourceDraft)) {
      const field = this.shadowRoot.querySelector(`[data-status-field="${key}"]`);
      if (!field) continue;
      const html = this._sourceStatus(key);
      if (field.innerHTML !== html) field.innerHTML = html;
    }
    const preview = this.shadowRoot.querySelector("[data-weight-preview]");
    if (preview) {
      const html = this._weightPreviewHtml();
      if (preview.innerHTML !== html) preview.innerHTML = html;
    }
    const outdoor = this.shadowRoot.querySelector("[data-outdoor-preview]");
    if (outdoor) {
      const html = this._outdoorPreviewHtml();
      if (outdoor.innerHTML !== html) outdoor.innerHTML = html;
      outdoor.hidden = !html;
    }
    const suggest = this.shadowRoot.querySelector("[data-outdoor-suggest]");
    if (suggest) {
      const html = this._outdoorSuggestHtml();
      if (suggest.innerHTML !== html) suggest.innerHTML = html;
    }
  }

  _renderSources() {
    const t = this._t;
    // Keep an active text input intact when unrelated Home Assistant states refresh.
    const signature = [
      // The draft is not part of the signature: edits are patched in place and
      // never rebuild the form. Load, save, reset and checkbox changes clear
      // _lastSig to force one rebuild.
      "sources", this._entryIndex, this._narrow, this._sourceLoading,
      this._sourceSaving, this._liveControlSignature(),
    ].join("#");
    if (signature === this._lastSig) {
      this._updateSourceHealth();
      return;
    }
    this._lastSig = signature;
    const dirty = this._sourceDirty("pumpsteer");
    const focus = this._captureFocus();
    const content = this._sourceLoading
      ? `<div class="muted">${t.sourceLoading}</div>`
      : this._sourceDraft
        ? `${this._sourceRows()}
          <p class="small muted">${esc(t.sourceHint)}</p>
          ${this._liveControls()}
          <div class="source-actions">
            <button class="btn" data-action="sources-reset" data-scope="pumpsteer" ${!dirty || this._sourceSaving ? "disabled" : ""}>${esc(t.sourceReset)}</button>
            <button class="btn primary" data-action="sources-save" data-scope="pumpsteer" ${!dirty || this._sourceSaving ? "disabled" : ""}>${esc(t.sourceSave)}</button>
          </div>`
        : `<div class="muted">${esc(this._sourceError || t.sourceFailed)}</div>
          <button class="btn" data-action="sources-reload">${esc(t.sourceLoading)}</button>`;
    this.shadowRoot.innerHTML = `${this._style()}<div class="page">
      ${this._header(null)}
      ${this._navigation()}
      ${this._entryTabs()}
      <section class="card">
        <h2>${esc(t.sources)}</h2>
        <p class="muted">${esc(t.sourceIntro)}</p>
        ${this._sourceMessages("pumpsteer")}
        ${content}
        <p class="small"><a href="/config/integrations">${esc(t.sourceNative)}</a></p>
      </section>
    </div>`;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) {
      menu.hass = this._hass;
      menu.narrow = this._narrow;
    }
    this._restoreFocus(focus);
  }

  _hotWaterEnabledDraft() {
    const entry = this._entries?.[this._entryIndex];
    return this._sourceDraft?.hot_water_enabled ?? entry?.hot_water_enabled ?? false;
  }

  _hotWaterChartsOn() {
    // Charts follow the saved configuration, not an unsaved checkbox.
    return this._entries?.[this._entryIndex]?.hot_water_enabled === true;
  }

  _hotWaterLayoutSignature() {
    // Only changes that alter the form or page structure may rebuild the DOM.
    // Live values (temperature, status, charts) are patched in place.
    return [
      "hot_water", this._entryIndex, this._narrow, this._hass?.language,
      this._hass?.user?.is_admin === true, this._hotWaterChartsOn(),
      !!this._state("dhw_status"), this._hwPlanHours, this._hwHistHours,
    ].join("#");
  }

  _hotWaterSettingsSignature() {
    // Draft edits are patched in place; see _renderSources.
    return [
      "hot_water_settings", this._entryIndex, this._narrow, this._hass?.language,
      this._sourceLoading, this._sourceSaving, JSON.stringify(this._sourceSnapshot),
      this._hotWaterEnabledDraft(),
    ].join("#");
  }

  _captureFocus() {
    if (this._focusAfterRender) {
      const id = this._focusAfterRender;
      this._focusAfterRender = null;
      return { id, start: null, end: null, picker: null };
    }
    const el = this.shadowRoot.activeElement;
    if (!el || !el.id) return null;
    let start = null;
    let end = null;
    try {
      start = typeof el.selectionStart === "number" ? el.selectionStart : null;
      end = typeof el.selectionEnd === "number" ? el.selectionEnd : null;
    } catch (_err) {
      // Checkboxes and selects have no text selection.
    }
    const picker = this._picker && el.dataset?.picker === this._picker.key ? { ...this._picker } : null;
    return { id: el.id, start, end, picker };
  }

  _restoreFocus(focus) {
    if (!focus) return;
    const el = this.shadowRoot.querySelector(`#${focus.id}`);
    if (!el || el.disabled) return;
    try {
      this._restoringFocus = true;
      el.focus({ preventScroll: true });
      if (focus.start !== null && typeof el.setSelectionRange === "function") {
        el.setSelectionRange(focus.start, focus.end ?? focus.start);
      }
    } catch (_err) {
      // Focus restoration is best effort.
    } finally {
      this._restoringFocus = false;
    }
    // A rebuild must not close a suggestion list the user is working in.
    if (focus.picker) {
      this._picker = null;
      this._openPicker(focus.picker.key, focus.picker.query, focus.picker.typed, focus.picker.active);
    }
  }

  _hotWaterStatus() {
    const t = this._t.hotWater;
    const status = this._state("dhw_status");
    if (!status) return `<p class="muted">${esc(t.unknown)}</p>`;
    const attrs = status.attributes || {};
    const block = this._state("dhw_block_requested")?.state === "on";
    const extra = this._state("dhw_extra_requested")?.state === "on";
    // Direct control publishes one ON/OFF request; anything but "off" is ON.
    const direct = attrs.control_mode === "direct_on_off";
    const heating = this._state("dhw_heating_requested")?.state !== "off";
    const safety = this._state("dhw_safety");
    const temperature = num(this._state("dhw_temperature")?.state);
    const remaining = num(this._state("dhw_remaining")?.state);
    const confidence = num(this._state("dhw_confidence")?.state);
    const reason = attrs.reason || "";
    const explanation = t.reasons[reason] || attrs.explanation || reason || t.unknown;
    const next = attrs.next_charge && !Number.isNaN(Date.parse(attrs.next_charge))
      ? this._time(attrs.next_charge) : t.unknown;
    const warnings = safety?.attributes?.warnings || [];
    const stateLabel = t.states[status.state] || t.unknown;
    return `
        <h2>${esc(stateLabel)}</h2>
        <p>${esc(explanation)}</p>
        ${direct
          ? `<p><strong>${esc(heating ? t.heatingOn : t.heatingOff)}</strong></p>
        <p class="small muted">${esc(t.advisoryDirect)}</p>`
          : `<p><strong>${esc(block ? t.blocked : t.allowed)}</strong> · ${esc(extra ? t.extra : t.noExtra)}</p>
        <p class="small muted">${esc(t.advisory)}</p>`}
        <div class="config-group">
          <div>${esc(t.temperature)}: <strong>${temperature === null ? esc(t.unknown) : `${this._fmt(temperature, 1)} °C`}</strong></div>
          <div>${esc(t.next)}: <strong>${esc(next)}</strong></div>
          <div>${esc(t.remaining)}: <strong>${remaining === null ? esc(t.unknown) : `${this._fmt(remaining, 0)} min`}</strong></div>
          <div>${esc(t.confidence)}: <strong>${confidence === null ? esc(t.unknown) : `${this._fmt(confidence, 0)} %`}</strong></div>
          <div>${esc(t.learning)}: <strong>${esc(attrs.learning_status || t.unknown)}</strong></div>
          <div>${esc(t.price)}: <strong>${esc(attrs.price_plan_status || t.unknown)}</strong></div>
          <div>${esc(t.hygiene)}: <strong>${esc(t.hygieneStates[attrs.hygiene_status] || t.unknown)}</strong></div>
          ${safety?.state === "on" ? `<div role="alert">${esc(t.safety)}: ${esc(warnings.join(", ") || reason)}</div>` : ""}
        </div>
        <p class="small muted">${esc(t.simulation)}</p>`;
  }

  _hotWaterLiveParts() {
    const charts = this._hotWaterChartsOn();
    const statusShown = this._hotWaterChartsOn() && !!this._state("dhw_status");
    return {
      status: statusShown ? this._hotWaterStatus() : "",
      plan: charts ? this._hwPlanBody() : "",
      history: charts ? this._hwHistoryBody() : "",
    };
  }

  _updateHotWaterLive() {
    const parts = this._hotWaterLiveParts();
    for (const [key, html] of Object.entries(parts)) {
      if (this._hwLive[key] === html) continue;
      const el = this.shadowRoot.querySelector(`[data-hw-live="${key}"]`);
      if (!el) {
        // The DOM no longer matches the layout: rebuild once, keeping focus.
        this._lastSig = null;
        this._renderHotWater();
        return;
      }
      el.innerHTML = html;
      this._hwLive[key] = html;
    }
    this._updateSourceHealth();
  }

  _hotWaterModeNote() {
    // The warning is text with a symbol, never colour alone.
    const t = this._t.hotWater;
    const mode = this._sourceDraft?.hot_water_control_mode;
    const note = { block_and_extra: t.controlModeWarning, direct_on_off: t.controlModeDirect }[mode];
    return note ? `<p class="small source-status warning" role="note" data-hw-mode-note>⚠ ${esc(note)}</p>` : "";
  }

  _hotWaterSafetyNotice() {
    // Static safety information. It adds no confirmation, setting or stored
    // state, and it uses text plus a symbol, never colour alone.
    const t = this._t.hotWater;
    return `<section class="card safety-note" role="note" aria-labelledby="hw-safety-title" data-hw-safety>
      <h2 id="hw-safety-title"><span aria-hidden="true">⚠</span> ${esc(t.safetyTitle)}</h2>
      <p class="small">${esc(t.safetyIntro)}</p>
      <ul class="small">${t.safetyPoints.map((point) => `<li>${esc(point)}</li>`).join("")}</ul>
    </section>`;
  }

  _renderHotWater() {
    const t = this._t.hotWater;
    const charts = this._hotWaterChartsOn();
    if (charts) {
      this._loadHotWaterPlan();
      this._loadHotWaterHistory();
    }
    const signature = this._hotWaterLayoutSignature();
    if (signature === this._lastSig) {
      this._updateHotWaterLive();
      return;
    }
    this._lastSig = signature;
    // The WaterSteer tab shows status and charts for the saved configuration;
    // the settings form lives under Settings → WaterSteer.
    const enabled = charts;
    const status = this._state("dhw_status");
    const admin = this._hass?.user?.is_admin;
    const live = this._hotWaterLiveParts();
    this._hwLive = { ...live };
    const statusCard = enabled && status
      ? `<section class="card" data-hw-live="status" aria-live="polite">${live.status}</section>`
      : enabled ? `<section class="card muted">${esc(t.unknown)}</section>` : "";
    const rangeButtons = (kind, values, current) => values.map((h) =>
      `<button type="button" id="hw-${kind}-range-${h}" class="seg-btn ${h === current ? "on" : ""}" data-action="hw-${kind}-range" data-value="${h}" aria-pressed="${h === current}">${h} h</button>`
    ).join("");
    const chartCards = charts ? `
      <section class="card">
        <div class="row-head">
          <div><h2>${esc(t.planTitle)}</h2><div class="small muted">${esc(t.planSub)}</div></div>
          <div class="segs" role="group" aria-label="${esc(t.planTitle)}">${rangeButtons("plan", [6, 12, 24], this._hwPlanHours)}</div>
        </div>
        <div data-hw-live="plan">${live.plan}</div>
      </section>
      <section class="card">
        <div class="row-head">
          <div><h2>${esc(t.historyTitle)}</h2><div class="small muted">${esc(t.historySub)}</div></div>
          <div class="segs" role="group" aria-label="${esc(t.historyTitle)}">${rangeButtons("hist", [12, 24, 48], this._hwHistHours)}</div>
        </div>
        <div data-hw-live="history">${live.history}</div>
      </section>` : "";
    const settingsButton = admin
      ? `<button class="btn" id="hw-open-settings" data-action="view" data-value="hot_water_settings">${esc(t.settingsOpen)}</button>`
      : "";
    const settingsCard = !enabled
      ? `<section class="card"><h2>${esc(t.title)}</h2><p class="muted">${esc(t.settingsOff)}</p>${settingsButton}</section>`
      : settingsButton ? `<section class="card">${settingsButton}</section>` : "";
    const focus = this._captureFocus();
    this.shadowRoot.innerHTML = `${this._style()}<div class="page">
      ${this._header(null)}${this._navigation()}${this._entryTabs()}
      ${statusCard}${chartCards}${settingsCard}
      ${this._hotWaterSafetyNotice()}
    </div>`;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) { menu.hass = this._hass; menu.narrow = this._narrow; }
    this._restoreFocus(focus);
  }

  _renderHotWaterSettings() {
    const t = this._t.hotWater;
    const signature = this._hotWaterSettingsSignature();
    if (signature === this._lastSig) {
      this._updateSourceHealth();
      return;
    }
    this._lastSig = signature;
    const enabled = this._hotWaterEnabledDraft();
    const dirty = this._sourceDirty("hot_water");
    const fields = enabled ? [
      ["hot_water_control_mode", t.controlMode, t.controlModeHelp],
      ["hot_water_temperature_entity", t.temperature, t.temperatureHelp],
      ["hot_water_production_entity", t.production, t.productionHelp],
      ["hot_water_production_change_driven", t.productionChangeDriven, t.productionChangeDrivenHelp],
      ["hot_water_hygiene_entity", t.hygiene, t.hygieneHelp],
    ] : [];
    const config = `<section class="card">
      <h2>${esc(t.title)}</h2>
      <p class="muted">${esc(t.intro)}</p>
      ${this._sourceLoading ? `<p>${esc(this._t.sourceLoading)}</p>` : !this._sourceDraft
        ? `<div class="muted">${esc(this._sourceError || this._t.sourceFailed)}</div>
          <button class="btn" data-action="sources-reload">${esc(this._t.sourceLoading)}</button>` : `
        <div class="source-row"><label for="ps-source-hot_water_enabled"><strong>${esc(t.enabled)}</strong></label>
          ${this._configInput("hot_water_enabled")}</div>
        ${fields.map(([key, label, help]) => `<div class="source-row">
          <label for="ps-source-${key}"><strong>${esc(label)}</strong></label>
          <p class="small muted">${esc(help)}</p>${this._configInput(key)}
          <div class="small" data-status-field="${key}">${this._sourceStatus(key)}</div>
          ${this._sourceFieldErrors[key] ? `<div class="small source-error" role="alert" data-error-field="${key}">${esc(this._t.sourceErrors[this._sourceFieldErrors[key]] || this._sourceFieldErrors[key])}</div>` : ""}
          ${key === "hot_water_control_mode" ? this._hotWaterModeNote() : ""}
        </div>`).join("")}
        ${enabled ? `<p class="small muted" data-hw-nosensor ${String(this._sourceDraft.hot_water_temperature_entity ?? "").trim() ? "hidden" : ""}>${esc(t.noSensor)}</p>` : ""}
        ${this._sourceMessages("hot_water")}
        <div class="source-actions">
          <button class="btn" id="hw-sources-reset" data-action="sources-reset" data-scope="hot_water" ${!dirty || this._sourceSaving ? "disabled" : ""}>${esc(this._t.sourceReset)}</button>
          <button class="btn primary" id="hw-sources-save" data-action="sources-save" data-scope="hot_water" ${!dirty || this._sourceSaving ? "disabled" : ""}>${esc(this._t.sourceSave)}</button>
        </div>`}
    </section>`;
    const focus = this._captureFocus();
    this.shadowRoot.innerHTML = `${this._style()}<div class="page">
      ${this._header(null)}${this._navigation()}${this._entryTabs()}
      ${this._hotWaterSafetyNotice()}
      ${config}
    </div>`;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) { menu.hass = this._hass; menu.narrow = this._narrow; }
    this._restoreFocus(focus);
  }

  // ── Hot water charts (read-only) ─────────────────────────────────────────

  async _loadHotWaterPlan() {
    const entryId = this._entries?.[this._entryIndex]?.entry_id;
    if (!entryId || this._hwPlanLoading || typeof this._hass?.callWS !== "function") return;
    // Refetch when the coordinator publishes a new decision, at most once a minute.
    const trigger = this._state("dhw_block_requested")?.last_updated ||
      this._state("dhw_status")?.last_updated || "";
    const now = Date.now();
    const age = now - this._hwPlanFetchedAt;
    if (this._hwPlanEntry === entryId &&
      (age < 60000 || (this._hwPlanTrigger === trigger && age < 5 * 60000))) return;
    this._hwPlanLoading = true;
    this._hwPlanFetchedAt = now;
    try {
      const result = await this._hass.callWS({ type: "pumpsteer/hot_water/plan", entry_id: entryId });
      if (this._entries?.[this._entryIndex]?.entry_id !== entryId) return;
      this._hwPlan = result;
      this._hwPlanError = false;
    } catch (err) {
      console.error("PumpSteer: hot water plan failed", err);
      if (this._entries?.[this._entryIndex]?.entry_id === entryId) this._hwPlanError = true;
    } finally {
      this._hwPlanLoading = false;
      if (this._entries?.[this._entryIndex]?.entry_id === entryId) {
        this._hwPlanEntry = entryId;
        this._hwPlanTrigger = trigger;
        this._hwPlanSeq += 1;
        this._scheduleRender();
      }
    }
  }

  _hwHistoryEntities() {
    const sources = this._hwPlan?.sources || {};
    return {
      temperature: sources.temperature || null,
      production: sources.production || null,
      hygiene: sources.hygiene || null,
      price: sources.price || null,
      block: this._ids.dhw_block_requested || null,
      extra: this._ids.dhw_extra_requested || null,
      confidence: this._ids.dhw_confidence || null,
    };
  }

  async _loadHotWaterHistory() {
    const entryId = this._entries?.[this._entryIndex]?.entry_id;
    if (!entryId || !this._hwPlan?.sources) return;
    if (typeof this._hass?.callWS !== "function") return;
    const ids = this._hwHistoryEntities();
    const list = [...new Set(Object.values(ids).filter(Boolean))];
    if (!list.length) return;
    const hours = this._hwHistHours;
    const key = `${entryId}|${list.join(",")}|${hours}`;
    const t1 = Date.now();
    // Bounded refresh: reuse cached history for five minutes, never start the
    // same request twice, and let a new key (sources, range, entry) supersede
    // a running request whose late answer is then discarded.
    if (this._hwHistKey === key && t1 - this._hwHistFetchedAt < HW_HISTORY_REFRESH_MS) return;
    if (this._hwHistLoading && this._hwHistPendingKey === key) return;
    const request = ++this._hwHistRequest;
    this._hwHistLoading = true;
    this._hwHistPendingKey = key;
    const t0 = t1 - hours * 3600000;
    let rows = {};
    let error = false;
    try {
      // Lightweight request: states only, no attributes.
      const res = await this._hass.callWS({
        type: "history/history_during_period",
        start_time: new Date(t0).toISOString(),
        end_time: new Date(t1).toISOString(),
        entity_ids: list,
        minimal_response: true,
        no_attributes: true,
        significant_changes_only: false,
      });
      for (const id of list) {
        rows[id] = (res?.[id] || [])
          .map((r) => {
            const ts = r.lu ?? r.lc ?? r.last_updated ?? r.last_changed;
            const at = typeof ts === "number" ? ts * 1000 : Date.parse(ts);
            return { t: Math.max(at, t0), s: r.s ?? r.state };
          })
          .filter((r) => Number.isFinite(r.t))
          .sort((a, b) => a.t - b.t);
      }
    } catch (err) {
      console.error("PumpSteer: hot water history failed", err);
      rows = {};
      error = true;
    }
    if (request !== this._hwHistRequest) return;
    this._hwHistLoading = false;
    this._hwHistPendingKey = null;
    if (this._entries?.[this._entryIndex]?.entry_id !== entryId) return;
    this._hwHist = { t0, t1, ids, rows, error };
    this._hwHistKey = key;
    this._hwHistFetchedAt = t1;
    this._hwHistSeq += 1;
    this._scheduleRender();
  }

  _hwZone() {
    // Follow Home Assistant's profile: "server" uses the instance time zone.
    const locale = this._hass?.locale;
    return locale?.time_zone === "server" && this._hass?.config?.time_zone
      ? this._hass.config.time_zone : undefined;
  }

  _hwFormatter(options) {
    const zone = this._hwZone();
    const key = `${this._lang}|${zone || ""}|${JSON.stringify(options)}`;
    this._hwFormatters = this._hwFormatters || new Map();
    if (!this._hwFormatters.has(key)) {
      let fmt;
      try {
        fmt = new Intl.DateTimeFormat(this._lang, { ...options, timeZone: zone });
      } catch (_err) {
        fmt = new Intl.DateTimeFormat(this._lang, options);
      }
      this._hwFormatters.set(key, fmt);
    }
    return this._hwFormatters.get(key);
  }

  _hwClock(ms) {
    const h12 = this._hass?.locale?.time_format === "12";
    return this._hwFormatter({ hour: "2-digit", minute: "2-digit", hourCycle: h12 ? "h12" : "h23" }).format(new Date(ms));
  }

  _hwTicks(t0, t1) {
    const hours = (t1 - t0) / 3600000;
    const step = hours <= 7 ? 1 : hours <= 14 ? 2 : hours <= 26 ? 3 : 6;
    const fmt = this._hwFormatter({ hour: "2-digit", minute: "2-digit", weekday: "short", hourCycle: "h23" });
    const out = [];
    const quarter = 15 * 60000;
    for (let at = Math.ceil(t0 / quarter) * quarter; at < t1; at += quarter) {
      const parts = Object.fromEntries(fmt.formatToParts(new Date(at)).map((p) => [p.type, p.value]));
      const hour = Number(parts.hour) % 24;
      if (parts.minute !== "00" || hour % step !== 0) continue;
      out.push({ left: ((at - t0) / (t1 - t0)) * 100, label: String(hour).padStart(2, "0"), day: hour === 0 ? parts.weekday : "" });
    }
    return out;
  }

  _hwValueAt(points, at) {
    // Last recorded value at or before `at`; null when unknown.
    let lo = 0;
    let hi = points.length - 1;
    if (hi < 0 || points[0][0] > at) return null;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (points[mid][0] <= at) lo = mid;
      else hi = mid - 1;
    }
    return points[lo][1];
  }

  _hwIntervals(points, t1, test) {
    // Contiguous periods where `test(value)` holds, using step semantics.
    const out = [];
    let start = null;
    points.forEach(([at, value]) => {
      const on = value !== null && test(value);
      if (on && start === null) start = at;
      if (!on && start !== null) {
        out.push([start, at]);
        start = null;
      }
    });
    if (start !== null) out.push([start, t1]);
    return out;
  }

  _hwThin(points, max = 600) {
    // Bucket min/max thinning; gaps and their edges are always kept.
    if (points.length <= max) return points;
    const buckets = Math.floor(max / 3);
    const t0 = points[0][0];
    const span = Math.max(1, points[points.length - 1][0] - t0);
    const keep = new Set([0, points.length - 1]);
    const best = new Map();
    points.forEach(([at, value], i) => {
      if (value === null || points[i - 1]?.[1] === null) {
        keep.add(i);
        if (i > 0) keep.add(i - 1);
        return;
      }
      const b = Math.min(buckets - 1, Math.floor(((at - t0) / span) * buckets));
      const slot = best.get(b) || { first: i, min: i, max: i };
      if (value < points[slot.min][1]) slot.min = i;
      if (value > points[slot.max][1]) slot.max = i;
      best.set(b, slot);
    });
    for (const slot of best.values()) {
      keep.add(slot.first);
      keep.add(slot.min);
      keep.add(slot.max);
    }
    return [...keep].sort((a, b) => a - b).map((i) => points[i]);
  }

  _hwStepPath(points, X, Y, tEnd) {
    let d = "";
    let open = false;
    for (const [at, value] of points) {
      if (value === null) {
        if (open) d += ` H${X(at)}`;
        open = false;
        continue;
      }
      d += open ? ` H${X(at)} V${Y(value)}` : ` M${X(at)} ${Y(value)}`;
      open = true;
    }
    if (open) d += ` H${X(tEnd)}`;
    return d.trim();
  }

  _hwBand(t0, t1, start, end, cls, title = "", extra = "") {
    const a = Math.max(t0, start);
    const b = Math.min(t1, end);
    if (b <= a) return "";
    const left = ((a - t0) / (t1 - t0)) * 100;
    const width = ((b - a) / (t1 - t0)) * 100;
    return `<div class="hw-band ${cls}" style="left:${left.toFixed(3)}%;width:${width.toFixed(3)}%"${title ? ` title="${esc(title)}"` : ""}>${extra}</div>`;
  }

  _hwChart(name, { t0, t1, lanes, overlays = "", nowAt = null, label = "" }) {
    const t = this._t.hotWater;
    const X = (at) => (((at - t0) / (t1 - t0)) * 1000).toFixed(1);
    const laneHtml = lanes.map((lane) => {
      const Y = (v) => (100 - ((v - lane.lo) / (lane.hi - lane.lo || 1)) * 100).toFixed(2);
      const grid = (lane.grid || []).map((g) =>
        `<div class="gl hw-gl ${g.cls || ""}" style="top:${Y(g.v)}%"><span>${esc(g.label)}</span>${g.name ? `<em>${esc(g.name)}</em>` : ""}</div>`
      ).join("");
      const svg = lane.svg ? lane.svg(X, Y) : "";
      return `<div class="hw-lane ${lane.cls || ""}" style="height:${lane.height}px">
        <div class="hw-lane-title">${esc(lane.title)}</div>
        ${lane.bands || ""}${grid}
        ${svg ? `<svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">${svg}</svg>` : ""}
        ${lane.empty ? `<div class="hw-lane-empty small muted">${esc(lane.empty)}</div>` : ""}
      </div>`;
    }).join("");
    const now = nowAt !== null && nowAt >= t0 && nowAt <= t1
      ? `<div class="hw-now" style="left:${(((nowAt - t0) / (t1 - t0)) * 100).toFixed(3)}%"><span>${esc(t.now)} ${esc(this._hwClock(nowAt))}</span></div>` : "";
    const ticks = this._hwTicks(t0, t1)
      .map((k) => `<span style="left:${k.left.toFixed(2)}%">${k.day ? `<b>${esc(k.day)}</b> ` : ""}${k.label}</span>`).join("");
    return `<div class="hw-chart" data-hw-chart="${name}" tabindex="0" role="img" aria-label="${esc(label)}">
      <div class="hw-plot">${overlays}${laneHtml}${now}</div>
      <div class="ticks hw-ticks">${ticks}</div>
      <div class="hw-cursor" hidden></div>
      <div class="readout" hidden></div>
    </div>`;
  }

  _hwPriceLane(slots, t0, t1, unit, highlight = null) {
    const t = this._t.hotWater;
    const values = slots.map((s) => s.v);
    const hi = Math.max(...values, 0);
    const lo = Math.min(...values, 0);
    const sorted = [...values].sort((a, b) => a - b);
    const q1 = sorted[Math.floor((sorted.length - 1) / 3)];
    const q2 = sorted[Math.floor(((sorted.length - 1) * 2) / 3)];
    const grid = [{ v: hi, label: this._fmt(hi, 2) }];
    if (lo < 0 && -lo > (hi - lo) * 0.15) grid.push({ v: 0, label: "0", cls: "zero" });
    grid.push({ v: lo, label: this._fmt(lo, 2) });
    return {
      title: `${t.priceLane}${unit ? ` (${unit})` : ""}`,
      height: 80,
      lo,
      hi: hi === lo ? hi + 1 : hi,
      grid,
      svg: (X, Y) => slots.map((s) => {
        const x0 = Number(X(Math.max(t0, s.s)));
        const x1 = Number(X(Math.min(t1, s.e)));
        const y0 = Number(Y(Math.max(0, lo)));
        const y = Number(Y(s.v));
        const color = s.v <= q1 ? CAT_COLOR.cheap : s.v >= q2 && q2 > q1 ? CAT_COLOR.expensive : CAT_COLOR.normal;
        const strong = highlight && s.s < highlight[1] && s.e > highlight[0];
        return `<rect class="hw-price" x="${(x0 + 0.6).toFixed(1)}" y="${Math.min(y, y0).toFixed(2)}" width="${Math.max(0.4, x1 - x0 - 1.2).toFixed(1)}" height="${Math.max(0.6, Math.abs(y0 - y)).toFixed(2)}" style="fill:${color}" opacity="${strong ? 1 : 0.7}"></rect>`;
      }).join(""),
    };
  }

  _hwPlanBody() {
    const t = this._t.hotWater;
    const p = this._hwPlan;
    const now = Date.now();
    const minute = Math.floor(now / 60000);
    const memo = [this._hwPlanSeq, this._hwHistSeq, this._hwPlanHours, minute, this._lang, this._hwZone(), t === TEXT.sv.hotWater, this._hwPlanError].join("|");
    if (this._hwPlanMemo?.key === memo) return this._hwPlanMemo.html;
    let html;
    if (!p) {
      html = `<div class="muted">${esc(this._hwPlanError ? t.planError : this._t.loading)}</div>`;
    } else if (p.available === false && p.reason === "disabled") {
      html = `<div class="muted">${esc(t.chartDisabled)}</div>`;
    } else {
      html = this._hwPlanChart(p, minute * 60000);
    }
    this._hwPlanMemo = { key: memo, html };
    return html;
  }

  _hwPlanChart(p, now) {
    const t = this._t.hotWater;
    const hours = this._hwPlanHours;
    const t0 = now - (hours * 3600000) / 8;
    const t1 = now + hours * 3600000;
    const ms = (v) => (v ? Date.parse(v) : NaN);
    const th = p.thresholds || {};
    const unit = p.price_unit || "";
    const slots = (p.prices || [])
      .map((s) => ({ s: ms(s.start), e: ms(s.end), v: num(s.price) }))
      .filter((s) => Number.isFinite(s.s) && Number.isFinite(s.e) && s.e > s.s && s.v !== null && s.e > t0 && s.s < t1)
      .sort((a, b) => a.s - b.s);
    const available = p.available === true;
    const plan = available ? p.plan || {} : {};
    const forecastSteps = (steps) => (steps || [])
      .map((s) => ({ s: ms(s.start), e: ms(s.end), v: num(s.temperature), heating: s.heating === true }))
      .filter((s) => Number.isFinite(s.s) && Number.isFinite(s.e) && s.v !== null);
    const forecast = available && p.forecast ? forecastSteps(p.forecast.optimized) : [];
    const baseline = available && p.forecast ? forecastSteps(p.forecast.normal) : [];
    const temperature = available ? num(p.temperature) : null;
    const windowStart = ms(plan.next_charge);
    const windowEnd = ms(plan.charge_end);
    const hasWindow = Number.isFinite(windowStart) && Number.isFinite(windowEnd) && windowEnd > windowStart;
    const holdEnd = available && p.advisory?.block ? ms(p.advisory.hold_until) : NaN;
    const hasHold = Number.isFinite(holdEnd) && holdEnd > now;

    // Measured tank temperature before now, from the history request.
    const hist = this._hwHist;
    const measuredId = hist?.ids?.temperature;
    const measured = measuredId && hist.rows[measuredId]
      ? hist.rows[measuredId].map((r) => [r.t, num(r.s)]).filter(([at]) => at <= now) : [];

    const temps = [
      ...forecast.map((s) => s.v),
      ...measured.filter(([at, v]) => at >= t0 && v !== null).map(([, v]) => v),
      temperature,
      th.absolute_minimum, th.precharge_target,
    ].filter((v) => num(v) !== null);
    const lo = Math.floor(Math.min(...temps) - 3);
    const hi = Math.ceil(Math.max(...temps) + 3);
    const thresholdLines = [
      ["absolute_minimum", t.thAbsolute, "th-abs"],
      ["comfort_minimum", t.thComfort, "th-comfort"],
      ["normal_target", t.thNormal, "th-normal"],
      ["precharge_target", t.thPrecharge, "th-precharge"],
    ].filter(([key]) => num(th[key]) !== null)
      .map(([key, name, cls]) => ({ v: num(th[key]), label: `${this._fmt(th[key], 0)}°`, name, cls: `hw-th ${cls}` }));

    const heatingStrip = forecast.filter((s) => s.heating)
      .map((s) => this._hwBand(t0, t1, s.s, s.e, "hw-heat-step", t.predictedHeating)).join("");
    const tempLane = {
      title: `${t.tankLane} (°C)`,
      height: 190,
      lo,
      hi,
      grid: thresholdLines,
      bands: heatingStrip ? `<div class="hw-strip">${heatingStrip}</div>` : "",
      svg: (X, Y) => {
        let out = "";
        const past = measured.length ? this._hwStepPath(this._hwThin(measured), X, Y, now) : "";
        if (past) out += `<path data-series="measured" d="${past}" class="hw-line measured" vector-effect="non-scaling-stroke"></path>`;
        if (baseline.length && temperature !== null) {
          const d = `M${X(now)} ${Y(temperature)} ` + baseline.map((s) => `L${X(s.e)} ${Y(s.v)}`).join(" ");
          out += `<path data-series="baseline" d="${d}" class="hw-line baseline" vector-effect="non-scaling-stroke"></path>`;
        }
        if (forecast.length && temperature !== null) {
          const d = `M${X(now)} ${Y(temperature)} ` + forecast.map((s) => `L${X(s.e)} ${Y(s.v)}`).join(" ");
          out += `<path data-series="forecast" d="${d}" class="hw-line forecast" vector-effect="non-scaling-stroke"></path>`;
        }
        return out;
      },
    };
    const marker = temperature !== null
      ? `<div class="hw-marker" style="left:${(((now - t0) / (t1 - t0)) * 100).toFixed(3)}%;top:${(100 - ((temperature - lo) / (hi - lo)) * 100).toFixed(2)}%" title="${esc(t.measuredNow)}"><span>${this._fmt(temperature, 1)}°</span></div>`
      : "";
    tempLane.bands += marker;
    const lanes = [];
    if (slots.length) lanes.push(this._hwPriceLane(slots, t0, t1, unit, hasWindow ? [windowStart, windowEnd] : null));
    else lanes.push({ title: t.priceLane, height: 44, lo: 0, hi: 1, empty: t.noPrices });
    lanes.push(tempLane);

    let overlays = "";
    if (hasHold) {
      overlays += this._hwBand(t0, t1, now, holdEnd, "hw-hold", `${t.holdRequested} → ${this._hwClock(holdEnd)}`,
        `<span>${esc(t.holdShort)}</span>`);
    }
    if (hasWindow) {
      overlays += this._hwBand(t0, t1, windowStart, windowEnd, "hw-window",
        `${t.plannedHeating} ${this._hwClock(windowStart)}–${this._hwClock(windowEnd)}`,
        `<span>${esc(t.plannedShort)}</span>`);
    }

    // Summary and explanations.
    const lastPrice = slots.length ? Math.max(...slots.map((s) => s.e)) : null;
    const notes = [];
    if (!available) {
      notes.push(p.reason === "fallback"
        ? `${t.planFallback} (${t.reasons[p.fallback_reason] || p.fallback_reason || ""})`
        : t.planWaiting);
    } else if (!forecast.length) {
      const reason = p.forecast_reason;
      if (reason === "insufficient_confidence") {
        notes.push(t.forecastLearning
          .replace("{min}", this._fmt(p.min_confidence, 0))
          .replace("{now}", this._fmt(p.confidence, 0)));
      } else {
        notes.push(t.forecastReasons[reason] || t.forecastReasons.model_not_learned);
      }
    }
    if (!slots.length) notes.push(t.noPrices);
    else if (lastPrice < t1) notes.push(t.priceCoverage.replace("{time}", this._hwClock(lastPrice)));
    if (available && p.stale) notes.push(t.forecastReasons.stale);

    const next = hasWindow ? `${this._hwClock(windowStart)}–${this._hwClock(windowEnd)}` : t.none;
    const request = !available ? t.requestNone
      : p.advisory?.block ? t.requestBlock
      : p.advisory?.extra_hot_water ? t.requestExtra : t.requestNone;
    const summary = `<div class="hist-sum">
      <div>${esc(t.next)} <b>${esc(next)}</b></div>
      <div>${esc(t.currentRequest)} <b>${esc(request)}</b></div>
      <div>${esc(t.confidence)} <b>${available ? `${this._fmt(p.confidence, 0)} %` : "–"}</b></div>
    </div>`;
    const legend = [
      slots.length ? `<span><i style="background:${CAT_COLOR.normal}"></i>${esc(t.priceLane)}${unit ? ` (${esc(unit)})` : ""}</span>` : "",
      measured.length ? `<span><i class="hw-key measured"></i>${esc(t.measured)}</span>` : "",
      temperature !== null ? `<span><i class="hw-key dot"></i>${esc(t.measuredNow)}</span>` : "",
      forecast.length ? `<span><i class="hw-key forecast"></i>${esc(t.forecast)}</span>` : "",
      baseline.length ? `<span><i class="hw-key baseline"></i>${esc(t.baseline)}</span>` : "",
      forecast.some((s) => s.heating) ? `<span><i class="hw-key heat"></i>${esc(t.predictedHeating)}</span>` : "",
      hasWindow ? `<span><i class="hw-key window"></i>${esc(t.plannedHeating)}</span>` : "",
      hasHold ? `<span><i class="hw-key hold"></i>${esc(t.holdRequested)}</span>` : "",
    ].join("");
    const label = `${t.planTitle}. ${t.next} ${next}. ${notes.join(" ")}`;
    const findSlot = (list, at) => list.find((s) => s.s <= at && at < s.e) || null;
    this._hwModels.plan = {
      t0, t1,
      describe: (at) => {
        const price = findSlot(slots, at);
        const step = findSlot(forecast, at);
        const rows = [`<b>${esc(this._hwClock(at))}</b>`];
        rows.push(`<div>${esc(t.priceLane)}: ${price ? `${this._fmt(price.v, 2)} ${esc(unit)}` : esc(t.noValue)}</div>`);
        if (at <= now) {
          const value = this._hwValueAt(measured, at);
          if (value !== null) rows.push(`<div>${esc(t.measured)}: ${this._fmt(value, 1)} °C</div>`);
        } else if (step) {
          rows.push(`<div>${esc(t.forecast)}: ${this._fmt(step.v, 1)} °C${step.heating ? ` · ${esc(t.predictedHeating)}` : ""}</div>`);
        }
        if (hasWindow && windowStart <= at && at < windowEnd) rows.push(`<div>${esc(t.plannedHeating)}</div>`);
        if (hasHold && now <= at && at < holdEnd) rows.push(`<div>${esc(t.holdRequested)}</div>`);
        return rows.join("");
      },
    };
    return `${summary}
      ${notes.length ? `<div class="hw-note small" role="note">${notes.map((n) => `<p>${esc(n)}</p>`).join("")}</div>` : ""}
      ${this._hwChart("plan", { t0, t1, lanes, overlays, nowAt: now, label })}
      <div class="legend compact hw-legend">${legend}</div>
      <p class="small muted">${esc(t.planFootnote)}</p>`;
  }

  _hwHistoryBody() {
    const t = this._t.hotWater;
    const h = this._hwHist;
    const memo = [this._hwHistSeq, this._hwPlanSeq, this._hwHistHours, this._lang, this._hwZone(), t === TEXT.sv.hotWater].join("|");
    if (this._hwHistMemo?.key === memo) return this._hwHistMemo.html;
    let html;
    if (!this._hwPlan) html = `<div class="muted">${esc(this._t.loading)}</div>`;
    else if (!h || this._hwHistKey === null && this._hwHistLoading) html = `<div class="muted">${esc(this._t.loading)}</div>`;
    else if (h.error) html = `<div class="muted" role="alert">${esc(t.historyError)}</div>`;
    else html = this._hwHistoryChart(h);
    this._hwHistMemo = { key: memo, html };
    return html;
  }

  _hwHistoryChart(h) {
    const t = this._t.hotWater;
    const { t0, t1, ids, rows } = h;
    const series = (id, parse) => (id && rows[id] ? rows[id].map((r) => [r.t, parse(r.s)]) : []);
    const numeric = (s) => (["unknown", "unavailable", "", null, undefined].includes(s) ? null : num(s));
    const binary = (s) => (s === "on" ? true : s === "off" ? false : null);
    const th = this._hwPlan?.thresholds || {};
    const threshold = num(this._hwPlan?.production_threshold_w);

    const temp = series(ids.temperature, numeric);
    const prodId = ids.production;
    const prodState = prodId ? this._hass?.states?.[prodId] : null;
    const prodUnit = String(prodState?.attributes?.unit_of_measurement || "").trim().toLowerCase();
    const prodIsPower = prodId?.startsWith("sensor.") && ["w", "kw"].includes(prodUnit);
    const watts = prodIsPower
      ? series(prodId, (s) => { const v = numeric(s); return v === null ? null : v * (prodUnit === "kw" ? 1000 : 1); })
      : [];
    const prodBinary = prodId && !prodIsPower ? series(prodId, binary) : [];
    const active = prodIsPower
      ? (threshold === null ? [] : this._hwIntervals(watts, t1, (w) => w > threshold))
      : this._hwIntervals(prodBinary, t1, (v) => v === true);
    const block = this._hwIntervals(series(ids.block, binary), t1, (v) => v === true);
    const extra = this._hwIntervals(series(ids.extra, binary), t1, (v) => v === true);
    const hygiene = ids.hygiene ? this._hwIntervals(series(ids.hygiene, binary), t1, (v) => v === true) : null;
    const price = series(ids.price, numeric);
    const priceUnit = (ids.price && this._hass?.states?.[ids.price]?.attributes?.unit_of_measurement) || this._hwPlan?.price_unit || "";
    const confidence = series(ids.confidence, numeric).filter(([, v]) => v !== null);

    const lanes = [];
    const tempValues = temp.map(([, v]) => v).filter((v) => v !== null);
    if (tempValues.length) {
      const extra = [th.absolute_minimum, th.comfort_minimum].filter((v) => num(v) !== null);
      const lo = Math.floor(Math.min(...tempValues, ...extra) - 2);
      const hi = Math.ceil(Math.max(...tempValues) + 2);
      lanes.push({
        title: `${t.tankLane} (°C)`, height: 170, lo, hi,
        grid: [
          { v: hi, label: `${hi}°` },
          ...(num(th.comfort_minimum) !== null ? [{ v: th.comfort_minimum, label: `${this._fmt(th.comfort_minimum, 0)}°`, name: t.thComfort, cls: "hw-th th-comfort" }] : []),
          ...(num(th.absolute_minimum) !== null ? [{ v: th.absolute_minimum, label: `${this._fmt(th.absolute_minimum, 0)}°`, name: t.thAbsolute, cls: "hw-th th-abs" }] : []),
          { v: lo, label: `${lo}°` },
        ],
        bands: active.map(([a, b]) => this._hwBand(t0, t1, a, b, "hw-active-soft")).join(""),
        svg: (X, Y) => `<path data-series="tank" d="${this._hwStepPath(this._hwThin(temp), X, Y, t1)}" class="hw-line measured" vector-effect="non-scaling-stroke"></path>`,
      });
    } else {
      lanes.push({ title: `${t.tankLane} (°C)`, height: 44, lo: 0, hi: 1, empty: ids.temperature ? t.noTankHistory : t.noTankSensor });
    }
    if (prodIsPower) {
      const values = watts.map(([, v]) => v).filter((v) => v !== null);
      const kw = values.length && Math.max(...values) >= 1000;
      const scale = kw ? 1000 : 1;
      const shown = watts.map(([at, v]) => [at, v === null ? null : v / scale]);
      const top = values.length ? Math.max(...values, (threshold ?? 0) * 2) / scale : 1;
      lanes.push({
        title: `${t.productionLane} (${kw ? "kW" : "W"})`, height: 90, lo: 0, hi: top * 1.1 || 1,
        grid: [
          { v: top * 1.1 || 1, label: this._fmt(top * 1.1, kw ? 1 : 0) },
          ...(threshold !== null ? [{ v: threshold / scale, label: "", name: `${t.activeThreshold} ${this._fmt(threshold, 0)} W`, cls: "hw-th th-active" }] : []),
          { v: 0, label: "0" },
        ],
        bands: active.map(([a, b]) => this._hwBand(t0, t1, a, b, "hw-active", `${t.productionActive} ${this._hwClock(a)}–${this._hwClock(b)}`)).join(""),
        svg: (X, Y) => values.length ? `<path data-series="power" d="${this._hwStepPath(this._hwThin(shown), X, Y, t1)}" class="hw-line power" vector-effect="non-scaling-stroke"></path>` : "",
        empty: values.length ? "" : t.noProductionHistory,
      });
    } else if (prodId) {
      lanes.push({
        title: t.productionLane, height: 36, lo: 0, hi: 1,
        bands: active.map(([a, b]) => this._hwBand(t0, t1, a, b, "hw-active", `${t.productionActive} ${this._hwClock(a)}–${this._hwClock(b)}`)).join(""),
        empty: prodBinary.length ? "" : t.noProductionHistory,
      });
    }
    const rowBand = (list, cls, name, row, rowsTotal) => `<div class="hw-row" style="top:${(row / rowsTotal) * 100}%;height:${100 / rowsTotal}%">
        <span class="hw-row-name">${esc(name)}</span>
        ${list.map(([a, b]) => this._hwBand(t0, t1, a, b, cls, `${name} ${this._hwClock(a)}–${this._hwClock(b)}`)).join("")}
      </div>`;
    const advisoryRows = [[block, "hw-hold", t.blockHistory], [extra, "hw-extra", t.extraHistory]];
    if (hygiene) advisoryRows.push([hygiene, "hw-hygiene", t.hygieneHistory]);
    lanes.push({
      title: t.advisoryLane, height: 22 * advisoryRows.length + 8, lo: 0, hi: 1, cls: "hw-advisory",
      bands: advisoryRows.map(([list, cls, name], i) => rowBand(list, cls, name, i, advisoryRows.length)).join(""),
    });
    const priceValues = price.map(([, v]) => v).filter((v) => v !== null);
    if (priceValues.length) {
      const hi = Math.max(...priceValues, 0);
      const lo = Math.min(...priceValues, 0);
      lanes.push({
        title: `${t.priceLane}${priceUnit ? ` (${priceUnit})` : ""}`, height: 80, lo, hi: hi === lo ? hi + 1 : hi,
        grid: [{ v: hi, label: this._fmt(hi, 2) }, ...(lo < 0 && -lo > (hi - lo) * 0.15 ? [{ v: 0, label: "0", cls: "zero" }] : []), { v: lo, label: this._fmt(lo, 2) }],
        svg: (X, Y) => `<path data-series="price" d="${this._hwStepPath(this._hwThin(price), X, Y, t1)}" class="hw-line price" vector-effect="non-scaling-stroke"></path>`,
      });
    }

    // Measured summary: production starts, heating and cooling rates.
    const valueNear = (at) => this._hwValueAt(temp, at);
    // Summary facts: escaped HTML for display, plain text for the aria-label.
    const facts = [];
    const factsText = [];
    const addFact = (label, value) => {
      facts.push(`${esc(label)} <b>${esc(value)}</b>`);
      factsText.push(`${label} ${value}`);
    };
    const lastRun = active[active.length - 1];
    if (lastRun) {
      addFact(t.lastProduction, this._hwClock(lastRun[0]));
      const startTemp = valueNear(lastRun[0]);
      const window = temp.filter(([at, v]) => v !== null && at >= lastRun[0] && at <= Math.min(t1, lastRun[1] + 30 * 60000));
      if (startTemp !== null && window.length) {
        const peak = window.reduce((best, p) => (p[1] > best[1] ? p : best));
        const minutes = (peak[0] - lastRun[0]) / 60000;
        if (peak[1] > startTemp && minutes >= 5) {
          addFact(t.riseRate, `+${this._fmt(peak[1] - startTemp, 1)} °C / ${this._fmt(minutes, 0)} min`);
        }
        const coolEnd = t1;
        const after = temp.filter(([at, v]) => v !== null && at > peak[0] && at <= coolEnd);
        const hoursAfter = (coolEnd - peak[0]) / 3600000;
        if (lastRun[1] < t1 && after.length && hoursAfter >= 1) {
          const endTemp = valueNear(coolEnd);
          if (endTemp !== null && endTemp < peak[1]) {
            addFact(t.coolRate, `−${this._fmt((peak[1] - endTemp) / hoursAfter, 2)} °C/h`);
          }
        }
      }
    } else if (prodId) {
      addFact(t.lastProduction, t.none);
    }
    const blockedHours = block.reduce((acc, [a, b]) => acc + (b - a), 0) / 3600000;
    addFact(t.blockHistory, `${this._fmt(blockedHours, 1)} h`);
    const avg = (intervals) => {
      let sum = 0;
      let dur = 0;
      price.forEach(([at, v], i) => {
        if (v === null) return;
        const end = i + 1 < price.length ? price[i + 1][0] : t1;
        for (const [a, b] of intervals) {
          const s = Math.max(a, at);
          const e = Math.min(b, end);
          if (e > s) { sum += v * (e - s); dur += e - s; }
        }
      });
      return dur > 0 ? sum / dur : null;
    };
    if (priceValues.length && block.length) {
      const during = avg(block);
      const overall = avg([[t0, t1]]);
      if (during !== null && overall !== null) {
        addFact(t.blockPrice, this._fmt(during, 2));
        addFact(t.avgPrice, this._fmt(overall, 2));
      }
    }
    if (confidence.length) {
      addFact(t.confidence, `${this._fmt(confidence[0][1], 0)} % → ${this._fmt(confidence[confidence.length - 1][1], 0)} %`);
    }

    const readAt = (list, at) => list.some(([a, b]) => a <= at && at < b);
    this._hwModels.history = {
      t0, t1,
      describe: (at) => {
        const rowsOut = [`<b>${esc(this._hwClock(at))}</b>`];
        const v = valueNear(at);
        rowsOut.push(`<div>${esc(t.tankLane)}: ${v === null ? esc(t.noValue) : `${this._fmt(v, 1)} °C`}</div>`);
        if (prodIsPower) {
          const w = this._hwValueAt(watts, at);
          rowsOut.push(`<div>${esc(t.productionLane)}: ${w === null ? esc(t.noValue) : `${this._fmt(w, 0)} W`}${readAt(active, at) ? ` · ${esc(t.productionActive)}` : ""}</div>`);
        } else if (prodId) {
          rowsOut.push(`<div>${esc(t.productionLane)}: ${readAt(active, at) ? esc(t.productionActive) : "–"}</div>`);
        }
        if (readAt(block, at)) rowsOut.push(`<div>${esc(t.blockHistory)}</div>`);
        if (readAt(extra, at)) rowsOut.push(`<div>${esc(t.extraHistory)}</div>`);
        if (hygiene && readAt(hygiene, at)) rowsOut.push(`<div>${esc(t.hygieneHistory)}</div>`);
        const p = this._hwValueAt(price, at);
        if (p !== null) rowsOut.push(`<div>${esc(t.priceLane)}: ${this._fmt(p, 2)} ${esc(priceUnit)}</div>`);
        return rowsOut.join("");
      },
    };
    const legend = [
      tempValues.length ? `<span><i class="hw-key measured"></i>${esc(t.measured)}</span>` : "",
      prodIsPower ? `<span><i class="hw-key power"></i>${esc(t.productionLane)}</span>` : "",
      prodId ? `<span><i class="hw-key active"></i>${esc(t.productionActive)}${prodIsPower && threshold !== null ? ` (&gt; ${this._fmt(threshold, 0)} W)` : ""}</span>` : "",
      `<span><i class="hw-key hold"></i>${esc(t.blockHistory)}</span>`,
      `<span><i class="hw-key extra"></i>${esc(t.extraHistory)}</span>`,
      hygiene ? `<span><i class="hw-key hygiene"></i>${esc(t.hygieneHistory)}</span>` : "",
      priceValues.length ? `<span><i class="hw-key price"></i>${esc(t.priceLane)}</span>` : "",
    ].join("");
    return `<div class="hist-sum">${facts.map((f) => `<div>${f}</div>`).join("")}</div>
      ${this._hwChart("history", { t0, t1, lanes, label: `${t.historyTitle}. ${factsText.join(". ")}` })}
      <div class="legend compact hw-legend">${legend}</div>
      <p class="small muted">${esc(t.historyFootnote)}</p>`;
  }

  _onHoverHotWater(ev) {
    const chart = ev?.composedPath?.().find((n) => n?.dataset?.hwChart);
    if (this._hwHoverChart && this._hwHoverChart !== chart) {
      const old = this._hwHoverChart;
      const oldOut = old.querySelector(".readout");
      if (oldOut) oldOut.hidden = true;
      const oldCur = old.querySelector(".hw-cursor");
      if (oldCur) oldCur.hidden = true;
    }
    this._hwHoverChart = chart || null;
    if (!chart) return;
    const model = this._hwModels[chart.dataset.hwChart];
    const plot = chart.querySelector(".hw-plot");
    const cur = chart.querySelector(".hw-cursor");
    const out = chart.querySelector(".readout");
    if (!model || !plot || !cur || !out) return;
    const pr = plot.getBoundingClientRect();
    const cr = chart.getBoundingClientRect();
    const f = Math.min(1, Math.max(0, (ev.clientX - pr.left) / Math.max(1, pr.width)));
    const at = model.t0 + f * (model.t1 - model.t0);
    const x = pr.left - cr.left + f * pr.width;
    cur.hidden = false;
    cur.style.left = `${x.toFixed(1)}px`;
    out.hidden = false;
    out.style.left = f > 0.55 ? "auto" : `${(x + 10).toFixed(1)}px`;
    out.style.right = f > 0.55 ? `${(cr.width - x + 10).toFixed(1)}px` : "auto";
    out.innerHTML = model.describe(at);
  }


  _buildDebugSnapshot(config = null, hotWaterPlan = null) {
    // Public issue export: use allowlists instead of dumping Home Assistant state.
    // Avoid entity IDs, device identifiers, names, secrets and service templates.
    const all = this._hass?.states || {};
    const entry = this._entries?.[this._entryIndex];
    const safeText = (value) => {
      if (typeof value !== "string") return null;
      return value.slice(0, 256)
        .replace(/https?:\/\/[^\s"'<]+/gi, "[url]")
        .replace(/\b[\w.%+-]+@[\w.-]+\.[a-z]{2,}\b/gi, "[email]")
        .replace(/\b(?:sensor|binary_sensor|weather|number|switch|climate|datetime|input_number|input_boolean|input_datetime|select|light|device_tracker)\.[a-z0-9_]+\b/gi, "[entity]");
    };
    const safeScalar = (value) => {
      if (value === null || typeof value === "boolean") return value;
      if (typeof value === "number") return Number.isFinite(value) ? value : null;
      return safeText(value);
    };
    const select = (attrs, keys) => {
      const result = {};
      for (const key of keys) {
        const value = attrs?.[key];
        if (value === undefined || (value !== null && typeof value === "object")) continue;
        result[key] = safeScalar(value);
      }
      return result;
    };
    const snapshotEntity = (key, keys = []) => {
      const entity = entry?.entities?.[key] && all[entry.entities[key]];
      if (!entity) return { available: false };
      return {
        available: entity.state !== "unavailable" && entity.state !== "unknown",
        state: safeScalar(entity.state),
        unit: safeScalar(entity.attributes?.unit_of_measurement),
        last_updated: safeScalar(entity.last_updated),
        attributes: select(entity.attributes, keys),
      };
    };
    const controllerKeys = [
      "mode", "status", "last_updated", "controller_state", "receiver_state",
      "temperature_input_status", "indoor_temperature", "target_temperature",
      "outdoor_temperature", "fake_outdoor_temperature", "heating_demand_c",
      "price_category", "current_price", "current_price_unit", "price_offset_c",
      "price_reference", "aggressiveness", "p30", "p80",
      "brake_factor", "ramp_in_minutes", "ramp_out_minutes",
      "minutes_until_expensive", "upcoming_expensive", "comfort_floor_c",
      "comfort_floor_reached", "bridge_limit_minutes",
      "preheat_headroom_c", "preheat_ceiling_c", "preheat_headroom_factor",
      "preheat_boost_c", "pi_error_c", "pi_p_term", "pi_i_term",
      "thermal_k", "thermal_k_valid", "thermal_k_samples",
      "thermal_pending_samples", "thermal_confidence",
      "thermal_confidence_percent", "thermal_fit_rmse_c_per_hour",
      "thermal_learning_active", "thermal_learning_reason",
      "thermal_learning_sessions", "thermal_validated_sessions",
      "thermal_prediction_mae_c", "thermal_validation_mean_drop_c",
      "thermal_relative_prediction_error", "thermal_expected_drop_c_per_hour",
      "thermal_last_prediction_error_c",
      "thermal_last_session_duration_minutes", "thermal_last_session_actual_drop_c",
      "thermal_last_session_predicted_drop_c",
    ];
    const outlookKeys = [
      "night_min_temp", "day_max_temp", "hours_below_threshold",
      "effective_temp_now", "warming_trend", "cooling_trend", "precool_risk",
      "preheat_worthwhile", "preheat_strength", "expected_drop_c",
    ];
    const relayKeys = [
      "status", "relay_state", "ohmigo_push_state", "recovery_attempts",
      "last_recovery", "last_failure",
    ];
    const ctrl = snapshotEntity("control", controllerKeys);
    const ctrlAttributes = this._state("control")?.attributes || {};
    const indoor = snapshotEntity("indoor");
    const indoorMix = this._state("indoor")?.attributes?.sensors;
    if (Array.isArray(indoorMix)) {
      indoor.weighted_sensors = indoorMix.slice(0, 3).map((sensor, index) => ({
        index: index + 1,
        active: sensor?.active === true,
        configured_weight: safeScalar(sensor?.configured_weight),
        effective_weight: safeScalar(sensor?.effective_weight),
      }));
    }
    const plan = Array.isArray(ctrlAttributes.price_plan) ? ctrlAttributes.price_plan : [];
    const pricePlan = plan.slice(0, 104).map((slot) => ({
      start: safeScalar(slot?.start),
      price: safeScalar(slot?.price),
      category: safeScalar(slot?.category),
    }));
    const shadow = ctrlAttributes.thermal_shadow;
    const shadowFields = [
      "status", "source", "reason", "last_interruption",
      "completed", "interrupted", "unavailable", "predicted_c", "actual_c",
      "elapsed_min", "error_c", "reference_error_c", "mae_c", "bias_c",
      "reference_mae_c", "skill",
    ];
    const shadowSummary = {};
    if (shadow && typeof shadow === "object" && !Array.isArray(shadow)) {
      for (const horizon of ["60", "120", "180"]) {
        if (shadow[horizon] && typeof shadow[horizon] === "object") {
          shadowSummary[horizon] = select(shadow[horizon], shadowFields);
        }
      }
      if (shadow.generation !== undefined) {
        shadowSummary.generation = safeScalar(shadow.generation);
      }
    }
    const result = {
      format: "pumpsteer-debug",
      schema_version: 1,
      pumpsteer_version: safeScalar(entry?.version),
      generated_at_utc: new Date().toISOString(),
      note: "Read-only selected diagnostics. Names, entity IDs, URLs, tokens and templates are omitted. Review before sharing.",
      home_assistant_version: safeScalar(this._hass?.config?.version),
      controller: ctrl,
      price_plan: { total_slots: plan.length, included_slots: pricePlan },
      thermal_shadow: shadowSummary,
      entities: {
        controller_status: snapshotEntity("controller_status", [
          "status", "receiver_state", "controller_state", "temperature_input_status", "outdoor_temperature",
        ]),
        indoor,
        outdoor: snapshotEntity("outdoor"),
        outlook: snapshotEntity("outlook", outlookKeys),
        savings: snapshotEntity("savings"),
        target_temperature: snapshotEntity("target_temperature"),
        aggressiveness: snapshotEntity("aggressiveness"),
        house_inertia: snapshotEntity("house_inertia"),
        summer_threshold: snapshotEntity("summer_threshold"),
        preheat: snapshotEntity("preheat"),
        notifications: snapshotEntity("notifications"),
        ohmigo_push: snapshotEntity("ohmigo_push"),
        relay_guard: snapshotEntity("relay_guard", relayKeys),
        holiday: snapshotEntity("holiday"),
      },
    };
    if (this._hotWaterChartsOn()) {
      // Only the backend diagnostics block and its binding; source entity
      // IDs from the plan answer are left out.
      // ``hotWaterPlan`` is a fresh read; "request_failed" means it failed and
      // the cached answer must not stand in for the current decision.
      const failed = hotWaterPlan === "request_failed";
      const plan = failed ? null : (hotWaterPlan || this._hwPlan);
      const own = plan && plan.entry_id === entry?.entry_id ? plan : null;
      const generatedAt = Date.parse(own?.diagnostics?.generated_at);
      const maxAge = Number(own?.diagnostics?.validity?.diagnostics_max_age_seconds);
      const expired = !Number.isFinite(generatedAt) ||
        (Number.isFinite(maxAge) && Date.now() - generatedAt > maxAge * 1000);
      const clean = (value, depth = 0) => {
        if (depth > 8) return null;
        if (Array.isArray(value)) return value.slice(0, 200).map((item) => clean(item, depth + 1));
        if (value && typeof value === "object") {
          const outObj = {};
          for (const [key, item] of Object.entries(value)) outObj[safeText(key) || "?"] = clean(item, depth + 1);
          return outObj;
        }
        return safeScalar(value ?? null);
      };
      result.hot_water = {
        enabled: true,
        available: own ? own.available === true : false,
        reason: safeScalar(own?.reason ?? null),
        fallback_reason: safeScalar(own?.fallback_reason ?? null),
        diagnostics_reason: failed
          ? "request_failed"
          : !own
            ? "not_loaded"
            : own.diagnostics && expired ? "stale" : safeScalar(own.diagnostics_reason ?? null),
        diagnostics: own?.diagnostics && !expired ? clean(own.diagnostics) : null,
      };
    }
    if (config && typeof config === "object") {
      const roles = [
        "indoor_temp_entity", "indoor_temp_entity_2", "indoor_temp_entity_3",
        "real_outdoor_entity", "electricity_price_entity",
        "price_tomorrow_entity", "weather_entity", "ohmigo_entity",
        "ohmigo_relay_entity",
      ];
      const sources = {};
      for (const role of roles) {
        const id = config[role];
        if (typeof id !== "string" || !id) {
          sources[role] = { configured: false };
          continue;
        }
        const entity = all[id];
        const attrs = entity?.attributes || {};
        const data = {
          configured: true,
          domain: id.split(".")[0],
          available: !!entity && !["unknown", "unavailable"].includes(entity.state),
          state: safeScalar(entity?.state ?? null),
          device_class: safeScalar(attrs.device_class),
          unit: safeScalar(attrs.unit_of_measurement),
          last_updated: safeScalar(entity?.last_updated),
        };
        if (role === "electricity_price_entity" || role === "price_tomorrow_entity") {
          const lists = {};
          for (const listKey of ["today", "raw_today", "tomorrow", "raw_tomorrow"]) {
            const slots = attrs[listKey];
            if (!Array.isArray(slots)) continue;
            const extractPrice = (item) => {
              if (item && typeof item === "object") {
                return item.value !== undefined ? item.value : item.price;
              }
              return item;
            };
            const priceSlots = slots.slice(0, 105).map((slot) => {
              const priceValue = extractPrice(slot);
              const n = typeof priceValue === "boolean" || priceValue === null ||
                priceValue === "" ? NaN : Number(priceValue);
              const simple = { price: Number.isFinite(n) ? n : null };
              if (slot && typeof slot === "object") {
                if (typeof slot.start === "string" && /^\d{4}-\d\d-\d\dT/.test(slot.start)) {
                  simple.start = safeScalar(slot.start);
                }
                if (typeof slot.end === "string" && /^\d{4}-\d\d-\d\dT/.test(slot.end)) {
                  simple.end = safeScalar(slot.end);
                }
              }
              return simple;
            });
            lists[listKey] = {
              total_slots: slots.length,
              sampled_slots: priceSlots,
              truncated: priceSlots.length !== slots.length,
            };
          }
          data.price_lists = lists;
        }
        sources[role] = data;
      }
      result.sources = sources;
      const numberKeys = [
        "indoor_temp_weight_1", "indoor_temp_weight_2", "indoor_temp_weight_3",
        "outdoor_sensor_weight", "outdoor_weather_weight",
        "ohmigo_interval_minutes", "modbus_interval_minutes",
      ];
      const numericOptions = {};
      for (const key of numberKeys) {
        const n = Number(config[key]);
        if (config[key] !== undefined && config[key] !== null && Number.isFinite(n)) {
          numericOptions[key] = n;
        }
      }
      result.options = {
        values: numericOptions,
        outdoor_source_mode: OUTDOOR_MODES.includes(config.outdoor_source_mode) ? config.outdoor_source_mode : "sensor",
        generic_output_enabled: !!config.modbus_service,
        ohmigo_output_enabled: !!config.ohmigo_entity,
        relay_configured: !!config.ohmigo_relay_entity,
      };
    }
    return result;
  }

  async _downloadDebugData() {
    // An optional admin-only read adds sensor health without exporting secrets.
    let config = null;
    const selectedIndex = this._entryIndex;
    const entryId = this._entries?.[selectedIndex]?.entry_id;
    if (entryId && this._hass?.user?.is_admin) {
      try {
        const response = await this._hass.callWS({
          type: "pumpsteer/config/get", entry_id: entryId,
        });
        config = response?.values || null;
      } catch (_err) {
        // The basic read-only snapshot still works if config access is denied.
      }
    }
    // A fresh read of the existing hot water plan command, so the export holds
    // the diagnostics of the decision published right now.
    let hotWaterPlan = null;
    if (entryId && this._hotWaterChartsOn() && typeof this._hass?.callWS === "function") {
      try {
        hotWaterPlan = await this._hass.callWS({
          type: "pumpsteer/hot_water/plan", entry_id: entryId,
        });
      } catch (_err) {
        // Never export an older answer as the current decision.
        hotWaterPlan = "request_failed";
      }
    }
    // Never mix config for one installation with another installation's state.
    if (
      this._entryIndex !== selectedIndex ||
      this._entries?.[selectedIndex]?.entry_id !== entryId
    ) return;
    const snapshot = this._buildDebugSnapshot(config, hotWaterPlan);
    const blob = new Blob([JSON.stringify(snapshot, null, 2) + "\n"], {
      type: "application/json;charset=utf-8",
    });
    const objectUrl = URL.createObjectURL(blob);
    const link = document.createElement("a");
    const stamp = snapshot.generated_at_utc.replace(/[:.]/g, "-");
    link.download = "pumpsteer-debug-" + stamp + ".json";
    link.href = objectUrl;
    try {
      document.body.appendChild(link);
      link.click();
    } finally {
      link.remove();
      // Leave enough time for the browser to start the download.
      setTimeout(() => URL.revokeObjectURL(objectUrl), 2000);
    }
  }

  _renderDebug() {
    const t = this._t;
    const ctrl = this._state("control");
    const attrs = this._controlAttributes(ctrl);
    const hotWaterOn = this._hotWaterChartsOn();
    // Reuses the hot water tab's WebSocket call and its refresh limits.
    if (hotWaterOn) this._loadHotWaterPlan();
    const signature = ["debug", this._entryIndex, this._narrow, ctrl?.last_updated || "", JSON.stringify(attrs), hotWaterOn, this._hwPlanSeq, this._hwPlanLoading, this._hwPlanError,
      // Re-check ages and request validity every 15 s even without new states.
      hotWaterOn ? Math.floor(Date.now() / 15000) : 0].join("#");
    if (signature === this._lastSig) return;
    this._lastSig = signature;
    const entries = [
      { title: t.debugLive, keys: ["mode", "status", "last_updated", "last_error", "receiver_state", "controller_state", "temperature_input_status", "fallback_active", "physical_output_active", "reason_codes", "input_reasons", "constraints"] },
      { title: t.debugInputs, keys: ["indoor_temperature", "outdoor_temperature", "target_temperature", "fake_outdoor_temperature", "current_price", "current_price_unit", "price_category", "price_offset_c", "p30", "p80", "brake_factor", "preheat_boost_c", "comfort_floor_c"] },
      { title: t.debugThermal, keys: ["thermal_k", "thermal_model_valid", "thermal_confidence", "thermal_confidence_percent", "thermal_fit_rmse_c_per_hour", "thermal_prediction_mae_c", "thermal_learning_sessions", "thermal_validated_sessions", "thermal_learning_reason", "thermal_shadow_predictions"] },
    ];
    const format = (value) => {
      if (value === undefined || value === null || value === "") return "—";
      return typeof value === "object" ? JSON.stringify(value) : String(value);
    };
    const cards = entries.map(({ title, keys }) => {
      const rows = keys.filter((key) => Object.hasOwn(attrs, key)).map((key) =>
        `<div class="debug-row"><span class="muted">${esc(key)}</span><strong>${esc(format(attrs[key]))}</strong></div>`
      ).join("");
      return `<section class="card"><h2>${esc(title)}</h2>${rows || `<p class="muted">${esc(t.debugNoData)}</p>`}</section>`;
    }).join("");
    const raw = JSON.stringify(attrs, null, 2) || "{}";
    this.shadowRoot.innerHTML = `${this._style()}<div class="page">
      ${this._header(null)}
      ${this._navigation()}
      ${this._entryTabs()}
      <section class="card">
        <h2>${esc(t.debugTab)}</h2>
        <p class="muted">${esc(t.debugIntro)}</p>
        <button class="btn" type="button" data-action="download-debug">${esc(t.debugDownload)}</button>
        <p class="small muted">${esc(t.debugDownloadHelp)}</p>
        <div class="debug-row"><span class="muted">Entity</span><strong>${esc(this._ids.control || "—")}</strong></div>
        <div class="debug-row"><span class="muted">State</span><strong>${esc(ctrl?.state || "—")}</strong></div>
      </section>
      ${cards}
      ${hotWaterOn ? this._hwDebugHtml() : ""}
      <section class="card">${this._debugDetails("all_attributes", false)}<summary>${esc(t.debugAll)}</summary><pre class="debug-raw">${esc(raw)}</pre></details></section>
    </div>`;
    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) { menu.hass = this._hass; menu.narrow = this._narrow; }
  }


  _hwDebugHtml() {
    // Presentation only: every value comes from the backend diagnostics block
    // of the published decision. Nothing here re-derives a decision.
    const t = this._t.hwDebug;
    const plan = this._hwPlan;
    const current = plan && plan.entry_id === this._entries?.[this._entryIndex]?.entry_id ? plan : null;
    const missing = t.missingValue;
    const shown = (value) => {
      if (value === undefined || value === null || value === "") return missing;
      if (typeof value === "boolean") return value ? t.yes : t.no;
      return typeof value === "object" ? JSON.stringify(value) : String(value);
    };
    const row = (label, value, attrs = "") =>
      `<div class="debug-row"${attrs}><span class="muted">${esc(label)}</span><strong>${esc(shown(value))}</strong></div>`;
    const section = (key, title, body, open = false) =>
      `<section class="card" data-hw-debug="${esc(title)}">${this._debugDetails(`hw_${key}`, open)}<summary><strong>${esc(title)}</strong></summary>${body}</details></section>`;
    const head = `<p class="muted">${esc(t.intro)}</p>`;
    const notice = (text, kind) =>
      `<section class="card" data-hw-debug="${esc(t.title)}"><h2>${esc(t.title)}</h2>${head}<p class="hw-debug-notice" data-hw-debug-state="${esc(kind)}">${esc(text)}</p></section>`;
    // A failed request never falls back to an older answer.
    if (this._hwPlanError) return notice(t.error, "error");
    if (!current) return notice(t.loading, "loading");
    const d = current.diagnostics;
    if (!d) {
      const reason = current.diagnostics_reason;
      return notice(`${t.missing}: ${t.reasons[reason] || reason || missing}.`, reason || "missing");
    }
    const validity = d.validity || {};
    const generated = Date.parse(d.generated_at);
    const maxAge = Number(validity.diagnostics_max_age_seconds);
    const ageSeconds = Number.isFinite(generated) ? Math.round((Date.now() - generated) / 1000) : null;
    // The cached answer passed its own limit since it was fetched.
    if (ageSeconds === null || ageSeconds < 0 || (Number.isFinite(maxAge) && ageSeconds > maxAge)) {
      return notice(`${t.missing}: ${t.reasons.stale}.`, "stale");
    }
    const out = d.output || {};
    const decision = out.decision || {};
    const requested = out.requested || {};
    const steps = Array.isArray(d.trace) ? d.trace : [];
    const stageReason = steps.find((step) => step.stage === d.decision_stage)?.reason;
    const arbitration = steps.find((step) => step.stage === "arbitration");
    const source = d.price?.source || null;
    const planner = d.price?.planner || null;
    const thermal = d.thermal || null;
    const usage = d.usage || null;
    const margin = d.margin || null;
    const inputs = d.inputs || {};
    const limits = d.limits || {};
    const optimization = d.optimization || {};

    const validUntil = Date.parse(requested.valid_until);
    const hasRequest = !!requested.kind && requested.kind !== "none";
    // Missing or unreadable validity is never presented as valid.
    let requestCurrent = false;
    let requestState = t.requestNone;
    if (hasRequest) {
      if (!Number.isFinite(validUntil)) requestState = t.requestNoValidity;
      else if (Date.now() > validUntil) requestState = t.requestExpired;
      else {
        requestCurrent = true;
        requestState = `${t.requestValid} ${requested.valid_until}`;
      }
    }

    const obstacles = [];
    if (!d.plan_valid) obstacles.push(`${t.invalidPlan} (${decision.reason || missing})`);
    if (d.discarded_by_finalize) obstacles.push(`${t.discarded}: ${d.discarded_by_finalize}`);
    if (source && source.reason !== "valid") obstacles.push(`${t.priceSource}: ${source.reason}`);
    if (planner) obstacles.push(`${t.planner}: ${planner.status} – ${planner.reason}`);
    if (thermal?.limited_by?.length) obstacles.push(`${t.limitedBy}: ${thermal.limited_by.join(", ")}`);
    for (const [name, value] of Object.entries(inputs)) {
      const reason = value?.reason;
      if (reason && reason !== "ok" && reason !== "not_configured") obstacles.push(`${t.inputProblem} ${name}: ${reason}`);
    }
    if (d.decision_stage && stageReason) obstacles.push(`${t.decisionStage}: ${d.decision_stage} – ${stageReason}`);
    // An optimisation that rests on an expired or unbounded request is past
    // decision history, not a current request.
    const historical = optimization.active && hasRequest && !requestCurrent;
    const summary = historical
      ? `<p data-hw-debug-summary="historical" data-hw-debug-kind="${esc(optimization.kind)}">${esc(t.historical)}: ${esc(t.optimizing[optimization.kind] || optimization.kind)}</p>`
      : optimization.active
      ? `<p data-hw-debug-summary="optimizing" data-hw-debug-kind="${esc(optimization.kind)}">${esc(t.optimizing[optimization.kind] || optimization.kind)}</p>`
      : `<p data-hw-debug-summary="not-optimizing"><strong>${esc(t.whyNot)}</strong></p>${obstacles.length ? `<ul>${obstacles.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : `<p class="muted">${esc(t.noLimits)}</p>`}`;
    const decisionCard = `<section class="card" data-hw-debug="${esc(t.title)}"><h2>${esc(t.title)}</h2>${head}${summary}
      ${row(t.decision, `${decision.intent || missing} · ${decision.status || missing} · ${decision.reason || missing}`)}
      ${row(t.decisionStage, d.decision_stage)}
      ${row(t.intentStage, d.intent_stage)}
      ${row(t.diagnosticsAgeNow, `${ageSeconds} ${t.seconds} / ${shown(validity.diagnostics_max_age_seconds)} ${t.seconds}`)}
      ${row(t.requestState, requestState, ' data-hw-debug-request="state"')}
    </section>`;

    const chainRows = steps.map((step) => {
      const changed = step.changed_intent || step.changed_reason;
      return `<tr${changed ? ' class="hw-debug-changed"' : ""}><td>${esc(step.stage)}</td><td>${esc(step.intent ?? "—")}</td><td>${esc(shown(step.reason))}</td><td>${changed ? esc(t.changed) : ""}</td></tr>`;
    }).join("");
    const chainCard = section("chain", t.chain, `<div class="hw-debug-table"><table><thead><tr><th>${esc(t.stage)}</th><th>${esc(t.intent)}</th><th>${esc(t.reason)}</th><th></th></tr></thead><tbody>${chainRows}</tbody></table></div>`, true);

    const controlCard = section("control", t.control, `
      ${row(t.calculated, arbitration ? `${shown(arbitration.intent)} · ${shown(arbitration.reason)}` : null)}
      ${row(t.published, `${decision.intent || missing} · ${decision.reason || missing}`)}
      ${row(t.requested, `${requested.kind || missing} · ${requestState}`)}
      ${row(t.productionAllowed, hasRequest && !requestCurrent ? null : !requested.block)}
      ${row(t.productionRequested, hasRequest && !requestCurrent ? null : requested.extra_hot_water)}
      ${row(t.command, out.command ?? t.none)}
      ${row(t.readback, out.readback)}
      ${row(t.observed, out.observed_production)}
      ${row(t.physical, out.physical_control === "not_confirmed" ? t.notConfirmed : out.physical_control)}
      ${row(t.requestValidity, validity.request_validity_seconds == null ? null : `${validity.request_validity_seconds} ${t.seconds}`)}`, true);

    const priceCard = section("price", t.price, `
      ${row(t.priceSource, source ? `${source.reason} · ${source.slot_count} ${t.slots}` : null)}
      ${row(t.currentPrice, source?.current_price)}
      ${row(t.planner, planner ? `${planner.status} · ${planner.reason}` : null)}
      ${row(t.nextCharge, planner?.next_charge ? `${planner.next_charge} – ${shown(planner.charge_end)}` : null)}
      ${row(t.peak, planner?.peak?.detected ? `${planner.peak.start} – ${planner.peak.end} · ${t.excludesPeak}: ${shown(planner.peak.selected_window_excludes_peak)}` : null)}`);

    const learning = [];
    if (thermal) {
      learning.push(`<h3>${esc(t.thermal)}</h3>`);
      learning.push(row(t.heatingRate, thermal.heating_rate_c_per_hour == null ? null : `${thermal.heating_rate_c_per_hour} °C/h`));
      learning.push(row(t.observations, `${thermal.observation_count} · ${shown(thermal.observation_hours)} h`));
      learning.push(row(t.passiveHours, thermal.confidence_factors?.passive_hours ? `${thermal.confidence_factors.passive_hours[0]} / ${thermal.confidence_factors.passive_hours[1]} h` : null));
      learning.push(row(t.passiveRuns, thermal.confidence_factors?.passive_runs ? `${thermal.confidence_factors.passive_runs[0]} / ${thermal.confidence_factors.passive_runs[1]}` : null));
      learning.push(row(t.heatingCycles, thermal.heating_segment_count));
      learning.push(row(t.lossConfidence, `${thermal.loss_confidence} % (${t.minimum} ${shown(limits.minimum_confidence)} %)`));
      learning.push(row(t.limitedBy, (thermal.limited_by || []).join(", ") || null));
      learning.push(row(t.learnedLoss, thermal.learned?.passive_loss_c_per_hour));
      learning.push(row(t.effectiveLoss, thermal.effective_loss_c_per_hour));
      learning.push(row("loss_model", thermal.loss_model));
    }
    if (usage) {
      learning.push(`<h3>${esc(t.usage)}</h3>`);
      learning.push(row(t.usageCoverage, `${usage.confidence} % (${usage.relevant_observed_days}/${usage.required_days} ${usage.profile_day_type})`));
      learning.push(row("demand_level", usage.demand_level));
      learning.push(row("demand_risk", d.demand_risk));
    }
    const learningCard = section("learning", t.learning, learning.join("") || `<p class="muted">${esc(missing)}</p>`);

    const marginCard = section("margin", t.margin, margin ? `
      ${row(t.marginMinutes, margin.minutes == null ? null : `${margin.minutes} min`)}
      ${row("margin_source", margin.source)}
      ${row("margin_reason", margin.reason)}
      ${row("usage_adjusted", margin.usage_adjusted)}
      ${row(t.marginConfidence, margin.confidence)}` : `<p class="muted">${esc(missing)}</p>`);

    const age = (value, limit) => value === null || value === undefined
      ? missing
      : `${value} ${t.seconds}${limit ? ` / ${limit} ${t.seconds}` : ""}`;
    const temp = inputs.temperature || null;
    const inputRows = [
      temp ? row(t.tank, `${shown(temp.value)} · ${shown(temp.reason)}`) : "",
      temp ? row(t.changedAge, age(temp.changed_age_seconds, limits.temperature_change_max_age_seconds)) : "",
      temp ? row(t.reportedAge, age(temp.report_age_seconds)) : "",
      inputs.production ? row(t.production, `${shown(inputs.production.value)} · ${shown(inputs.production.reason)} · ${shown(inputs.production.reporting_mode)} · ${age(inputs.production.report_age_seconds, limits.production_report_max_age_seconds)}`) : "",
      inputs.hygiene ? row(t.hygiene, `${shown(inputs.hygiene.status)} · ${shown(inputs.hygiene.reason)} · ${age(inputs.hygiene.report_age_seconds, limits.hygiene_report_max_age_seconds)}`) : "",
    ].join("");
    const limitRows = ["absolute_minimum", "comfort_minimum", "normal_target", "precharge_target"]
      .map((key) => row(key, limits[key] == null ? null : `${limits[key]} °C`)).join("") +
      row("minimum_confidence", limits.minimum_confidence == null ? null : `${limits.minimum_confidence} %`);
    const inputsCard = section("inputs", t.inputs, `${inputRows || `<p class="muted">${esc(missing)}</p>`}<h3>${esc(t.limits)}</h3>${limitRows}`);

    const safety = d.safety || {};
    const charge = d.charge || {};
    const safetyCard = section("safety", t.safety, `
      ${row("force_latched", safety.force_latched)}
      ${row("hold_minutes", safety.hold_minutes)}
      ${row("max_hold_hours", safety.max_hold_hours)}
      ${row("hold_lockout_until", safety.hold_lockout_until)}
      ${row("startup_verification_active", safety.startup_verification_active)}
      ${row("warnings", safety.warnings)}
      ${row("charge", charge.active_intent)}
      ${row("assist_after_minutes", charge.assist_after_minutes)}
      ${row("start_delay_minutes", charge.start_delay_minutes)}`);

    const raw = section("raw", t.raw, `<pre class="debug-raw">${esc(JSON.stringify(d, null, 2))}</pre>`);
    return decisionCard + chainCard + controlCard + priceCard + learningCard + marginCard + inputsCard + safetyCard + raw;
  }

  _controlAttributes(ctrl) {
    const attrs = ctrl?.attributes || {};
    const status = this._state("controller_status");
    if (num(ctrl?.state) !== null && attrs.mode) return attrs;
    if (status?.state && !["unknown", "unavailable"].includes(status.state)) {
      return { ...(status.attributes || {}), mode: status.state };
    }
    return { ...attrs, mode: attrs.mode || "error" };
  }

  _state(key) {
    const id = this._ids[key];
    return id ? this._hass.states[id] : undefined;
  }

  _scheduleRender() {
    if (this._raf) return;
    this._raf = requestAnimationFrame(() => {
      this._raf = null;
      this._render();
    });
  }

  _signature() {
    // Re-render only when one of our entities changed (hass updates are frequent).
    const parts = Object.values(this._ids).map((id) => this._hass.states[id]?.last_updated || "");
    const indoorMix = JSON.stringify(this._state("indoor")?.attributes?.sensors || []);
    return [parts.join("|"), indoorMix, this._range, this._entryIndex, this._view, this._sourceLoading, this._sourceSaving, this._sourceError, this._sourceFeedback, this._statsKey, this._narrow, !!this._stats, this._histHours, this._histKey, [...this._helpOpen].join(","), this._confirm ? this._confirm.key : ""].join("#");
  }

  async _loadStats() {
    const id = this._ids.savings;
    if (!id || this._statsLoading) return;
    const key = `${id}:${this._range}`;
    if (this._statsKey === key) return;
    this._statsLoading = true;
    const period = this._range === 365 ? "month" : "day";
    const start = new Date();
    start.setHours(0, 0, 0, 0);
    if (this._range === 365) {
      start.setDate(1);
      start.setMonth(start.getMonth() - 11);
    } else {
      start.setDate(start.getDate() - (this._range - 1));
    }
    try {
      const res = await this._hass.callWS({
        type: "recorder/statistics_during_period",
        start_time: start.toISOString(),
        statistic_ids: [id],
        period,
        types: ["change"],
      });
      this._stats = (res?.[id] || []).map((r) => ({
        start: typeof r.start === "number" ? new Date(r.start) : new Date(r.start),
        change: num(r.change) ?? 0,
      }));
    } catch (err) {
      console.error("PumpSteer: statistics failed", err);
      this._stats = [];
    }
    this._statsKey = key;
    this._statsLoading = false;
    this._lastSig = null;
    this._scheduleRender();
  }

  _fmt(v, digits = 1) {
    let n = num(v);
    if (n === null) return "–";
    if (Math.abs(n) < 0.5 * 10 ** -digits) n = 0; // avoid "−0,0"
    return n.toLocaleString(this._lang, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }

  _money(v, digits = 0) {
    const n = num(v);
    if (n === null) return "–";
    const cur = this._state("savings")?.attributes?.unit_of_measurement || "";
    return `${n.toLocaleString(this._lang, { minimumFractionDigits: digits, maximumFractionDigits: digits })} ${esc(cur)}`.trim();
  }

  _time(d) {
    // 24 h clock unless the user explicitly chose 12 h in their HA profile.
    const h12 = this._hass?.locale?.time_format === "12";
    return new Date(d).toLocaleTimeString(this._lang, { hour: "2-digit", minute: "2-digit", hour12: h12 });
  }

  async _onClick(ev) {
    const first = ev.composedPath()[0];
    // A click in an already focused sensor field reopens its suggestions.
    if (first?.dataset?.picker && this._picker?.key !== first.dataset.picker) {
      this._openPicker(first.dataset.picker, first.value, false);
      return;
    }
    if (first && first.tagName === "DIALOG" && this._confirm) {
      // Click on the backdrop (outside the dialog content) cancels.
      this._confirm = null;
      this._scheduleRender();
      return;
    }
    const el = ev.composedPath().find((n) => n.dataset && n.dataset.action);
    if (this._themeMenuOpen && !ev.composedPath().some((n) => n.dataset && "themeControl" in n.dataset)) {
      this._themeMenuOpen = false;
      this._paintThemeControl();
    }
    if (el?.dataset.action === "theme-menu") {
      this._themeMenuOpen = !this._themeMenuOpen;
      this._paintThemeControl();
      return;
    }
    if (el?.dataset.action === "theme-set") {
      this._setThemePref(el.dataset.value);
      this.shadowRoot.querySelector(".theme-btn")?.focus?.();
      return;
    }
    if (!el) return;
    const a = el.dataset.action;
    const hass = this._hass;
    try {
      if (a === "view") {
        let view = el.dataset.value;
        // The Settings main tab opens its first sub-tab the user may see.
        if (view === "settings") view = SETTINGS_VIEWS.includes(this._view) ? this._view : hass?.user?.is_admin ? "sources" : "debug";
        if (["sources", "hot_water_settings"].includes(view) && !hass?.user?.is_admin) return;
        this._view = ["sources", "hot_water_settings", "debug", "hot_water"].includes(view) ? view : "overview";
        this._lastSig = null;
        if (["sources", "hot_water_settings"].includes(this._view) && hass?.user?.is_admin && !this._sourceDraft) this._loadSourceConfig();
        this._scheduleRender();
      } else if (a === "download-debug") {
        await this._downloadDebugData();
      } else if (a === "sources-save") {
        await this._saveSourceConfig(el.dataset.scope === "hot_water" ? "hot_water" : "pumpsteer");
      } else if (a === "picker-pick") {
        this._pickEntity(el.dataset.key, el.dataset.value);
      } else if (a === "outdoor-use-weather") {
        if (this._sourceDraft && Object.hasOwn(this._sourceDraft, "outdoor_source_mode")) {
          this._sourceDraft.outdoor_source_mode = "weather";
          this._sourceFieldEdited("outdoor_source_mode");
          this._focusAfterRender = "ps-source-outdoor_source_mode";
          this._lastSig = null;
          this._scheduleRender();
        }
      } else if (a === "picker-clear") {
        this._pickEntity(el.dataset.key, "");
        this._openPicker(el.dataset.key, "", false);
      } else if (a === "sources-reset") {
        // Cancel: return this form to the last saved values for this instance.
        // Unsaved edits in the other settings form are kept.
        const scope = el.dataset.scope === "hot_water" ? "hot_water" : "pumpsteer";
        const keys = this._scopeKeys(scope, this._sourceSnapshot);
        if (this._sourceSnapshot && this._sourceDraft) {
          for (const key of keys) this._sourceDraft[key] = this._sourceSnapshot[key];
        }
        const resetEntry = this._entries?.[this._entryIndex]?.entry_id;
        const stash = resetEntry ? this._sourceStash[resetEntry] : null;
        if (stash) {
          for (const key of keys) delete stash[key];
          if (!Object.keys(stash).length) delete this._sourceStash[resetEntry];
        }
        for (const key of keys) delete this._sourceFieldErrors[key];
        this._sourceError = "";
        this._sourceFeedback = "";
        this._sourceMsgScope = null;
        this._lastSig = null;
        this._scheduleRender();
      } else if (a === "sources-reload") {
        await this._loadSourceConfig();
      } else if (a === "live-switch") {
        await this._toggleLiveControl(el.dataset.key);
      } else if (a === "aggr") {
        await hass.callService("number", "set_value", { entity_id: this._ids.aggressiveness, value: Number(el.dataset.value) });
      } else if (a === "step") {
        const key = el.dataset.key;
        const st = this._state(key);
        const attrs = st?.attributes || {};
        const step = num(attrs.step) ?? 0.5;
        const cur = num(st?.state) ?? 0;
        let next = cur + step * Number(el.dataset.dir);
        if (num(attrs.min) !== null) next = Math.max(attrs.min, next);
        if (num(attrs.max) !== null) next = Math.min(attrs.max, next);
        await hass.callService("number", "set_value", { entity_id: this._ids[key], value: Math.round(next * 100) / 100 });
      } else if (a === "toggle") {
        const key = el.dataset.key;
        if (key === "holiday") {
          // Holiday mode changes comfort a lot: always ask first.
          const on = this._state(key)?.state !== "on";
          const dates = this._holidayDates();
          const start = new Date();
          start.setSeconds(0, 0);
          this._confirm = {
            key,
            on,
            useDates: !!dates,
            start: toLocalInput(dates ? dates.start : start),
            end: dates ? toLocalInput(dates.end) : "",
            error: "",
          };
          this._scheduleRender();
          return;
        }
        await hass.callService("switch", "toggle", { entity_id: this._ids[key] });
      } else if (a === "confirm-yes") {
        await this._confirmHoliday();
      } else if (a === "confirm-no") {
        this._confirm = null;
        this._scheduleRender();
      } else if (a === "range") {
        this._range = Number(el.dataset.value);
        this._stats = null;
        this._statsKey = null;
        this._scheduleRender();
      } else if (a === "help") {
        const k = el.dataset.key;
        if (this._helpOpen.has(k)) this._helpOpen.delete(k);
        else this._helpOpen.add(k);
        this._scheduleRender();
      } else if (a === "hist") {
        this._histHours = Number(el.dataset.value);
        this._hist = null;
        this._histKey = null;
        this._scheduleRender();
      } else if (a === "hw-plan-range" || a === "hw-hist-range") {
        const hours = Number(el.dataset.value);
        if (a === "hw-plan-range" && [6, 12, 24].includes(hours)) this._hwPlanHours = hours;
        if (a === "hw-hist-range" && [12, 24, 48].includes(hours)) this._hwHistHours = hours;
        this._scheduleRender();
      } else if (a === "entry") {
        this._resetLiveControls();
        this._hwPlan = null;
        this._hwPlanEntry = null;
        this._hwHist = null;
        this._hwHistKey = null;
        this._hwHistRequest += 1; // Discard any in-flight answer for the old entry.
        this._hwHistLoading = false;
        this._hwHistPendingKey = null;
        this._hwLive = {};
        this._stashSourceDraft();
        this._picker = null;
        this._entryIndex = Number(el.dataset.value);
        this._sourceDraft = null;
        this._sourceSnapshot = null;
        if (["sources", "hot_water_settings"].includes(this._view) && hass?.user?.is_admin) this._loadSourceConfig();
        this._stats = null;
        this._statsKey = null;
        this._hist = null;
        this._histKey = null;
        this._lastSig = null;
        this._scheduleRender();
      }
    } catch (err) {
      console.error("PumpSteer: action failed", err);
    }
  }

  _explain(mode, a) {
    const t = this._t;
    const sv = t === TEXT.sv;
    const unit = esc((a.current_price_unit || "").split("/")[0]);
    const price = `${this._fmt(a.current_price, 2)} ${unit}`.trim();
    const off = this._fmt(Math.abs(num(a.price_offset_c) ?? 0), 1);
    const min = num(a.minutes_until_expensive);
    const minTxt = min !== null ? `${Math.round(min)} min` : "";
    switch (mode) {
      case "braking":
        return sv
          ? `Elpriset (${price}) ligger över dagens P80 (${this._fmt(a.p80, 2)}). PumpSteer höjer signalen till värmepumpen med ${off}° så att den drar ner. Bromsen släpper om inne går under ${this._fmt(a.comfort_floor_c)}°.`
          : `The price (${price}) is above today's P80 (${this._fmt(a.p80, 2)}). PumpSteer raises the signal to the heat pump by ${off}° so it backs off. The brake releases if indoor drops below ${this._fmt(a.comfort_floor_c)}°.`;
      case "pre_braking":
        return sv
          ? `En dyr period börjar om ${minTxt}. Bromsen rampas in i förväg så att den är på plats när priset stiger.`
          : `An expensive period starts in ${minTxt}. The brake ramps in early so it is in place when the price rises.`;
      case "brake_hold":
        return sv
          ? `Kort billigare paus mellan två dyra perioder – bromsen hålls kvar i stället för att släppa och ta i igen.`
          : `Short cheaper gap between two expensive periods – the brake is held instead of releasing and re-engaging.`;
      case "preheating":
        return sv
          ? `Dyr el om ${minTxt} och kallt väder väntas. Huset värms ${this._fmt(a.preheat_boost_c)}° extra medan elen är billigare.`
          : `Expensive power in ${minTxt} and cold weather ahead. The house is heated ${this._fmt(a.preheat_boost_c)}° extra while power is cheaper.`;
      case "precool":
        return sv
          ? `Varmt väder väntas. Signalen höjs för att undvika övervärmning.`
          : `Warm weather ahead. The signal is raised to avoid overheating.`;
      case "summer_mode":
        return sv
          ? `Ute är varmare än sommargränsen – den riktiga utetemperaturen skickas oförändrad.`
          : `Outdoor is above the summer threshold – the real outdoor temperature is passed through.`;
      case "holiday":
        return sv ? `Semesterläge: lägre måltemperatur, annars samma prislogik.` : `Holiday mode: lower target, otherwise the same price logic.`;
      case "starting":
        return sv
          ? "Väntar på att Home Assistant och temperaturkällorna ska stabiliseras. Ingen styrsignal skickas."
          : "Waiting for Home Assistant and the temperature sources to settle. No control signal is sent.";
      case "safe_mode":
      case "error":
        return sv
          ? `Säkert läge – optimeringen är pausad. ${esc(a.status || "")}`
          : `Safe mode – optimisation paused. ${esc(a.status || "")}`;
      default: {
        if (num(a.aggressiveness) === 0) {
          return sv ? `Prisstyrning avstängd (aggressivitet 0). PumpSteer håller bara inomhustemperaturen.` : `Price control off (aggressiveness 0). PumpSteer only holds the indoor temperature.`;
        }
        if ((num(a.price_offset_c) ?? 0) > 0.05) {
          return sv ? `Bromsen rampas ut mjukt efter en dyr period.` : `The brake is ramping out softly after an expensive period.`;
        }
        return sv
          ? `Normal drift. PumpSteer håller inne nära målet (${this._fmt(a.target_temperature)}°). Priset är ${t[a.price_category] ? t[a.price_category].toLowerCase() : "normalt"} just nu.`
          : `Normal operation. PumpSteer holds indoor near the target (${this._fmt(a.target_temperature)}°). Price is ${t[a.price_category] ? t[a.price_category].toLowerCase() : "normal"} right now.`;
      }
    }
  }

  _priceChart(a, preheatOn) {
    const t = this._t;
    const plan = Array.isArray(a.price_plan) ? a.price_plan : [];
    if (!plan.length) return `<div class="muted">${t.noPlan}</div>`;
    const max = Math.max(...plan.map((p) => num(p.price) ?? 0), 0.0001);
    const min = Math.min(...plan.map((p) => num(p.price) ?? 0), 0);
    const span = max - Math.min(min, 0) || 1;
    const bars = plan
      .map((p, i) => {
        const v = num(p.price) ?? 0;
        const h = Math.max(3, Math.round(((v - Math.min(min, 0)) / span) * 100));
        const tip = `${this._time(p.start)} · ${this._fmt(v, 2)}`;
        return `<div class="bar${i === 0 ? " now" : ""}" title="${esc(tip)}" style="height:${h}%;background:${CAT_COLOR[p.category] || CAT_COLOR.normal};opacity:${i === 0 ? 1 : 0.6}"></div>`;
      })
      .join("");
    const planRow = plan
      .map((p) => {
        const c = p.category === "expensive" ? MODE_COLOR.braking : p.category === "cheap" && preheatOn ? MODE_COLOR.preheating : "var(--ps-track)";
        return `<div class="seg" style="background:${c}"></div>`;
      })
      .join("");
    const labels = plan
      .map((p) => {
        const d = new Date(p.start);
        const show = d.getMinutes() === 0 && d.getHours() % 3 === 0;
        return `<div class="lbl">${show ? String(d.getHours()).padStart(2, "0") : ""}</div>`;
      })
      .join("");
    const cols = `grid-template-columns:repeat(${plan.length},minmax(0,1fr))`;
    const t0 = new Date(plan[0].start).getTime();
    const slotMs = plan.length > 1 ? new Date(plan[1].start).getTime() - t0 : 3600000;
    const frac = Math.min(1, Math.max(0, (Date.now() - t0) / slotMs));
    const nowLeft = ((frac / plan.length) * 100).toFixed(3);
    return `
      <div class="chart-wrap">
        <div class="chart" style="${cols}">${bars}</div>
        <div class="nowline" style="left:${nowLeft}%"><span>${t.now} ${this._time(Date.now())}</span></div>
      </div>
      <div class="labels" style="${cols}">${labels}</div>
      <div class="small muted" style="margin:14px 0 6px">${t.plan}</div>
      <div class="planrow" style="${cols}">${planRow}</div>
      <div class="legend">
        <span><i style="background:${CAT_COLOR.cheap}"></i>${t.cheap}</span>
        <span><i style="background:${CAT_COLOR.normal}"></i>${t.normal}</span>
        <span><i style="background:${CAT_COLOR.expensive}"></i>${t.expensive}</span>
        <span class="sep"></span>
        <span><i style="background:${MODE_COLOR.braking}"></i>${t.planBrake}</span>
        <span><i style="background:${MODE_COLOR.preheating}"></i>${t.planPreheat}</span>
      </div>`;
  }

  _savingsSlots() {
    // One slot per day (or month) in the selected range, so a fresh install
    // shows a single thin bar at the right instead of one huge block.
    const year = this._range === 365;
    const key = (d) => (year ? `${d.getFullYear()}-${d.getMonth()}` : `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`);
    const byKey = new Map();
    (this._stats || []).forEach((r) => {
      const k = key(r.start);
      byKey.set(k, (byKey.get(k) ?? 0) + r.change);
    });
    const slots = [];
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    if (year) d.setDate(1);
    const n = year ? 12 : this._range;
    for (let i = n - 1; i >= 0; i--) {
      const s = new Date(d);
      if (year) s.setMonth(s.getMonth() - i);
      else s.setDate(s.getDate() - i);
      slots.push({ start: s, value: byKey.has(key(s)) ? byKey.get(key(s)) : null });
    }
    return slots;
  }

  _moneyAuto(v) {
    const n = Math.abs(num(v) ?? 0);
    return this._money(v, n < 10 ? 2 : n < 100 ? 1 : 0);
  }

  _savingsSection() {
    const t = this._t;
    const sav = this._state("savings");
    if (!sav) return "";
    const attrs = sav.attributes || {};
    const cur = esc(attrs.unit_of_measurement || "");
    const ranges = [7, 30, 365]
      .map((r) => `<button class="seg-btn ${r === this._range ? "on" : ""}" data-action="range" data-value="${r}">${r === 7 ? t.d7 : r === 30 ? t.d30 : t.year}</button>`)
      .join("");
    const tiles = (sum, perDay) => `
      <div class="tiles">
        <div class="tile"><div class="cap">${t.savedIn}, ${t.rangeName[this._range]}</div><div class="big" style="color:${textColor(SAVE_COLOR)}">${sum}</div></div>
        <div class="tile"><div class="cap">${t.perDay}</div><div class="big">${perDay}</div></div>
        <div class="tile"><div class="cap">${t.total}</div><div class="big">${this._moneyAuto(sav.state)}</div></div>
        <div class="tile"><div class="cap">${t.shifted}</div><div class="big">${this._fmt(attrs.reduced_kwh, num(attrs.reduced_kwh) < 10 ? 1 : 0)} kWh</div></div>
      </div>`;
    let body;
    if (!this._stats) {
      body = `<div class="muted">${t.loading}</div>`;
    } else {
      const year = this._range === 365;
      const slots = this._savingsSlots();
      const have = slots.filter((s) => s.value !== null);
      const sum = have.reduce((a, s) => a + s.value, 0);
      const days = year ? Math.max(1, have.length * 30.4) : Math.max(1, have.length);
      // Fixed minimum scale so near-zero days stay near zero instead of filling the chart.
      const minScale = year ? 10 : 1;
      const hi = Math.max(minScale, ...have.map((s) => s.value));
      const lo = Math.min(0, ...have.map((s) => s.value));
      const span = hi - lo;
      const Y = (v) => ((hi - v) / span) * 100; // % from top
      const zero = Y(0);
      const bars = slots
        .map((s) => {
          const label = s.start.toLocaleDateString(this._lang, year ? { month: "long", year: "numeric" } : { weekday: "short", day: "numeric", month: "short" });
          if (s.value === null) return `<div class="sb empty" title="${esc(label)}"></div>`;
          const top = Math.min(Y(s.value), zero);
          const h = Math.max(0.8, Math.abs(Y(s.value) - zero));
          const color = s.value >= 0 ? SAVE_COLOR : "var(--ps-error)";
          return `<div class="sb" title="${esc(label)} · ${this._moneyAuto(s.value)}"><div style="top:${top.toFixed(2)}%;height:${h.toFixed(2)}%;background:${color}"></div></div>`;
        })
        .join("");
      const grid = [hi, hi / 2, 0];
      if (lo < 0) grid.push(lo);
      const gridHtml = grid
        .map((g) => `<div class="gl${g === 0 ? " zero" : ""}" style="top:${Y(g).toFixed(2)}%"><span>${this._fmt(g, hi < 10 ? 1 : 0)}</span></div>`)
        .join("");
      const step = year ? 1 : this._range <= 7 ? 1 : 5;
      const labels = slots
        .map((s, i) => {
          const isLast = i === slots.length - 1;
          const show = year || this._range <= 7 || isLast || (slots.length - 1 - i) % step === 0;
          const txt = year
            ? s.start.toLocaleDateString(this._lang, { month: "narrow" })
            : this._range <= 7
              ? s.start.toLocaleDateString(this._lang, { weekday: "short" })
              : String(s.start.getDate());
          return `<div>${show ? esc(txt) : ""}</div>`;
        })
        .join("");
      const cols = `grid-template-columns:repeat(${slots.length},minmax(0,1fr))`;
      const collecting = have.length < 2 ? `<div class="small muted collecting">${t.collecting}</div>` : "";
      body = `
        ${tiles(this._moneyAuto(sum), this._moneyAuto(sum / days))}
        ${collecting}
        <div class="sv-chart">
          <div class="sv-axis-unit small muted">${cur}</div>
          <div class="lc" style="height:180px">
            ${gridHtml}
            <div class="sv-bars" style="${cols}">${bars}</div>
          </div>
          <div class="sv-labels" style="${cols}">${labels}</div>
        </div>`;
    }
    return `
      <section class="card">
        <div class="row-head">
          <div><h2>${t.savings}</h2><div class="small muted">${t.savingsSub}</div></div>
          <div class="segs">${ranges}</div>
        </div>
        ${body}
        <div class="small muted note">${t.estimateNote}</div>
      </section>`;
  }

  async _loadHistory() {
    const id = this._ids.control;
    if (!id || this._histLoading) return;
    const key = `${id}:${this._histHours}`;
    if (this._histKey === key) return;
    this._histLoading = true;
    const t1 = Date.now();
    const t0 = t1 - this._histHours * 3600000;
    try {
      const res = await this._hass.callWS({
        type: "history/history_during_period",
        start_time: new Date(t0).toISOString(),
        entity_ids: [id],
        minimal_response: false,
        no_attributes: false,
        significant_changes_only: false,
      });
      let lastA = {};
      let rows = (res?.[id] || [])
        .map((r) => {
          const a = r.a || lastA;
          lastA = a;
          const ts = r.lu ?? r.lc ?? r.last_updated;
          const t = typeof ts === "number" ? ts * 1000 : Date.parse(ts);
          return { t: Math.max(t, t0), s: num(r.s ?? r.state), a };
        })
        .filter((r) => Number.isFinite(r.t));
      // Keep the browser responsive: thin out dense data but keep every mode change.
      const maxRows = 1500;
      if (rows.length > maxRows) {
        const stride = Math.ceil(rows.length / maxRows);
        rows = rows.filter((r, i) => i % stride === 0 || i === rows.length - 1 || r.a.mode !== rows[i - 1]?.a.mode);
      }
      this._hist = { t0, t1, rows };
    } catch (err) {
      console.error("PumpSteer: history failed", err);
      this._hist = { t0, t1, rows: [] };
    }
    this._histKey = key;
    this._histLoading = false;
    this._lastSig = null;
    this._scheduleRender();
  }

  _ticks(t0, t1) {
    const hours = (t1 - t0) / 3600000;
    const step = hours <= 6 ? 1 : hours <= 24 ? 3 : 6;
    const out = [];
    const d = new Date(t0);
    d.setMinutes(0, 0, 0);
    d.setHours(d.getHours() + 1);
    for (; d.getTime() < t1; d.setHours(d.getHours() + 1)) {
      if (d.getHours() % step === 0) {
        out.push({ left: ((d.getTime() - t0) / (t1 - t0)) * 100, label: String(d.getHours()).padStart(2, "0") });
      }
    }
    return out;
  }

  _lineChart(series, { t0, t1, height = 150, fixed = null, unit = "", digits = 1, bands = "" }) {
    const vals = series.flatMap((s) => s.points.map((p) => p[1]).filter((v) => v !== null));
    if (!vals.length) return "";
    let lo = fixed ? fixed[0] : Math.min(...vals);
    let hi = fixed ? fixed[1] : Math.max(...vals);
    if (!fixed) {
      const pad = (hi - lo) * 0.08 || 0.5;
      lo -= pad;
      hi += pad;
    }
    const X = (t) => (((t - t0) / (t1 - t0)) * 1000).toFixed(1);
    const Y = (v) => (100 - ((v - lo) / (hi - lo)) * 100).toFixed(2);
    const paths = series
      .map((s) => {
        let d = "";
        let open = false;
        s.points.forEach(([t, v]) => {
          if (v === null) {
            open = false;
            return;
          }
          d += open ? ` H${X(t)} V${Y(v)}` : ` M${X(t)} ${Y(v)}`;
          open = true;
        });
        if (open) d += ` H1000`;
        return `<path d="${d}" fill="none" style="stroke:${s.color}" stroke-width="${s.width || 2}" ${s.dash ? 'stroke-dasharray="6 4"' : ""} vector-effect="non-scaling-stroke"></path>`;
      })
      .join("");
    const grid = [hi, (hi + lo) / 2, lo];
    if (lo < 0 && hi > 0) {
      const near = (g) => Math.abs(g) / (hi - lo) < 0.12;
      for (let k = grid.length - 1; k >= 0; k--) if (near(grid[k])) grid.splice(k, 1);
      grid.push(0);
    }
    const gridHtml = grid
      .map((g) => `<div class="gl${g === 0 ? " zero" : ""}" style="top:${Y(g)}%"><span>${this._fmt(g, digits)}${unit}</span></div>`)
      .join("");
    const legend = series.map((s) => `<span><i class="${s.dash ? "dash" : ""}" style="${s.dash ? `border-color:${s.color}` : `background:${s.color}`}"></i>${s.name}</span>`).join("");
    return `
      <div class="lc" style="height:${height}px">
        ${bands}
        ${gridHtml}
        <svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">${paths}</svg>
      </div>
      <div class="legend compact">${legend}</div>`;
  }

  _historySection() {
    const t = this._t;
    const hh = [24, 48]
      .map((h) => `<button class="seg-btn ${h === this._histHours ? "on" : ""}" data-action="hist" data-value="${h}">${h} h</button>`)
      .join("");
    const h = this._hist;
    let body;
    if (!h) {
      body = `<div class="muted">${t.loading}</div>`;
    } else if (!h.rows.length) {
      body = `<div class="muted">${t.noHist}</div>`;
    } else {
      const R = h.rows;
      const span = h.t1 - h.t0;
      // Group consecutive rows into control phases (braking, preheating, ...).
      const runs = [];
      R.forEach((r) => {
        const g = PHASE[r.a.mode] || null;
        const last = runs[runs.length - 1];
        if (last && last.g === g) return;
        if (last) last.end = r.t;
        runs.push({ g, start: r.t, end: h.t1 });
      });
      const hours = (g) => runs.filter((r) => r.g === g).reduce((acc, r) => acc + (r.end - r.start), 0) / 3600000;
      const bands = runs
        .filter((r) => r.g)
        .map((r) => {
          const left = ((r.start - h.t0) / span) * 100;
          const w = ((r.end - r.start) / span) * 100;
          const label = `${t[r.g]} ${this._time(r.start)}–${this._time(r.end)}`;
          return `<div class="phase" style="left:${left.toFixed(3)}%;width:${w.toFixed(3)}%;background:${PHASE_COLOR[r.g]}" title="${esc(label)}"></div>`;
        })
        .join("");
      const indoorVals = R.map((r) => num(r.a.indoor_temperature)).filter((v) => v !== null);
      const minIn = indoorVals.length ? Math.min(...indoorVals) : null;
      const chart = this._lineChart(
        [
          { name: t.sIndoor, color: "var(--primary-text-color)", points: R.map((r) => [r.t, num(r.a.indoor_temperature)]), width: 2.5 },
          { name: t.sTarget, color: "var(--ps-ok)", points: R.map((r) => [r.t, num(r.a.target_temperature)]), dash: true },
        ],
        { t0: h.t0, t1: h.t1, height: 220, unit: "°", bands }
      );
      const ticks = this._ticks(h.t0, h.t1)
        .map((k) => `<span style="left:${k.left.toFixed(2)}%">${k.label}</span>`)
        .join("");
      body = `
        <div class="hist-sum">
          <div><span class="dot" style="background:${MODE_COLOR.braking}"></span>${t.braked} <b>${this._fmt(hours("braked"), 1)} h</b></div>
          <div><span class="dot" style="background:${MODE_COLOR.preheating}"></span>${t.preheated} <b>${this._fmt(hours("preheated"), 1)} h</b></div>
          <div>${t.lowestIndoor} <b>${this._fmt(minIn)}°</b></div>
        </div>
        <div class="hov">
          ${chart.replace('<div class="legend compact">', `<div class="ticks">${ticks}</div><div class="legend compact">`)}
          <div class="cursor" hidden></div>
          <div class="readout" hidden></div>
        </div>`;
    }
    return `
      <section class="card">
        <div class="row-head">
          <div><h2>${t.history}</h2><div class="small muted">${t.historySub}</div></div>
          <div class="segs">${hh}</div>
        </div>
        ${body}
      </section>`;
  }

  _onHover(ev) {
    if (this._view === "hot_water") {
      this._onHoverHotWater(ev);
      return;
    }
    const box = ev && ev.composedPath().find((n) => n.classList && n.classList.contains("hov"));
    const root = this.shadowRoot.querySelector(".hov");
    if (!root) return;
    const cur = root.querySelector(".cursor");
    const out = root.querySelector(".readout");
    if (!box || !this._hist?.rows.length) {
      cur.hidden = true;
      out.hidden = true;
      return;
    }
    const rect = root.getBoundingClientRect();
    const AXIS = 40; // px reserved for the y-axis labels
    const f = Math.min(1, Math.max(0, (ev.clientX - rect.left - AXIS) / Math.max(1, rect.width - AXIS)));
    const { t0, t1, rows } = this._hist;
    const tt = t0 + f * (t1 - t0);
    let lo = 0;
    let hi = rows.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (rows[mid].t <= tt) lo = mid;
      else hi = mid - 1;
    }
    const r = rows[lo];
    const t = this._t;
    const a = r.a;
    cur.hidden = false;
    const x = AXIS + f * (rect.width - AXIS);
    cur.style.left = `${x.toFixed(1)}px`;
    out.hidden = false;
    out.style.left = f > 0.55 ? "auto" : `${(x + 10).toFixed(1)}px`;
    out.style.right = f > 0.55 ? `${(rect.width - x + 10).toFixed(1)}px` : "auto";
    out.innerHTML = `
      <b>${this._time(tt)} · ${esc(t.modes[a.mode] || a.mode || "")}</b>
      <div>${t.sIndoor} ${this._fmt(a.indoor_temperature)}° · ${t.sTarget} ${this._fmt(a.target_temperature)}°</div>
      <div>${t.sFake} ${this._fmt(r.s)}° · ${t.sOutdoor} ${this._fmt(a.outdoor_temperature)}°</div>
      <div>${t.priceNow} ${this._fmt(a.current_price, 2)}</div>`;
  }

  _holidayDates() {
    const dt = (key) => {
      const st = this._state(key);
      const d = st && !["unknown", "unavailable", ""].includes(st.state) ? new Date(st.state) : null;
      return d && !Number.isNaN(d.getTime()) && d.getFullYear() > 1970 ? d : null;
    };
    const start = dt("holiday_start");
    const end = dt("holiday_end");
    return start && end && end > start ? { start, end } : null;
  }

  _onInput(ev) {
    const el = ev.composedPath()[0];
    const source = el?.dataset?.source;
    if (source && this._sourceDraft && Object.hasOwn(this._sourceDraft, source)) {
      this._sourceDraft[source] = el.type === "checkbox" ? el.checked : el.value;
      this._sourceFieldEdited(source);
      if (el.type === "checkbox" || source === "outdoor_source_mode" || source === "hot_water_control_mode") {
        // Checkboxes can change the layout (e.g. WaterSteer fields): rebuild
        // once; focus is restored by the render.
        this._lastSig = null;
        this._scheduleRender();
        return;
      }
      // Text, numbers and selects are patched in place, so focus, caret and
      // an open suggestion list survive while the user types or pastes.
      if (ev.type === "input" && el.dataset?.picker) this._openPicker(source, el.value, true);
      return;
    }
    const field = el?.dataset?.field;
    if (!field || !this._confirm) return;
    if (field === "mode") {
      this._confirm.useDates = el.value === "dates";
      this._confirm.error = "";
      this._refreshDialog();
    } else {
      this._confirm[field] = el.value;
      if (this._confirm.error) {
        this._confirm.error = "";
        this.shadowRoot.querySelector(".modal .err")?.remove();
      }
    }
  }

  _sourceFieldEdited(key) {
    // The user's own edit clears that field's save error, nothing else.
    const hadError = Object.hasOwn(this._sourceFieldErrors, key);
    delete this._sourceFieldErrors[key];
    if (hadError && !Object.keys(this._sourceFieldErrors).length) this._sourceError = "";
    this._sourceFeedback = "";
    const root = this.shadowRoot;
    const all = (selector) => (typeof root.querySelectorAll === "function" ? [...root.querySelectorAll(selector)] : []);
    if (hadError) {
      root.querySelector(`[data-error-field="${key}"]`)?.remove();
      root.querySelector(`#ps-source-${key}`)?.removeAttribute?.("aria-invalid");
    }
    for (const message of all("[data-source-message]")) {
      if (message.classList?.contains("source-success") || !this._sourceError) message.remove();
    }
    for (const button of all('[data-action="sources-save"], [data-action="sources-reset"]')) {
      const scope = button.dataset?.scope === "hot_water" ? "hot_water" : "pumpsteer";
      button.disabled = !this._sourceDirty(scope) || this._sourceSaving;
    }
    const noSensor = root.querySelector("[data-hw-nosensor]");
    if (noSensor) noSensor.hidden = !!String(this._sourceDraft?.hot_water_temperature_entity ?? "").trim();
    this._updateSourceHealth();
  }

  _stashSourceDraft() {
    // Keep unsaved edits per integration instance when the user switches.
    const entryId = this._entries?.[this._entryIndex]?.entry_id;
    if (!entryId || !this._sourceDraft || !this._sourceSnapshot) return;
    const changes = {};
    for (const key of Object.keys(this._sourceDraft)) {
      if (this._sourceEdited(key)) changes[key] = this._sourceDraft[key];
    }
    if (Object.keys(changes).length) this._sourceStash[entryId] = changes;
    else delete this._sourceStash[entryId];
  }

  _pickerMatches(key, query) {
    const tokens = String(query ?? "").toLowerCase().split(/\s+/).filter(Boolean);
    return this._sourceCandidates(key).filter((state) => {
      const text = `${state.attributes?.friendly_name || ""} ${state.entity_id}`.toLowerCase();
      return tokens.every((token) => text.includes(token));
    });
  }

  _openPicker(key, query, typed, active = -1) {
    const input = this.shadowRoot.querySelector(`#ps-source-${key}`);
    const list = this.shadowRoot.querySelector(`#ps-list-${key}`);
    if (!input || !list || input.disabled) return;
    // On focus every suggestion is listed; typing filters on name and entity_id.
    const filter = typed ? String(query ?? "") : "";
    const matches = this._pickerMatches(key, filter);
    const items = matches.slice(0, PICKER_LIMIT).map((state) => state.entity_id);
    this._picker = { key, query: filter, typed, items, more: matches.length > items.length, active: Math.min(active, items.length - 1) };
    this._paintPicker();
  }

  _paintPicker() {
    const p = this._picker;
    if (!p) return;
    const input = this.shadowRoot.querySelector(`#ps-source-${p.key}`);
    const list = this.shadowRoot.querySelector(`#ps-list-${p.key}`);
    if (!input || !list) return;
    const t = this._t;
    const current = String(this._sourceDraft?.[p.key] ?? "").trim();
    const options = p.items.map((entityId, i) => {
      const st = this._hass?.states?.[entityId];
      const name = st?.attributes?.friendly_name || entityId;
      const unit = st?.attributes?.unit_of_measurement || "";
      const value = st ? ` · ${st.state}${unit ? " " + unit : ""}` : "";
      return `<li id="ps-opt-${p.key}-${i}" role="option" class="picker-option${i === p.active ? " active" : ""}${entityId === current ? " current" : ""}" data-action="picker-pick" data-key="${p.key}" data-value="${esc(entityId)}" aria-selected="${i === p.active}"><span class="picker-name">${esc(name)}</span><span class="picker-meta">${esc(entityId)}${esc(value)}</span></li>`;
    }).join("");
    const note = !p.items.length ? t.pickerNone : p.more ? t.pickerMore : "";
    list.innerHTML = `${options}${note ? `<li class="picker-note" role="presentation">${esc(note)}</li>` : ""}`;
    list.hidden = false;
    input.setAttribute?.("aria-expanded", "true");
    if (p.active >= 0) {
      input.setAttribute?.("aria-activedescendant", `ps-opt-${p.key}-${p.active}`);
      this.shadowRoot.querySelector(`#ps-opt-${p.key}-${p.active}`)?.scrollIntoView?.({ block: "nearest" });
    } else {
      input.removeAttribute?.("aria-activedescendant");
    }
  }

  _closePicker(key = this._picker?.key) {
    if (!key) return;
    const list = this.shadowRoot.querySelector(`#ps-list-${key}`);
    const input = this.shadowRoot.querySelector(`#ps-source-${key}`);
    if (list) list.hidden = true;
    input?.setAttribute?.("aria-expanded", "false");
    input?.removeAttribute?.("aria-activedescendant");
    if (this._picker?.key === key) this._picker = null;
  }

  _pickEntity(key, entityId) {
    if (!this._sourceDraft || !Object.hasOwn(this._sourceDraft, key)) return;
    const input = this.shadowRoot.querySelector(`#ps-source-${key}`);
    if (input) {
      input.value = entityId;
      input.focus?.();
    }
    this._sourceDraft[key] = entityId;
    this._closePicker(key);
    this._sourceFieldEdited(key);
  }

  _onPickerFocus(ev, entering) {
    const el = ev.composedPath()[0];
    const key = el?.dataset?.picker;
    if (!key) return;
    if (entering) {
      if (!this._restoringFocus) this._openPicker(key, el.value, false);
      return;
    }
    // Delay so a tap on a suggestion is handled before the list closes.
    setTimeout(() => {
      if (this.shadowRoot.activeElement?.dataset?.picker !== key) this._closePicker(key);
    }, 150);
  }

  _onPickerKey(ev) {
    if (ev.key === "Escape" && this._themeMenuOpen) {
      ev.preventDefault();
      this._themeMenuOpen = false;
      this._paintThemeControl();
      this.shadowRoot.querySelector(".theme-btn")?.focus?.();
      return;
    }
    const el = ev.composedPath()[0];
    const key = el?.dataset?.picker;
    if (!key) return;
    const p = this._picker?.key === key ? this._picker : null;
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      if (!p) {
        this._openPicker(key, el.value, false, 0);
        return;
      }
      const n = p.items.length;
      if (!n) return;
      p.active = ev.key === "ArrowDown" ? (p.active + 1) % n : (p.active <= 0 ? n - 1 : p.active - 1);
      this._paintPicker();
    } else if (ev.key === "Enter" && p) {
      ev.preventDefault();
      if (p.active >= 0) this._pickEntity(key, p.items[p.active]);
      else this._closePicker(key);
    } else if (ev.key === "Escape" && p) {
      ev.preventDefault();
      ev.stopPropagation();
      this._closePicker(key);
    } else if (ev.key === "Tab") {
      this._closePicker(key);
    }
  }

  _refreshDialog() {
    const old = this.shadowRoot.querySelector("dialog.modal");
    if (old) old.remove();
    if (!this._confirm) return;
    this.shadowRoot.querySelector(".page")?.insertAdjacentHTML("beforeend", this._confirmDialog());
    const dlg = this.shadowRoot.querySelector("dialog.modal");
    if (!dlg) return;
    try {
      dlg.showModal(); // top layer: always centred in the viewport
    } catch (_e) {
      dlg.setAttribute("open", "");
    }
    // Native Escape closes the dialog; keep our state in step.
    dlg.addEventListener("cancel", () => {
      this._confirm = null;
      this._scheduleRender();
    });
  }

  async _confirmHoliday() {
    const c = this._confirm;
    if (!c) return;
    const hass = this._hass;
    const ids = this._ids;
    const setDt = (key, iso) => (ids[key] ? hass.callService("datetime", "set_value", { entity_id: ids[key], datetime: iso }) : null);
    const CLEARED = "1970-01-01T00:00:00+00:00"; // holiday.py treats 1970 as "no date"

    if (!c.on) {
      this._confirm = null;
      this._scheduleRender();
      await hass.callService("switch", "turn_off", { entity_id: ids.holiday });
      if (this._holidayDates()) await Promise.all([setDt("holiday_start", CLEARED), setDt("holiday_end", CLEARED)]);
      return;
    }

    if (!c.useDates) {
      this._confirm = null;
      this._scheduleRender();
      if (this._holidayDates()) await Promise.all([setDt("holiday_start", CLEARED), setDt("holiday_end", CLEARED)]);
      await hass.callService("switch", "turn_on", { entity_id: ids.holiday });
      return;
    }

    const start = c.start ? new Date(c.start) : null;
    const end = c.end ? new Date(c.end) : null;
    if (!start || !end || Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
      c.error = this._t.errMissing;
      this._refreshDialog();
      return;
    }
    if (end <= start || end.getTime() <= Date.now()) {
      c.error = this._t.errEnd;
      this._refreshDialog();
      return;
    }
    this._confirm = null;
    this._scheduleRender();
    await Promise.all([setDt("holiday_start", start.toISOString()), setDt("holiday_end", end.toISOString())]);
    // Started already: switch on now. Future start: holiday.py turns it on at the start time.
    if (start.getTime() <= Date.now()) await hass.callService("switch", "turn_on", { entity_id: ids.holiday });
  }

  _holidayPeriodText() {
    const dates = this._holidayDates();
    if (!dates) return "";
    const fmt = (d) => `${d.toLocaleDateString(this._lang, { day: "numeric", month: "short" })} ${this._time(d)}`;
    return esc(`${fmt(dates.start)} – ${fmt(dates.end)}`);
  }

  _confirmDialog() {
    const c = this._confirm;
    if (!c) return "";
    const t = this._t;
    const dates = this._holidayDates();
    const fmt = (d) => `${d.toLocaleDateString(this._lang, { day: "numeric", month: "short" })} ${this._time(d)}`;
    const canDates = !!(this._ids.holiday_start && this._ids.holiday_end);
    let body;
    let primary;
    if (!c.on) {
      const lines = [t.holidayOffText];
      if (dates) lines.push(`${t.holidayPeriod}: ${fmt(dates.start)} – ${fmt(dates.end)}`, t.holidayClears);
      body = lines.map((l) => `<p>${esc(l)}</p>`).join("");
      primary = t.holidayOffBtn;
    } else {
      const startFuture = c.useDates && c.start && new Date(c.start).getTime() > Date.now();
      const choice = canDates
        ? `<div class="radio-row" role="radiogroup">
            <label class="radio ${!c.useDates ? "on" : ""}"><input type="radio" name="ps-mode" value="manual" data-field="mode" ${!c.useDates ? "checked" : ""}>${t.holidayUntilOff}</label>
            <label class="radio ${c.useDates ? "on" : ""}"><input type="radio" name="ps-mode" value="dates" data-field="mode" ${c.useDates ? "checked" : ""}>${t.holidayWithDates}</label>
          </div>`
        : "";
      const fields = c.useDates
        ? `<div class="date-grid">
            <label>${t.holidayStart}<input type="datetime-local" data-field="start" value="${esc(c.start)}"></label>
            <label>${t.holidayEnd}<input type="datetime-local" data-field="end" value="${esc(c.end)}" min="${esc(c.start)}"></label>
          </div>
          <p>${esc(t.holidayFuture)}</p>`
        : `<p>${esc(t.holidayOnManual)}</p>`;
      body = `<p>${esc(t.holidayOnText)}</p>${choice}${fields}${c.error ? `<p class="err" role="alert">${esc(c.error)}</p>` : ""}`;
      primary = c.useDates && startFuture ? t.holidaySave : t.holidayOnBtn;
    }
    return `
      <dialog class="modal" aria-labelledby="ps-dlg-title">
        <div class="modal-in">
          <h2 id="ps-dlg-title">${c.on ? t.holidayOnTitle : t.holidayOffTitle}</h2>
          ${body}
          <div class="modal-actions">
            <button class="btn" data-action="confirm-no">${t.cancel}</button>
            <button class="btn primary" data-action="confirm-yes">${primary}</button>
          </div>
        </div>
      </dialog>`;
  }

  _helpBtn(key) {
    const open = this._helpOpen.has(key);
    return `<button class="help-btn ${open ? "on" : ""}" data-action="help" data-key="${key}" aria-expanded="${open}" aria-label="${this._t.helpLabel}">?</button>`;
  }

  _helpText(key, arg) {
    if (!this._helpOpen.has(key)) return "";
    const fn = this._t.help[key];
    return fn ? `<div class="help-text">${esc(fn(arg))}</div>` : "";
  }

  _settings() {
    const t = this._t;
    const aggr = num(this._state("aggressiveness")?.state);
    const aggrBtns = [0, 1, 2, 3, 4, 5]
      .map((n) => `<button class="seg-btn big-btn ${aggr === n ? "on accent" : ""}" data-action="aggr" data-value="${n}" aria-label="${t.aggressiveness} ${n}">${n}</button>`)
      .join("");
    const label = (key, main, sub) => `
      <div class="lbl-wrap">
        <div class="lbl-line"><span class="lbl-main">${main}</span>${this._helpBtn(key)}</div>
        ${sub ? `<div class="small muted">${sub}</div>` : ""}
      </div>`;
    const sw = (key, main, sub) => {
      const st = this._state(key);
      if (!st) return "";
      const on = st.state === "on";
      return `<div class="set-item"><div class="set-row">
          ${label(key, main, sub)}
          <button class="switch ${on ? "on" : ""}" role="switch" aria-checked="${on}" aria-label="${main}" data-action="toggle" data-key="${key}"><span></span></button>
        </div>${this._helpText(key)}</div>`;
    };
    const stepper = (key, main, sub, digits, unit = "") => {
      const st = this._state(key);
      if (!st) return "";
      return `<div class="set-item"><div class="set-row">
          ${label(key, main, sub)}
          <div class="stepper">
            <button data-action="step" data-key="${key}" data-dir="-1" aria-label="${main} −">−</button>
            <span>${this._fmt(st.state, digits)}${unit}</span>
            <button data-action="step" data-key="${key}" data-dir="1" aria-label="${main} +">+</button>
          </div>
        </div>${this._helpText(key, num(st.state))}</div>`;
    };
    return `
      <section class="card">
        <h2>${t.settings}</h2>
        ${this._state("aggressiveness") ? `
        <div class="set-block">
          <div class="row-head" style="margin-bottom:10px">
            <div class="lbl-line"><span class="lbl-main">${t.aggressiveness}</span>${this._helpBtn("aggressiveness")}</div>
            <span class="small muted">${aggr !== null ? t.aggrNames[aggr] || "" : ""}</span>
          </div>
          <div class="segs full">${aggrBtns}</div>
          ${this._helpText("aggressiveness", aggr ?? 0)}
        </div>` : ""}
        ${stepper("target_temperature", t.targetTemp, t.indoor, 1, "°")}
        ${sw("preheat", t.preheat, t.preheatSub)}
        ${sw("holiday", t.holiday, this._holidayPeriodText() || t.holidaySub)}
        ${stepper("house_inertia", t.ramp, t.rampSub, 1)}
        ${stepper("summer_threshold", t.summer, t.summerSub, 1, "°")}
      </section>`;
  }

  _render() {
    if (!this._hass) return;
    const t = this._t;
    if (this._entries === null) {
      this.shadowRoot.innerHTML = `${this._style()}<div class="page"><div class="muted">${t.loading}</div></div>`;
      return;
    }
    if (this._view === "sources" && this._hass?.user?.is_admin) {
      this._renderSources();
      return;
    }
    if (this._view === "hot_water_settings" && this._hass?.user?.is_admin) {
      this._renderHotWaterSettings();
      return;
    }
    if (this._view === "hot_water") {
      this._renderHotWater();
      return;
    }
    if (this._view === "debug") {
      this._renderDebug();
      return;
    }
    const ctrl = this._state("control");
    if (!ctrl) {
      this.shadowRoot.innerHTML = `${this._style()}<div class="page">${this._header(null)}<div class="card muted">${t.notFound}</div></div>`;
      return;
    }
    this._loadStats();
    this._loadHistory();
    const sig = this._signature();
    if (sig === this._lastSig) return;
    if (this._confirm && this.shadowRoot.querySelector(".modal")) return; // keep the open dialog intact
    this._lastSig = sig;

    const a = this._controlAttributes(ctrl);
    const mode = a.mode;
    const color = MODE_COLOR[mode] || MODE_COLOR.normal;
    const fake = num(ctrl.state);
    const out = num(a.outdoor_temperature);
    const indoor = num(a.indoor_temperature);
    const target = num(a.target_temperature);
    const outlook = this._state("outlook");
    const preheatOn = this._state("preheat")?.state === "on";
    const priceUnit = esc(a.current_price_unit || "");
    const catTxt = t[a.price_category] || "";
    const diff = (x, y) => (x !== null && y !== null ? `${x - y >= 0 ? "+" : "−"}${this._fmt(Math.abs(x - y))}°` : "");
    const updated = a.last_updated ? this._time(a.last_updated) : "–";

    const indoorSensors = this._state("indoor")?.attributes?.sensors || [];
    const indoorMixHtml = indoorSensors.length > 1
      ? `<div class="indoor-mix">${indoorSensors.map((s) => {
          const label = this._hass.states[s.entity_id]?.attributes?.friendly_name || s.entity_id;
          const pct = Math.round((num(s.effective_weight) ?? 0) * 100);
          return `<div class="mix-row${s.active ? "" : " off"}"><div class="mix-head"><span>${esc(label)}</span><span>${s.active ? `${pct}%` : t.inactiveSensor}</span></div><div class="mix-track"><div class="mix-fill" style="width:${pct}%"></div></div></div>`;
        }).join("")}</div>`
      : "";

    const entryTabs =
      (this._entries || []).length > 1
        ? `<div class="segs">${this._entries.map((e, i) => `<button class="seg-btn ${i === this._entryIndex ? "on" : ""}" data-action="entry" data-value="${i}">${esc(e.title)}</button>`).join("")}</div>`
        : "";

    this.shadowRoot.innerHTML = `
      ${this._style()}
      <div class="page">
        ${this._header({ mode, color })}
        ${this._navigation()}
        ${entryTabs}
        <div class="tiles kpis">
          <div class="card tile">
            <div class="cap">${t.toPump}</div>
            <div class="huge" style="color:${textColor(color)}">${this._fmt(fake)}°</div>
            <div class="small muted">${t.realOut} ${this._fmt(out)}° · ${diff(fake, out)}</div>
          </div>
          <div class="card tile">
            <div class="cap">${indoorSensors.length > 1 ? t.weightedIndoor : t.indoor}</div>
            <div class="huge">${this._fmt(indoor)}°</div>
            <div class="small muted">${t.target} ${this._fmt(target)}° · ${diff(indoor, target)}</div>
            ${indoorMixHtml}
          </div>
          <div class="card tile">
            <div class="cap">${t.priceNow}</div>
            <div class="huge">${this._fmt(a.current_price, 2)}<span class="unit"> ${priceUnit}</span></div>
            <div class="small" style="color:${CAT_COLOR[a.price_category] ? textColor(CAT_COLOR[a.price_category]) : "var(--secondary-text-color)"}">${catTxt} · P30 ${this._fmt(a.p30, 2)} / P80 ${this._fmt(a.p80, 2)}</div>
          </div>
          ${outlook ? `
          <div class="card tile">
            <div class="cap">${t.outlook}</div>
            <div class="huge">${this._fmt(outlook.attributes?.night_min_temp)}°</div>
            <div class="small muted">${t.nightMin} · ${esc(outlook.state)}</div>
          </div>` : ""}
        </div>

        <div class="layout">
          <main>
            <section class="card">
              <h2>${t.next24}</h2>
              ${this._priceChart(a, preheatOn)}
            </section>
            <section class="card why">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="M12 8v5"></path><path d="M12 16h.01"></path></svg>
              <div><h2>${t.why}</h2><p>${this._explain(mode, a)}</p></div>
            </section>
            ${this._historySection()}
            ${this._savingsSection()}
          </main>
          <aside>
            ${this._settings()}
            <section class="card">
              <h2>${t.status}</h2>
              <div class="stat-row"><span>${t.updated}</span><span>${updated}</span></div>
              <div class="stat-row"><span>Status</span><span>${esc(a.status || "–")}</span></div>
              <div class="stat-row"><span>${t.learning}</span><span>${this._fmt(a.thermal_confidence_percent, 0)} %</span></div>
            </section>
          </aside>
        </div>
      </div>`;

    if (this._confirm) {
      this._refreshDialog();
      this.shadowRoot.querySelector('.modal [data-action="confirm-no"]')?.focus();
    }

    const menu = this.shadowRoot.querySelector("ha-menu-button");
    if (menu) {
      menu.hass = this._hass;
      menu.narrow = this._narrow;
    }
  }

  _header(info) {
    const t = this._t;
    const pill = info
      ? `<div class="pill" style="color:${textColor(info.color)};border-color:${info.color}"><span class="dot" style="background:${info.color}"></span>${esc(t.modes[info.mode] || info.mode)}</div>`
      : "";
    return `
      <header>
        <div class="title">
          ${this._narrow ? "<ha-menu-button></ha-menu-button>" : ""}
          <h1>${t.title}</h1>
        </div>
        <div class="header-end">${pill}<div class="theme-control" data-theme-control>${this._themeControl()}</div></div>
      </header>`;
  }

  _style() {
    return `<style>
      :host {
        display: block;
        --ps-card: var(--card-background-color, #1c1f24);
        --ps-track: var(--secondary-background-color, #2a2e35);
        /* Semantic colors follow Home Assistant's theme variables first. */
        --ps-ok: var(--success-color, #3ecf8e);
        --ps-warn: var(--warning-color, #ff9f43);
        --ps-error: var(--error-color, #ef5350);
        --ps-info: var(--info-color, #4fa3ff);
        --ps-neutral: var(--secondary-text-color, #8a929c);
        --ps-violet: #a78bfa;
        --ps-cheap: var(--ps-info);
        --ps-expensive: var(--ps-warn);
        --ps-text-mix: 100%;
        --ps-ok-text: color-mix(in srgb, var(--ps-ok) var(--ps-text-mix), var(--primary-text-color));
        --ps-warn-text: color-mix(in srgb, var(--ps-warn) var(--ps-text-mix), var(--primary-text-color));
        --ps-error-text: color-mix(in srgb, var(--ps-error) var(--ps-text-mix), var(--primary-text-color));
        color-scheme: dark;
        --ps-radius: var(--ha-card-border-radius, 14px);
        background: var(--primary-background-color);
        color: var(--primary-text-color);
        min-height: 100vh;
        font-family: var(--paper-font-body1_-_font-family, Roboto, system-ui, sans-serif);
      }
      /* A forced Light/Dark choice that differs from Home Assistant's mode uses
         Home Assistant's default base palette for that mode, in this panel only. */
      :host([data-theme-override="light"]) { --primary-text-color: #212121; --secondary-text-color: #727272; --primary-background-color: #fafafa; --secondary-background-color: #e5e5e5; --card-background-color: #ffffff; --divider-color: rgba(0, 0, 0, 0.12); --disabled-color: #bdbdbd; }
      :host([data-theme-override="dark"]) { --primary-text-color: #e1e1e1; --secondary-text-color: #9b9b9b; --primary-background-color: #111111; --secondary-background-color: #282828; --card-background-color: #1c1c1c; --divider-color: rgba(225, 225, 225, 0.12); --disabled-color: #6f6f6f; }
      /* Light mode: darker text shades keep semantic text readable on light cards. */
      :host([data-theme="light"]) { --ps-text-mix: 62%; --ps-violet: #7c4dff; --ps-card: var(--card-background-color, #fff); --ps-track: var(--secondary-background-color, #eef0f3); color-scheme: light; }
      * { box-sizing: border-box; }
      .page { max-width: 1360px; margin: 0 auto; padding: clamp(12px, 3vw, 32px); display: flex; flex-direction: column; gap: 16px; }
      header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }
      .header-end { display: flex; align-items: center; gap: 8px; margin-left: auto; }
      .theme-control { position: relative; }
      .theme-btn { display: inline-flex; align-items: center; gap: 4px; min-width: 36px; height: 36px; padding: 0 8px; border: 1px solid var(--divider-color); border-radius: 999px; background: transparent; color: var(--secondary-text-color); font: inherit; font-size: 12px; cursor: pointer; }
      .theme-btn:hover, .theme-btn:focus-visible, .theme-btn[aria-expanded="true"] { color: var(--primary-text-color); background: var(--ps-track); }
      .theme-menu { position: absolute; right: 0; top: calc(100% + 6px); z-index: 30; min-width: 230px; padding: 4px; background: var(--ps-card); color: var(--primary-text-color); border: 1px solid var(--divider-color); border-radius: 10px; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.3); }
      .theme-item { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 40px; padding: 8px 10px; border: none; border-radius: 7px; background: transparent; color: inherit; font: inherit; font-size: 14px; text-align: left; cursor: pointer; }
      .theme-item:hover, .theme-item:focus-visible { background: var(--ps-track); }
      .theme-item.on { font-weight: 600; }
      .theme-check { width: 14px; color: var(--primary-color); }
      .title { display: flex; align-items: center; gap: 8px; }
      h1 { margin: 0; font-size: 24px; font-weight: 600; }
      h2 { margin: 0 0 12px; font-size: 16px; font-weight: 600; }
      .pill { display: inline-flex; align-items: center; gap: 8px; padding: 6px 14px; border-radius: 999px; border: 1px solid; font-weight: 600; font-size: 14px; }
      .dot { width: 8px; height: 8px; border-radius: 50%; }
      .card { background: var(--ps-card); border-radius: var(--ps-radius); padding: 18px; border: 1px solid var(--divider-color, transparent); box-shadow: var(--ha-card-box-shadow, none); }
      .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }
      .kpis { grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); }
      .tile .cap, .cap { font-size: 12px; color: var(--secondary-text-color); text-transform: uppercase; letter-spacing: .05em; }
      .huge { font-size: clamp(28px, 6vw, 36px); font-weight: 700; margin: 4px 0 2px; }
      .big { font-size: 26px; font-weight: 700; margin-top: 4px; }
      .unit { font-size: 15px; font-weight: 500; color: var(--secondary-text-color); }
      .small { font-size: 13px; }
      .muted { color: var(--secondary-text-color); }
      .safety-note { border-left: 4px solid var(--ps-warn); }
      .safety-note h2 { color: var(--primary-text-color); }
      .safety-note ul { margin: 8px 0 0; padding-left: 20px; }
      .safety-note li + li { margin-top: 4px; }
      .indoor-mix { margin-top: 8px; display: flex; flex-direction: column; gap: 5px; }
      .mix-row.off { opacity: 0.55; }
      .mix-head { display: flex; justify-content: space-between; gap: 8px; font-size: 12px; color: var(--secondary-text-color); }
      .mix-head span:first-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
      .mix-track { height: 4px; border-radius: 999px; background: var(--ps-track); overflow: hidden; margin-top: 2px; }
      .mix-fill { height: 100%; border-radius: 999px; background: var(--primary-color, #4dabf7); }
      .layout { display: flex; flex-wrap: wrap; gap: 16px; align-items: flex-start; }
      main { flex: 999 1 560px; min-width: 0; display: flex; flex-direction: column; gap: 16px; }
      aside { flex: 1 1 300px; min-width: 0; display: flex; flex-direction: column; gap: 16px; }
      .chart { display: grid; gap: 1px; align-items: end; height: 200px; }
      .chart .bar { border-radius: 3px 3px 1px 1px; min-width: 0; }
      .labels, .planrow { display: grid; gap: 1px; }
      .labels { margin-top: 6px; }
      .lbl { font-size: 11px; color: var(--secondary-text-color); overflow: visible; white-space: nowrap; }
      .planrow .seg { height: 10px; border-radius: 2px; }
      .legend { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 12px; font-size: 12px; color: var(--secondary-text-color); align-items: center; }
      .legend span { display: inline-flex; align-items: center; gap: 6px; }
      .legend i { width: 10px; height: 10px; border-radius: 3px; display: inline-block; }
      .legend i.dash { width: 16px; height: 0; border-top: 2px dashed var(--primary-text-color); border-radius: 0; }
      .legend .sep { width: 1px; height: 12px; background: var(--divider-color); }
      .why { display: flex; gap: 12px; align-items: flex-start; }
      .why svg { flex: none; margin-top: 2px; color: var(--secondary-text-color); }
      .why h2 { margin-bottom: 4px; font-size: 15px; }
      .why p { margin: 0; line-height: 1.55; }
      .row-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 10px; margin-bottom: 14px; }
      .row-head h2 { margin-bottom: 4px; }
      .segs { display: inline-flex; gap: 4px; background: var(--ps-track); padding: 4px; border-radius: 10px; flex-wrap: wrap; }
      .segs.full { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); width: 100%; }
      .nav-tabs { align-self: flex-start; }
      .sub-tabs { margin-top: -6px; }
      .source-row { padding: 18px 0; border-top: 1px solid var(--divider-color); }
      .source-row label { display: block; margin-bottom: 4px; }
      .source-row p { line-height: 1.55; margin: 4px 0 12px; }
      .source-input { width: 100%; min-height: 44px; padding: 10px 12px; border-radius: 9px; border: 1px solid var(--divider-color); color: var(--primary-text-color); background: var(--ps-track); font: inherit; margin-bottom: 7px; }
      .source-input:focus { outline: 2px solid var(--primary-color); outline-offset: 1px; }
      .source-input[aria-invalid="true"] { border-color: var(--ps-error); }
      .entity-picker { position: relative; }
      .weight-preview { margin: 4px 0 8px; padding: 14px; border-radius: 10px; background: var(--ps-track); }
      .weight-preview h4 { margin: 0 0 6px; font-size: 14px; }
      .weight-preview p { margin: 4px 0 8px; line-height: 1.5; }
      .wp-table { display: grid; gap: 6px; margin: 8px 0; }
      .wp-row { display: grid; grid-template-columns: minmax(0, 2fr) repeat(3, minmax(0, 1fr)); gap: 8px; align-items: center; padding: 8px 10px; border-radius: 8px; background: var(--ps-card); font-size: 13px; }
      .wp-row small { display: block; font-size: 11px; color: var(--secondary-text-color); }
      .wp-row.off { opacity: 0.75; }
      .outdoor-suggest { margin-top: 8px; padding: 10px 12px; border-radius: 10px; background: var(--ps-track); display: flex; flex-wrap: wrap; gap: 8px 12px; align-items: center; }
      .outdoor-suggest p { margin: 0; flex: 1 1 220px; }
      .wp-row.off span:nth-child(3) { color: var(--ps-warn-text); }
      .wp-name { overflow-wrap: anywhere; font-weight: 600; }
      .wp-result { font-size: 14px; }
      @media (max-width: 560px) { .wp-row { grid-template-columns: repeat(3, minmax(0, 1fr)); } .wp-name { grid-column: 1 / -1; } }
      .picker-input { padding-right: 40px; }
      .picker-clear { position: absolute; right: 6px; top: 6px; width: 32px; height: 32px; border: none; border-radius: 50%; background: transparent; color: var(--secondary-text-color); font-size: 20px; line-height: 1; cursor: pointer; }
      .picker-clear:hover, .picker-clear:focus-visible { background: var(--ps-card); color: var(--primary-text-color); }
      .picker-input:placeholder-shown ~ .picker-clear { visibility: hidden; }
      .picker-list { position: absolute; z-index: 20; left: 0; right: 0; top: calc(100% - 3px); max-height: min(320px, 50vh); overflow-y: auto; margin: 0; padding: 4px; list-style: none; background: var(--ps-card); border: 1px solid var(--divider-color); border-radius: 10px; box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35); }
      .picker-option { display: flex; flex-direction: column; gap: 2px; padding: 9px 10px; border-radius: 7px; cursor: pointer; }
      .picker-option.active, .picker-option:hover { background: var(--ps-track); }
      .picker-option.current .picker-name::after { content: " ✓"; color: var(--primary-color); }
      .picker-name { font-weight: 600; overflow-wrap: anywhere; }
      .picker-meta { font-size: 12px; color: var(--secondary-text-color); overflow-wrap: anywhere; }
      .picker-note { padding: 9px 10px; font-size: 12px; line-height: 1.45; color: var(--secondary-text-color); }
      .source-error { color: var(--ps-error-text); }
      .source-success { color: var(--ps-ok-text); }
      .source-actions { display: flex; justify-content: flex-end; gap: 8px; flex-wrap: wrap; margin-top: 18px; }
      .source-actions button:disabled { opacity: .55; cursor: not-allowed; }
      .config-group { margin: 20px 0 30px; border-top: 1px solid var(--divider-color); }
      .config-group h3 { margin: 18px 0 8px; font-size: 15px; }
      .source-status { display: inline-flex; gap: 6px; align-items: center; font-weight: 500; }
      .source-status.valid { color: var(--ps-ok-text); }
      .source-status.warning { color: var(--ps-warn-text); }
      .source-status.invalid { color: var(--ps-error-text); }
      .source-status.neutral { color: var(--secondary-text-color); }
      .source-template { width: 100%; font-family: monospace; resize: vertical; }

      .live-control-row { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; padding: 12px 0; border-top: 1px solid var(--divider-color); }
      .live-control-name { font-weight: 500; }
      .live-control-side { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 10px; }
      .live-toggle { display: inline-flex; align-items: center; justify-content: center; gap: 10px; min-width: 100px; min-height: 42px; padding: 6px 12px; border-radius: 999px; border: 1px solid var(--divider-color); background: var(--secondary-background-color); color: var(--primary-text-color); font: inherit; cursor: pointer; }
      .live-toggle.on { border-color: var(--ps-ok); }
      .live-toggle:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 3px; }
      .live-toggle:disabled { opacity: .8; cursor: not-allowed; }
      .live-toggle-track { display: block; width: 40px; height: 22px; background: var(--disabled-color, #7d858d); border-radius: 999px; padding: 3px; transition: background .15s ease; flex: none; }
      .live-toggle-thumb { display: block; width: 16px; height: 16px; background: white; border-radius: 50%; transition: transform .15s ease; }
      .live-toggle.on .live-toggle-track { background: var(--ps-ok); }
      .live-toggle.on .live-toggle-thumb { transform: translateX(18px); }
      .live-message { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; max-width: 330px; }
      .live-message.pending { color: var(--ps-warn-text); }
      .live-message.error { color: var(--ps-error-text); }
      .live-message.success { color: var(--ps-ok-text); }
      .live-spinner { display: inline-block; width: 12px; height: 12px; border: 2px solid currentColor; border-right-color: transparent; border-radius: 50%; animation: ps-live-spin .8s linear infinite; }
      @keyframes ps-live-spin { to { transform: rotate(360deg); } }
      .debug-row { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; padding: 9px 0; border-top: 1px solid var(--divider-color); overflow-wrap: anywhere; }
      .debug-row strong { text-align: right; max-width: 100%; }
      .hw-debug-table { overflow-x: auto; }
      .hw-debug-table table { width: 100%; border-collapse: collapse; font-size: 13px; color: var(--primary-text-color); }
      [data-hw-debug] h3 { font-size: 14px; margin: 16px 0 4px; }
      .hw-debug-table th, .hw-debug-table td { text-align: left; padding: 6px 8px; border-top: 1px solid var(--divider-color); overflow-wrap: anywhere; }
      [data-hw-debug] summary { cursor: pointer; padding: 2px 0; }
      .hw-debug-notice { font-weight: 600; }
      .hw-debug-changed td { font-weight: 600; background: var(--secondary-background-color); }
      .debug-raw { white-space: pre-wrap; overflow-wrap: anywhere; max-height: 60vh; overflow-y: auto; font-size: 12px; line-height: 1.5; }
      details summary { cursor: pointer; }
      .seg-btn { border: none; background: transparent; color: var(--primary-text-color); font: inherit; font-size: 13px; font-weight: 600; min-width: 52px; height: 36px; border-radius: 7px; cursor: pointer; padding: 0 10px; }
      .seg-btn.on { background: var(--ps-card); }
      .seg-btn.on.accent { background: var(--primary-color); color: var(--text-primary-color, #fff); }
      .big-btn { height: 44px; font-size: 15px; min-width: 0; }
      .chart-wrap { position: relative; }
      .collecting { margin: 4px 0 10px; }
      .sv-chart { position: relative; margin-top: 30px; }
      .sv-axis-unit { position: absolute; top: -22px; left: 0; font-size: 11px; }
      .sv-bars { position: absolute; inset: 0; display: grid; gap: 3px; }
      .sb { position: relative; min-width: 0; max-width: 36px; width: 100%; justify-self: center; }
      .sb > div { position: absolute; left: 0; right: 0; border-radius: 3px; opacity: .9; }
      .sb:hover > div { opacity: 1; }
      .sv-labels { display: grid; gap: 3px; margin: 6px 0 0 40px; font-size: 11px; color: var(--secondary-text-color); text-align: center; white-space: nowrap; }
      .chart-wrap svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; pointer-events: none; }
      .note { margin-top: 12px; }
      .set-block { margin-bottom: 8px; }
      .set-item { border-top: 1px solid var(--divider-color); }
      .set-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; min-height: 56px; padding: 6px 0; }
      .lbl-line { display: flex; align-items: center; gap: 6px; }
      .help-btn { flex: none; width: 22px; height: 22px; border-radius: 50%; border: 1px solid var(--divider-color); background: transparent; color: var(--secondary-text-color); font: inherit; font-size: 12px; font-weight: 700; cursor: pointer; padding: 0; line-height: 1; position: relative; }
      .help-btn::after { content: ""; position: absolute; inset: -11px; }
      .help-btn.on { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
      .help-text { font-size: 13px; line-height: 1.5; color: var(--secondary-text-color); background: var(--ps-track); border-radius: 8px; padding: 10px 12px; margin: 0 0 10px; }
      .set-block .help-text { margin-top: 10px; }
      .lbl-main { font-size: 14px; font-weight: 500; }
      .switch { flex: none; width: 52px; height: 30px; border-radius: 999px; border: none; padding: 3px; cursor: pointer; display: flex; justify-content: flex-start; background: var(--ps-track); }
      .switch.on { justify-content: flex-end; background: var(--primary-color); }
      .switch span { width: 24px; height: 24px; border-radius: 50%; background: #fff; display: block; }
      .stepper { display: flex; align-items: center; gap: 6px; }
      .stepper button { width: 44px; height: 44px; border: none; border-radius: 10px; background: var(--ps-track); color: var(--primary-text-color); font-size: 20px; cursor: pointer; }
      .stepper span { min-width: 48px; text-align: center; font-weight: 600; }
      .stat-row { display: flex; justify-content: space-between; gap: 12px; padding: 9px 0; border-top: 1px solid var(--divider-color); font-size: 14px; }
      .stat-row span:last-child { color: var(--secondary-text-color); text-align: right; overflow-wrap: anywhere; }
      .chart .bar.now { opacity: 1; animation: ps-pulse 1.6s ease-in-out infinite; box-shadow: 0 0 0 2px var(--primary-text-color); }
      @keyframes ps-pulse { 0%, 100% { filter: brightness(1); } 50% { filter: brightness(1.6); } }
      @media (prefers-reduced-motion: reduce) { .chart .bar.now { animation: none; } }
      .nowline { position: absolute; top: -18px; bottom: 0; width: 0; border-left: 2px solid var(--primary-text-color); pointer-events: none; }
      .nowline span { position: absolute; top: 0; left: 4px; font-size: 11px; font-weight: 600; white-space: nowrap; background: var(--ps-card); padding: 0 4px; border-radius: 4px; }
      section.card > .chart-wrap { margin-top: 22px; }
      .hov { position: relative; touch-action: pan-y; }
      .lc { position: relative; margin-left: 40px; }
      .lc svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
      .phase { position: absolute; top: 0; bottom: 0; }
      .hist-sum { display: flex; flex-wrap: wrap; gap: 8px 20px; font-size: 13px; color: var(--secondary-text-color); margin-bottom: 14px; }
      .hist-sum b { color: var(--primary-text-color); font-weight: 600; margin-left: 4px; }
      .hist-sum .dot { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; }
      .gl { position: absolute; left: 0; right: 0; border-top: 1px solid var(--divider-color); }
      .gl.zero { border-top: 1px solid var(--secondary-text-color); }
      .gl span { position: absolute; right: calc(100% + 6px); top: -8px; font-size: 11px; color: var(--secondary-text-color); white-space: nowrap; }
      .legend.compact { margin: 8px 0 0 40px; gap: 12px; }
      .ticks { position: relative; height: 16px; margin: 6px 0 0 40px; }
      .ticks span { position: absolute; transform: translateX(-50%); font-size: 11px; color: var(--secondary-text-color); }
      .cursor { position: absolute; top: 0; bottom: 52px; width: 0; border-left: 1px dashed var(--primary-text-color); pointer-events: none; }
      .readout { position: absolute; top: 8px; z-index: 2; pointer-events: none; background: var(--ps-card); border: 1px solid var(--divider-color); border-radius: 8px; padding: 8px 10px; font-size: 12px; line-height: 1.5; box-shadow: 0 4px 16px rgba(0,0,0,.25); white-space: nowrap; }
      .hw-chart { position: relative; touch-action: pan-y; outline: none; }
      .hw-chart:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 4px; border-radius: 6px; }
      .hw-plot { position: relative; margin: 0 8px 0 44px; display: flex; flex-direction: column; gap: 10px; }
      .hw-lane { position: relative; }
      .hw-lane svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: hidden; }
      .hw-lane-title { position: absolute; top: -2px; left: 4px; z-index: 1; font-size: 11px; color: var(--secondary-text-color); background: var(--ps-card); padding: 0 4px; border-radius: 4px; pointer-events: none; }
      .hw-lane-empty { position: absolute; inset: 14px 0 0 4px; display: flex; align-items: center; }
      .hw-gl em { position: absolute; right: 2px; top: -15px; font-size: 10px; font-style: normal; color: var(--secondary-text-color); white-space: nowrap; }
      .hw-th { border-top-style: dashed; }
      .hw-th.th-abs { border-top-color: var(--ps-error); }
      .hw-th.th-comfort { border-top-color: var(--ps-warn); }
      .hw-th.th-normal { border-top-color: var(--ps-ok); }
      .hw-th.th-precharge { border-top-color: var(--ps-info); }
      .hw-th.th-active { border-top-color: var(--secondary-text-color); }
      .hw-line { fill: none; stroke-width: 2; }
      .hw-line.measured { stroke: var(--primary-text-color); stroke-width: 2.2; }
      .hw-line.forecast { stroke: var(--primary-color, #4dabf7); stroke-dasharray: 6 4; stroke-width: 2.2; }
      .hw-line.baseline { stroke: var(--secondary-text-color); stroke-dasharray: 2 4; stroke-width: 1.5; }
      .hw-line.power { stroke: var(--ps-warn); }
      .hw-line.price { stroke: var(--ps-neutral); }
      .hw-band { position: absolute; top: 0; bottom: 0; }
      .hw-band span { position: absolute; top: 2px; left: 4px; font-size: 10px; font-weight: 600; white-space: nowrap; }
      .hw-window { background: color-mix(in srgb, var(--ps-ok) 16%, transparent); border-left: 2px solid var(--ps-ok); border-right: 2px solid var(--ps-ok); z-index: 0; }
      .hw-window span { color: var(--ps-ok-text); top: auto; bottom: 2px; }
      .hw-hold, .hw-row .hw-hold { background: repeating-linear-gradient(135deg, color-mix(in srgb, var(--ps-warn) 28%, transparent) 0 6px, color-mix(in srgb, var(--ps-warn) 10%, transparent) 6px 12px); }
      .hw-hold span { color: var(--ps-warn-text); }
      .hw-plot > .hw-band { z-index: 0; pointer-events: none; }
      .hw-strip { position: absolute; left: 0; right: 0; bottom: 0; height: 6px; }
      .hw-heat-step { background: var(--ps-ok); opacity: .8; }
      .hw-active { background: color-mix(in srgb, var(--ps-warn) 35%, transparent); }
      .hw-active-soft { background: color-mix(in srgb, var(--ps-warn) 12%, transparent); }
      .hw-extra { background: color-mix(in srgb, var(--ps-info) 50%, transparent); }
      .hw-hygiene { background: color-mix(in srgb, var(--ps-violet) 50%, transparent); }
      .hw-advisory { background: var(--ps-track); border-radius: 6px; margin-top: 14px; }
      .hw-row { position: absolute; left: 0; right: 0; border-top: 1px solid var(--divider-color); }
      .hw-row:first-child { border-top: none; }
      .hw-row-name { position: absolute; left: 6px; top: 50%; transform: translateY(-50%); z-index: 1; font-size: 10px; color: var(--secondary-text-color); white-space: nowrap; pointer-events: none; }
      .hw-advisory .hw-lane-title { top: -16px; }
      .hw-row .hw-band { top: 3px; bottom: 3px; border-radius: 3px; }
      .hw-marker { position: absolute; width: 10px; height: 10px; margin: -5px 0 0 -5px; border-radius: 50%; background: var(--primary-text-color); border: 2px solid var(--ps-card); z-index: 2; }
      .hw-marker span { position: absolute; left: 12px; top: -7px; font-size: 11px; font-weight: 600; background: var(--ps-card); padding: 0 3px; border-radius: 3px; white-space: nowrap; }
      .hw-now { position: absolute; top: -16px; bottom: 0; width: 0; border-left: 2px solid var(--primary-text-color); pointer-events: none; z-index: 1; }
      .hw-now span { position: absolute; top: 0; left: 4px; font-size: 11px; font-weight: 600; white-space: nowrap; background: var(--ps-card); padding: 0 4px; border-radius: 4px; }
      .hw-ticks { margin: 6px 8px 0 44px; }
      .hw-ticks b { font-weight: 600; }
      .hw-cursor { position: absolute; top: 0; bottom: 22px; width: 0; border-left: 1px dashed var(--primary-text-color); pointer-events: none; }
      .hw-note { background: var(--ps-track); border-radius: 8px; padding: 8px 12px; margin: 0 0 14px; line-height: 1.5; }
      .hw-note p { margin: 2px 0; }
      .hw-legend { margin-left: 44px; }
      .hw-key { display: inline-block; width: 16px !important; height: 10px; border-radius: 2px; }
      .hw-key.measured { height: 0 !important; border-top: 2px solid var(--primary-text-color); border-radius: 0 !important; }
      .hw-key.forecast { height: 0 !important; border-top: 2px dashed var(--primary-color, #4dabf7); border-radius: 0 !important; }
      .hw-key.baseline { height: 0 !important; border-top: 2px dotted var(--secondary-text-color); border-radius: 0 !important; }
      .hw-key.power { height: 0 !important; border-top: 2px solid var(--ps-warn); border-radius: 0 !important; }
      .hw-key.price { height: 0 !important; border-top: 2px solid var(--ps-neutral); border-radius: 0 !important; }
      .hw-key.dot { width: 10px !important; border-radius: 50% !important; background: var(--primary-text-color); }
      .hw-key.heat { background: var(--ps-ok); height: 5px; }
      .hw-key.window { background: color-mix(in srgb, var(--ps-ok) 35%, transparent); border: 1px solid var(--ps-ok); }
      .hw-key.hold { background: repeating-linear-gradient(135deg, color-mix(in srgb, var(--ps-warn) 60%, transparent) 0 3px, color-mix(in srgb, var(--ps-warn) 20%, transparent) 3px 6px); }
      .hw-key.active { background: color-mix(in srgb, var(--ps-warn) 45%, transparent); }
      .hw-key.extra { background: color-mix(in srgb, var(--ps-info) 60%, transparent); }
      .hw-key.hygiene { background: color-mix(in srgb, var(--ps-violet) 60%, transparent); }
      @media (max-width: 600px) { .hw-gl em { display: none; } }
      dialog.modal { background: var(--ps-card); color: var(--primary-text-color); border: 1px solid var(--divider-color); border-radius: var(--ps-radius); padding: 0; max-width: min(420px, calc(100vw - 32px)); width: 100%; box-shadow: 0 12px 40px rgba(0, 0, 0, .4); }
      dialog.modal::backdrop { background: rgba(0, 0, 0, .55); }
      .modal-in { padding: 22px; }
      .modal h2 { font-size: 18px; margin: 0 0 10px; }
      .modal p { margin: 0 0 10px; line-height: 1.5; color: var(--secondary-text-color); font-size: 14px; }
      .radio-row { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; background: var(--ps-track); padding: 4px; border-radius: 10px; margin: 6px 0 12px; }
      .radio { display: flex; align-items: center; justify-content: center; min-height: 40px; border-radius: 7px; font-size: 14px; font-weight: 600; cursor: pointer; text-align: center; padding: 0 8px; }
      .radio input { position: absolute; opacity: 0; pointer-events: none; }
      .radio.on { background: var(--ps-card); }
      .radio:focus-within { outline: 2px solid var(--primary-color); outline-offset: 1px; }
      .date-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 10px; margin-bottom: 10px; }
      .date-grid label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--secondary-text-color); }
      .date-grid input { min-height: 44px; border-radius: 8px; border: 1px solid var(--divider-color); background: var(--ps-track); color: var(--primary-text-color); font: inherit; padding: 0 10px; color-scheme: dark light; }
      .modal .err { color: var(--ps-error-text); }
      .modal-actions { display: flex; justify-content: flex-end; gap: 10px; margin-top: 16px; flex-wrap: wrap; }
      .btn { min-height: 44px; padding: 0 18px; border-radius: 10px; border: 1px solid var(--divider-color); background: transparent; color: var(--primary-text-color); font: inherit; font-weight: 600; cursor: pointer; }
      .btn.primary { background: var(--primary-color); border-color: var(--primary-color); color: var(--text-primary-color, #fff); }
      button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; }
    </style>`;
  }
}

if (!customElements.get("pumpsteer-panel")) {
  customElements.define("pumpsteer-panel", PumpSteerPanel);
}

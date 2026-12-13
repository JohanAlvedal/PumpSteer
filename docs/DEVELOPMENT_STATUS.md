# PumpSteer – arbetsstatus

2026-12-13 · `feature/thermal-learning-validation` · basrevision `5630f54`

**Grön testbaslinje.** Thermal K-korrigeringen och Ohmigos uppdaterade testförväntningar är verifierade lokalt. Inga kända testfel blockerar fortsatt arbete med skuggprognoser.

## Verifierat

- [sensor.py](../custom_components/pumpsteer/sensor.py) hoppar över återställning av k vid uttryckligen falsk giltighetsflagga. Diagnostikhistorik och äldre data utan flagga hanteras som tidigare. Aktiv styrning och fysisk utmatning är oförändrade av korrigeringen.
- [Återställningstesterna](../tests/test_thermal_restore.py) passerar i alla fyra fallen, inklusive ogiltigt reservvärde, giltigt k på 0,0123 och 0,05 samt äldre data utan flagga.
- Python 3.14.4 gav **792 godkända och 0 misslyckade**. Ruff check godkändes och Ruff format --check godkände samtliga 58 filer. [Tidigare baslinje och tekniskt underlag](../THERMAL_REVIEW.md).

## Bekräftat designbeslut för Ohmigo

[Temperaturupplösningen 0,1 °C](../custom_components/pumpsteer/ohmigo.py#L175) är avsiktlig och ska behållas. Revision `5630f54` ersatte avrundning till halva grader med en decimal. Sex testfall förväntade fortfarande −3,5 °C vid indata −3,3 °C.

Endast tre förväntade värden ändrades till −3,3 °C i [watchdog-testet](../tests/test_ohmigo_watchdog_safety.py#L306) och [safe mode-testerna](../tests/test_safe_mode_output.py#L100). Alla 67 tester i de två filerna passerade även separat. Kontrollerna av Active-läge, utgångsvärden, separata sändintervall och utebliven utmatning vid ogiltig utetemperatur är kvar. Verifieringen gjordes i testmiljö utan fysisk mottagare.

Relaterade säkerhetskrav finns i [#250 om keepalive](https://github.com/JohanAlvedal/PumpSteer/issues/250) och [#257 om Relay Guard](https://github.com/JohanAlvedal/PumpSteer/issues/257). Fortsatt arbete följer [arkitekturen](ARCHITECTURE.md), [designbesluten](DECISIONS.md) och [befintlig roadmap](ROADMAP.md).

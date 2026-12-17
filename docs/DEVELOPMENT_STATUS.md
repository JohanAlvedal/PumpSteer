# PumpSteer – arbetsstatus

## Relay Guard — source report clock

A change confined to source_report_clock preserves an otherwise valid write after rechecking the inputs. Other changes still revoke the grant. Offline tests cover dispatch, stabilization and verification. The full suite passed on Python 3.12–3.14. Awaiting review before submission.

## Hourly weather reuse

The two control reads and Thermal Outlook can share one per-entry weather snapshot for up to five minutes. Current outdoor readings and prices remain live. A paired offline day used 288 forecast calls instead of 8,640 with identical outputs for unchanged forecasts. Revisions may reach control up to five minutes later. Full local tests passed on Python 3.12–3.14, including expiry, gaps and fallback. Awaiting maintainer review of the refresh interval.

## PR #300 — Relay Guard source selection

Guarded writes track the selected outdoor sensor and every configured indoor sensor. Standby reports cannot block relay recovery. Tests cover both outdoor roles during dispatch, reconnect and verification, including transient loss of the selected source. Unknown selections retain both outdoor listeners.

## PR #300 — outdoor availability during configuration

Configure and full panel settings accept a live backup during a primary outage. Tests exercise both validators and the panel save payload. Single-source requirements and runtime guards remain unchanged.

## PR #300 — backup outdoor sensor

Updated against ad34014 with weighted indoor inputs and panel settings. Local Python 3.13 passed 891 tests including failback, interrupted writes and shadow interruption. Ruff checks passed. Await PR CI and maintainer review.

## Thermal confidence — mixed validation history

Measured drops now have a separate count across restarts. Earlier errors without drop data retain the sensor-resolution scale. Offline migration and refit regressions and the full suite passed on Python 3.12–3.14. Awaiting review before submission.

## Stage B — diagnostic shadow predictions

2026-12-13 · `feature/thermal-shadow-predictions` · base `aa54c14` · local review pending

- `sensor.pumpsteer` exposes one Recorder-excluded `thermal_shadow` summary. Keys `60`, `120` and `180` report predicted and observed drops, signed error (positive means faster cooling), MAE, bias, unchanged-temperature reference error and MAE, skill, and separate completion, interruption and unavailability counts. Skill is omitted as a numeric result below 0.1 °C mean absolute reference change.
- One forecast set per brake episode starts at the first qualifying observation. Each horizon uses the first qualified reading from its target through two minutes late, inclusive. Gaps over five minutes, invalid time order, loss of eligibility or restart interrupt pending targets only. Early comfort release is reported separately. Only fixed-size scores and episode metadata survive restart. A successful refit starts fresh shadow scores at the next issue.
- Existing hourly weather is frozen at issue. The first step uses current outdoor temperature. Horizons lacking consecutive forecast hours use constant outdoor temperature. Scores describe continued qualified braking and may underrepresent early releases.
- Local verification on Python 3.14.4 passed 813 tests (792 existing, 21 new), Ruff lint and format checks. Simulated cycles produced identical controller states and output requests with diagnostics enabled, disabled, or failing. No physical hardware or production accuracy was verified.
- Next decision: approve Stage B for publication and CI. No control changes or Stage C work.

## Previous baseline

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

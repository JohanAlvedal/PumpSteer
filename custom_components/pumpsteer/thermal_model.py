# thermal_model.py

"""
Empirical thermal model for PumpSteer.

The model estimates the house's observed cooling response during PumpSteer braking.
It deliberately learns only from relevant heating/braking periods; it is not intended
to accumulate general year-round household telemetry.

In PumpSteer 2.2.x the fitted model remains diagnostic with respect to control
decisions. It can predict expected temperature drop and validate those predictions,
but it does NOT directly change brake depth or state-machine decisions.
"""

from __future__ import annotations

import logging
import math
from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Deque, Optional, Sequence

from .settings import THERMAL_SHADOW_HORIZONS, THERMAL_SHADOW_TOLERANCE_MINUTES

if TYPE_CHECKING:
    from .forecast import ForecastPoint

_LOGGER = logging.getLogger(__name__)

# Minimum braking samples before the model is considered valid.
_MIN_SAMPLES = 20

# Keep learning memory bounded even if several short sessions occur before a fit.
# At approximately one sample/minute this is at most about four hours of relevant data.
_MAX_LEARNING_SAMPLES = 240

# Fallback k if insufficient braking history exists.
_FALLBACK_K = 0.05

# Plausible range for k. During PumpSteer braking the heat pump is throttled,
# not stopped (fake outdoor = real outdoor + BRAKE_DELTA_C), so the observed
# effective k can be far below a true passive cooling constant.
_K_MIN = 0.001
_K_MAX = 0.5

# Small rolling buffer used only to estimate dT/dt. This is not retained training data.
_TEMP_BUFFER_SIZE = 10

# Minimum history span before rate is considered reliable.
_MIN_RATE_WINDOW_MINUTES = 3.0

# Break temperature history and sessions across stale observations.
_MAX_TEMP_GAP_MINUTES = 5.0

# Plausible bounds for measured indoor temperature rate (°C/h).
_MIN_RATE_C_PER_HOUR = -5.0
_MAX_RATE_C_PER_HOUR = 1.0

# Validation sessions shorter than this are too sensitive to sensor noise.
_MIN_VALIDATION_SESSION_MINUTES = 10.0

# A session must be at least this long before its drop is compared with the
# prediction. Short sessions on a slow house mostly measure sensor quantization,
# and a heavy house may hold its temperature before it starts to drop.
_MIN_PREDICTION_VALIDATION_MINUTES = 60.0

# Typical indoor sensor resolution. A drop smaller than this cannot be told apart
# from zero, and it is the smallest scale prediction errors are judged against.
_SENSOR_RESOLUTION_C = 0.1

# A flat session still validates the model when the model clearly predicted a drop.
_MIN_PREDICTED_DROP_FOR_FLAT_VALIDATION_C = 0.3

# Refit an already fitted model only after enough validation shows it is wrong.
# Refitting after every session would discard each validation before it can count.
_REFIT_MIN_VALIDATED_SESSIONS = 3
_REFIT_MAE_THRESHOLD_C = 0.3

# Without real prediction validation the confidence score is capped.
_UNVALIDATED_CONFIDENCE_CAP = 0.5


@dataclass(frozen=True)
class _ShadowForecast:
    """Immutable issue-time inputs and results. Never retain live weather objects."""

    start: float
    indoor: float
    outdoor: float
    k: float
    generation: int
    factor: float
    depth: float
    floor: float
    weather: tuple[float, ...]
    predictions: tuple[tuple[float, str], ...]


@dataclass
class _ShadowScore:
    """Last outcome and running totals for one horizon, independent of confidence."""

    status: str = "idle"
    source: str | None = None
    reason: str | None = None
    last_interruption: str | None = None
    predicted: float | None = None
    actual: float | None = None
    elapsed: float | None = None
    completed: int = 0
    interrupted: int = 0
    unavailable: int = 0
    absolute: float = 0.0
    signed: float = 0.0
    reference: float = 0.0

    def issue(
        self, predicted: float | None, source: str | None, reason: str | None = None
    ) -> None:
        self.predicted = predicted
        self.source = source
        self.actual = self.elapsed = None
        self.reason = reason
        if predicted is None:
            self.status = "unavailable"
            self.unavailable += 1
        else:
            self.status = "pending"

    def interrupt(self, reason: str) -> None:
        if self.status == "pending":
            self.status = "interrupted"
            self.interrupted += 1
            self.reason = self.last_interruption = reason

    def score(self, elapsed: float, actual: float) -> None:
        error = actual - self.predicted
        self.status = "complete"
        self.elapsed = elapsed
        self.actual = actual
        self.completed += 1
        self.absolute += abs(error)
        self.signed += error
        self.reference += abs(actual)

    def diagnostics(self) -> dict:
        n = self.completed
        error = self.actual - self.predicted if self.actual is not None else None
        # Avoid dividing by a mean change below the assumed sensor resolution.
        skill = (
            1 - self.absolute / self.reference
            if n and self.reference / n >= _SENSOR_RESOLUTION_C - 1e-9
            else None
        )
        values = {
            "predicted_c": self.predicted,
            "actual_c": self.actual,
            "elapsed_min": self.elapsed,
            "error_c": error,
            "reference_error_c": abs(self.actual) if self.actual is not None else None,
            "mae_c": self.absolute / n if n else None,
            "bias_c": self.signed / n if n else None,
            "reference_mae_c": self.reference / n if n else None,
            "skill": skill,
        }
        return {
            "status": self.status,
            "source": self.source,
            "reason": self.reason,
            "last_interruption": self.last_interruption,
            "completed": n,
            "interrupted": self.interrupted,
            "unavailable": self.unavailable,
            **{
                key: round(value, 4) if value is not None else None
                for key, value in values.items()
            },
        }


@dataclass
class ThermalSample:
    """One relevant data point collected during a stable braking period."""

    indoor_temp: float
    outdoor_temp: float
    rate: float  # °C/h, negative when indoor temperature is falling


@dataclass
class _ValidationSession:
    """Small in-memory summary used to validate one relevant brake session."""

    start_time: datetime
    start_indoor: float
    prediction_k: float
    prediction_valid: bool
    outdoor_sum: float
    outdoor_samples: int
    last_time: datetime
    last_indoor: float


class ThermalModel:
    """Estimate and validate observed house cooling response during braking."""

    def __init__(self) -> None:
        self._k: float = _FALLBACK_K
        self._valid: bool = False
        self._sample_count: int = 0
        self._fit_rmse: Optional[float] = None

        # Only relevant braking samples are retained, and the buffer is bounded.
        self._samples: Deque[ThermalSample] = deque(maxlen=_MAX_LEARNING_SAMPLES)

        # Tiny rolling buffer used to estimate indoor temperature rate.
        self._temp_history: Deque[tuple[datetime, float]] = deque(
            maxlen=_TEMP_BUFFER_SIZE
        )

        # Session-level validation statistics. Raw sessions are never persisted.
        self._session: Optional[_ValidationSession] = None
        self._learning_sessions: int = 0
        self._validated_sessions: int = 0
        self._prediction_mae: Optional[float] = None
        # Mean actual drop of the validated sessions; the scale MAE is judged on.
        self._validation_mean_drop: Optional[float] = None
        self._validation_drop_count = 0
        self._last_prediction_error: Optional[float] = None
        self._last_session_duration_minutes: Optional[float] = None
        self._last_session_actual_drop: Optional[float] = None
        self._last_session_predicted_drop: Optional[float] = None

        # Issue at most once until the actual brake phase has fully ended.
        self._shadow_issued = False
        self._shadow: _ShadowForecast | None = None
        self._comfort_release: dict | None = None
        self._shadow_last = 0.0
        self._generation = 0
        self._shadow_generation = 0
        self._scores = {h: _ShadowScore() for h in THERMAL_SHADOW_HORIZONS}

    # ── Public properties ──────────────────────────────────────────────────────

    @property
    def k(self) -> float:
        """Estimated cooling rate constant in °C/h per °C delta."""
        return self._k

    @property
    def is_valid(self) -> bool:
        """True if k was fitted from relevant braking data."""
        return self._valid

    @property
    def sample_count(self) -> int:
        """Number of samples used in the most recent successful fit."""
        return self._sample_count

    @property
    def pending_samples(self) -> int:
        """Number of relevant samples waiting for the next fit."""
        return len(self._samples)

    @property
    def fit_rmse(self) -> Optional[float]:
        """RMSE of the most recent successful dT/dt fit in °C/h."""
        return self._fit_rmse

    @property
    def learning_sessions(self) -> int:
        """Number of completed relevant thermal-learning sessions."""
        return self._learning_sessions

    @property
    def validated_sessions(self) -> int:
        """Number of sessions validated using an already fitted model."""
        return self._validated_sessions

    @property
    def prediction_mae(self) -> Optional[float]:
        """Running mean absolute prediction error across validated sessions."""
        return self._prediction_mae

    @property
    def validation_mean_drop(self) -> Optional[float]:
        """Mean actual drop (°C) of the sessions that validated predictions."""
        return self._validation_mean_drop

    @property
    def validation_drop_count(self) -> int:
        """Number of measured drops contributing to the mean."""
        return self._validation_drop_count

    @property
    def relative_prediction_error(self) -> Optional[float]:
        """Prediction MAE relative to the size of the drops being predicted.

        The scale is never smaller than the sensor resolution, so a house that
        barely cools cannot look accurate just because every error is small.
        """
        if self._prediction_mae is None:
            return None
        scale = max(self._validation_mean_drop or 0.0, _SENSOR_RESOLUTION_C)
        # Legacy errors have no measured drop. Keep their resolution-scale
        # denominator instead of applying the first new drop to every error.
        missing = self._validated_sessions - self._validation_drop_count
        if missing:
            scale = (
                self._validation_drop_count * scale + missing * _SENSOR_RESOLUTION_C
            ) / self._validated_sessions
        return self._prediction_mae / scale

    def expected_drop_rate(self, indoor: float, outdoor: float) -> Optional[float]:
        """Expected indoor drop in °C/h under braking right now (k × ΔT)."""
        if not self._valid:
            return None
        try:
            delta_t = float(indoor) - float(outdoor)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(delta_t):
            return None
        return self._k * max(0.0, delta_t)

    @property
    def last_prediction_error(self) -> Optional[float]:
        """Signed error from the latest validated session: actual - predicted drop."""
        return self._last_prediction_error

    @property
    def last_session_duration_minutes(self) -> Optional[float]:
        return self._last_session_duration_minutes

    @property
    def last_session_actual_drop(self) -> Optional[float]:
        return self._last_session_actual_drop

    @property
    def last_session_predicted_drop(self) -> Optional[float]:
        return self._last_session_predicted_drop

    @property
    def validation_session_active(self) -> bool:
        return self._session is not None

    @property
    def confidence(self) -> float:
        """Return a conservative 0..1 diagnostic confidence score.

        This is intentionally a heuristic quality indicator, not a statistical
        probability. It combines fit sample count, fit residual quality, completed
        learning sessions and real prediction validation.
        """
        if not self._valid:
            return 0.0

        sample_score = min(1.0, self._sample_count / 60.0)
        fit_score = (
            0.0
            if self._fit_rmse is None
            else max(0.0, min(1.0, 1.0 - (self._fit_rmse / 1.0)))
        )
        session_score = min(1.0, self._learning_sessions / 5.0)
        relative_error = self.relative_prediction_error
        validation_score = (
            0.0 if relative_error is None else max(0.0, min(1.0, 1.0 - relative_error))
        )

        score = max(
            0.0,
            min(
                1.0,
                0.35 * sample_score
                + 0.35 * fit_score
                + 0.15 * session_score
                + 0.15 * validation_score,
            ),
        )
        # A good in-sample fit does not prove predictive accuracy.
        if self._validated_sessions == 0:
            score = min(score, _UNVALIDATED_CONFIDENCE_CAP)
        else:
            # Validation is the real test. Predictions no better than the drops
            # they predict earn no more trust than an unvalidated model.
            score = min(
                score,
                _UNVALIDATED_CONFIDENCE_CAP
                + (1.0 - _UNVALIDATED_CONFIDENCE_CAP) * validation_score,
            )
        return score

    def should_refit(self) -> bool:
        """Return True when pending samples should replace the current k.

        An unfitted model is fitted as soon as enough samples exist. A fitted
        model is kept until validation sessions show a consistent error, so
        each new k actually gets validated before it is replaced.
        """
        if len(self._samples) < _MIN_SAMPLES:
            return False
        if not self._valid:
            return True
        return (
            self._validated_sessions >= _REFIT_MIN_VALIDATED_SESSIONS
            and self._prediction_mae is not None
            and self._prediction_mae > _REFIT_MAE_THRESHOLD_C
        )

    # ── Persistence ────────────────────────────────────────────────────────────

    def restore_k(self, k: float) -> None:
        """Restore k from previously saved Home Assistant state."""
        if math.isfinite(k) and _K_MIN < k < _K_MAX:
            self._k = k
            self._valid = True
            _LOGGER.debug("ThermalModel: restored k=%.4f from state", k)
        else:
            _LOGGER.debug(
                "ThermalModel: restored k=%.4f is out of range, using fallback", k
            )

    def restore_diagnostics(
        self,
        *,
        sample_count: int = 0,
        fit_rmse: Optional[float] = None,
        learning_sessions: int = 0,
        validated_sessions: int = 0,
        prediction_mae: Optional[float] = None,
        last_prediction_error: Optional[float] = None,
        last_session_duration_minutes: Optional[float] = None,
        last_session_actual_drop: Optional[float] = None,
        last_session_predicted_drop: Optional[float] = None,
        validation_mean_drop: Optional[float] = None,
        validation_drop_count: Optional[int] = None,
    ) -> None:
        """Restore compact model-quality summaries without restoring raw samples."""
        self._sample_count = max(0, int(sample_count))
        self._fit_rmse = self._finite_or_none(fit_rmse)
        self._learning_sessions = max(0, int(learning_sessions))
        self._validated_sessions = max(0, int(validated_sessions))
        self._prediction_mae = self._finite_or_none(prediction_mae)
        self._validation_mean_drop = self._finite_or_none(validation_mean_drop)
        # Older snapshots with a mean have no separate count. Preserve their
        # existing weight. Snapshots without a mean contribute no measured drops.
        if validation_drop_count is None:
            validation_drop_count = self._validated_sessions
        if (
            self._validation_mean_drop is not None
            and type(validation_drop_count) is int
            and 0 < validation_drop_count <= self._validated_sessions
        ):
            self._validation_drop_count = validation_drop_count
        else:
            self._validation_drop_count = 0
            self._validation_mean_drop = None
        self._last_prediction_error = self._signed_finite_or_none(last_prediction_error)
        self._last_session_duration_minutes = self._finite_or_none(
            last_session_duration_minutes
        )
        self._last_session_actual_drop = self._finite_or_none(last_session_actual_drop)
        self._last_session_predicted_drop = self._finite_or_none(
            last_session_predicted_drop
        )

    @staticmethod
    def _signed_finite_or_none(value: Optional[float]) -> Optional[float]:
        if value is None:
            return None
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return None
        return numeric if math.isfinite(numeric) else None

    @staticmethod
    def _finite_or_none(value: Optional[float]) -> Optional[float]:
        if value is None:
            return None
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return None
        return numeric if math.isfinite(numeric) and numeric >= 0.0 else None

    # ── Temperature history and learning samples ───────────────────────────────

    def record_temp(self, now: datetime, indoor_temp: Optional[float]) -> None:
        """
        Record indoor temperature for later cooling-rate estimation.

        Call every polling cycle, including missing readings, so an invalid
        observation breaks the rate history instead of inventing a temperature.
        """
        if indoor_temp is None or not math.isfinite(indoor_temp):
            self._temp_history.clear()
            return
        if self._temp_history:
            elapsed_seconds = now.timestamp() - self._temp_history[-1][0].timestamp()
            if elapsed_seconds <= 0.0 or elapsed_seconds > _MAX_TEMP_GAP_MINUTES * 60:
                self._temp_history.clear()
        self._temp_history.append((now, indoor_temp))

    def reset_temp_history(self, now: datetime, indoor_temp: float) -> None:
        """Start a fresh rate window when stable thermal learning becomes eligible."""
        self._temp_history.clear()
        self._temp_history.append((now, indoor_temp))

    def collect_braking_sample(
        self,
        indoor_temp: float,
        outdoor_temp: float,
    ) -> bool:
        """Collect one relevant stable-braking sample.

        The caller is responsible for deciding whether current operating conditions
        are relevant for learning. This method still rejects noisy/non-cooling data.

        Returns True when a sample was accepted.
        """
        rate = self._compute_rate()
        if rate is None:
            return False

        # Flat and slightly rising rates are kept on purpose. With a 0.1 °C sensor
        # most short-window rates are 0 or one quantization step; dropping the
        # non-negative ones keeps only the noise that points downward and biases
        # k upwards. The bounds below still reject implausible values.
        if rate < _MIN_RATE_C_PER_HOUR or rate > _MAX_RATE_C_PER_HOUR:
            return False

        delta_t = indoor_temp - outdoor_temp
        if abs(delta_t) < 2.0:
            return False

        self._samples.append(
            ThermalSample(
                indoor_temp=indoor_temp,
                outdoor_temp=outdoor_temp,
                rate=rate,
            )
        )
        return True

    def _compute_rate(self) -> Optional[float]:
        """
        Compute indoor temperature rate of change in °C/h.

        Returns None if:
        - there are fewer than two samples
        - the history span is too short to be reliable
        """
        if len(self._temp_history) < 2:
            return None

        t_old, temp_old = self._temp_history[0]
        t_now, temp_now = self._temp_history[-1]

        dt_hours = (t_now.timestamp() - t_old.timestamp()) / 3600.0
        if dt_hours < (_MIN_RATE_WINDOW_MINUTES / 60.0):
            # Too little history — the estimate becomes noisy and unstable.
            return None

        return (temp_now - temp_old) / dt_hours

    # ── Model fitting ──────────────────────────────────────────────────────────

    def fit(self) -> bool:
        """Fit k from accumulated relevant braking samples.

        Returns True when a new valid fit was accepted.
        """
        if len(self._samples) < _MIN_SAMPLES:
            _LOGGER.debug(
                "ThermalModel: only %d relevant braking samples, keeping k=%.4f",
                len(self._samples),
                self._k,
            )
            return False

        samples = list(self._samples)
        sum_xy = 0.0
        sum_xx = 0.0
        for sample in samples:
            delta_t = sample.indoor_temp - sample.outdoor_temp
            sum_xy += sample.rate * delta_t
            sum_xx += delta_t**2

        if sum_xx < 1e-6:
            _LOGGER.debug("ThermalModel: degenerate data, skipping fit")
            return False

        k = -sum_xy / sum_xx

        if math.isfinite(k) and _K_MIN < k < _K_MAX:
            residual_sq = 0.0
            for sample in samples:
                delta_t = sample.indoor_temp - sample.outdoor_temp
                predicted_rate = -k * delta_t
                residual_sq += (sample.rate - predicted_rate) ** 2

            self._k = k
            self._valid = True
            self._generation += 1
            self._sample_count = len(samples)
            self._fit_rmse = math.sqrt(residual_sq / len(samples))

            # Prediction metrics describe the previous k and must be revalidated.
            # Keep the historical learning-session count, not the old accuracy.
            self.cancel_validation_session()
            self._validated_sessions = 0
            self._prediction_mae = None
            self._validation_drop_count = 0
            self._validation_mean_drop = None
            self._last_prediction_error = None
            self._last_session_duration_minutes = None
            self._last_session_actual_drop = None
            self._last_session_predicted_drop = None

            _LOGGER.info(
                "ThermalModel: fitted k=%.4f from %d relevant samples (RMSE=%.3f°C/h)",
                k,
                self._sample_count,
                self._fit_rmse,
            )
            self._samples.clear()
            return True

        _LOGGER.warning(
            "ThermalModel: fitted k=%.4f outside [%.3f, %.3f], keeping k=%.4f",
            k,
            _K_MIN,
            _K_MAX,
            self._k,
        )
        self._samples.clear()
        return False

    # ── Session validation ─────────────────────────────────────────────────────

    def start_validation_session(
        self,
        now: datetime,
        indoor_temp: float,
        outdoor_temp: float,
    ) -> None:
        """Start one relevant stable-braking validation session."""
        if self._session is not None:
            return

        self._session = _ValidationSession(
            start_time=now,
            start_indoor=indoor_temp,
            prediction_k=self._k,
            prediction_valid=self._valid,
            outdoor_sum=outdoor_temp,
            outdoor_samples=1,
            last_time=now,
            last_indoor=indoor_temp,
        )

    def update_validation_session(
        self, now: datetime, indoor_temp: float, outdoor_temp: float
    ) -> bool:
        """Update only contiguous observations during stable price braking."""
        session = self._session
        if session is None:
            return False
        elapsed = (now.timestamp() - session.last_time.timestamp()) / 60.0
        if (
            elapsed <= 0.0
            or elapsed > _MAX_TEMP_GAP_MINUTES
            or not all(math.isfinite(x) for x in (indoor_temp, outdoor_temp))
        ):
            self.cancel_validation_session()
            return False
        session.last_time = now
        session.last_indoor = indoor_temp
        session.outdoor_sum += outdoor_temp
        session.outdoor_samples += 1
        return True

    def end_validation_session(self, now: datetime, indoor_temp: float) -> bool:
        """Finish a session and compare predicted with actual temperature drop.

        Returns True when the session was long enough to count as a learning session.
        Validation error statistics are updated only if the model was already fitted
        when the session started.
        """
        session = self._session
        self._session = None
        if session is None:
            return False

        # Do not attribute time after the last stable-brake observation.
        duration_minutes = (
            session.last_time.timestamp() - session.start_time.timestamp()
        ) / 60.0
        if duration_minutes < _MIN_VALIDATION_SESSION_MINUTES:
            return False

        actual_drop = max(0.0, session.start_indoor - session.last_indoor)
        avg_outdoor = session.outdoor_sum / max(session.outdoor_samples, 1)
        predicted_drop = self._predict_drop_with_k(
            session.prediction_k,
            session.start_indoor,
            avg_outdoor,
            duration_minutes,
        )

        self._learning_sessions += 1
        self._last_session_duration_minutes = duration_minutes
        self._last_session_actual_drop = actual_drop
        self._last_session_predicted_drop = predicted_drop

        # Flat readings alone do not prove the model accurate, but a flat session
        # where the model predicted a clear drop is real evidence against it.
        # Only long sessions are compared: short ones mostly measure sensor noise.
        if (
            session.prediction_valid
            and duration_minutes >= _MIN_PREDICTION_VALIDATION_MINUTES
            and (
                actual_drop >= _SENSOR_RESOLUTION_C
                or predicted_drop >= _MIN_PREDICTED_DROP_FOR_FLAT_VALIDATION_C
            )
        ):
            error = actual_drop - predicted_drop
            abs_error = abs(error)
            previous_count = self._validated_sessions
            previous_total = (self._prediction_mae or 0.0) * previous_count
            self._validated_sessions += 1
            self._prediction_mae = (
                previous_total + abs_error
            ) / self._validated_sessions
            measured_total = (
                self._validation_mean_drop or 0.0
            ) * self._validation_drop_count
            self._validation_drop_count += 1
            self._validation_mean_drop = (
                measured_total + actual_drop
            ) / self._validation_drop_count
            self._last_prediction_error = error
            _LOGGER.info(
                "ThermalModel validation: duration=%.0fmin actual_drop=%.2f°C "
                "predicted_drop=%.2f°C error=%+.2f°C",
                duration_minutes,
                actual_drop,
                predicted_drop,
                error,
            )

        return True

    def cancel_validation_session(self) -> None:
        """Discard an active validation session without changing statistics."""
        self._session = None

    # ── Prediction helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _predict_drop_with_k(
        k: float,
        indoor: float,
        outdoor: float,
        duration_minutes: float,
    ) -> float:
        delta_t = max(0.0, indoor - outdoor)
        return max(0.0, k * delta_t * (duration_minutes / 60.0))

    def predict_drop(
        self,
        indoor: float,
        outdoor: float,
        duration_minutes: float,
    ) -> float:
        """Estimate indoor temperature drop for a constant outdoor temperature."""
        return self._predict_drop_with_k(
            self._k,
            indoor,
            outdoor,
            duration_minutes,
        )

    def predict_drop_profile(
        self,
        indoor: float,
        current_outdoor: float,
        future_outdoor_temps: Optional[Sequence[float]],
        duration_minutes: float,
        step_minutes: float = 60.0,
    ) -> float:
        """Estimate temperature drop using the available future outdoor profile.

        The model advances in bounded steps. When the requested duration extends past
        the available forecast, the last available outdoor temperature is held.
        """
        if duration_minutes <= 0.0:
            return 0.0

        profile = [current_outdoor]
        if future_outdoor_temps:
            profile.extend(float(value) for value in future_outdoor_temps)

        temp = indoor
        remaining = duration_minutes
        index = 0
        step_minutes = max(1.0, step_minutes)

        while remaining > 0.0:
            dt_minutes = min(step_minutes, remaining)
            outdoor = profile[min(index, len(profile) - 1)]
            delta_t = max(0.0, temp - outdoor)
            temp -= self._k * delta_t * (dt_minutes / 60.0)
            remaining -= dt_minutes
            index += 1

        return max(0.0, indoor - temp)

    def _freeze_shadow(
        self,
        timestamp: float,
        indoor: float,
        outdoor: float,
        points: Sequence[ForecastPoint],
        factor: float,
        depth: float,
        floor: float,
    ) -> _ShadowForecast:
        # The profile starts with measured outdoor temperature. Each subsequent
        # step uses the UTC hourly bin containing that step's start.
        hourly = {int(p.timestamp.timestamp() // 3600): p.outdoor_temp for p in points}
        weather = []
        for offset in range(1, max(self._scores) // 60):
            value = hourly.get(int(timestamp // 3600) + offset)
            if value is None or not math.isfinite(value):
                break
            weather.append(value)

        predictions = []
        for h in self._scores:
            if h > 60 and len(weather) >= h // 60 - 1:
                drop = self.predict_drop_profile(indoor, outdoor, weather, h)
                source = "weather_profile"
            else:
                drop = self.predict_drop(indoor, outdoor, h)
                source = "constant"
            if not math.isfinite(drop):
                raise ValueError("Non-finite shadow prediction")
            predictions.append((drop, source))
        return _ShadowForecast(
            timestamp,
            indoor,
            outdoor,
            self.k,
            self._generation,
            factor,
            depth,
            floor,
            tuple(weather),
            tuple(predictions),
        )

    def observe_shadow(
        self,
        now: datetime,
        indoor: float,
        outdoor: float,
        points: Sequence[ForecastPoint],
        factor: float,
        depth: float,
        floor: float,
    ) -> None:
        """Observe only qualified braking. Never recompute an issued prediction."""
        timestamp = now.timestamp()
        if not self._shadow_issued:
            self._shadow_issued = True
            self._comfort_release = None
            if self._shadow_generation != self._generation:
                # Start a new score cohort only when the next model is first used.
                self._scores = {h: _ShadowScore() for h in THERMAL_SHADOW_HORIZONS}
                self._shadow_generation = self._generation
            if (
                not self._valid
                or not math.isfinite(indoor)
                or not math.isfinite(outdoor)
            ):
                reason = "unfitted" if not self._valid else "missing_sensor"
                for score in self._scores.values():
                    score.issue(None, None, reason)
                return

            try:
                self._shadow = self._freeze_shadow(
                    timestamp, indoor, outdoor, points, factor, depth, floor
                )
            except Exception:
                # A partially computed set must never leave pending targets.
                for score in self._scores.values():
                    score.issue(None, None, "diagnostic_error")
                _LOGGER.exception("Could not issue thermal shadow predictions")
                return
            for score, (drop, source) in zip(
                self._scores.values(), self._shadow.predictions, strict=True
            ):
                score.issue(drop, source)
            self._shadow_last = timestamp
            return

        forecast = self._shadow
        if forecast is None:
            return
        if not 0 < timestamp - self._shadow_last <= _MAX_TEMP_GAP_MINUTES * 60:
            self.interrupt_shadow("observation_gap")
            return
        if not math.isfinite(indoor) or not math.isfinite(outdoor):
            self.interrupt_shadow("missing_sensor")
            return
        self._shadow_last = timestamp
        elapsed = (timestamp - forecast.start) / 60
        for h, score in self._scores.items():
            if score.status != "pending" or elapsed < h:
                continue
            if elapsed > h + THERMAL_SHADOW_TOLERANCE_MINUTES:
                score.interrupt("missed_target")
            else:
                score.score(elapsed, forecast.indoor - indoor)

    def record_shadow_release(self, now: datetime, indoor: float) -> None:
        """Compare a comfort release with the frozen curve, outside target MAE."""
        forecast = self._shadow
        if forecast is None:
            return
        elapsed = (now.timestamp() - forecast.start) / 60
        if not 0 < now.timestamp() - self._shadow_last <= _MAX_TEMP_GAP_MINUTES * 60:
            return
        # The existing profile is piecewise linear within each hourly step.
        previous = 0.0
        for h, (drop, source) in zip(self._scores, forecast.predictions, strict=True):
            if elapsed <= h:
                if source == "constant":
                    expected = drop * elapsed / h
                else:
                    expected = previous + (drop - previous) * (elapsed - h + 60) / 60
                predicted = forecast.indoor - expected
                self._comfort_release = {
                    "elapsed_min": round(elapsed, 2),
                    "observed_c": indoor,
                    "predicted_c": round(predicted, 4),
                    "margin_c": round(predicted - forecast.floor, 4),
                }
                return
            previous = drop

    def interrupt_shadow(self, reason: str) -> None:
        """Close outstanding targets but keep the episode latch through a hold."""
        for score in self._scores.values():
            score.interrupt(reason)
        self._shadow = None

    def end_shadow_episode(self, reason: str = "brake_ended") -> None:
        self.interrupt_shadow(reason)
        self._shadow_issued = False

    def shadow_diagnostics(self) -> dict:
        return {str(h): score.diagnostics() for h, score in self._scores.items()}

    def shadow_summary(self) -> dict:
        """Expose current scores without publishing time series or weather lists."""
        data = self.shadow_diagnostics()
        data["generation"] = self._shadow_generation
        if self._shadow is not None:
            data["start"] = self._shadow.start
            data["k"] = self._shadow.k
        if self._comfort_release is not None:
            data["comfort_release"] = self._comfort_release.copy()
        return data

    def shadow_state(self) -> dict:
        """Persist three bounded summaries, never observations or weather data."""
        return {
            "version": 1,
            "issued": self._shadow_issued,
            "generation": self._generation,
            "cohort": self._shadow_generation,
            "scores": {str(h): asdict(score) for h, score in self._scores.items()},
        }

    def restore_shadow(self, state: dict) -> None:
        """Reject invalid summaries atomically and never bridge a restart."""
        if not isinstance(state, dict) or state.get("version") != 1:
            return
        try:
            scores = {}
            for h in THERMAL_SHADOW_HORIZONS:
                score = _ShadowScore(**state["scores"][str(h)])
                counts = (
                    score.completed,
                    score.interrupted,
                    score.unavailable,
                    state["generation"],
                    state["cohort"],
                )
                if any(type(n) is not int or not 0 <= n < 2**63 for n in counts):
                    return
                if score.status not in (
                    "idle",
                    "unavailable",
                    "pending",
                    "complete",
                    "interrupted",
                ):
                    return
                if any(
                    v is not None and (not isinstance(v, str) or len(v) > 64)
                    for v in (score.source, score.reason, score.last_interruption)
                ):
                    return
                if any(
                    not math.isfinite(v)
                    for v in (score.absolute, score.signed, score.reference)
                ):
                    return
                if score.absolute < 0 or score.reference < 0:
                    return
                if any(
                    v is not None and not math.isfinite(v)
                    for v in (score.actual, score.predicted, score.elapsed)
                ):
                    return
                if (
                    score.actual is not None or score.status == "pending"
                ) and score.predicted is None:
                    return
                score.interrupt("restart")
                scores[h] = score
        except (KeyError, TypeError, ValueError, OverflowError):
            return
        self._scores = scores
        self._generation = state["generation"]
        self._shadow_generation = state["cohort"]
        self._shadow_issued = state.get("issued") is True
        self._shadow = None

    def brake_is_safe(
        self,
        indoor: float,
        outdoor: float,
        brake_duration_minutes: float,
        comfort_floor: float,
    ) -> bool:
        """Estimate whether indoor temperature remains above the comfort floor."""
        drop = self.predict_drop(indoor, outdoor, brake_duration_minutes)
        predicted = indoor - drop
        return predicted >= comfort_floor

"""Async Open-Meteo weather & compliant Nominatim reverse-geocoding services."""

from __future__ import annotations

import asyncio
import json
import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from backend.config import Settings
from backend.db.sqlite import SQLiteRepository
from backend.schemas.phase3 import WeatherFreshnessMeta, WeatherMetrics
from backend.services.resilience import InFlightDeduplicator, RequestDeadline, parse_retry_after

WMO_LABELS: dict[int, dict[str, str]] = {
    0: {"en": "Clear sky", "te": "నిర్మలమైన ఆకాశం", "hi": "साफ आसमान"},
    1: {"en": "Mainly clear", "te": "ఎక్కువగా నిర్మలం", "hi": "मुख्य रूप से साफ"},
    2: {"en": "Partly cloudy", "te": "పాక్షిక మేఘావృతం", "hi": "आंशिक बादल"},
    3: {"en": "Overcast", "te": "మేఘావృతం", "hi": "घने बादल"},
    45: {"en": "Foggy", "te": "పొగమంచు", "hi": "कोहरा"},
    48: {"en": "Dense fog", "te": "దట్టమైన పొగమంచు", "hi": "घना कोहरा"},
    51: {"en": "Light drizzle", "te": "తేలికపాటి జల్లు", "hi": "हल्की बूंदाबांदी"},
    53: {"en": "Moderate drizzle", "te": "మోస్తరు జల్లు", "hi": "मध्यम बूंदाबांदी"},
    55: {"en": "Dense drizzle", "te": "భారీ జల్లు", "hi": "तेज बूंदाबांदी"},
    61: {"en": "Slight rain", "te": "తేలికపాటి వర్షం", "hi": "हल्की बारिश"},
    63: {"en": "Moderate rain", "te": "మోస్తరు వర్షం", "hi": "मध्यम बारिश"},
    65: {"en": "Heavy rain", "te": "భారీ వర్షం", "hi": "भारी बारिश"},
    80: {"en": "Rain showers", "te": "వర్షపు జల్లులు", "hi": "बारिश की बौछारें"},
    81: {"en": "Moderate showers", "te": "మోస్తరు జల్లులు", "hi": "मध्यम बौछारें"},
    82: {"en": "Heavy showers", "te": "భారీ జల్లులు", "hi": "तेज बौछारें"},
    95: {"en": "Thunderstorm", "te": "ఉరుములతో కూడిన వర్షం", "hi": "आंधी-तूफान"},
}

STALE_SUFFIX: dict[str, str] = {
    "en": "cached",
    "te": "నిల్వ సమాచారం",
    "hi": "सहेजा गया",
}


class WeatherServiceError(RuntimeError):
    """Raised when live weather cannot be fetched and no cached entry is available."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


def normalize_lang_code(raw: str | None) -> str:
    val = (raw or "en").strip().lower()
    if val in ("te", "telugu", "తెలుగు"):
        return "te"
    if val in ("hi", "hindi", "हिन्दी", "हिंदी"):
        return "hi"
    return "en"


def validate_coordinates(lat: float | None, lon: float | None) -> tuple[float, float] | None:
    """Validate optional GPS coordinates strictly against finite WGS84 bounds."""
    if lat is None and lon is None:
        return None
    if lat is None or lon is None:
        raise ValueError("Both lat and lon must be provided together")
    if not (math.isfinite(lat) and math.isfinite(lon)):
        raise ValueError("Coordinates must be finite numbers")
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        raise ValueError("Coordinates out of valid latitude/longitude range")
    return (float(lat), float(lon))


def localized_wmo_condition(code: int, lang: str) -> str:
    entry = WMO_LABELS.get(code)
    if entry is None:
        if code in (56, 57, 66, 67):
            entry = WMO_LABELS[61]
        elif code in (71, 73, 75, 77, 85, 86):
            entry = WMO_LABELS[45]
        elif code in (96, 99):
            entry = WMO_LABELS[95]
        else:
            entry = {"en": "Changing weather", "te": "మారుతున్న వాతావరణం", "hi": "बदलता मौसम"}
    return entry.get(lang, entry["en"])


@dataclass(frozen=True)
class WeatherResult:
    """Combined location, weather metrics, and freshness metadata."""

    location: str
    is_fallback_location: bool
    lat_round: float
    lon_round: float
    wmo_code: int
    weather: WeatherMetrics
    meta: WeatherFreshnessMeta


class WeatherService:
    """Handles Open-Meteo retrieval, Nominatim reverse geocoding, and SQLite caching."""

    def __init__(
        self,
        settings: Settings,
        repo: SQLiteRepository,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self._external_client = client
        self._nominatim_lock = asyncio.Lock()
        self._last_nominatim_call: float = 0.0
        self._weather_inflight = InFlightDeduplicator(ttl_seconds=0.0)

    def local_now(self) -> datetime:
        return datetime.now(ZoneInfo(self.settings.default_timezone))

    async def _get_json(
        self,
        url: str,
        params: dict[str, Any],
        headers: dict[str, str] | None,
        timeout: float,
    ) -> dict[str, Any]:
        if self._external_client is not None:
            res = await self._external_client.get(
                url, params=params, headers=headers, timeout=timeout
            )
            res.raise_for_status()
            return dict(res.json())
        async with httpx.AsyncClient(timeout=timeout) as client:
            res = await client.get(url, params=params, headers=headers)
            res.raise_for_status()
            return dict(res.json())

    async def resolve_location_name(
        self,
        lat: float,
        lon: float,
        is_fallback: bool,
    ) -> str:
        """Resolve 'City, District' only when real coordinates were supplied."""
        if is_fallback:
            return self.settings.default_fallback_city

        lat_r = round(lat, 2)
        lon_r = round(lon, 2)
        cache_key = f"geo:{lat_r:.2f},{lon_r:.2f}"
        now_utc = datetime.now(timezone.utc)

        cached = await self.repo.get_geocode_cache(cache_key)
        if cached is not None:
            try:
                exp = datetime.fromisoformat(str(cached["expires_at"]))
                if exp > now_utc:
                    return str(cached["location_label"])
            except ValueError:
                pass

        label: str | None = None
        try:
            async with self._nominatim_lock:
                elapsed = time.monotonic() - self._last_nominatim_call
                if self._last_nominatim_call > 0 and elapsed < 1.0:
                    await asyncio.sleep(1.0 - elapsed)
                self._last_nominatim_call = time.monotonic()

                data = await self._get_json(
                    self.settings.nominatim_base_url,
                    params={
                        "format": "jsonv2",
                        "lat": f"{lat:.5f}",
                        "lon": f"{lon:.5f}",
                        "zoom": 10,
                        "addressdetails": 1,
                    },
                    headers={"User-Agent": self.settings.nominatim_user_agent},
                    timeout=5.0,
                )
            addr = data.get("address") or {}
            city = (
                addr.get("city")
                or addr.get("town")
                or addr.get("village")
                or addr.get("suburb")
                or addr.get("county")
            )
            district = addr.get("state_district") or addr.get("county") or addr.get("state")
            parts = [str(p).strip() for p in (city, district) if p and str(p).strip()]
            # Avoid "City, City" duplication
            deduped = list(dict.fromkeys(parts))
            if deduped:
                label = ", ".join(deduped[:2])
        except (httpx.HTTPError, ValueError, KeyError):
            label = None

        if not label:
            # Coordinates-only fallback when Nominatim fails (never fake a city name).
            label = f"{lat:.2f}, {lon:.2f}"
        else:
            expires_at = (
                now_utc + timedelta(seconds=self.settings.geocode_cache_ttl_seconds)
            ).isoformat()
            await self.repo.set_geocode_cache(
                cache_key=cache_key,
                lat_round=lat_r,
                lon_round=lon_r,
                location_label=label,
                expires_at=expires_at,
            )

        return label

    def _pick_rain_probability(self, payload: dict[str, Any], local_dt: datetime) -> int:
        hourly = payload.get("hourly") or {}
        times = hourly.get("time") or []
        probs = hourly.get("precipitation_probability") or []
        if not times or not probs:
            return 0
        target_prefix = local_dt.strftime("%Y-%m-%dT%H:00")
        for idx, t_str in enumerate(times):
            if str(t_str) == target_prefix and idx < len(probs) and probs[idx] is not None:
                return max(0, min(100, int(round(float(probs[idx])))))
        valid = [float(p) for p in probs[:6] if p is not None]
        return max(0, min(100, int(round(valid[0])))) if valid else 0

    async def get_weather(
        self,
        lat: float | None = None,
        lon: float | None = None,
        lang: str = "en",
    ) -> WeatherResult:
        """Fetch live/cached Open-Meteo weather with Asia/Kolkata local timing & stale transparency."""
        lang_code = normalize_lang_code(lang)
        coords = validate_coordinates(lat, lon)
        is_fallback = coords is None
        eff_lat, eff_lon = (
            coords
            if coords is not None
            else (self.settings.default_fallback_lat, self.settings.default_fallback_lon)
        )

        lat_r = round(eff_lat, 2)
        lon_r = round(eff_lon, 2)
        cache_key = f"wx:{lat_r:.2f},{lon_r:.2f}:fb={int(is_fallback)}"
        now_utc = datetime.now(timezone.utc)
        local_dt = now_utc.astimezone(ZoneInfo(self.settings.default_timezone))

        location_label = await self.resolve_location_name(eff_lat, eff_lon, is_fallback)

        cached = await self.repo.get_weather_cache(cache_key)
        if cached is not None:
            try:
                exp = datetime.fromisoformat(str(cached["expires_at"]))
                if exp > now_utc:
                    raw_payload = json.loads(str(cached["payload_json"]))
                    return self._build_result(
                        raw_payload=raw_payload,
                        location_label=location_label or str(cached["location_label"]),
                        is_fallback=is_fallback,
                        lat_r=lat_r,
                        lon_r=lon_r,
                        lang_code=lang_code,
                        freshness="cached",
                        is_stale=False,
                        fetched_at=str(cached["fetched_at"]),
                        expires_at=str(cached["expires_at"]),
                        local_dt=local_dt,
                    )
            except (ValueError, json.JSONDecodeError, KeyError):
                pass

        # Cache miss or expired -> coalesce identical grid fetches & bounded 1x jitter retry
        grid_key = InFlightDeduplicator.build_key(cache_key, lang_code)
        return await self._weather_inflight.run(
            grid_key,
            lambda: self._fetch_open_meteo_with_fallback(
                eff_lat=eff_lat,
                eff_lon=eff_lon,
                lat_r=lat_r,
                lon_r=lon_r,
                is_fallback=is_fallback,
                cache_key=cache_key,
                location_label=location_label,
                lang_code=lang_code,
                cached=cached,
                now_utc=now_utc,
                local_dt=local_dt,
            ),
        )

    async def _fetch_open_meteo_with_fallback(
        self,
        *,
        eff_lat: float,
        eff_lon: float,
        lat_r: float,
        lon_r: float,
        is_fallback: bool,
        cache_key: str,
        location_label: str,
        lang_code: str,
        cached: dict[str, Any] | None,
        now_utc: datetime,
        local_dt: datetime,
    ) -> WeatherResult:
        params: dict[str, Any] = {
            "latitude": f"{eff_lat:.4f}",
            "longitude": f"{eff_lon:.4f}",
            "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
            "hourly": "precipitation_probability",
            "wind_speed_unit": "kmh",
            "timezone": self.settings.default_timezone,
            "forecast_days": 1,
        }
        om_key = self.settings.open_meteo_api_key.get_secret_value().strip()
        if om_key:
            params["apikey"] = om_key

        deadline = RequestDeadline(self.settings.open_meteo_timeout_seconds)
        data: dict[str, Any] | None = None
        last_exc: Exception | None = None

        for attempt in range(2):
            try:
                per_timeout = deadline.remaining(cap=self.settings.open_meteo_timeout_seconds)
                data = await self._get_json(
                    self.settings.open_meteo_base_url,
                    params=params,
                    headers={"Accept": "application/json"},
                    timeout=per_timeout,
                )
                break
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                status = exc.response.status_code
                if status in (429, 500, 502, 503, 504) and attempt == 0 and deadline.has_time(0.8):
                    retry_after = parse_retry_after(exc.response.headers.get("Retry-After"))
                    await deadline.sleep_backoff(0, max_wait_seconds=1.5, retry_after=retry_after)
                    continue
                break
            except (httpx.TimeoutException, TimeoutError, httpx.HTTPError) as exc:
                last_exc = exc
                if attempt == 0 and deadline.has_time(0.8):
                    await deadline.sleep_backoff(0, max_wait_seconds=1.0)
                    continue
                break

        if data is None:
            if cached is not None:
                return self._stale_from_cache(
                    cached, location_label, is_fallback, lat_r, lon_r, lang_code, local_dt
                )
            if isinstance(last_exc, (httpx.TimeoutException, TimeoutError)):
                raise WeatherServiceError("Weather provider timed out", status_code=504) from last_exc
            raise WeatherServiceError("Unable to retrieve weather right now", status_code=502) from last_exc

        try:
            current = data.get("current") or {}
            temp_c = int(round(float(current["temperature_2m"])))
            humidity_pct = max(0, min(100, int(round(float(current["relative_humidity_2m"])))))
            wind_kmh = max(0, int(round(float(current["wind_speed_10m"]))))
            wmo_code = int(current.get("weather_code", 0))
            rain_pct = self._pick_rain_probability(data, local_dt)

            normalized_payload = {
                "temp_c": temp_c,
                "humidity_pct": humidity_pct,
                "wind_kmh": wind_kmh,
                "wmo_code": wmo_code,
                "rain_pct": rain_pct,
            }
            fetched_iso = now_utc.isoformat()
            expires_iso = (
                now_utc + timedelta(seconds=self.settings.weather_cache_ttl_seconds)
            ).isoformat()

            await self.repo.set_weather_cache(
                cache_key=cache_key,
                lat_round=lat_r,
                lon_round=lon_r,
                location_label=location_label,
                payload=normalized_payload,
                expires_at=expires_iso,
            )

            return self._build_result(
                raw_payload=normalized_payload,
                location_label=location_label,
                is_fallback=is_fallback,
                lat_r=lat_r,
                lon_r=lon_r,
                lang_code=lang_code,
                freshness="live",
                is_stale=False,
                fetched_at=fetched_iso,
                expires_at=expires_iso,
                local_dt=local_dt,
            )
        except (KeyError, TypeError, ValueError) as exc:
            if cached is not None:
                return self._stale_from_cache(cached, location_label, is_fallback, lat_r, lon_r, lang_code, local_dt)
            raise WeatherServiceError("Unable to retrieve weather right now", status_code=502) from exc

    def _stale_from_cache(
        self,
        cached: dict[str, Any],
        location_label: str,
        is_fallback: bool,
        lat_r: float,
        lon_r: float,
        lang_code: str,
        local_dt: datetime,
    ) -> WeatherResult:
        raw_payload = json.loads(str(cached["payload_json"]))
        return self._build_result(
            raw_payload=raw_payload,
            location_label=location_label or str(cached["location_label"]),
            is_fallback=is_fallback,
            lat_r=lat_r,
            lon_r=lon_r,
            lang_code=lang_code,
            freshness="stale_fallback",
            is_stale=True,
            fetched_at=str(cached["fetched_at"]),
            expires_at=str(cached["expires_at"]),
            local_dt=local_dt,
        )

    def _build_result(
        self,
        raw_payload: dict[str, Any],
        location_label: str,
        is_fallback: bool,
        lat_r: float,
        lon_r: float,
        lang_code: str,
        freshness: str,
        is_stale: bool,
        fetched_at: str,
        expires_at: str,
        local_dt: datetime,
    ) -> WeatherResult:
        wmo_code = int(raw_payload["wmo_code"])
        condition = localized_wmo_condition(wmo_code, lang_code)
        if is_stale:
            try:
                fetched_ist = datetime.fromisoformat(fetched_at).astimezone(
                    ZoneInfo(self.settings.default_timezone)
                )
                time_label = fetched_ist.strftime("%H:%M IST")
            except ValueError:
                time_label = "IST"
            condition = f"{condition} ({STALE_SUFFIX.get(lang_code, 'cached')} {time_label})"

        return WeatherResult(
            location=location_label,
            is_fallback_location=is_fallback,
            lat_round=lat_r,
            lon_round=lon_r,
            wmo_code=wmo_code,
            weather=WeatherMetrics(
                temp_c=int(raw_payload["temp_c"]),
                condition=condition,
                rain_pct=int(raw_payload["rain_pct"]),
                humidity_pct=int(raw_payload["humidity_pct"]),
                wind_kmh=int(raw_payload["wind_kmh"]),
            ),
            meta=WeatherFreshnessMeta(
                source="open-meteo",
                freshness=freshness,  # type: ignore[arg-type]
                is_stale_cache=is_stale,
                fetched_at=fetched_at,
                expires_at=expires_at,
                local_date=local_dt.date().isoformat(),
                timezone=self.settings.default_timezone,
            ),
        )

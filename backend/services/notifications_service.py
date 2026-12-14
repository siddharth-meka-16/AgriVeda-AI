"""Smart, session-scoped farming suggestions, reminders, and cautions for the Bell drawer."""

from __future__ import annotations

import json
from typing import Any

from backend.config import Settings
from backend.db.sqlite import SQLiteRepository
from backend.schemas.phase3 import NotificationItem, NotificationsResponse
from backend.services.crop_lifecycle import CropLifecycleService
from backend.services.weather_service import normalize_lang_code

_CROP_LABELS: dict[str, dict[str, str]] = {
    "tomato": {"en": "Tomato", "te": "టమాటా", "hi": "टमाटर"},
    "paddy": {"en": "Paddy", "te": "వరి", "hi": "धान"},
    "chilli": {"en": "Chilli", "te": "మిరప", "hi": "मिर्च"},
    "cotton": {"en": "Cotton", "te": "పత్తి", "hi": "कपास"},
    "maize": {"en": "Maize", "te": "మొక్కజొన్న", "hi": "मक्का"},
    "groundnut": {"en": "Groundnut", "te": "వేరుశనగ", "hi": "मूंगफली"},
    "black gram": {"en": "Black gram", "te": "మినుము", "hi": "उड़द"},
    "green gram": {"en": "Green gram", "te": "పెసర", "hi": "मूंग"},
    "red gram": {"en": "Red gram", "te": "కంది", "hi": "अरहर"},
    "bengal gram": {"en": "Bengal gram", "te": "శనగ", "hi": "चना"},
    "wheat": {"en": "Wheat", "te": "గోధుమ", "hi": "गेहूँ"},
    "soybean": {"en": "Soybean", "te": "సోయాబీన్", "hi": "सोयाबीन"},
    "sorghum": {"en": "Sorghum", "te": "జొన్న", "hi": "ज्वार"},
    "millet": {"en": "Millet", "te": "సజ్జలు", "hi": "बाजरा"},
    "okra": {"en": "Okra", "te": "బెండ", "hi": "भिंडी"},
    "mustard": {"en": "Mustard", "te": "ఆవాలు", "hi": "सरसों"},
    "sesame": {"en": "Sesame", "te": "నువ్వులు", "hi": "तिल"},
}


def _crop_label(crop_key: str, lang_code: str) -> str:
    entry = _CROP_LABELS.get(crop_key.strip().lower())
    if entry:
        return entry.get(lang_code, entry["en"])
    return crop_key.strip().capitalize() or "Crop"


_STAGE_SUGGESTIONS: dict[str, dict[str, str]] = {
    "seedling": {
        "en": "Keep {crop} beds gently moist without standing water; inspect seedling stems after irrigation.",
        "te": "{crop} నారుమడిలో నీరు నిలవకుండా తేమను సమంగా ఉంచండి; తడి తర్వాత మొక్కల కాండాలను చూడండి.",
        "hi": "{crop} की नर्सरी/पौध में जलभराव न होने दें; हल्की नमी बनाए रखें और तने की जांच करें।",
    },
    "growth": {
        "en": "Clear inter-row weeds around {crop} early so leaves get sunlight and airflow in {plot}.",
        "te": "{plot} లోని {crop} సాళ్ళలో కలుపును త్వరగా తీసి మొక్కలకు గాలి, ఎండ తగిలేలా చూడండి.",
        "hi": "{plot} में {crop} की कतारों के बीच की खरपतवार समय पर हटाएं ताकि हवा व धूप अच्छी रहे।",
    },
    "flowering": {
        "en": "Avoid water stress in {crop} during flowering; inspect buds in cool morning hours only.",
        "te": "పూత దశలో {crop} కు నీటి కొరత రాకుండా చూసి ఉదయం చల్లని వేళలో మొగ్గలను గమనించండి.",
        "hi": "फूल आने के समय {crop} में नमी की कमी न होने दें; सुबह ठंडे समय में ही निरीक्षण करें।",
    },
    "fruiting": {
        "en": "Support heavy {crop} branches in {plot} and remove damaged pods or fruits early.",
        "te": "{plot} లో కాయ బరువు ఉన్న {crop} కొమ్మలకు ఊతం ఇచ్చి పాడైన కాయలను తొలగించండి.",
        "hi": "{plot} में फल/दाने से भरी {crop} की शाखाओं को सहारा दें और खराब फल समय पर हटाएं।",
    },
    "harvest": {
        "en": "Pick dry {crop} produce after morning dew clears and keep harvest crates shaded cleanly.",
        "te": "ఉదయం మంచు ఆరిన తర్వాత {crop} కోత కోసి నీడలో శుభ్రంగా నిల్వ చేయండి.",
        "hi": "सुबह ओस सूखने के बाद ही {crop} की कटाई करें और उपज को छाया में साफ रखें।",
    },
}

_TEXT: dict[str, dict[str, str]] = {
    "en": {
        "setup_t": "Reminder: Add your crop profile",
        "setup_b": "Open My Crop and tap the top header to enter your crop, variety, and planting date for tailored suggestions and cautions.",
        "sugg_t": "Suggestion · {crop} ({plot})",
        "rem_t": "Reminder · {crop} (Day {days})",
        "rem_b": "{stage}. Watch plant vigor and soil moisture in {plot} before irrigation or inputs; ask local officer if unsure.",
        "rem2_t": "2nd crop · {crop} ({plot})",
        "rem2_b": "{stage} (Day {days}) — tap My Crop header to switch between plots.",
        "caut_rain_t": "Caution · Rain expected ({pct}%)",
        "caut_rain_b": "Delay foliar spraying on {crop} and keep furrow/bund drains clear before rain.",
        "caut_wind_t": "Caution · Strong wind ({kmh} km/h)",
        "caut_wind_b": "Avoid spraying {crop} during gusty wind to prevent chemical drift onto nearby plants.",
        "caut_heat_t": "Caution · High heat ({temp}°C)",
        "caut_heat_b": "Irrigate and inspect {crop} early morning or evening; avoid midday sprays under intense sun.",
        "caut_humid_t": "Caution · High humidity ({rh}% RH)",
        "caut_humid_b": "Damp canopy favors leaf spot or sucking pests on {crop} — check undersides of lower leaves.",
        "caut_gen_t": "Field caution · {crop}",
        "caut_gen_b": "Check drainage after watering and never apply unverified pesticide dosages — follow label or local officer guidance.",
        "crop_fallback": "your crop",
    },
    "te": {
        "setup_t": "రిమైండర్: మీ పంటను జోడించండి",
        "setup_b": "మీ పంటకు తగిన సూచనలు మరియు జాగ్రత్తల కోసం My Crop పైభాగాన్ని నొక్కి పంట, రకం మరియు నాటిన తేదీ నమోదు చేయండి.",
        "sugg_t": "సూచన · {crop} ({plot})",
        "rem_t": "రిమైండర్ · {crop} ({days}వ రోజు)",
        "rem_b": "{stage}. నీరు లేదా మందులు వాడే ముందు {plot} లో మొక్కల బలం, నేల తేమ చూడండి; సందేహం ఉంటే వ్యవసాయ అధికారిని అడగండి.",
        "rem2_t": "2వ పంట · {crop} ({plot})",
        "rem2_b": "{stage} ({days}వ రోజు) — ప్లాట్ల మధ్య మారడానికి My Crop పైభాగాన్ని నొక్కండి.",
        "caut_rain_t": "హెచ్చరిక · వర్ష సూచన ({pct}%)",
        "caut_rain_b": "వర్షం పడే అవకాశం ఉన్నందున {crop} పై పిచికారీ వాయిదా వేసి నీటి కాలువలు శుభ్రంగా ఉంచండి.",
        "caut_wind_t": "హెచ్చరిక · బలమైన గాలి ({kmh} కిమీ/గం)",
        "caut_wind_b": "బలమైన గాలిలో {crop} పై పిచికారీ చేయకండి — మందు గాలికి కొట్టుకుపోయే ప్రమాదం ఉంది.",
        "caut_heat_t": "హెచ్చరిక · అధిక వేడి ({temp}°C)",
        "caut_heat_b": "మధ్యాహ్నం ఎండలో పిచికారీ వద్దు; ఉదయం లేదా సాయంత్రం {crop} కు నీరు పెట్టండి.",
        "caut_humid_t": "హెచ్చరిక · అధిక తేమ ({rh}% RH)",
        "caut_humid_b": "తేమ ఎక్కువగా ఉంటే {crop} కింది ఆకులపై మచ్చలు లేదా రసం పీల్చే పురుగులు రావచ్చు — పరిశీలించండి.",
        "caut_gen_t": "జాగ్రత్త · {crop}",
        "caut_gen_b": "తడి తర్వాత నీరు నిలవకుండా చూడండి మరియు నిర్ధారణ లేని మందుల మోతాదులు వాడకండి.",
        "crop_fallback": "మీ పంట",
    },
    "hi": {
        "setup_t": "रिमाइंडर: अपनी फसल जोड़ें",
        "setup_b": "सटीक सुझाव व सावधानियों के लिए My Crop के ऊपर टैप करके फसल, किस्म और रोपाई की तिथि दर्ज करें।",
        "sugg_t": "सुझाव · {crop} ({plot})",
        "rem_t": "रिमाइंडर · {crop} (दिन {days})",
        "rem_b": "{stage}। सिंचाई या छिड़काव से पहले {plot} में पौधों की सेहत व नमी जांचें; संदेह हो तो कृषि अधिकारी से पूछें।",
        "rem2_t": "दूसरी फसल · {crop} ({plot})",
        "rem2_b": "{stage} (दिन {days}) — प्लॉट बदलने के लिए My Crop हेडर पर टैप करें।",
        "caut_rain_t": "सावधानी · बारिश की संभावना ({pct}%)",
        "caut_rain_b": "बारिश से पहले {crop} पर छिड़काव टालें और खेत की जल निकासी नालियां साफ रखें।",
        "caut_wind_t": "सावधानी · तेज हवा ({kmh} किमी/घं)",
        "caut_wind_b": "तेज हवा में {crop} पर छिड़काव न करें, इससे दवा उड़कर दूसरी फसलों पर जा सकती है।",
        "caut_heat_t": "सावधानी · तेज गर्मी ({temp}°C)",
        "caut_heat_b": "{crop} में सिंचाई सुबह जल्दी या शाम को करें; दोपहर की तेज धूप में छिड़काव टालें।",
        "caut_humid_t": "सावधानी · अधिक नमी ({rh}% RH)",
        "caut_humid_b": "उमस भरे मौसम में {crop} की निचली पत्तियों पर धब्बे व रस चूसने वाले कीट जांचें।",
        "caut_gen_t": "खेत सावधानी · {crop}",
        "caut_gen_b": "सिंचाई के बाद जल निकासी जांचें और बिना प्रमाणित मात्रा के कोई भी दवा न डालें।",
        "crop_fallback": "आपकी फसल",
    },
}


class NotificationsService:
    """Computes and persists concise crop/stage/weather suggestions, reminders, and cautions."""

    def __init__(
        self,
        settings: Settings,
        repo: SQLiteRepository,
        crop_service: CropLifecycleService,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.crop_service = crop_service

    async def _get_cached_weather(self) -> dict[str, Any] | None:
        lat_r = round(self.settings.default_fallback_lat, 2)
        lon_r = round(self.settings.default_fallback_lon, 2)
        cached = await self.repo.get_weather_cache(f"wx:{lat_r:.2f},{lon_r:.2f}:fb=1")
        if not cached:
            return None
        try:
            return dict(json.loads(str(cached["payload_json"])))
        except (ValueError, TypeError, json.JSONDecodeError):
            return None

    async def get_notifications(
        self,
        session_id: str,
        lang: str = "en",
    ) -> NotificationsResponse:
        lang_code = normalize_lang_code(lang)
        t = _TEXT[lang_code]
        timeline = await self.crop_service.get_timeline(session_id=session_id, lang=lang_code)
        all_crops = await self.crop_service.list_crops(session_id=session_id, lang=lang_code)
        today_str = timeline.local_date

        # Build exact current advisory set (Suggestion + Reminder + Caution + optional 2nd crop)
        entries: list[tuple[str, str, str, str]] = []
        active_crop_label = t["crop_fallback"]

        if not timeline.has_profile or timeline.crop_profile is None:
            entries.append(
                ("crop_setup_needed", t["setup_t"], t["setup_b"], "crop_setup")
            )
        else:
            cp = timeline.crop_profile
            crop_name = _crop_label(cp.crop_name, lang_code)
            active_crop_label = crop_name
            plot = cp.plot_label or "Plot 1"
            stage_key = timeline.stage_key or "seedling"
            stage_label = timeline.stage_label or stage_key.capitalize()

            # 1. Stage-specific agronomic suggestion (no task duplication)
            sugg_tmpl = _STAGE_SUGGESTIONS.get(stage_key, _STAGE_SUGGESTIONS["seedling"])[lang_code]
            entries.append(
                (
                    f"suggestion:{cp.crop_name}:{plot}:{stage_key}",
                    t["sugg_t"].format(crop=crop_name, plot=plot),
                    sugg_tmpl.format(crop=crop_name, plot=plot),
                    "suggestion",
                )
            )

            # 2. Growth-stage & observation reminder
            entries.append(
                (
                    f"reminder:{cp.crop_name}:{plot}:{stage_key}",
                    t["rem_t"].format(crop=crop_name, days=timeline.days_since_planting or 0),
                    t["rem_b"].format(stage=stage_label, plot=plot),
                    "reminder",
                )
            )

            # Optional 2nd crop/plot reminder (concise summary of inactive plot)
            other_crops = [c for c in all_crops.crops if not c.is_active]
            if other_crops:
                second = other_crops[0]
                sec_name = _crop_label(second.crop_name, lang_code)
                entries.append(
                    (
                        f"reminder2:{second.crop_name}:{second.plot_label}:{second.stage_key}",
                        t["rem2_t"].format(crop=sec_name, plot=second.plot_label),
                        t["rem2_b"].format(
                            stage=second.stage_label,
                            days=second.days_since_planting,
                        ),
                        "reminder",
                    )
                )

        # 3. Weather / Spray / Pest Caution from real cached Open-Meteo metrics
        wx = await self._get_cached_weather()
        if wx is not None:
            rain_pct = int(wx.get("rain_pct", 0))
            wind_kmh = int(wx.get("wind_kmh", 0))
            temp_c = int(wx.get("temp_c", 0))
            humidity_pct = int(wx.get("humidity_pct", 0))
            if rain_pct >= 50:
                entries.append(
                    (
                        f"caution:rain:{active_crop_label}",
                        t["caut_rain_t"].format(pct=rain_pct),
                        t["caut_rain_b"].format(crop=active_crop_label),
                        "caution",
                    )
                )
            elif wind_kmh >= 15:
                entries.append(
                    (
                        f"caution:wind:{active_crop_label}",
                        t["caut_wind_t"].format(kmh=wind_kmh),
                        t["caut_wind_b"].format(crop=active_crop_label),
                        "caution",
                    )
                )
            elif temp_c >= 35:
                entries.append(
                    (
                        f"caution:heat:{active_crop_label}",
                        t["caut_heat_t"].format(temp=temp_c),
                        t["caut_heat_b"].format(crop=active_crop_label),
                        "caution",
                    )
                )
            elif humidity_pct >= 65:
                entries.append(
                    (
                        f"caution:humid:{active_crop_label}",
                        t["caut_humid_t"].format(rh=humidity_pct),
                        t["caut_humid_b"].format(crop=active_crop_label),
                        "caution",
                    )
                )
            else:
                entries.append(
                    (
                        f"caution:field:{active_crop_label}",
                        t["caut_gen_t"].format(crop=active_crop_label),
                        t["caut_gen_b"].format(crop=active_crop_label),
                        "caution",
                    )
                )
        else:
            entries.append(
                (
                    f"caution:field:{active_crop_label}",
                    t["caut_gen_t"].format(crop=active_crop_label),
                    t["caut_gen_b"].format(crop=active_crop_label),
                    "caution",
                )
            )

        # Persist current entries & remove stale items from deleted/replaced crops or past days
        active_keys = [k for k, *_ in entries]
        for dedup_key, title, body, category in entries:
            await self.repo.sync_notification(
                session_id=session_id,
                event_date=today_str,
                dedup_key=dedup_key,
                title=title,
                body=body,
                category=category,
            )
        await self.repo.prune_stale_notifications(
            session_id=session_id,
            event_date=today_str,
            active_keys=active_keys,
        )

        rows = await self.repo.list_notifications(session_id=session_id, event_date=today_str, limit=10)
        items = [
            NotificationItem(
                id=int(r["id"]),
                title=str(r["title"]),
                body=str(r["body"]),
                category=str(r["category"]),
                is_read=bool(r["is_read"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]
        unread_count = sum(1 for item in items if not item.is_read)
        return NotificationsResponse(
            language=lang_code,
            unread_count=unread_count,
            items=items,
        )

    async def mark_read(
        self,
        session_id: str,
        ids: list[int] | None = None,
        lang: str = "en",
    ) -> tuple[int, int]:
        marked = await self.repo.mark_notifications_read(session_id, ids)
        rows = await self.repo.list_notifications(
            session_id=session_id,
            event_date=self.crop_service.today_local_date().isoformat(),
            limit=20,
        )
        unread = sum(1 for r in rows if not bool(r["is_read"]))
        return marked, unread

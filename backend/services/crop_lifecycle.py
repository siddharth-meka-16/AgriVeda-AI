"""Deterministic crop lifecycle estimation and crop-specific smart daily tasks (Asia/Kolkata)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from backend.config import Settings
from backend.db.sqlite import SQLiteRepository
from backend.schemas.phase3 import (
    CropListResponse,
    CropProfileListItem,
    CropProfileSummary,
    CropTimelineResponse,
    DailyTaskItem,
    TaskToggleResponse,
)
from backend.services.weather_service import normalize_lang_code

FRONTEND_LIMITATION_NOTE = (
    "Stage and task guidance are estimates derived from planting date, crop variety, and "
    "available local conditions; verify directly on field plants."
)

ESTIMATE_NOTE: dict[str, str] = {
    "en": "Estimated stage based on crop, variety, planting date & local conditions — verify in the field.",
    "te": "పంట, రకం, నాటిన తేదీ మరియు స్థానిక వాతావరణం ఆధారంగా అంచనా దశ — పొలంలో నేరుగా సరిచూడండి.",
    "hi": "फसल, किस्म, रोपाई तिथि और स्थानीय मौसम के आधार पर अनुमानित अवस्था — खेत में जांच करें।",
}

ESTIMATE_PREFIX: dict[str, str] = {
    "en": "Est.",
    "te": "అంచనా:",
    "hi": "अनुमानित:",
}

STAGE_LABELS: dict[str, dict[str, str]] = {
    "seedling": {
        "en": "Seedling stage",
        "te": "నారు దశ",
        "hi": "अंकुरण अवस्था",
    },
    "growth": {
        "en": "Vegetative growth",
        "te": "పెరుగుదల దశ",
        "hi": "वानस्पतिक वृद्धि",
    },
    "flowering": {
        "en": "Flowering stage",
        "te": "పూత దశ",
        "hi": "फूल आने की अवस्था",
    },
    "fruiting": {
        "en": "Fruiting & grain fill",
        "te": "కాయ / గింజ పెరుగుదల",
        "hi": "फल और दाने भरने की अवस्था",
    },
    "harvest": {
        "en": "Maturity & harvest",
        "te": "పక్వత & కోత దశ",
        "hi": "पकने और कटाई की अवस्था",
    },
}

# Verified crop calendars aligned with TNAU / PPQS / ICAR cultivation durations
CROP_STAGE_WINDOWS: dict[str, tuple[tuple[str, int, int], ...]] = {
    "tomato": (
        ("seedling", 0, 20),
        ("growth", 21, 40),
        ("flowering", 41, 65),
        ("fruiting", 66, 95),
        ("harvest", 96, 150),
    ),
    "paddy": (
        ("seedling", 0, 20),
        ("growth", 21, 50),
        ("flowering", 51, 80),
        ("fruiting", 81, 110),
        ("harvest", 111, 160),
    ),
    "chilli": (
        ("seedling", 0, 25),
        ("growth", 26, 55),
        ("flowering", 56, 85),
        ("fruiting", 86, 120),
        ("harvest", 121, 180),
    ),
    "cotton": (
        ("seedling", 0, 25),
        ("growth", 26, 60),
        ("flowering", 61, 95),
        ("fruiting", 96, 140),
        ("harvest", 141, 190),
    ),
    "maize": (
        ("seedling", 0, 15),
        ("growth", 16, 45),
        ("flowering", 46, 65),
        ("fruiting", 66, 90),
        ("harvest", 91, 130),
    ),
    "groundnut": (
        ("seedling", 0, 15),
        ("growth", 16, 35),
        ("flowering", 36, 65),
        ("fruiting", 66, 100),
        ("harvest", 101, 135),
    ),
    "black gram": (
        ("seedling", 0, 12),
        ("growth", 13, 28),
        ("flowering", 29, 45),
        ("fruiting", 46, 62),
        ("harvest", 63, 85),
    ),
    "green gram": (
        ("seedling", 0, 12),
        ("growth", 13, 26),
        ("flowering", 27, 42),
        ("fruiting", 43, 58),
        ("harvest", 59, 80),
    ),
    "red gram": (
        ("seedling", 0, 20),
        ("growth", 21, 60),
        ("flowering", 61, 95),
        ("fruiting", 96, 135),
        ("harvest", 136, 175),
    ),
    "bengal gram": (
        ("seedling", 0, 15),
        ("growth", 16, 40),
        ("flowering", 41, 65),
        ("fruiting", 66, 90),
        ("harvest", 91, 120),
    ),
    "wheat": (
        ("seedling", 0, 20),
        ("growth", 21, 55),
        ("flowering", 56, 80),
        ("fruiting", 81, 105),
        ("harvest", 106, 135),
    ),
    "soybean": (
        ("seedling", 0, 15),
        ("growth", 16, 35),
        ("flowering", 36, 58),
        ("fruiting", 59, 85),
        ("harvest", 86, 110),
    ),
    "sorghum": (
        ("seedling", 0, 15),
        ("growth", 16, 45),
        ("flowering", 46, 68),
        ("fruiting", 69, 95),
        ("harvest", 96, 120),
    ),
    "millet": (
        ("seedling", 0, 12),
        ("growth", 13, 35),
        ("flowering", 36, 55),
        ("fruiting", 56, 78),
        ("harvest", 79, 105),
    ),
    "okra": (
        ("seedling", 0, 14),
        ("growth", 15, 32),
        ("flowering", 33, 50),
        ("fruiting", 51, 75),
        ("harvest", 76, 105),
    ),
    "mustard": (
        ("seedling", 0, 15),
        ("growth", 16, 42),
        ("flowering", 43, 68),
        ("fruiting", 69, 95),
        ("harvest", 96, 125),
    ),
    "sesame": (
        ("seedling", 0, 12),
        ("growth", 13, 30),
        ("flowering", 31, 50),
        ("fruiting", 51, 72),
        ("harvest", 73, 95),
    ),
}

TIME_SUBTITLES: dict[str, dict[str, str]] = {
    "morning": {"en": "Morning", "te": "ఉదయం", "hi": "सुबह"},
    "evening": {"en": "Evening", "te": "సాయంత్రం", "hi": "शाम"},
}

# Fallback stage tasks when a secondary crop isn't explicitly listed in CROP_SPECIFIC_TASKS
STAGE_TASK_TEMPLATES: dict[str, tuple[dict[str, str], dict[str, str]]] = {
    "seedling": (
        {
            "key": "t0",
            "category": "moisture",
            "en": "Check seedling bed moisture",
            "te": "నారుమడి తేమను పరిశీలించండి",
            "hi": "नर्सरी की नमी जांचें",
        },
        {
            "key": "t1",
            "category": "pest",
            "en": "Check seedlings for damping off",
            "te": "నారుపై ఎండు తెగులు చూడండి",
            "hi": "पौध में गलन रोग देखें",
        },
    ),
    "growth": (
        {
            "key": "t0",
            "category": "moisture",
            "en": "Check root-zone moisture & weeds",
            "te": "వేరు వద్ద తేమ & కలుపు చూడండి",
            "hi": "जड़ क्षेत्र की नमी व खरपतवार देखें",
        },
        {
            "key": "t1",
            "category": "pest",
            "en": "Inspect new leaves for sucking pests",
            "te": "లేత ఆకులపై పురుగులను చూడండి",
            "hi": "नई पत्तियों पर रस चूसक कीट देखें",
        },
    ),
    "flowering": (
        {
            "key": "t0",
            "category": "moisture",
            "en": "Keep steady moisture for flowering",
            "te": "పూతకు సరిపడా తేమ ఉంచండి",
            "hi": "फूल के लिए संतुलित नमी रखें",
        },
        {
            "key": "t1",
            "category": "pest",
            "en": "Inspect flowers & lower leaves",
            "te": "పూలు & దిగువ ఆకులు పరిశీలించండి",
            "hi": "फूल और निचली पत्तियां जांचें",
        },
    ),
    "fruiting": (
        {
            "key": "t0",
            "category": "moisture",
            "en": "Check irrigation uniformity",
            "te": "నీటిపారుదల సమానంగా ఉందో చూడండి",
            "hi": "सिंचाई की समानता जांचें",
        },
        {
            "key": "t1",
            "category": "pest",
            "en": "Check developing pods/fruits for borers",
            "te": "కాయలపై తొలుచు పురుగులను చూడండి",
            "hi": "फल व फली पर छेदक कीट देखें",
        },
    ),
    "harvest": (
        {
            "key": "t0",
            "category": "harvest",
            "en": "Inspect maturity & field dryness",
            "te": "పంట పక్వత & పొలం తడి చూడండి",
            "hi": "पकने की स्थिति व खेत सूखापन देखें",
        },
        {
            "key": "t1",
            "category": "harvest",
            "en": "Plan clean harvest handling",
            "te": "శుభ్రమైన కోత ఏర్పాట్లు చూడండి",
            "hi": "साफ-सुथरी कटाई की तैयारी करें",
        },
    ),
}

# Crop-specific, stage-specific smart daily tasks (distinct per crop + stage)
CROP_SPECIFIC_TASKS: dict[str, dict[str, tuple[dict[str, str], dict[str, str]]]] = {
    "tomato": {
        "seedling": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Check tomato nursery moisture & shade",
                "te": "టమాటా నారు తేమ & నీడ చూడండి",
                "hi": "टमाटर नर्सरी की नमी व छांव देखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Check tomato stems for damping off",
                "te": "టమాటా నారు కాండం కుళ్ళు చూడండి",
                "hi": "टमाटर पौध के तने में गलन देखें",
            },
        ),
        "growth": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Check tomato staking & mulch moisture",
                "te": "టమాటా ఊతం & మొదలు తేమ చూడండి",
                "hi": "टमाटर सहारा व जड़ की नमी जांचें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Check lower tomato leaves for leaf curl",
                "te": "టమాటా కింది ఆకుల ముడత చూడండి",
                "hi": "टमाटर की निचली पत्तियों में मरोड़ देखें",
            },
        ),
        "flowering": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Water tomato roots evenly for fruit set",
                "te": "టమాటా పూత నిలవడానికి సమంగా నీరు పెట్టండి",
                "hi": "टमाटर में फूल लगने हेतु समान सिंचाई करें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Inspect tomato flowers & early blight spots",
                "te": "టమాటా పూలు & ఆకు మచ్చలు చూడండి",
                "hi": "टमाटर के फूल और अगेती झुलसा धब्बे देखें",
            },
        ),
        "fruiting": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Keep tomato root moisture steady (no cracking)",
                "te": "టమాటా కాయలు పగలకుండా తేమ సమంగా ఉంచండి",
                "hi": "टमाटर फल फटने से रोकने को स्थिर नमी रखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Inspect green tomatoes for fruit borer holes",
                "te": "టమాటా కాయలపై తొలుచు పురుగు రంధ్రాలు చూడండి",
                "hi": "हरे टमाटरों पर फल छेदक सुंडी देखें",
            },
        ),
        "harvest": (
            {
                "key": "t0",
                "category": "harvest",
                "en": "Pick breaker-stage tomatoes in cool morning",
                "te": "ఉదయం వేళ పక్వమైన టమాటాలను కోయండి",
                "hi": "सुबह ठंडे समय पके टमाटरों की तुड़ाई करें",
            },
            {
                "key": "t1",
                "category": "harvest",
                "en": "Remove rotten tomatoes away from field",
                "te": "కుళ్ళిన టమాటాలను పొలం బయట పారవేయండి",
                "hi": "सड़े टमाटर खेत से दूर हटाएं",
            },
        ),
    },
    "paddy": {
        "seedling": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Keep paddy nursery drained with thin moisture",
                "te": "వరి నారుమడిలో పలుచని తేమ మాత్రమే ఉంచండి",
                "hi": "धान नर्सरी में हल्की नमी व जल निकासी रखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Check rice seedlings for thrips & green tips",
                "te": "వరి నారు ఆకులపై తామర పురుగులు చూడండి",
                "hi": "धान पौध पर थ्रिप्स व पत्ती पीलापन देखें",
            },
        ),
        "growth": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Maintain shallow water at paddy tillering",
                "te": "వరి పిలకల దశలో 2-3 సెం.మీ నీరు ఉంచండి",
                "hi": "धान कल्ले फूटने पर उथला पानी बनाए रखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Check paddy tillers for deadhearts & stem borer",
                "te": "వరి దుబ్బులలో మొవ్వ చచ్చుట గమనించండి",
                "hi": "धान में तना छेदक व सूखी गोभ की जांच करें",
            },
        ),
        "flowering": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Keep shallow bund water during panicle bloom",
                "te": "వరి ఈనె & పూత దశలో మడిలో తేమ ఉంచండి",
                "hi": "बाली निकलते समय धान में उथली नमी बनाए रखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Check paddy base for brown plant hopper",
                "te": "వరి మొదలు వద్ద దోమ పోటు గమనించండి",
                "hi": "धान के तने के पास भूरा फुदका (BPH) देखें",
            },
        ),
        "fruiting": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Drain excess water slowly at paddy dough stage",
                "te": "వరి గింజ గట్టిపడే దశలో నీరు మెల్లగా తీయండి",
                "hi": "धान दाने भरने पर अतिरिक्त पानी धीरे निकालें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Watch paddy panicles for neck blast & bugs",
                "te": "వరి వెన్నుపై మెడ విరుపు & కంపు నల్లి చూడండి",
                "hi": "धान की बाली पर गर्दन तोड़ रोग व गंधी बग देखें",
            },
        ),
        "harvest": (
            {
                "key": "t0",
                "category": "harvest",
                "en": "Drain paddy bunds dry 10 days pre-harvest",
                "te": "వరి కోతకు ముందు మడిని పూర్తిగా ఆరనివ్వండి",
                "hi": "धान कटाई से पहले खेत का पानी पूरी तरह सुखाएं",
            },
            {
                "key": "t1",
                "category": "harvest",
                "en": "Check panicle yellowing before harvesting rice",
                "te": "వరి వెన్నులు 80% పసుపు రంగులోకి వచ్చాయో చూడండి",
                "hi": "कटाई से पहले बालियों का सुनहरा पकना जांचें",
            },
        ),
    },
    "cotton": {
        "seedling": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Check cotton furrow drainage & gap filling",
                "te": "పత్తి సాలు నీటి నడక & ఖాళీల నాట్లు చూడండి",
                "hi": "कपास नालियों की जल निकासी व खाली स्थान देखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Inspect young cotton leaves for aphids & jassids",
                "te": "లేత పత్తి ఆకుల కింద పేనుబంక & పచ్చదోమ చూడండి",
                "hi": "कपास की नई पत्तियों पर माहू व हरा तेला देखें",
            },
        ),
        "growth": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Weed cotton inter-rows & inspect square buds",
                "te": "పత్తి సాళ్ళలో కలుపు & గూడ మొగ్గలు చూడండి",
                "hi": "कपास में निराई करें व कलियाँ (स्क्वायर) जांचें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Check cotton leaf undersides for whitefly nymphs",
                "te": "పత్తి ఆకుల కింద తెల్లదోమ పిల్లలను చూడండి",
                "hi": "कपास के पत्तों के नीचे सफेद मक्खी की जांच करें",
            },
        ),
        "flowering": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Maintain even moisture to avoid cotton square drop",
                "te": "పత్తి పూత & గూడ రాలకుండా తేమ ఉంచండి",
                "hi": "कपास में कलियाँ झड़ने से रोकने को नमी बनाए रखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Inspect rosette cotton flowers for pink bollworm",
                "te": "పత్తి పూలలో గులాబీ రంగు పురుగు చూడండి",
                "hi": "कपास के बंद फूलों में गुलाबी सुंडी की जांच करें",
            },
        ),
        "fruiting": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Check cotton bolls for clean moisture & rot signs",
                "te": "పత్తి కాయలు కుళ్ళకుండా పొలం తేమ చూడండి",
                "hi": "कपास के टिंडों में सड़न व खेत नमी की जांच करें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Inspect green bolls for entry holes & stainers",
                "te": "పత్తి కాయలపై రంధ్రాలు & ఎర్ర పురుగులు చూడండి",
                "hi": "हरे टिंडों पर छेद व लाल बग की जांच करें",
            },
        ),
        "harvest": (
            {
                "key": "t0",
                "category": "harvest",
                "en": "Pick dry open cotton bolls after morning dew",
                "te": "మంచు ఆరిన తర్వాత విచ్చుకున్న పత్తిని తీయండి",
                "hi": "सुबह ओस सूखने के बाद खिली कपास चुनें",
            },
            {
                "key": "t1",
                "category": "harvest",
                "en": "Store clean white cotton separate from stained lint",
                "te": "మచ్చ పత్తిని మంచి పత్తి నుండి వేరుగా ఉంచండి",
                "hi": "साफ रुई को दागी टिंडों से अलग रखें",
            },
        ),
    },
    "chilli": {
        "seedling": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Check raised chilli bed moisture & airflow",
                "te": "మిరప నారుమడి తేమ & గాలి వెలుతురు చూడండి",
                "hi": "मिर्च उठी हुई क्यारी की नमी व हवा देखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Inspect chilli nursery for thrips & virus curl",
                "te": "మిరప నారుపై తామర పురుగు & ముడత చూడండి",
                "hi": "मिर्च पौध में थ्रिप्स व पत्ती मरोड़ की जांच करें",
            },
        ),
        "growth": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Irrigate chilli ridges lightly without waterlogging",
                "te": "మిరప బోదెలకు నీరు నిలవకుండా తడి ఇవ్వండి",
                "hi": "मिर्च मेड़ों में जलभराव बिना हल्की सिंचाई करें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Check upward vs downward chilli leaf curl signs",
                "te": "మిరప ఆకులు పైకి లేదా కిందికి ముడుచుకోవడం చూడండి",
                "hi": "मिर्च पत्तियों के ऊपर या नीचे मुड़ने के लक्षण देखें",
            },
        ),
        "flowering": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Keep steady soil moisture to prevent flower drop",
                "te": "మిరప పూత రాలకుండా భూమిలో తేమ నిలపండి",
                "hi": "मिर्च फूल झड़ने से रोकने को स्थिर नमी रखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Inspect chilli blooms for thrips & black thrips",
                "te": "మిరప పూలలో నల్ల తామర పురుగులను చూడండి",
                "hi": "मिर्च फूलों में थ्रिप्स व काले थ्रिप्स जांचें",
            },
        ),
        "fruiting": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Avoid midday stress while chilli pods fill",
                "te": "మిరప కాయ ఎదిగే దశలో ఎండ ఒత్తిడి రాకుండా చూడండి",
                "hi": "मिर्च फल बनते समय दोपहर जल तनाव से बचाएं",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Check chilli pods for dieback & fruit rot spots",
                "te": "మిరప కాయలపై కొమ్మ ఎండు & కాయ కుళ్ళు చూడండి",
                "hi": "मिर्च फलों पर फल सड़न व डाईबैक धब्बे देखें",
            },
        ),
        "harvest": (
            {
                "key": "t0",
                "category": "harvest",
                "en": "Pick ripe chilli pods cleanly in dry weather",
                "te": "పొడి వాతావరణంలో పండిన మిరప కాయలు కోయండి",
                "hi": "सूखे मौसम में पकी लाल मिर्च की तुड़ाई करें",
            },
            {
                "key": "t1",
                "category": "harvest",
                "en": "Dry harvested chillies on clean tarpaulin sheets",
                "te": "కోసిన మిరపను శుభ్రమైన టార్పాలిన్‌పై ఆరబెట్టండి",
                "hi": "तुड़ाई के बाद मिर्च साफ तिरपाल पर सुखाएं",
            },
        ),
    },
    "maize": {
        "seedling": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Check maize emergence & drainage in furrows",
                "te": "మొక్కజొన్న మొలక & సాలులో నీటి నడక చూడండి",
                "hi": "मक्का अंकुरण व मेड़ों की जल निकासी जांचें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Check young maize whorls for pinhole feeding",
                "te": "లేత మొక్కజొన్న సుడిలో రంధ్రాల నష్టం చూడండి",
                "hi": "मक्का के पौध गभ में सुंडी छेद देखें",
            },
        ),
        "growth": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Earth up maize rows & clear weeds at knee stage",
                "te": "మోకాలు ఎత్తు మొక్కజొన్నకు మట్టి ఎగదోసి కలుపు తీయండి",
                "hi": "घुटने तक मक्का में मिट्टी चढ़ाएं व निराई करें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Inspect maize leaf whorls for fall armyworm",
                "te": "మొక్కజొన్న సుడిలో కత్తెర పురుగు జాడ చూడండి",
                "hi": "मक्का के गाभ में फॉल आर्मीवर्म की जांच करें",
            },
        ),
        "flowering": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Prioritize moisture during maize tasseling & silk",
                "te": "మొక్కజొన్న పూత & జుట్టు దశలో తగిన తేమ ఉంచండి",
                "hi": "मक्का में नर मंजरी व रेशम अवस्था पर नमी रखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Check tassels & leaf blight lesions on maize",
                "te": "మొక్కజొన్న ఆకులపై ఎండు మచ్చలు & పురుగులు చూడండి",
                "hi": "मक्का पत्तियों पर झुलसा धब्बे व कीट जांचें",
            },
        ),
        "fruiting": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Keep root moisture steady during maize grain fill",
                "te": "మొక్కజొన్న కంకిలో గింజ నిండే దశలో తేమ చూడండి",
                "hi": "मक्का भुट्टे में दाने भरते समय नमी बनाए रखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Check cob tips for earworm damage & mold",
                "te": "మొక్కజొన్న కంకి చివర పురుగు నష్టం చూడండి",
                "hi": "मक्का भुट्टे के सिरे पर सुंडी व फफूंद देखें",
            },
        ),
        "harvest": (
            {
                "key": "t0",
                "category": "harvest",
                "en": "Check dried maize husks & grain black layer",
                "te": "మొక్కజొన్న పొట్టు ఆరడం & గింజ గట్టితనం చూడండి",
                "hi": "मक्का छिलके का सूखना व दाने की सख्ती जांचें",
            },
            {
                "key": "t1",
                "category": "harvest",
                "en": "Sun-dry harvested maize cobs before shelling",
                "te": "కోసిన మొక్కజొన్న కంకులను ఎండబెట్టి గింజ తీయండి",
                "hi": "मक्का भुट्टों को सुखाकर ही दाने अलग करें",
            },
        ),
    },
    "groundnut": {
        "seedling": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Check groundnut germination & sandy topsoil crust",
                "te": "వేరుశనగ మొలక & పైమట్టి గట్టిపడకుండా చూడండి",
                "hi": "मूंगफली अंकुरण व ऊपरी मिट्टी की पपड़ी देखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Watch groundnut seedlings for bud necrosis aphids",
                "te": "వేరుశనగ నారుపై పేనుబంక & మొదలు కుళ్ళు చూడండి",
                "hi": "मूंगफली पौध में माहू व जड़ सड़न की जांच करें",
            },
        ),
        "growth": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Hoe inter-row weeds before groundnut pegs form",
                "te": "వేరుశనగ ఊడలు దిగేలోపు కలుపు తీసి మట్టి గుల్ల చేయండి",
                "hi": "मूंगफली में खूंटी बनने से पहले निराई-गुड़ाई करें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Inspect groundnut leaves for leaf miner webbing",
                "te": "వేరుశనగ ఆకులపై ఆకు ముడత పురుగు గమనించండి",
                "hi": "मूंगफली की पत्तियों पर लीफ माइनर जाला देखें",
            },
        ),
        "flowering": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Keep topsoil loose & moist for peg penetration",
                "te": "వేరుశనగ ఊడలు దిగేందుకు మట్టి తేమగా, వదులుగా ఉంచండి",
                "hi": "मूंगफली खूंटी धंसने हेतु ऊपरी मिट्टी भुरभुरी व नम रखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Inspect lower groundnut leaves for tikka spots",
                "te": "వేరుశనగ కింది ఆకులపై టిక్కా ఆకుమచ్చ చూడండి",
                "hi": "मूंगफली की निचली पत्तियों पर टिक्का धब्बे देखें",
            },
        ),
        "fruiting": (
            {
                "key": "t0",
                "category": "moisture",
                "en": "Avoid inter-cultivation now to protect pods",
                "te": "కాయ ఊరే దశలో అంతర కృషి చేయకుండా తేమ చూడండి",
                "hi": "फली विकास के समय निराई न करें, हल्की नमी रखें",
            },
            {
                "key": "t1",
                "category": "pest",
                "en": "Inspect pod zone for white grubs & stem rot",
                "te": "వేరుశనగ వేరు వద్ద గొంగళి పురుగు & కుళ్ళు చూడండి",
                "hi": "मूंगफली जड़ क्षेत्र में सफेद लट व तना सड़न देखें",
            },
        ),
        "harvest": (
            {
                "key": "t0",
                "category": "harvest",
                "en": "Check inner shell darkening on sample pods",
                "te": "కొన్ని వేరుశనగ కాయల లోపలి పొర నల్లబడటం చూడండి",
                "hi": "नमूना मूंगफली छिलके के अंदर कालापन जांचें",
            },
            {
                "key": "t1",
                "category": "harvest",
                "en": "Cure lifted groundnut pods dry to prevent mold",
                "te": "పీకిన వేరుశనగను బాగా ఆరబెట్టి బూజు రాకుండా ఉంచండి",
                "hi": "उखाड़ी गई मूंगफली को फफूंद से बचाने को अच्छी तरह सुखाएं",
            },
        ),
    },
}

DEFAULT_CROP_ALIASES: dict[str, str] = {
    "rice": "paddy",
    "corn": "maize",
    "peanut": "groundnut",
    "chillies": "chilli",
    "chili": "chilli",
    "blackgram": "black gram",
    "greengram": "green gram",
    "redgram": "red gram",
    "bengalgram": "bengal gram",
    "chickpea": "bengal gram",
    "urad": "black gram",
    "moong": "green gram",
    "arhar": "red gram",
    "tur": "red gram",
    "chana": "bengal gram",
    "gehu": "wheat",
    "gehun": "wheat",
    "tamatar": "tomato",
    "mirchi": "chilli",
    "mirch": "chilli",
    "kapas": "cotton",
    "makka": "maize",
    "moongfali": "groundnut",
    "dhan": "paddy",
}


def canonical_crop_key(crop_name: str) -> str:
    low = re.sub(r"\s+", " ", (crop_name or "").strip().lower())
    return DEFAULT_CROP_ALIASES.get(low, low)


@dataclass(frozen=True)
class LifecycleSnapshot:
    """Computed estimated crop age and growth stage."""

    days_since_planting: int
    stage_index: int
    stage_key: str
    stage_label: str
    progress_pct: int
    is_estimated: bool = True
    estimation_note: str = ""


def _duration_scale_factor(variety: str = "", temp_c: float | None = None) -> float:
    scale = 1.0
    v_low = (variety or "").strip().lower()
    if any(tok in v_low for tok in ("short", "early", "quick", "60", "65", "70", "extra-early")):
        scale *= 0.90
    elif any(tok in v_low for tok in ("long", "late", "150", "160", "180", "tall")):
        scale *= 1.10

    if temp_c is not None:
        if temp_c >= 35.0:
            scale *= 0.96
        elif temp_c <= 18.0:
            scale *= 1.05
    return scale


def calculate_lifecycle(
    crop_name: str,
    planted_date_str: str,
    as_of_date: date,
    lang: str = "en",
    *,
    variety: str = "",
    temp_c: float | None = None,
) -> LifecycleSnapshot:
    """Estimate days since planting and growth stage from crop calendar, variety & local conditions."""
    planted = date.fromisoformat(planted_date_str)
    if planted > as_of_date:
        raise ValueError("planted_date cannot be in the future")

    days = (as_of_date - planted).days
    crop_key = canonical_crop_key(crop_name)
    base_windows = CROP_STAGE_WINDOWS.get(crop_key, CROP_STAGE_WINDOWS["tomato"])
    scale = _duration_scale_factor(variety=variety, temp_c=temp_c)

    scaled_windows: list[tuple[str, int, int]] = []
    prev_end = -1
    for idx, (s_key, s_start, s_end) in enumerate(base_windows):
        adj_start = 0 if idx == 0 else prev_end + 1
        adj_end = max(adj_start + 3, int(round(s_end * scale)))
        scaled_windows.append((s_key, adj_start, adj_end))
        prev_end = adj_end

    total_cycle_days = max(1, scaled_windows[-1][2])

    stage_index = len(scaled_windows) - 1
    stage_key = scaled_windows[-1][0]
    for idx, (s_key, start_d, end_d) in enumerate(scaled_windows):
        if start_d <= days <= end_d:
            stage_index = idx
            stage_key = s_key
            break

    lang_code = normalize_lang_code(lang)
    base_stage = STAGE_LABELS[stage_key].get(lang_code, STAGE_LABELS[stage_key]["en"])
    prefix = ESTIMATE_PREFIX.get(lang_code, ESTIMATE_PREFIX["en"])
    stage_label = f"{prefix} {base_stage}"
    progress_pct = max(5, min(100, int(round((days / total_cycle_days) * 100))))

    return LifecycleSnapshot(
        days_since_planting=days,
        stage_index=stage_index,
        stage_key=stage_key,
        stage_label=stage_label,
        progress_pct=progress_pct,
        is_estimated=True,
        estimation_note=ESTIMATE_NOTE.get(lang_code, ESTIMATE_NOTE["en"]),
    )


def _display_crop_name(crop_key: str, lang_code: str) -> str:
    localized: dict[str, dict[str, str]] = {
        "tomato": {"en": "My tomato crop", "te": "నా టమాటా పంట", "hi": "मेरी टमाटर की फसल"},
        "paddy": {"en": "My paddy crop", "te": "నా వరి పంట", "hi": "मेरी धान की फसल"},
        "chilli": {"en": "My chilli crop", "te": "నా మిరప పంట", "hi": "मेरी मिर्च की फसल"},
        "cotton": {"en": "My cotton crop", "te": "నా పత్తి పంట", "hi": "मेरी कपास की फसल"},
        "maize": {"en": "My maize crop", "te": "నా మొక్కజొన్న పంట", "hi": "मेरी मक्का की फसल"},
        "groundnut": {"en": "My groundnut crop", "te": "నా వేరుశనగ పంట", "hi": "मेरी मूंगफली की फसल"},
        "black gram": {"en": "My black gram", "te": "నా మినుము పంట", "hi": "मेरी उड़द की फसल"},
        "green gram": {"en": "My green gram", "te": "నా పెసర పంట", "hi": "मेरी मूंग की फसल"},
        "red gram": {"en": "My red gram", "te": "నా కంది పంట", "hi": "मेरी अरहर की फसल"},
        "bengal gram": {"en": "My bengal gram", "te": "నా శనగ పంట", "hi": "मेरी चना की फसल"},
        "wheat": {"en": "My wheat crop", "te": "నా గోధుమ పంట", "hi": "मेरी गेहूं की फसल"},
    }
    entry = localized.get(crop_key)
    if entry:
        return entry.get(lang_code, entry["en"])
    pretty = crop_key.strip().capitalize()
    if lang_code == "te":
        return f"నా {pretty} పంట"
    if lang_code == "hi":
        return f"मेरी {pretty} की फसल"
    return f"My {pretty} crop"


def _crop_tailored_tasks(
    crop_key: str, stage_key: str
) -> tuple[dict[str, str], dict[str, str]]:
    crop_map = CROP_SPECIFIC_TASKS.get(crop_key)
    if crop_map and stage_key in crop_map:
        return crop_map[stage_key]
    base = STAGE_TASK_TEMPLATES[stage_key]
    pretty = crop_key.strip().capitalize()
    if not pretty:
        return base
    # Customize fallback tasks cleanly by crop name so every crop stays distinct
    customized: list[dict[str, str]] = []
    for tmpl in base:
        copy_item = dict(tmpl)
        copy_item["en"] = f"{pretty}: {tmpl['en']}"
        copy_item["te"] = f"{pretty}: {tmpl['te']}"
        copy_item["hi"] = f"{pretty}: {tmpl['hi']}"
        customized.append(copy_item)
    return (customized[0], customized[1])


class CropLifecycleService:
    """Manages session-scoped crop profiles, schedules, and local-date daily tasks."""

    def __init__(self, settings: Settings, repo: SQLiteRepository) -> None:
        self.settings = settings
        self.repo = repo

    def today_local_date(self, override_date: date | None = None) -> date:
        if override_date is not None:
            return override_date
        return datetime.now(ZoneInfo(self.settings.default_timezone)).date()

    async def _cached_local_weather(self) -> dict[str, Any] | None:
        lat_r = round(self.settings.default_fallback_lat, 2)
        lon_r = round(self.settings.default_fallback_lon, 2)
        cached = await self.repo.get_weather_cache(f"wx:{lat_r:.2f},{lon_r:.2f}:fb=1")
        if not cached:
            return None
        try:
            return dict(json.loads(str(cached["payload_json"])))
        except (ValueError, TypeError, json.JSONDecodeError):
            return None

    async def save_crop_profile(
        self,
        session_id: str,
        crop_name: str,
        planted_date: str,
        variety: str = "",
        soil_type: str = "",
        plot_label: str = "Plot 1",
        location_label: str = "Vijayawada",
        lang: str = "en",
        as_of_date: date | None = None,
        crop_id: int | None = None,
    ) -> CropTimelineResponse:
        today = self.today_local_date(as_of_date)
        wx_payload = await self._cached_local_weather()
        temp_c = float(wx_payload["temp_c"]) if wx_payload and "temp_c" in wx_payload else None
        snapshot = calculate_lifecycle(
            crop_name,
            planted_date,
            today,
            lang=lang,
            variety=variety,
            temp_c=temp_c,
        )
        crop_key = canonical_crop_key(crop_name)

        profile = await self.repo.upsert_crop_profile(
            session_id=session_id,
            crop_name=crop_key,
            variety=variety.strip(),
            soil_type=soil_type.strip(),
            growth_stage=snapshot.stage_key,
            location_label=location_label.strip() or self.settings.default_fallback_city,
            planted_date=planted_date,
            plot_label=plot_label.strip() or "Plot 1",
            deactivate_others=True,
            crop_profile_id=crop_id,
        )
        windows = CROP_STAGE_WINDOWS.get(crop_key, CROP_STAGE_WINDOWS["tomato"])
        tasks_by_stage = _crop_tailored_tasks
        for stage_key, d_start, d_end in windows:
            stage_tasks = tasks_by_stage(crop_key, stage_key)
            await self.repo.upsert_growth_schedule(
                session_id=session_id,
                crop_profile_id=int(profile["id"]),
                stage_key=stage_key,
                stage_name=STAGE_LABELS[stage_key]["en"],
                day_start=d_start,
                day_end=d_end,
                guidance_summary=stage_tasks[0]["en"],
            )

        return await self.get_timeline(
            session_id=session_id,
            lang=lang,
            as_of_date=today,
        )

    async def list_crops(
        self,
        session_id: str,
        lang: str = "en",
        as_of_date: date | None = None,
    ) -> CropListResponse:
        lang_code = normalize_lang_code(lang)
        today = self.today_local_date(as_of_date)
        wx_payload = await self._cached_local_weather()
        temp_c = float(wx_payload["temp_c"]) if wx_payload and "temp_c" in wx_payload else None
        rows = await self.repo.list_crop_profiles(session_id)
        items: list[CropProfileListItem] = []
        for row in rows:
            if not row.get("planted_date"):
                continue
            snap = calculate_lifecycle(
                str(row["crop_name"]),
                str(row["planted_date"]),
                today,
                lang=lang_code,
                variety=str(row.get("variety") or ""),
                temp_c=temp_c,
            )
            items.append(
                CropProfileListItem(
                    id=int(row["id"]),
                    crop_name=str(row["crop_name"]),
                    variety=str(row.get("variety") or ""),
                    soil_type=str(row.get("soil_type") or ""),
                    plot_label=str(row.get("plot_label") or "Plot 1"),
                    location_label=str(row.get("location_label") or self.settings.default_fallback_city),
                    planted_date=str(row["planted_date"]),
                    days_since_planting=snap.days_since_planting,
                    stage_key=snap.stage_key,
                    stage_label=snap.stage_label,
                    progress_pct=snap.progress_pct,
                    is_active=bool(row.get("is_active")),
                )
            )
        return CropListResponse(crops=items)

    async def activate_crop(
        self,
        session_id: str,
        crop_id: int,
        lang: str = "en",
    ) -> CropTimelineResponse | None:
        activated = await self.repo.activate_crop_profile(session_id, crop_id)
        if activated is None:
            return None
        return await self.get_timeline(session_id=session_id, lang=lang)

    async def delete_crop(
        self,
        session_id: str,
        crop_id: int,
        lang: str = "en",
    ) -> CropTimelineResponse | None:
        deleted = await self.repo.delete_crop_profile(session_id, crop_id)
        if not deleted:
            return None
        return await self.get_timeline(session_id=session_id, lang=lang)

    async def get_timeline(
        self,
        session_id: str,
        lang: str = "en",
        as_of_date: date | None = None,
    ) -> CropTimelineResponse:
        lang_code = normalize_lang_code(lang)
        today = self.today_local_date(as_of_date)
        today_str = today.isoformat()
        profile = await self.repo.get_active_crop_profile(session_id)

        if profile is None or not profile.get("planted_date"):
            existing_tasks = await self.repo.list_daily_tasks(
                session_id, task_date=today_str, profile_scope_id=0
            )
            tasks = [
                DailyTaskItem(
                    task_key=str(t["task_key"]),
                    task_date=str(t["task_date"]),
                    title=str(t["title"]),
                    subtitle=str(t["subtitle"]),
                    category=str(t["category"]),
                    done=bool(t["done"]),
                )
                for t in existing_tasks
            ]
            return CropTimelineResponse(
                has_profile=False,
                language=lang_code,
                local_date=today_str,
                timezone=self.settings.default_timezone,
                is_estimated=True,
                estimation_note=ESTIMATE_NOTE.get(lang_code, ESTIMATE_NOTE["en"]),
                tasks=tasks,
                frontend_limitation_note=FRONTEND_LIMITATION_NOTE,
            )

        wx_payload = await self._cached_local_weather()
        temp_c = float(wx_payload["temp_c"]) if wx_payload and "temp_c" in wx_payload else None
        rain_pct = int(wx_payload.get("rain_pct", 0)) if wx_payload else 0
        wind_kmh = int(wx_payload.get("wind_kmh", 0)) if wx_payload else 0

        crop_key = canonical_crop_key(str(profile["crop_name"]))
        snapshot = calculate_lifecycle(
            crop_key,
            str(profile["planted_date"]),
            today,
            lang=lang_code,
            variety=str(profile.get("variety") or ""),
            temp_c=temp_c,
        )
        templates = _crop_tailored_tasks(crop_key, snapshot.stage_key)
        tasks: list[DailyTaskItem] = []
        for idx, tmpl in enumerate(templates):
            time_slot = "morning" if idx == 0 else "evening"
            subtitle = TIME_SUBTITLES[time_slot].get(lang_code, TIME_SUBTITLES[time_slot]["en"])
            if idx == 0 and rain_pct >= 50:
                rain_note = {
                    "en": "Morning · Rain likely",
                    "te": "ఉదయం · వర్ష సూచన",
                    "hi": "सुबह · बारिश संभावना",
                }[lang_code]
                subtitle = rain_note
            elif idx == 0 and temp_c is not None and temp_c >= 35.0:
                heat_note = {
                    "en": "Early morning · High heat",
                    "te": "ఉదయం · అధిక వేడి",
                    "hi": "सुबह · तेज गर्मी",
                }[lang_code]
                subtitle = heat_note
            elif idx == 1 and wind_kmh >= 15:
                wind_note = {
                    "en": "Evening · Windy",
                    "te": "సాయంత్రం · బలమైన గాలి",
                    "hi": "शाम · तेज हवा",
                }[lang_code]
                subtitle = wind_note

            title = tmpl.get(lang_code, tmpl["en"])
            row = await self.repo.upsert_daily_task(
                session_id=session_id,
                crop_profile_id=int(profile["id"]),
                stage_key=snapshot.stage_key,
                task_date=today_str,
                task_key=tmpl["key"],
                title=title,
                subtitle=subtitle,
                category=tmpl["category"],
            )
            tasks.append(
                DailyTaskItem(
                    task_key=str(row["task_key"]),
                    task_date=str(row["task_date"]),
                    title=str(row["title"]),
                    subtitle=str(row["subtitle"]),
                    category=str(row["category"]),
                    done=bool(row["done"]),
                )
            )

        return CropTimelineResponse(
            has_profile=True,
            language=lang_code,
            local_date=today_str,
            timezone=self.settings.default_timezone,
            crop_profile=CropProfileSummary(
                id=int(profile["id"]),
                crop_name=crop_key,
                variety=str(profile.get("variety") or ""),
                soil_type=str(profile.get("soil_type") or ""),
                plot_label=str(profile.get("plot_label") or "Plot 1"),
                location_label=str(profile.get("location_label") or self.settings.default_fallback_city),
                planted_date=str(profile["planted_date"]),
            ),
            days_since_planting=snapshot.days_since_planting,
            stage_index=snapshot.stage_index,
            stage_key=snapshot.stage_key,
            stage_label=snapshot.stage_label,
            is_estimated=True,
            estimation_note=snapshot.estimation_note,
            progress_pct=snapshot.progress_pct,
            tasks=tasks,
            frontend_limitation_note=FRONTEND_LIMITATION_NOTE,
        )

    async def toggle_task(
        self,
        session_id: str,
        task_key: str,
        done: bool | None = None,
        task_date_str: str | None = None,
        lang: str = "en",
        as_of_date: date | None = None,
    ) -> TaskToggleResponse:
        lang_code = normalize_lang_code(lang)
        effective_date = task_date_str or self.today_local_date(as_of_date).isoformat()
        profile = await self.repo.get_active_crop_profile(session_id)

        if profile is not None and profile.get("planted_date") and task_date_str is None:
            await self.get_timeline(session_id=session_id, lang=lang_code, as_of_date=date.fromisoformat(effective_date))

        scope_id = int(profile["id"]) if profile is not None else 0
        existing_today = await self.repo.list_daily_tasks(
            session_id, task_date=effective_date, profile_scope_id=scope_id
        )
        match = next((t for t in existing_today if t["task_key"] == task_key), None)

        if match is None:
            fallback_titles = {
                "t0": {"en": "Check soil moisture", "te": "నేల తేమను చూడండి", "hi": "मिट्टी की नमी जांचें"},
                "t1": {"en": "Look for pests", "te": "పురుగులను గమనించండి", "hi": "कीटों की जांच करें"},
            }
            slot = "morning" if task_key == "t0" else "evening"
            title_map = fallback_titles.get(task_key, {"en": f"Task {task_key}", "te": task_key, "hi": task_key})
            match = await self.repo.upsert_daily_task(
                session_id=session_id,
                task_date=effective_date,
                task_key=task_key,
                title=title_map.get(lang_code, title_map["en"]),
                subtitle=TIME_SUBTITLES[slot].get(lang_code, TIME_SUBTITLES[slot]["en"]),
                category="general",
                crop_profile_id=int(profile["id"]) if profile else None,
            )

        target_done = (not bool(match["done"])) if done is None else bool(done)
        updated = await self.repo.set_daily_task_done_by_key(
            session_id=session_id,
            task_date=effective_date,
            task_key=task_key,
            done=target_done,
            profile_scope_id=scope_id,
        )
        assert updated is not None

        all_today = await self.repo.list_daily_tasks(
            session_id, task_date=effective_date, profile_scope_id=scope_id
        )
        done_count = sum(1 for t in all_today if bool(t["done"]))
        total_tasks = len(all_today)
        base_pct = 0
        if profile is not None and profile.get("planted_date"):
            wx_payload = await self._cached_local_weather()
            temp_c = float(wx_payload["temp_c"]) if wx_payload and "temp_c" in wx_payload else None
            snap = calculate_lifecycle(
                str(profile["crop_name"]),
                str(profile["planted_date"]),
                date.fromisoformat(effective_date),
                lang=lang_code,
                variety=str(profile.get("variety") or ""),
                temp_c=temp_c,
            )
            base_pct = snap.progress_pct
        elif total_tasks > 0:
            base_pct = int(round((done_count / total_tasks) * 100))

        return TaskToggleResponse(
            task_key=str(updated["task_key"]),
            task_date=str(updated["task_date"]),
            done=bool(updated["done"]),
            done_count=done_count,
            total_tasks=total_tasks,
            progress_pct=base_pct,
        )

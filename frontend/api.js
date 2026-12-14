(() => {
  if (window.__agrivedaApiLoaded) return;
  window.__agrivedaApiLoaded = true;

  const REQUEST_TIMEOUT_MS = 15000;
  const SCAN_TIMEOUT_MS = 20000;
  // Configurable public Render backend URL (empty = same-origin /api/* via local FastAPI or Vercel rewrites)
  const RAW_API_BASE =
    typeof window.AGRIVEDA_API_BASE === "string" ? window.AGRIVEDA_API_BASE.trim().replace(/\/+$/, "") : "";
  const API_BASE = /^https?:\/\/[A-Za-z0-9._:-]+$/i.test(RAW_API_BASE) ? RAW_API_BASE : "";
  const apiUrl = (path) => (API_BASE ? `${API_BASE}${path}` : path);
  const apiCredentials = () => (API_BASE ? "include" : "same-origin");
  const LANG_ORDER = ["en", "te", "hi"];
  const SUPPORTED_LANGS = new Set(LANG_ORDER);
  const MAX_CHAT_CHARS = 200;
  const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
  const MAX_AUDIO_BYTES = 5 * 1024 * 1024;
  const MAX_RECORD_MS = 30000;
  const MIN_RECORD_MS = 600;
  const MIN_AUDIO_BYTES = 1500;
  const SPEECH_RMS_THRESHOLD = 3.5;
  const SILENCE_STOP_MS = 1500;
  const ALLOWED_IMAGE_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);
  const CONFIDENCE_BAR_WIDTH = {
    high: "85%",
    medium: "55%",
    low: "25%",
  };
  const ISSUE_TYPE_KEYS = {
    disease: "t_disease",
    pest: "t_pest",
    nutrient: "t_nutrient",
    weed: "t_weed",
    healthy: "t_healthy",
  };
  const CONFIDENCE_KEYS = {
    high: "conf_high",
    medium: "conf_medium",
    low: "conf_low",
  };

  // Fallback translations matching ui.js AgriUI.t keys.
  const FALLBACK_UI_KEYS = {
    finding: ["Finding your location…", "మీ స్థానాన్ని వెతుకుతోంది…", "आपका स्थान खोज रहे हैं…"],
    weather_wait: ["Checking weather…", "వాతావరణం చూస్తోంది…", "मौसम देख रहे हैं…"],
    plan_loading: ["Loading today’s plan…", "నేటి ప్రణాళిక వస్తోంది…", "आज की योजना आ रही है…"],
    dots: ["…", "…", "…"],
    you_asked: ["You asked", "మీరు అడిగారు", "आपने पूछा"],
    ask_prompt: ["Ask anything about your crop", "మీ పంట గురించి ఏదైనా అడగండి", "अपनी फसल के बारे में कुछ भी पूछें"],
    ready: ["Ready", "సిద్ధం", "तैयार"],
    ask_hint: ["Speak or type in your chosen language.", "మీరు ఎంచుకున్న భాషలో మాట్లాడండి లేదా టైప్ చేయండి.", "अपनी चुनी हुई भाषा में बोलें या लिखें।"],
    tap_speak: ["Tap to speak", "మాట్లాడటానికి నొక్కండి", "बोलने के लिए दबाएँ"],
    tap_stop: ["Tap to stop", "ఆపడానికి నొక్కండి", "रोकने के लिए दबाएँ"],
    wait: ["Please wait", "దయచేసి వేచి ఉండండి", "कृपया प्रतीक्षा करें"],
    stop: ["Stop", "ఆపు", "रोकें"],
    listening: ["Listening…", "వింటున్నాను…", "सुन रहा हूँ…"],
    thinking: ["Thinking…", "ఆలోచిస్తోంది…", "सोच रहा हूँ…"],
    scan_sub: ["Leaf, pest or damage", "ఆకు, పురుగు లేదా నష్టం", "पत्ता, कीट या नुकसान"],
    ready_scan: ["Ready to scan", "స్కాన్‌కు సిద్ధం", "स्कैन के लिए तैयार"],
    clear_photo: ["Use a clear photo in daylight", "పగటి వెలుగులో స్పష్టమైన ఫోటో తీయండి", "दिन की रोशनी में साफ़ फोटो लें"],
    tip1_t: ["Fill the frame", "ఫ్రేమ్ నిండేలా తీయండి", "फ्रेम भरकर फोटो लें"],
    tip1_s: ["One leaf or pest, in focus", "ఒక ఆకు లేదా పురుగు, స్పష్టంగా", "एक पत्ता या कीट, साफ़ फोकस में"],
    tip2_t: ["Use daylight", "పగటి వెలుగు వాడండి", "दिन की रोशनी में लें"],
    tip2_s: ["Avoid shadows and blur", "నీడలు, మసకను నివారించండి", "छाया और धुंधलापन से बचें"],
    take_photo: ["Take photo", "ఫోటో తీయండి", "फोटो लें"],
    scan_again: ["Scan again", "మళ్లీ స్కాన్ చేయండి", "फिर से स्कैन करें"],
    analyzing: ["Analyzing photo…", "ఫోటోను విశ్లేషిస్తోంది…", "फोटो का विश्लेषण हो रहा है…"],
    t_disease: ["Disease", "వ్యాధి", "रोग"],
    t_pest: ["Pest", "పురుగు", "कीट"],
    t_nutrient: ["Nutrient", "పోషక లోపం", "पोषक तत्व की कमी"],
    t_weed: ["Weed", "కలుపు", "खरपतवार"],
    t_healthy: ["Healthy", "ఆరోగ్యంగా ఉంది", "स्वस्थ"],
    conf_high: ["High confidence", "అధిక నమ్మకం", "उच्च विश्वास"],
    conf_medium: ["Medium confidence", "మధ్యస్థ నమ్మకం", "मध्यम विश्वास"],
    conf_low: ["Low confidence", "తక్కువ నమ్మకం", "कम विश्वास"],
  };

  const UI_STRINGS = {
    en: {
      couldNotLoadPlan: "Could not load plan",
      previewNote: "Sample preview",
      previewPlanTitle: "Check soil moisture",
      previewPlanSub: "Sample preview — AI plan connects next",
      previewPlan2Title: "Inspect lower leaves",
      previewPlan2Sub: "Sample — look for early spots",
      previewPlan3Title: "Avoid midday spray",
      previewPlan3Sub: "Sample — best in cool morning",
      previewAskAnswer: "Sample preview — live AI chat & voice connect in the next step.",
      previewScanSub: "Connect /api/scan in next step",
      previewScanStep2: "Tap here to ask about this photo",
      previewVoiceText: "Voice message",
      thinkingAnswer: "Checking practical advice for your crop.",
      listeningAnswer: "Speak your question (stops automatically after pause).",
      transcribingHeadline: "Listening finished",
      transcribingAnswer: "Understanding your voice…",
      emptyQuestion: "Please type a question first.",
      tooLongQuestion: "Please keep your question under 200 characters.",
      networkError: "Unable to connect right now. Please try again.",
      timeoutError: "Request timed out. Please try again.",
      errorTitle: "Error",
      micUnsupportedTitle: "Mic not supported",
      micUnsupportedDetail: "This browser cannot record audio. Please type your question below.",
      micDeniedTitle: "Microphone blocked",
      micDeniedDetail: "Please allow microphone permission in your browser, or type your question below.",
      silenceTitle: "Try again",
      silenceDetail: "I didn't catch that, please try again",
      recordingTooLarge: "Recording too large",
      audioTooLargeDetail: "Recording was too large (max 5 MB). Please record a shorter question.",
      invalidImage: "Please pick a JPEG, PNG, or WebP photo.",
      imageTooLarge: "Photo must be 5 MB or smaller.",
      scanSelected: "Selected photo",
      scanFailed: "Scan failed",
      scanFailedSub: "Could not scan photo",
      unclearNotPlant: "Unclear — not a plant",
      unclearPrefix: "Unclear",
      scanClearPhotoStep: "Please photo a single plant leaf in daylight",
      emptyCropTitle: "Add your crop",
      emptyCropSub: "Tap here to set crop, variety & date",
      emptyCropStage: "Tap above to set planting date",
      plantedPrefix: "Planted",
      cropSheetTitle: "My Crop details",
      cropLabel: "Crop",
      varietyLabel: "Variety (optional)",
      varietyPh: "e.g. Arka Vikas / MTU-1010",
      plotLabel: "Plot",
      plantedDateLabel: "Planting date",
      saveCropBtn: "Save crop details",
      saveNewCropBtn: "Add crop & plot",
      savingCropBtn: "Saving…",
      savedPlotsLabel: "Saved plots",
      addPlotBtn: "+ Add 2nd crop",
      deleteCropAria: "Remove plot",
      notifEmpty: "No active alerts right now.",
      notifTitle: "Field alerts",
    },
    te: {
      couldNotLoadPlan: "ప్రణాళిక లోడ్ కాలేదు",
      previewNote: "నమూనా ప్రివ్యూ",
      previewPlanTitle: "నేల తేమను చూడండి",
      previewPlanSub: "నమూనా ప్రివ్యూ — AI ప్రణాళిక తర్వాత కలుపుతాము",
      previewPlan2Title: "దిగువ ఆకులు పరిశీలించండి",
      previewPlan2Sub: "నమూనా — ఆకులపై మచ్చలు చూడండి",
      previewPlan3Title: "మధ్యాహ్నం పిచికారీ వద్దు",
      previewPlan3Sub: "నమూనా — ఉదయం చల్లగా ఉన్నప్పుడు మంచిది",
      previewAskAnswer: "నమూనా ప్రివ్యూ — లైవ్ AI చాట్ మరియు వాయిస్ తర్వాత కలుపుతాము.",
      previewScanSub: "తదుపరి దశలో /api/scan కలుపుతాము",
      previewScanStep2: "ఈ ఫోటో గురించి అడగడానికి ఇక్కడ నొక్కండి",
      previewVoiceText: "వాయిస్ సందేశం",
      thinkingAnswer: "మీ పంటకు తగిన సలహాను సిద్ధం చేస్తోంది.",
      listeningAnswer: "మీ ప్రశ్నను మాట్లాడండి (విరామం తర్వాత స్వయంగా ఆగుతుంది).",
      transcribingHeadline: "రికార్డింగ్ పూర్తయింది",
      transcribingAnswer: "మీ మాటను అర్థం చేసుకుంటోంది…",
      emptyQuestion: "దయచేసి ముందుగా ప్రశ్నను టైప్ చేయండి.",
      tooLongQuestion: "దయచేసి ప్రశ్నను 200 అక్షరాలలోపు ఉంచండి.",
      networkError: "ప్రస్తుతం కనెక్ట్ కాలేదు. దయచేసి మళ్లీ ప్రయత్నించండి.",
      timeoutError: "సమయం ముగిసింది. దయచేసి మళ్లీ ప్రయత్నించండి.",
      errorTitle: "లోపం",
      micUnsupportedTitle: "మైక్ సపోర్ట్ లేదు",
      micUnsupportedDetail: "ఈ బ్రౌజర్‌లో వాయిస్ రికార్డింగ్ లేదు. దయచేసి క్రింద టైప్ చేయండి.",
      micDeniedTitle: "మైక్రోఫోన్ అనుమతి లేదు",
      micDeniedDetail: "దయచేసి బ్రౌజర్‌లో మైక్ అనుమతి ఇవ్వండి లేదా క్రింద టైప్ చేయండి.",
      silenceTitle: "మళ్లీ ప్రయత్నించండి",
      silenceDetail: "నాకు సరిగ్గా వినిపించలేదు, దయచేసి మళ్లీ ప్రయత్నించండి",
      recordingTooLarge: "రికార్డింగ్ పెద్దదిగా ఉంది",
      audioTooLargeDetail: "రికార్డింగ్ 5 MB కంటే ఎక్కువగా ఉంది. దయచేసి చిన్న ప్రశ్నను రికార్డ్ చేయండి.",
      invalidImage: "దయచేసి JPEG, PNG లేదా WebP ఫోటోను ఎంచుకోండి.",
      imageTooLarge: "ఫోటో 5 MB కంటే తక్కువగా ఉండాలి.",
      scanSelected: "ఎంచుకున్న ఫోటో",
      scanFailed: "స్కాన్ విఫలమైంది",
      scanFailedSub: "ఫోటోను స్కాన్ చేయడం సాధ్యం కాలేదు",
      unclearNotPlant: "స్పష్టంగా లేదు — మొక్క కాదు",
      unclearPrefix: "స్పష్టంగా లేదు",
      scanClearPhotoStep: "Please photo a single plant leaf in daylight",
      emptyCropTitle: "మీ పంటను జోడించండి",
      emptyCropSub: "పంట, రకం & నాటిన తేదీ కోసం నొక్కండి",
      emptyCropStage: "పెరుగుదల దశ కోసం పైన నొక్కండి",
      plantedPrefix: "నాటిన తేదీ",
      cropSheetTitle: "నా పంట వివరాలు",
      cropLabel: "పంట",
      varietyLabel: "రకం (ఐచ్ఛికం)",
      varietyPh: "ఉదా. అర్క వికాస్ / MTU-1010",
      plotLabel: "ప్లాట్",
      plantedDateLabel: "నాటిన తేదీ",
      saveCropBtn: "పంట వివరాలు సేవ్ చేయండి",
      saveNewCropBtn: "కొత్త పంట సేవ్ చేయండి",
      savingCropBtn: "సేవ్ చేస్తోంది…",
      savedPlotsLabel: "సేవ్ చేసిన ప్లాట్లు",
      addPlotBtn: "+ 2వ పంట జోడించండి",
      deleteCropAria: "ప్లాట్ తొలగించు",
      notifEmpty: "ప్రస్తుతం కొత్త అలర్ట్స్ లేవు.",
      notifTitle: "పొలం అలర్ట్స్",
    },
    hi: {
      couldNotLoadPlan: "योजना लोड नहीं हो सकी",
      previewNote: "नमूना प्रीव्यू",
      previewPlanTitle: "मिट्टी की नमी जाँचें",
      previewPlanSub: "नमूना प्रीव्यू — AI योजना आगे जुड़ेगी",
      previewPlan2Title: "निचली पत्तियाँ देखें",
      previewPlan2Sub: "नमूना — पत्तियों पर धब्बे जाँचें",
      previewPlan3Title: "दोपहर में छिड़काव टालें",
      previewPlan3Sub: "नमूना — सुबह ठंडे समय में बेहतर",
      previewAskAnswer: "नमूना प्रीव्यू — लाइव AI चैट और वॉइस अगले चरण में जुड़ेंगे।",
      previewScanSub: "अगले चरण में /api/scan जोड़ें",
      previewScanStep2: "इस फ़ोटो के बारे में पूछने के लिए दबाएँ",
      previewVoiceText: "वॉइस संदेश",
      thinkingAnswer: "आपकी फसल के लिए उपयोगी सलाह तैयार की जा रही है।",
      listeningAnswer: "अपना प्रश्न बोलें (रुकने पर अपने आप बंद होगा)।",
      transcribingHeadline: "रिकॉर्डिंग पूरी हुई",
      transcribingAnswer: "आपकी आवाज़ समझी जा रही है…",
      emptyQuestion: "कृपया पहले अपना प्रश्न लिखें।",
      tooLongQuestion: "कृपया प्रश्न 200 अक्षरों से कम रखें।",
      networkError: "अभी कनेक्ट नहीं हो सका। कृपया फिर प्रयास करें।",
      timeoutError: "अनुरोध में बहुत समय लगा। कृपया फिर प्रयास करें।",
      errorTitle: "त्रुटि",
      micUnsupportedTitle: "माइक समर्थित नहीं",
      micUnsupportedDetail: "यह ब्राउज़र ऑडियो रिकॉर्ड नहीं कर सकता। कृपया नीचे लिखें।",
      micDeniedTitle: "माइक्रोफ़ोन की अनुमति नहीं",
      micDeniedDetail: "कृपया ब्राउज़र में माइक की अनुमति दें या नीचे लिखें।",
      silenceTitle: "फिर प्रयास करें",
      silenceDetail: "मैं ठीक से समझ नहीं पाया, कृपया फिर से प्रयास करें",
      recordingTooLarge: "रिकॉर्डिंग बहुत बड़ी है",
      audioTooLargeDetail: "रिकॉर्डिंग 5 MB से बड़ी है। कृपया छोटा प्रश्न रिकॉर्ड करें।",
      invalidImage: "कृपया JPEG, PNG या WebP फ़ोटो चुनें।",
      imageTooLarge: "फ़ोटो 5 MB या उससे कम होनी चाहिए।",
      scanSelected: "चुनी गई फ़ोटो",
      scanFailed: "स्कैन विफल रहा",
      scanFailedSub: "फ़ोटो स्कैन नहीं हो सका",
      unclearNotPlant: "स्पष्ट नहीं — पौधा नहीं है",
      unclearPrefix: "स्पष्ट नहीं",
      scanClearPhotoStep: "Please photo a single plant leaf in daylight",
      emptyCropTitle: "अपनी फसल जोड़ें",
      emptyCropSub: "फसल, किस्म और रोपाई तिथि चुनें",
      emptyCropStage: "विकास अवस्था के लिए ऊपर दबाएँ",
      plantedPrefix: "रोपाई",
      cropSheetTitle: "मेरी फसल का विवरण",
      cropLabel: "फसल",
      varietyLabel: "किस्म (वैकल्पिक)",
      varietyPh: "जैसे अर्का विकास / MTU-1010",
      plotLabel: "प्लॉट",
      plantedDateLabel: "रोपाई की तिथि",
      saveCropBtn: "फसल विवरण सहेजें",
      saveNewCropBtn: "नई फसल जोड़ें",
      savingCropBtn: "सहेजा जा रहा है…",
      savedPlotsLabel: "सहेजे गए प्लॉट",
      addPlotBtn: "+ दूसरी फसल जोड़ें",
      deleteCropAria: "प्लॉट हटाएं",
      notifEmpty: "अभी कोई सक्रिय अलर्ट नहीं है।",
      notifTitle: "खेत अलर्ट",
    },
  };

  function currentLang() {
    const uiLang =
      window.AgriUI && typeof window.AgriUI.getLang === "function"
        ? window.AgriUI.getLang()
        : "";
    const raw = String(uiLang || document.documentElement.lang || "en").toLowerCase();
    return SUPPORTED_LANGS.has(raw) ? raw : "en";
  }

  function msg(lang, key) {
    const bucket = UI_STRINGS[lang] || UI_STRINGS.en;
    return bucket[key] || UI_STRINGS.en[key];
  }

  function uiT(key) {
    if (window.AgriUI && typeof window.AgriUI.t === "function") {
      return window.AgriUI.t(key);
    }
    const idx = LANG_ORDER.indexOf(currentLang());
    const entry = FALLBACK_UI_KEYS[key];
    return (entry && entry[idx >= 0 ? idx : 0]) || key;
  }

  function uiSet(el, text) {
    if (!el) return;
    const val = text == null ? "" : String(text);
    if (window.AgriUI && typeof window.AgriUI.set === "function") {
      window.AgriUI.set(el, val);
    } else {
      el.dataset.dyn = "1";
      el.textContent = val;
    }
  }

  function uiReset(el) {
    if (!el) return;
    if (window.AgriUI && typeof window.AgriUI.reset === "function") {
      window.AgriUI.reset(el);
    } else {
      delete el.dataset.dyn;
      const key = el.dataset.i18n;
      if (key) el.textContent = uiT(key);
    }
  }

  function truncateWords(text, maxWords) {
    const words = String(text || "").trim().split(/\s+/).filter(Boolean);
    if (words.length <= maxWords) return words.join(" ");
    return words.slice(0, maxWords).join(" ").replace(/[.,;:!?]+$/, "") + "…";
  }

  async function fetchJsonWithTimeout(url, options = {}, lang = "en", timeoutMs = REQUEST_TIMEOUT_MS) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const targetUrl = typeof url === "string" && url.startsWith("/") ? apiUrl(url) : url;
    const reqOpts = {
      credentials: apiCredentials(),
      ...options,
      signal: controller.signal,
    };
    try {
      const response = await fetch(targetUrl, reqOpts);
      const contentType = (response.headers.get("content-type") || "").toLowerCase();
      let data = null;
      if (contentType.includes("application/json")) {
        try {
          data = await response.json();
        } catch (_) {
          data = null;
        }
      }
      if (!response.ok || !data) {
        if (
          response.status === 404 ||
          response.status === 405 ||
          response.status === 501 ||
          !contentType.includes("application/json")
        ) {
          const noBackendErr = new Error(msg(lang, "previewPlanSub"));
          noBackendErr.isNoBackend = true;
          throw noBackendErr;
        }
        const detail = data && typeof data.detail === "string" ? data.detail : msg(lang, "networkError");
        const httpErr = new Error(detail);
        httpErr.status = response.status;
        throw httpErr;
      }
      return data;
    } catch (err) {
      if (err && err.name === "AbortError") {
        throw new Error(msg(lang, "timeoutError"));
      }
      if (err instanceof Error && err.message && err.message !== "Failed to fetch") {
        throw err;
      }
      throw new Error(msg(lang, "networkError"));
    } finally {
      clearTimeout(timer);
    }
  }

  async function hasLiveBackend() {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 2000);
    try {
      const res = await fetch(apiUrl("/api/health"), {
        method: "GET",
        credentials: apiCredentials(),
        signal: controller.signal,
      });
      const contentType = (res.headers.get("content-type") || "").toLowerCase();
      return res.ok && contentType.includes("application/json");
    } catch (_) {
      return false;
    } finally {
      clearTimeout(timer);
    }
  }

  // 1. WEATHER AND PLAN (#Main)
  function initMainScreen() {
    const mainEl = document.getElementById("Main");
    if (!mainEl) return null;

    const locationEl = document.getElementById("home-location");
    const weatherNoteEl = document.getElementById("weather-note");
    const weatherChipEl = weatherNoteEl ? weatherNoteEl.parentElement : null;
    const tempEl =
      document.getElementById("home-temp") ||
      [...mainEl.querySelectorAll("div")].find(
        (d) => d.children.length === 1 && d.firstElementChild?.tagName === "SPAN" && d.textContent.includes("°C")
      );

    const rainRing = {
      outer: document.getElementById("ring-rain"),
      valueEl: document.getElementById("ring-rain-val"),
    };
    const humidityRing = {
      outer: document.getElementById("ring-humidity"),
      valueEl: document.getElementById("ring-humidity-val"),
    };
    const windRing = {
      outer: document.getElementById("ring-wind"),
      valueEl: document.getElementById("ring-wind-val"),
    };

    const planItems = [1, 2, 3].map((n) => {
      const titleEl = document.getElementById(`plan-${n}-title`);
      const subEl = document.getElementById(`plan-${n}-sub`);
      const rowEl = titleEl && titleEl.parentElement ? titleEl.parentElement.parentElement : null;
      return { titleEl, subEl, rowEl };
    });

    const setRowVisible = (rowEl, visible) => {
      if (!rowEl) return;
      rowEl.hidden = !visible;
      rowEl.style.display = visible ? "flex" : "none";
    };

    const setChipVisible = (chipEl, visible) => {
      if (!chipEl) return;
      chipEl.hidden = !visible;
      chipEl.style.display = visible ? "" : "none";
    };

    const setRing = (ring, pct, text) => {
      if (!ring.outer || !ring.valueEl) return;
      const clamped = Math.max(0, Math.min(100, pct));
      ring.outer.style.background = `conic-gradient(#DFF63B 0 ${clamped}%,rgba(255,255,255,.16) 0)`;
      uiSet(ring.valueEl, text);
    };

    const setLoadingState = () => {
      uiReset(locationEl);
      setChipVisible(weatherChipEl, true);
      uiReset(weatherNoteEl);
      if (tempEl) tempEl.innerHTML = `–°<span style="font-size:44px">C</span>`;
      setRing(rainRing, 0, "–");
      setRing(humidityRing, 0, "–");
      setRing(windRing, 0, "–");
      planItems.forEach(({ titleEl, subEl, rowEl }) => {
        setRowVisible(rowEl, true);
        if (rowEl) rowEl.classList.add("is-loading");
        uiReset(titleEl);
        uiSet(subEl, "\u00A0");
      });
    };

    const renderPlan = (data) => {
      uiSet(locationEl, data.location || "Vijayawada");
      if (tempEl) tempEl.innerHTML = `${data.weather.temp_c}°<span style="font-size:44px">C</span>`;
      setChipVisible(weatherChipEl, true);
      uiSet(weatherNoteEl, data.weather.condition || "");
      setRing(rainRing, data.weather.rain_pct, `${data.weather.rain_pct}%`);
      setRing(humidityRing, data.weather.humidity_pct, `${data.weather.humidity_pct}%`);
      const windFill = Math.round((data.weather.wind_kmh / 40) * 100);
      setRing(windRing, windFill, `${data.weather.wind_kmh}`);

      planItems.forEach(({ titleEl, subEl, rowEl }, idx) => {
        if (rowEl) rowEl.classList.remove("is-loading");
        const action = data.actions && data.actions[idx];
        if (action) {
          setRowVisible(rowEl, true);
          uiSet(titleEl, action.title || "");
          uiSet(subEl, action.reason || "");
        } else {
          setRowVisible(rowEl, false);
          uiSet(titleEl, "");
          uiSet(subEl, "");
        }
      });
    };

    const renderPreviewState = (lang) => {
      uiSet(locationEl, "Vijayawada");
      if (tempEl) tempEl.innerHTML = `29°<span style="font-size:44px">C</span>`;
      setChipVisible(weatherChipEl, true);
      uiSet(weatherNoteEl, msg(lang, "previewNote"));
      setRing(rainRing, 20, "20%");
      setRing(humidityRing, 64, "64%");
      setRing(windRing, 30, "12");
      const previewRows = [
        [msg(lang, "previewPlanTitle"), msg(lang, "previewPlanSub")],
        [msg(lang, "previewPlan2Title"), msg(lang, "previewPlan2Sub")],
        [msg(lang, "previewPlan3Title"), msg(lang, "previewPlan3Sub")],
      ];
      planItems.forEach(({ titleEl, subEl, rowEl }, idx) => {
        if (rowEl) rowEl.classList.remove("is-loading");
        const pair = previewRows[idx];
        setRowVisible(rowEl, true);
        uiSet(titleEl, pair[0]);
        uiSet(subEl, pair[1]);
      });
    };

    const renderWeatherError = (errorText, lang) => {
      uiSet(locationEl, "Vijayawada");
      if (tempEl) tempEl.innerHTML = `–°<span style="font-size:44px">C</span>`;
      setChipVisible(weatherChipEl, false);
      uiSet(weatherNoteEl, "");
      setRing(rainRing, 0, "–");
      setRing(humidityRing, 0, "–");
      setRing(windRing, 0, "–");
      planItems.forEach(({ titleEl, subEl, rowEl }, idx) => {
        if (rowEl) rowEl.classList.remove("is-loading");
        if (idx === 0) {
          setRowVisible(rowEl, true);
          uiSet(titleEl, msg(lang, "couldNotLoadPlan"));
          uiSet(subEl, errorText);
        } else {
          setRowVisible(rowEl, false);
          uiSet(titleEl, "");
          uiSet(subEl, "");
        }
      });
    };

    let lastCoords = null;
    let loadSeq = 0;

    const loadPlan = async (coords) => {
      lastCoords = coords;
      const mySeq = ++loadSeq;
      const lang = currentLang();
      const params = new URLSearchParams({ language: lang });
      if (coords) {
        params.set("lat", String(coords.latitude));
        params.set("lon", String(coords.longitude));
      }
      setLoadingState();
      try {
        const data = await fetchJsonWithTimeout(`/api/plan?${params.toString()}`, {}, lang);
        if (mySeq !== loadSeq) return;
        renderPlan(data);
      } catch (err) {
        if (mySeq !== loadSeq) return;
        if (err && err.isNoBackend) {
          renderPreviewState(lang);
        } else {
          renderWeatherError((err && err.message) || msg(lang, "networkError"), lang);
        }
      }
    };

    // Load immediately so Home never hangs waiting for GPS permission prompts.
    loadPlan(null);
    if ("geolocation" in navigator) {
      navigator.geolocation.getCurrentPosition(
        (pos) => loadPlan(pos.coords),
        () => {},
        { timeout: 6000, maximumAge: 300000 }
      );
    }

    return () => loadPlan(lastCoords);
  }

  // 2. ASK (#Ask)
  function initAskScreen() {
    const askEl = document.getElementById("Ask");
    const wave = document.getElementById("wave");
    const mic = document.getElementById("mic");
    const micLabel = document.getElementById("mic-label") || mic;
    const typed = document.getElementById("typed");
    const q = document.getElementById("q");
    if (!askEl || !wave || !mic || !typed || !q) return null;

    const chatFeed = document.getElementById("ask-chat");
    let currentQCard = askEl.querySelector(".chat-q");
    let currentACard = document.getElementById("ask-answer-card");
    let askedLabelEl = document.getElementById("ask-question-label");
    let askedEl = document.getElementById("ask-question");
    let headlineEl = document.getElementById("ask-headline");
    let answerEl = document.getElementById("ask-answer");
    const submitBtn = typed.querySelector("button");
    let hasAskedResult = false;
    let turnCommitted = false;
    let currentTurnHasQuestion = false;
    let askRuntimeKind = "idle";

    q.maxLength = MAX_CHAT_CHARS;

    const scrollChatToBottom = () => {
      if (!chatFeed) return;
      chatFeed.scrollTop = chatFeed.scrollHeight;
    };

    const setCardLoading = (on) => {
      if (!currentACard) return;
      currentACard.classList.toggle("is-loading", !!on);
      const existingDots = currentACard.querySelector(".typing-dots");
      if (on && !existingDots) {
        const dots = document.createElement("div");
        dots.className = "typing-dots";
        dots.setAttribute("aria-hidden", "true");
        dots.innerHTML = "<span></span><span></span><span></span>";
        currentACard.insertBefore(dots, headlineEl || currentACard.firstChild);
      } else if (!on && existingDots) {
        existingDots.remove();
      }
      scrollChatToBottom();
    };

    const SPEAK_ICON_SVG =
      '<svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M11 5L6 9H2v6h4l5 4V5z"/><path d="M15.5 8.5a5 5 0 010 7"/><path d="M18.5 5.5a9 9 0 010 13"/></svg>';
    const BCP47_FALLBACK = { en: "en-IN", te: "te-IN", hi: "hi-IN" };

    const setSpeakVisible = (card, visible, langCode) => {
      if (!card) return;
      if (langCode) card.dataset.lang = langCode;
      const foot = card.querySelector(".chat-a-foot");
      if (foot) foot.hidden = !visible;
    };

    const archiveActiveTurn = () => {
      setCardLoading(false);
      [askedLabelEl, askedEl, currentACard, headlineEl, answerEl].forEach((el) => {
        if (!el) return;
        el.removeAttribute("id");
        el.removeAttribute("data-i18n");
      });
    };

    const beginTurn = (questionText) => {
      if (turnCommitted && chatFeed && currentTurnHasQuestion) {
        archiveActiveTurn();

        const qCard = document.createElement("div");
        qCard.className = "chat-q";
        const qLabel = document.createElement("div");
        qLabel.id = "ask-question-label";
        qLabel.className = "chat-q-label";
        qLabel.dataset.i18n = "you_asked";
        const qText = document.createElement("div");
        qText.id = "ask-question";
        qText.className = "chat-q-text";
        qCard.append(qLabel, qText);

        const aCard = document.createElement("div");
        aCard.id = "ask-answer-card";
        aCard.className = "chat-a";
        const aHead = document.createElement("div");
        aHead.id = "ask-headline";
        aHead.className = "chat-a-head";
        const aBody = document.createElement("div");
        aBody.id = "ask-answer";
        aBody.className = "chat-a-body";
        const aFoot = document.createElement("div");
        aFoot.className = "chat-a-foot";
        aFoot.hidden = true;
        const aBtn = document.createElement("button");
        aBtn.type = "button";
        aBtn.className = "speak-btn";
        aBtn.setAttribute("aria-label", "Listen");
        aBtn.innerHTML = SPEAK_ICON_SVG;
        aFoot.appendChild(aBtn);
        aCard.append(aHead, aBody, aFoot);

        chatFeed.append(qCard, aCard);
        currentQCard = qCard;
        currentACard = aCard;
        askedLabelEl = qLabel;
        askedEl = qText;
        headlineEl = aHead;
        answerEl = aBody;
        uiReset(askedLabelEl);
        hasAskedResult = false;
        currentTurnHasQuestion = false;
      }

      if (questionText !== null) {
        if (currentQCard) currentQCard.hidden = false;
        currentTurnHasQuestion = true;
        turnCommitted = true;
      } else if (currentQCard && !currentTurnHasQuestion) {
        currentQCard.hidden = true;
      }
      setSpeakVisible(currentACard, false);
      scrollChatToBottom();
    };

    const setAskReply = (questionText, headlineText, answerText) => {
      if (questionText !== null) {
        if (currentQCard) currentQCard.hidden = false;
        currentTurnHasQuestion = true;
        turnCommitted = true;
        if (askedEl) uiSet(askedEl, questionText);
      }
      if (headlineEl) uiSet(headlineEl, headlineText);
      if (answerEl) uiSet(answerEl, answerText);
      scrollChatToBottom();
    };

    const setWaveState = (stateName) => {
      wave.dataset.state = stateName;
      if (stateName === "listening") {
        uiSet(micLabel, uiT("tap_stop"));
      } else if (stateName === "thinking") {
        uiSet(micLabel, uiT("wait"));
      } else if (stateName === "speaking") {
        uiSet(micLabel, uiT("stop"));
      } else {
        uiReset(micLabel);
      }
      mic.disabled = stateName === "thinking";
      if (submitBtn) submitBtn.disabled = stateName === "thinking" || stateName === "listening";
    };

    const refreshAskTexts = () => {
      const lang = currentLang();
      const stateName = wave.dataset.state || "idle";
      if (stateName === "listening") {
        uiSet(micLabel, uiT("tap_stop"));
        uiSet(headlineEl, uiT("listening"));
        uiSet(answerEl, msg(lang, "listeningAnswer"));
      } else if (stateName === "thinking") {
        uiSet(micLabel, uiT("wait"));
        if (askRuntimeKind === "transcribing") {
          uiSet(headlineEl, msg(lang, "transcribingHeadline"));
          uiSet(answerEl, msg(lang, "transcribingAnswer"));
        } else {
          uiSet(headlineEl, uiT("thinking"));
          uiSet(answerEl, msg(lang, "thinkingAnswer"));
        }
      } else if (stateName === "speaking") {
        uiSet(micLabel, uiT("stop"));
      } else {
        uiReset(micLabel);
      }

      if (askRuntimeKind === "preview" && stateName === "idle") {
        uiSet(headlineEl, msg(lang, "previewNote"));
        uiSet(answerEl, msg(lang, "previewAskAnswer"));
        if (currentACard) currentACard.dataset.lang = lang;
      } else if (!hasAskedResult && !turnCommitted && stateName === "idle") {
        uiReset(askedLabelEl);
        uiReset(askedEl);
        uiReset(headlineEl);
        uiReset(answerEl);
      }
    };

    const pickAudioMimeType = () => {
      if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") {
        return "";
      }
      const candidates = [
        "audio/webm;codecs=opus",
        "audio/webm",
        "audio/mp4;codecs=mp4a.40.2",
        "audio/mp4",
        "audio/ogg;codecs=opus",
        "audio/ogg",
      ];
      return candidates.find((type) => MediaRecorder.isTypeSupported(type)) || "";
    };

    const audioFilenameForMime = (mime) => {
      const lower = (mime || "").toLowerCase();
      if (lower.includes("mp4") || lower.includes("m4a")) return "recording.m4a";
      if (lower.includes("ogg")) return "recording.ogg";
      return "recording.webm";
    };

    const MALE_VOICE_RE = /\b(prabhat|mohan|madhur|ravi|hemant|mark|david|daniel|rishi|george|arthur|male|man|boy)\b/i;
    const FEMALE_VOICE_RE = /\b(neerja|shruti|swara|heera|kalpana|priya|lekha|veena|zira|hazel|susan|samantha|victoria|karen|female|woman|girl)\b/i;

    const isVerifiedMaleVoice = (v) => {
      if (!v || !v.name) return false;
      const label = `${v.name} ${v.voiceURI || ""}`;
      if (FEMALE_VOICE_RE.test(label)) return false;
      return MALE_VOICE_RE.test(label);
    };

    const findVoiceForLang = (langCode) => {
      if (typeof window.speechSynthesis === "undefined" || typeof SpeechSynthesisUtterance === "undefined") {
        return null;
      }
      const voices = window.speechSynthesis.getVoices() || [];
      const prefix = (langCode || "en").toLowerCase();
      // Prefer exact Indian locale, then same-language locale, strictly requiring verified male voice.
      const buckets =
        prefix === "te" || prefix === "hi"
          ? [
              voices.filter((v) => v.lang && v.lang.toLowerCase() === `${prefix}-in`),
              voices.filter((v) => v.lang && v.lang.toLowerCase().startsWith(`${prefix}-`)),
              voices.filter((v) => v.lang && v.lang.toLowerCase() === prefix),
            ]
          : [
              voices.filter((v) => v.lang && v.lang.toLowerCase() === "en-in"),
              voices.filter((v) => v.lang && v.lang.toLowerCase().startsWith("en-")),
              voices.filter((v) => v.lang && v.lang.toLowerCase() === "en"),
            ];

      for (const group of buckets) {
        const match = group.find(isVerifiedMaleVoice);
        if (match) return match;
      }
      // Do not guess unverified voices; preserve readable text rather than speaking in a female voice.
      return null;
    };

    const ensureVoicesLoaded = () => {
      if (typeof window.speechSynthesis === "undefined") return Promise.resolve([]);
      const current = window.speechSynthesis.getVoices() || [];
      if (current.length > 0) return Promise.resolve(current);
      return new Promise((resolve) => {
        let done = false;
        const finish = () => {
          if (done) return;
          done = true;
          clearTimeout(timer);
          if (typeof window.speechSynthesis.removeEventListener === "function") {
            window.speechSynthesis.removeEventListener("voiceschanged", finish);
          }
          resolve(window.speechSynthesis.getVoices() || []);
        };
        const timer = setTimeout(finish, 350);
        if (typeof window.speechSynthesis.addEventListener === "function") {
          window.speechSynthesis.addEventListener("voiceschanged", finish);
        } else {
          finish();
        }
      });
    };

    if (typeof window.speechSynthesis !== "undefined") {
      window.speechSynthesis.getVoices();
      if (typeof window.speechSynthesis.addEventListener === "function") {
        window.speechSynthesis.addEventListener("voiceschanged", () => {
          window.speechSynthesis.getVoices();
        });
      }
    }

    const clearSpeakIndicators = () => {
      if (!chatFeed) return;
      chatFeed.querySelectorAll(".speak-btn.speaking").forEach((b) => b.classList.remove("speaking"));
    };

    const ttsAudio = typeof Audio !== "undefined" ? new Audio() : null;
    let currentAudioUrl = null;
    let ttsAbortController = null;
    let speechSeq = 0;

    const cleanupAudioObject = () => {
      if (ttsAudio) {
        try {
          ttsAudio.onended = null;
          ttsAudio.onerror = null;
          ttsAudio.pause();
          ttsAudio.removeAttribute("src");
          ttsAudio.load();
        } catch (_) {}
      }
      if (currentAudioUrl) {
        try {
          URL.revokeObjectURL(currentAudioUrl);
        } catch (_) {}
        currentAudioUrl = null;
      }
    };

    const stopSpeech = () => {
      speechSeq += 1;
      if (ttsAbortController) {
        try {
          ttsAbortController.abort();
        } catch (_) {}
        ttsAbortController = null;
      }
      cleanupAudioObject();
      clearSpeakIndicators();
      if (typeof window.speechSynthesis !== "undefined") {
        try {
          window.speechSynthesis.cancel();
        } catch (_) {}
      }
    };

    const speakWithBrowserFallback = async (spoken, langCode, card, mySeq) => {
      if (
        mySeq !== speechSeq ||
        typeof window.speechSynthesis === "undefined" ||
        typeof SpeechSynthesisUtterance === "undefined"
      ) {
        if (mySeq === speechSeq) {
          clearSpeakIndicators();
          if (wave.dataset.state === "speaking") setWaveState("idle");
        }
        return false;
      }

      await ensureVoicesLoaded();
      if (mySeq !== speechSeq) return false;

      const voice = findVoiceForLang(langCode);
      if (!voice) {
        clearSpeakIndicators();
        if (wave.dataset.state === "speaking") setWaveState("idle");
        return false;
      }

      try {
        clearSpeakIndicators();
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(spoken);
        utterance.voice = voice;
        utterance.lang = voice.lang || BCP47_FALLBACK[langCode] || "en-IN";
        utterance.rate = 0.96;
        const cardBtn = card ? card.querySelector(".speak-btn") : null;
        if (cardBtn) cardBtn.classList.add("speaking");
        setWaveState("speaking");
        const finish = () => {
          if (cardBtn) cardBtn.classList.remove("speaking");
          if (mySeq === speechSeq && wave.dataset.state === "speaking") {
            setWaveState("idle");
          }
        };
        utterance.onend = finish;
        utterance.onerror = finish;
        window.speechSynthesis.speak(utterance);
        return true;
      } catch (_) {
        clearSpeakIndicators();
        if (mySeq === speechSeq && wave.dataset.state === "speaking") setWaveState("idle");
        return false;
      }
    };

    const speakAnswer = async (headline, answer, langCode, card = currentACard) => {
      const spoken = [headline, answer].filter(Boolean).join(". ").trim();
      stopSpeech();
      const mySeq = speechSeq;
      if (!spoken) {
        setWaveState("idle");
        return;
      }

      const cardBtn = card ? card.querySelector(".speak-btn") : null;
      if (ttsAudio) {
        const controller = new AbortController();
        ttsAbortController = controller;
        const timer = setTimeout(() => controller.abort(), 12000);
        try {
          const res = await fetch(apiUrl("/api/tts"), {
            method: "POST",
            credentials: apiCredentials(),
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ text: spoken, language: langCode || "en" }),
            signal: controller.signal,
          });
          clearTimeout(timer);
          if (mySeq !== speechSeq) return;

          const ctype = (res.headers.get("content-type") || "").toLowerCase();
          if (res.ok && ctype.includes("audio/mpeg")) {
            const blob = await res.blob();
            if (mySeq !== speechSeq) return;
            if (blob && blob.size > 0) {
              const objUrl = URL.createObjectURL(blob);
              cleanupAudioObject();
              currentAudioUrl = objUrl;
              ttsAudio.src = objUrl;
              const finishAudio = () => {
                if (mySeq !== speechSeq) return;
                cleanupAudioObject();
                if (cardBtn) cardBtn.classList.remove("speaking");
                if (wave.dataset.state === "speaking") setWaveState("idle");
              };
              ttsAudio.onended = finishAudio;
              ttsAudio.onerror = async () => {
                cleanupAudioObject();
                await speakWithBrowserFallback(spoken, langCode, card, mySeq);
              };
              await ttsAudio.play();
              if (mySeq !== speechSeq) {
                cleanupAudioObject();
                return;
              }
              clearSpeakIndicators();
              if (cardBtn) cardBtn.classList.add("speaking");
              setWaveState("speaking");
              ttsAbortController = null;
              return;
            }
          }
        } catch (_) {
          clearTimeout(timer);
        } finally {
          if (ttsAbortController === controller) ttsAbortController = null;
        }
      }

      await speakWithBrowserFallback(spoken, langCode, card, mySeq);
    };

    if (chatFeed) {
      chatFeed.addEventListener("click", (e) => {
        const btn = e.target.closest(".speak-btn");
        if (!btn) return;
        const card = btn.closest(".chat-a");
        if (!card) return;
        if (btn.classList.contains("speaking")) {
          stopSpeech();
          setWaveState("idle");
          return;
        }
        const head = card.querySelector(".chat-a-head")?.textContent.trim() || "";
        const body = card.querySelector(".chat-a-body")?.textContent.trim() || "";
        const cardLang = card.dataset.lang || currentLang();
        speakAnswer(head, body, cardLang, card);
      });
    }

    document.addEventListener("screenchange", (e) => {
      if (e.detail && e.detail.id !== "Ask" && wave.dataset.state === "speaking") {
        stopSpeech();
        setWaveState("idle");
      }
    });

    refreshAskTexts();
    setWaveState("idle");

    let activeRecorder = null;
    let activeStream = null;
    let maxRecordTimer = null;
    let silenceTimer = null;
    let audioContext = null;

    const cleanupMedia = () => {
      clearTimeout(maxRecordTimer);
      clearInterval(silenceTimer);
      maxRecordTimer = null;
      silenceTimer = null;
      if (activeStream) {
        activeStream.getTracks().forEach((track) => track.stop());
        activeStream = null;
      }
      if (audioContext) {
        try {
          audioContext.close();
        } catch (_) {}
        audioContext = null;
      }
      activeRecorder = null;
    };

    const sendChatQuestion = async (raw, lang, readAloud) => {
      const clipped = raw.slice(0, MAX_CHAT_CHARS).trim();
      beginTurn(clipped);
      askRuntimeKind = "thinking";
      setAskReply(clipped, uiT("thinking"), msg(lang, "thinkingAnswer"));
      setCardLoading(true);
      setWaveState("thinking");

      try {
        const data = await fetchJsonWithTimeout(
          "/api/chat",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ message: clipped, language: lang }),
          },
          lang
        );
        const safeHeadline = truncateWords(data && data.headline ? data.headline : uiT("ready"), 4);
        const safeAnswer = truncateWords(data && data.answer ? data.answer : "", 45);
        hasAskedResult = true;
        askRuntimeKind = "answered";
        setCardLoading(false);
        const replyLang = (data && data.language) || lang;
        setAskReply(clipped, safeHeadline, safeAnswer);
        setSpeakVisible(currentACard, true, replyLang);
        if (readAloud) {
          speakAnswer(safeHeadline, safeAnswer, replyLang, currentACard);
        } else {
          setWaveState("idle");
        }
      } catch (err) {
        if (!err || !err.isNoBackend) {
          setCardLoading(false);
        }
        throw err;
      }
    };

    const tryBrowserSpeechRecognition = (langCode) => {
      const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SpeechRec) return Promise.resolve(null);
      return new Promise((resolve) => {
        let settled = false;
        const rec = new SpeechRec();
        rec.lang = BCP47_FALLBACK[langCode] || "en-IN";
        rec.interimResults = false;
        rec.maxAlternatives = 1;
        const done = (val) => {
          if (settled) return;
          settled = true;
          clearTimeout(timer);
          resolve(val);
        };
        const timer = setTimeout(() => {
          try {
            rec.stop();
          } catch (_) {}
          done(null);
        }, 7000);
        rec.onresult = (ev) => {
          const text = ev && ev.results && ev.results[0] && ev.results[0][0]
            ? String(ev.results[0][0].transcript || "").trim()
            : "";
          done(text || null);
        };
        rec.onerror = () => done(null);
        rec.onend = () => done(null);
        try {
          rec.start();
        } catch (_) {
          done(null);
        }
      });
    };

    const handleRecordedAudio = async (chunks, chosenMime, durationMs, sawSound, errLang) => {
      let heardText = null;
      try {
        const mimeType = (chunks[0] && chunks[0].type) || chosenMime || "audio/webm";
        const blob = new Blob(chunks, { type: mimeType });

        if (durationMs < MIN_RECORD_MS || blob.size < MIN_AUDIO_BYTES || !sawSound) {
          askRuntimeKind = "error";
          setAskReply(null, msg(errLang, "silenceTitle"), msg(errLang, "silenceDetail"));
          setWaveState("idle");
          return;
        }
        if (blob.size > MAX_AUDIO_BYTES) {
          askRuntimeKind = "error";
          setAskReply(null, msg(errLang, "recordingTooLarge"), msg(errLang, "audioTooLargeDetail"));
          setWaveState("idle");
          return;
        }

        askRuntimeKind = "transcribing";
        setAskReply(null, msg(errLang, "transcribingHeadline"), msg(errLang, "transcribingAnswer"));
        setCardLoading(true);
        setWaveState("thinking");

        const formData = new FormData();
        formData.append("audio", blob, audioFilenameForMime(mimeType));
        formData.append("language", errLang);
        formData.append("duration_ms", String(Math.max(0, Math.round(durationMs))));

        const transcribed = await fetchJsonWithTimeout(
          "/api/transcribe",
          { method: "POST", body: formData },
          errLang
        );
        const text = (transcribed && transcribed.text ? transcribed.text : "").trim();
        const letters = text.match(/[A-Za-z\u0900-\u097F\u0C00-\u0C7F]/g) || [];
        if (letters.length < 3) {
          setCardLoading(false);
          askRuntimeKind = "error";
          setAskReply(null, msg(errLang, "silenceTitle"), msg(errLang, "silenceDetail"));
          setWaveState("idle");
          return;
        }

        heardText = text;
        const selectedLang = currentLang();
        await sendChatQuestion(heardText, selectedLang, true);
      } catch (err) {
        if (err && err.isNoBackend) {
          setCardLoading(true);
          await new Promise((resolve) => setTimeout(resolve, 650));
          setCardLoading(false);
          hasAskedResult = true;
          turnCommitted = true;
          askRuntimeKind = "preview";
          setAskReply(
            heardText || msg(errLang, "previewVoiceText"),
            msg(errLang, "previewNote"),
            msg(errLang, "previewAskAnswer")
          );
          setSpeakVisible(currentACard, true, errLang);
          speakAnswer(msg(errLang, "previewNote"), msg(errLang, "previewAskAnswer"), errLang, currentACard);
          return;
        } else if (err && err.status >= 500 && (window.SpeechRecognition || window.webkitSpeechRecognition)) {
          setAskReply(null, uiT("listening"), msg(errLang, "listeningAnswer"));
          setWaveState("listening");
          const fallbackText = await tryBrowserSpeechRecognition(errLang);
          const letters = (fallbackText || "").match(/[A-Za-z\u0900-\u097F\u0C00-\u0C7F]/g) || [];
          if (fallbackText && letters.length >= 3) {
            heardText = fallbackText;
            await sendChatQuestion(heardText, currentLang(), true);
            return;
          }
          setCardLoading(false);
          askRuntimeKind = "error";
          setSpeakVisible(currentACard, false);
          setAskReply(heardText, msg(errLang, "errorTitle"), (err && err.message) || msg(errLang, "networkError"));
        } else {
          setCardLoading(false);
          askRuntimeKind = "error";
          setSpeakVisible(currentACard, false);
          setAskReply(heardText, msg(errLang, "errorTitle"), (err && err.message) || msg(errLang, "networkError"));
        }
        setWaveState("idle");
      }
    };

    mic.addEventListener("click", async () => {
      const currentState = wave.dataset.state || "idle";
      const errLang = currentLang();

      if (currentState === "speaking") {
        stopSpeech();
        setWaveState("idle");
        return;
      }

      if (currentState === "listening") {
        if (activeRecorder && activeRecorder.state === "recording") {
          activeRecorder.stop();
        } else {
          cleanupMedia();
          setWaveState("idle");
        }
        return;
      }

      if (currentState !== "idle") return;

      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
        beginTurn(null);
        askRuntimeKind = "error";
        setAskReply(null, msg(errLang, "micUnsupportedTitle"), msg(errLang, "micUnsupportedDetail"));
        setWaveState("idle");
        return;
      }

      stopSpeech();
      // Prime mobile Web Speech inside the user tap so voice answers speak automatically after transcription.
      if (typeof window.speechSynthesis !== "undefined" && typeof SpeechSynthesisUtterance !== "undefined") {
        try {
          const primer = new SpeechSynthesisUtterance("");
          primer.volume = 0;
          window.speechSynthesis.speak(primer);
        } catch (_) {}
      }
      let stream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (_) {
        beginTurn(null);
        askRuntimeKind = "error";
        setAskReply(null, msg(errLang, "micDeniedTitle"), msg(errLang, "micDeniedDetail"));
        setWaveState("idle");
        return;
      }

      activeStream = stream;
      const chosenMime = pickAudioMimeType();
      let recorder;
      try {
        recorder = chosenMime ? new MediaRecorder(stream, { mimeType: chosenMime }) : new MediaRecorder(stream);
      } catch (_) {
        cleanupMedia();
        askRuntimeKind = "error";
        setAskReply(null, msg(errLang, "micUnsupportedTitle"), msg(errLang, "micUnsupportedDetail"));
        setWaveState("idle");
        return;
      }

      activeRecorder = recorder;
      const chunks = [];
      const startedAt = Date.now();
      let meterActive = false;
      let speechDetected = false;
      let lastSpeechAt = 0;

      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (AudioCtx) {
          audioContext = new AudioCtx();
          if (audioContext.state === "suspended" && typeof audioContext.resume === "function") {
            audioContext.resume().catch(() => {});
          }
          const source = audioContext.createMediaStreamSource(stream);
          const analyser = audioContext.createAnalyser();
          analyser.fftSize = 512;
          source.connect(analyser);
          const samples = new Uint8Array(analyser.fftSize);
          meterActive = true;
          silenceTimer = setInterval(() => {
            analyser.getByteTimeDomainData(samples);
            let sumSq = 0;
            for (let i = 0; i < samples.length; i++) {
              const dev = samples[i] - 128;
              sumSq += dev * dev;
            }
            const rms = Math.sqrt(sumSq / samples.length);
            const now = Date.now();
            if (rms >= SPEECH_RMS_THRESHOLD) {
              speechDetected = true;
              lastSpeechAt = now;
            } else if (speechDetected && now - lastSpeechAt >= SILENCE_STOP_MS) {
              if (activeRecorder && activeRecorder.state === "recording") {
                activeRecorder.stop();
              }
            }
          }, 100);
        }
      } catch (_) {
        meterActive = false;
      }

      recorder.ondataavailable = (ev) => {
        if (ev.data && ev.data.size > 0) chunks.push(ev.data);
      };

      recorder.onerror = () => {
        cleanupMedia();
        askRuntimeKind = "error";
        setAskReply(null, msg(errLang, "errorTitle"), msg(errLang, "networkError"));
        setWaveState("idle");
      };

      recorder.onstop = () => {
        const durationMs = Date.now() - startedAt;
        const sawSound = !meterActive || speechDetected;
        const finalMime = recorder.mimeType || chosenMime;
        cleanupMedia();
        handleRecordedAudio(chunks, finalMime, durationMs, sawSound, errLang);
      };

      try {
        recorder.start(250);
      } catch (_) {
        cleanupMedia();
        askRuntimeKind = "error";
        setAskReply(null, msg(errLang, "micUnsupportedTitle"), msg(errLang, "micUnsupportedDetail"));
        setWaveState("idle");
        return;
      }

      beginTurn(null);
      askRuntimeKind = "listening";
      setAskReply(null, uiT("listening"), msg(errLang, "listeningAnswer"));
      setWaveState("listening");
      maxRecordTimer = setTimeout(() => {
        if (activeRecorder && activeRecorder.state === "recording") {
          activeRecorder.stop();
        }
      }, MAX_RECORD_MS);
    });

    typed.addEventListener("submit", async (e) => {
      e.preventDefault();
      stopSpeech();
      const raw = q.value.trim();
      const selectedLang = currentLang();
      if (!raw) {
        beginTurn(null);
        askRuntimeKind = "error";
        setAskReply(null, msg(selectedLang, "emptyQuestion"), "");
        return;
      }
      if (raw.length > MAX_CHAT_CHARS) {
        beginTurn(null);
        askRuntimeKind = "error";
        setAskReply(null, msg(selectedLang, "tooLongQuestion"), "");
        return;
      }

      q.value = "";
      try {
        await sendChatQuestion(raw, selectedLang, false);
      } catch (err) {
        if (err && err.isNoBackend) {
          setCardLoading(true);
          await new Promise((resolve) => setTimeout(resolve, 650));
          setCardLoading(false);
          hasAskedResult = true;
          turnCommitted = true;
          askRuntimeKind = "preview";
          setAskReply(raw, msg(selectedLang, "previewNote"), msg(selectedLang, "previewAskAnswer"));
          setSpeakVisible(currentACard, true, selectedLang);
        } else {
          setCardLoading(false);
          askRuntimeKind = "error";
          setSpeakVisible(currentACard, false);
          setAskReply(raw, msg(selectedLang, "errorTitle"), (err && err.message) || msg(selectedLang, "networkError"));
        }
        setWaveState("idle");
      }
    });

    return refreshAskTexts;
  }

  // 3. LEAF / CROP SCAN (#Scan)
  function initScanScreen() {
    const scanEl = document.getElementById("Scan");
    if (!scanEl) return null;

    const bgImg = document.querySelector("#Scan img.bg");
    const cropEl = document.getElementById("scan-crop");
    const typeEl = document.getElementById("scan-type");
    const problemEl = document.getElementById("scan-problem");
    const barEl = document.getElementById("scan-confidence-bar");
    const confidenceEl = document.getElementById("scan-confidence-label");
    const step1El = document.getElementById("scan-step-1");
    const step2El = document.getElementById("scan-step-2");
    const step1Title = step1El ? step1El.querySelector(".row-title") : null;
    const step1Detail = step1El ? step1El.querySelector(".row-sub") : null;
    const step2Title = step2El ? step2El.querySelector(".row-title") : null;
    const step2Detail = step2El ? step2El.querySelector(".row-sub") : null;
    const scanBtn = document.getElementById("scan-btn");
    if (!scanBtn) return null;

    let hasScannedOnce = false;
    let isScanning = false;
    let lastScanResult = null;
    let scanRuntimeKind = "idle";
    let currentPreviewUrl = null;
    const fileInput = document.createElement("input");
    fileInput.type = "file";
    fileInput.accept = "image/*";
    fileInput.hidden = true;
    document.body.appendChild(fileInput);

    const setScanningUI = (on) => {
      if (window.AgriUI && typeof window.AgriUI.scan === "function") {
        window.AgriUI.scan(!!on);
      }
    };

    const setBar = (widthPct, color = "#DFF63B") => {
      if (!barEl) return;
      if (!widthPct) {
        barEl.style.background = "linear-gradient(90deg,#DFF63B 0%,rgba(255,255,255,.2) 0%)";
        return;
      }
      barEl.style.background = `linear-gradient(90deg,${color} ${widthPct}%,rgba(255,255,255,.2) ${widthPct}%)`;
    };

    const setSteps = (s1Title, s1Sub, s2Title, s2Sub) => {
      uiSet(step1Title, s1Title || "");
      uiSet(step1Detail, s1Sub || "");
      uiSet(step2Title, s2Title || "");
      uiSet(step2Detail, s2Sub || "");
      if (step2El) {
        const showStep2 = Boolean(s2Title || s2Sub);
        step2El.hidden = !showStep2;
        step2El.style.display = showStep2 ? "flex" : "none";
      }
    };

    const refreshScanTexts = () => {
      const lang = currentLang();
      if (hasScannedOnce) {
        uiSet(scanBtn, uiT("scan_again"));
      } else {
        uiReset(scanBtn);
      }

      if (isScanning) {
        uiSet(cropEl, msg(lang, "scanSelected"));
        uiSet(problemEl, uiT("analyzing"));
        uiSet(confidenceEl, uiT("wait"));
        setSteps(uiT("wait"), "", "", "");
      } else if (scanRuntimeKind === "preview") {
        if (typeEl) {
          uiSet(typeEl, uiT("t_disease"));
          typeEl.hidden = false;
        }
        uiSet(cropEl, msg(lang, "scanSelected"));
        uiSet(problemEl, msg(lang, "previewNote"));
        uiSet(confidenceEl, uiT("conf_high"));
        setBar("85%", "#DFF63B");
        setSteps(msg(lang, "previewScanSub"), "", msg(lang, "previewScanStep2"), "");
      } else if (lastScanResult) {
        if (lastScanResult.isUnclear) {
          if (typeEl) typeEl.hidden = true;
          const notPlant =
            lastScanResult.data.is_plant === false ||
            lastScanResult.data.is_plant_leaf === false;
          uiSet(
            confidenceEl,
            notPlant
              ? msg(lang, "unclearNotPlant")
              : `${msg(lang, "unclearPrefix")} (${uiT(CONFIDENCE_KEYS[lastScanResult.conf])})`
          );
        } else {
          const typeKey = ISSUE_TYPE_KEYS[lastScanResult.data.issue_type];
          if (typeEl && typeKey) {
            uiSet(typeEl, uiT(typeKey));
            typeEl.hidden = false;
          }
          uiSet(confidenceEl, uiT(CONFIDENCE_KEYS[lastScanResult.conf]));
        }
      } else if (!hasScannedOnce) {
        if (typeEl) typeEl.hidden = true;
        uiReset(cropEl);
        uiReset(problemEl);
        setBar(null);
        uiReset(confidenceEl);
        if (step2El) {
          step2El.hidden = false;
          step2El.style.display = "flex";
        }
        uiReset(step1Title);
        uiReset(step1Detail);
        uiReset(step2Title);
        uiReset(step2Detail);
      }
    };

    refreshScanTexts();

    scanBtn.addEventListener("click", () => {
      fileInput.value = "";
      fileInput.click();
    });

    fileInput.addEventListener("change", async () => {
      const file = fileInput.files && fileInput.files[0];
      if (!file) return;

      const lang = currentLang();
      const hasAllowedType = Boolean(file.type && file.type.startsWith("image/"));
      const hasAllowedExt = /\.(jpe?g|png|webp|heic|heif|bmp|gif)$/i.test(file.name || "");
      if (!hasAllowedType && !hasAllowedExt) {
        lastScanResult = null;
        scanRuntimeKind = "error";
        if (typeEl) typeEl.hidden = true;
        uiSet(problemEl, msg(lang, "scanFailed"));
        uiSet(confidenceEl, msg(lang, "invalidImage"));
        setBar(null);
        setSteps(msg(lang, "scanClearPhotoStep"), "", "", "");
        return;
      }
      if (file.size > MAX_IMAGE_BYTES) {
        lastScanResult = null;
        scanRuntimeKind = "error";
        if (typeEl) typeEl.hidden = true;
        uiSet(problemEl, msg(lang, "scanFailed"));
        uiSet(confidenceEl, msg(lang, "imageTooLarge"));
        setBar(null);
        setSteps(msg(lang, "scanClearPhotoStep"), "", "", "");
        return;
      }

      if (bgImg) {
        if (currentPreviewUrl) URL.revokeObjectURL(currentPreviewUrl);
        currentPreviewUrl = URL.createObjectURL(file);
        bgImg.src = currentPreviewUrl;
      }

      hasScannedOnce = true;
      isScanning = true;
      lastScanResult = null;
      scanRuntimeKind = "scanning";
      uiSet(scanBtn, uiT("scan_again"));
      scanBtn.disabled = true;
      if (typeEl) typeEl.hidden = true;
      uiSet(cropEl, msg(lang, "scanSelected"));
      uiSet(problemEl, uiT("analyzing"));
      uiSet(confidenceEl, uiT("wait"));
      setBar(null);
      setSteps(uiT("wait"), "", "", "");
      setScanningUI(true);

      try {
        const backendLive = await hasLiveBackend();
        if (!backendLive) {
          const previewErr = new Error(msg(lang, "previewScanSub"));
          previewErr.isNoBackend = true;
          throw previewErr;
        }

        const formData = new FormData();
        formData.append("image", file);
        formData.append("language", lang);

        const data = await fetchJsonWithTimeout(
          "/api/scan",
          { method: "POST", body: formData },
          lang,
          SCAN_TIMEOUT_MS
        );
        if (!data || typeof data.problem !== "string") {
          throw new Error(msg(lang, "networkError"));
        }

        const conf = CONFIDENCE_BAR_WIDTH[data.confidence] ? data.confidence : "low";
        const confText = uiT(CONFIDENCE_KEYS[conf]);
        const isUnclear =
          data.issue_type === "unclear" ||
          data.is_plant === false ||
          data.is_plant_leaf === false ||
          Boolean(data.not_sure);

        lastScanResult = { data, isUnclear, conf };
        scanRuntimeKind = "result";

        if (isUnclear) {
          if (typeEl) typeEl.hidden = true;
          if (data.crop && data.crop.toLowerCase() !== "unknown") {
            uiSet(cropEl, data.crop);
          } else {
            uiReset(cropEl);
          }
          uiSet(problemEl, truncateWords(data.problem || msg(lang, "unclearPrefix"), 4));
          uiSet(
            confidenceEl,
            data.is_plant === false || data.is_plant_leaf === false
              ? msg(lang, "unclearNotPlant")
              : `${msg(lang, "unclearPrefix")} (${confText})`
          );
          setBar(
            data.is_plant === false || data.is_plant_leaf === false
              ? "20%"
              : CONFIDENCE_BAR_WIDTH[conf],
            "#FFB08A"
          );
          setSteps(msg(lang, "scanClearPhotoStep"), "", "", "");
        } else {
          if (typeEl) {
            const typeKey = ISSUE_TYPE_KEYS[data.issue_type];
            if (typeKey) {
              uiSet(typeEl, uiT(typeKey));
              typeEl.hidden = false;
            } else {
              typeEl.hidden = true;
            }
          }
          if (data.crop) {
            uiSet(cropEl, data.crop);
          } else {
            uiReset(cropEl);
          }
          uiSet(problemEl, truncateWords(data.problem || "", 4));
          uiSet(confidenceEl, confText);
          setBar(CONFIDENCE_BAR_WIDTH[conf], "#DFF63B");
          const steps = Array.isArray(data.steps) ? data.steps : [];
          setSteps(truncateWords(steps[0] || "", 8), "", truncateWords(steps[1] || "", 8), "");
        }
      } catch (err) {
        lastScanResult = null;
        if (typeEl) typeEl.hidden = true;
        if (err && err.isNoBackend) {
          await new Promise((resolve) => setTimeout(resolve, 2200));
          scanRuntimeKind = "preview";
          if (typeEl) {
            uiSet(typeEl, uiT("t_disease"));
            typeEl.hidden = false;
          }
          uiSet(cropEl, msg(lang, "scanSelected"));
          uiSet(problemEl, msg(lang, "previewNote"));
          uiSet(confidenceEl, uiT("conf_high"));
          setBar("85%", "#DFF63B");
          setSteps(msg(lang, "previewScanSub"), "", msg(lang, "previewScanStep2"), "");
        } else {
          scanRuntimeKind = "error";
          uiSet(cropEl, msg(lang, "scanFailedSub"));
          uiSet(problemEl, msg(lang, "scanFailed"));
          uiSet(confidenceEl, (err && err.message) || msg(lang, "networkError"));
          setBar(null);
          setSteps(msg(lang, "scanClearPhotoStep"), "", "", "");
        }
      } finally {
        isScanning = false;
        setScanningUI(false);
        scanBtn.disabled = false;
      }
    });

    return refreshScanTexts;
  }

  // 2B. MY CROP TIMELINE (#Timeline) & NOTIFICATIONS (.bell) — non-visual SQLite sync
  const CROP_CHOICES = [
    { id: "tomato", labels: { en: "Tomato", te: "టమాటా", hi: "टमाटर" } },
    { id: "paddy", labels: { en: "Paddy", te: "వరి", hi: "धान" } },
    { id: "chilli", labels: { en: "Chilli", te: "మిరప", hi: "मिर्च" } },
    { id: "cotton", labels: { en: "Cotton", te: "పత్తి", hi: "कपास" } },
    { id: "maize", labels: { en: "Maize", te: "మొక్కజొన్న", hi: "मक्का" } },
    { id: "groundnut", labels: { en: "Groundnut", te: "వేరుశనగ", hi: "मूंगफली" } },
    { id: "black gram", labels: { en: "Black gram", te: "మినుము", hi: "उड़द" } },
    { id: "green gram", labels: { en: "Green gram", te: "పెసర", hi: "मूंग" } },
    { id: "red gram", labels: { en: "Red gram", te: "కంది", hi: "अरहर" } },
    { id: "bengal gram", labels: { en: "Bengal gram", te: "శనగ", hi: "चना" } },
    { id: "wheat", labels: { en: "Wheat", te: "గోధుమ", hi: "गेहूँ" } },
    { id: "soybean", labels: { en: "Soybean", te: "సోయాబీన్", hi: "सोयाबीन" } },
    { id: "sorghum", labels: { en: "Sorghum", te: "జొన్న", hi: "ज्वार" } },
    { id: "millet", labels: { en: "Millet", te: "సజ్జలు", hi: "बाजरा" } },
    { id: "okra", labels: { en: "Okra", te: "బెండ", hi: "भिंडी" } },
    { id: "mustard", labels: { en: "Mustard", te: "ఆవాలు", hi: "सरसों" } },
    { id: "sesame", labels: { en: "Sesame", te: "నువ్వులు", hi: "तिल" } },
  ];

  const PLOT_CHOICES = ["Plot 1", "Plot 2", "North Plot", "South Plot"];

  function cropDisplayName(cropName, langCode) {
    const key = String(cropName || "").trim().toLowerCase();
    const found = CROP_CHOICES.find((c) => c.id === key);
    if (found) return found.labels[langCode] || found.labels.en;
    const raw = String(cropName || "").trim();
    return raw ? raw.charAt(0).toUpperCase() + raw.slice(1) : "";
  }

  function formatCropHeading(cropName, langCode) {
    const key = String(cropName || "").trim().toLowerCase();
    const found = CROP_CHOICES.find((c) => c.id === key);
    const label = found ? found.labels[langCode] || found.labels.en : cropName;
    if (langCode === "te") return `నా ${label} పంట`;
    if (langCode === "hi") return `मेरी ${label} की फसल`;
    return `My ${String(label).toLowerCase()} crop`;
  }

  function localTodayIso(daysAgo = 0) {
    const d = new Date(Date.now() - daysAgo * 86400000);
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, "0");
    const day = String(d.getDate()).padStart(2, "0");
    return `${y}-${m}-${day}`;
  }

  function defaultPlantingDate(daysAgo = 21) {
    return localTodayIso(daysAgo);
  }

  function initNotificationsBell() {
    const appRoot = document.getElementById("app");
    const bellBtns = [...document.querySelectorAll('button[aria-label="Notifications"]')];
    let liveReady = false;
    let latestItems = [];

    const updateBadges = (unreadCount) => {
      bellBtns.forEach((b) => b.classList.toggle("has-unread", unreadCount > 0));
    };

    const syncNotifications = async () => {
      const lang = currentLang();
      try {
        const data = await fetchJsonWithTimeout(
          `/api/notifications?language=${encodeURIComponent(lang)}`,
          { credentials: apiCredentials() },
          lang
        );
        if (data && Array.isArray(data.items)) {
          liveReady = true;
          latestItems = data.items;
          updateBadges(Number(data.unread_count || 0));
        }
      } catch (err) {
        if (err && err.isNoBackend) {
          liveReady = false;
        }
      }
    };

    const renderLiveSheet = async () => {
      if (!appRoot) return;
      const lang = currentLang();
      await syncNotifications();
      const backdrop = ensureSharedSheet(appRoot);
      if (!backdrop) return;
      const titleEl = backdrop.querySelector(".sheet-title");
      const bodyEl = backdrop.querySelector(".sheet-body");
      if (titleEl) titleEl.textContent = msg(lang, "notifTitle");
      if (bodyEl) {
        bodyEl.innerHTML = "";
        if (!latestItems.length) {
          const emptyCard = document.createElement("div");
          emptyCard.className = "sheet-alert";
          const sDiv = document.createElement("div");
          sDiv.className = "sheet-alert-s";
          sDiv.textContent = msg(lang, "notifEmpty");
          emptyCard.appendChild(sDiv);
          bodyEl.appendChild(emptyCard);
        } else {
          latestItems.forEach((item) => {
            const card = document.createElement("div");
            card.className = "sheet-alert";
            const tDiv = document.createElement("div");
            tDiv.className = "sheet-alert-t";
            tDiv.textContent = item.title;
            const sDiv = document.createElement("div");
            sDiv.className = "sheet-alert-s";
            sDiv.textContent = item.body;
            card.append(tDiv, sDiv);
            bodyEl.appendChild(card);
          });
        }
      }
      const sheetEl = backdrop.querySelector(".glass-sheet");
      if (sheetEl) sheetEl.scrollTop = 0;
      backdrop.classList.add("open");
      if (latestItems.some((i) => !i.is_read)) {
        try {
          const res = await fetchJsonWithTimeout(
            "/api/notifications/read",
            {
              method: "POST",
              credentials: apiCredentials(),
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ language: lang }),
            },
            lang
          );
          if (res && typeof res.unread_count === "number") {
            updateBadges(res.unread_count);
          } else {
            updateBadges(0);
          }
        } catch (_) {}
      }
    };

    if (appRoot) {
      appRoot.addEventListener(
        "click",
        (e) => {
          const btn = e.target && e.target.closest ? e.target.closest('button[aria-label="Notifications"]') : null;
          if (!btn || !liveReady) return;
          e.stopPropagation();
          e.preventDefault();
          renderLiveSheet();
        },
        true
      );
    }

    syncNotifications();
    return syncNotifications;
  }

  function ensureSharedSheet(appRoot) {
    let backdrop = appRoot.querySelector(".sheet-backdrop");
    if (!backdrop) {
      backdrop = document.createElement("div");
      backdrop.className = "sheet-backdrop";
      backdrop.setAttribute("role", "dialog");
      backdrop.setAttribute("aria-modal", "true");
      backdrop.innerHTML =
        '<div class="glass-sheet"><div class="sheet-head"><div class="sheet-title"></div><button type="button" class="sheet-close" aria-label="Close">×</button></div><div class="sheet-body"></div></div>';
      appRoot.appendChild(backdrop);
      backdrop.addEventListener("click", (e) => {
        if (e.target === backdrop || e.target.closest(".sheet-close")) {
          backdrop.classList.remove("open");
        }
      });
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && backdrop.classList.contains("open")) {
          backdrop.classList.remove("open");
        }
      });
    }
    const sheetEl = backdrop.querySelector(".glass-sheet");
    if (sheetEl) sheetEl.scrollTop = 0;
    return backdrop;
  }

  function initTimelineScreen(onProfileOrTaskUpdated) {
    const tlEl = document.getElementById("Timeline");
    if (!tlEl) return null;
    const appRoot = document.getElementById("app");

    const titleEl = tlEl.querySelector('[data-i18n="tl_title"]');
    const subEl = tlEl.querySelector('[data-i18n="tl_sub"]');
    const headerTapEl = titleEl ? titleEl.parentElement : null;
    const ringCardEl = tlEl.querySelector(".col > div:nth-of-type(3)");
    const progressRing = ringCardEl ? ringCardEl.querySelector("div") : null;
    const daysSinceEl = tlEl.querySelector('[data-i18n="days_since"]');
    const daysEl = daysSinceEl
      ? daysSinceEl.previousElementSibling
      : progressRing
      ? progressRing.querySelector(":scope > div > div:first-child")
      : null;
    const taskRows = [...tlEl.querySelectorAll(".col > div:nth-of-type(4) > div:nth-of-type(n+2)")];
    const stageEl = tlEl.querySelector('[data-i18n="flowering"]');
    const stageBars = [...tlEl.querySelectorAll(".col > div:nth-of-type(5) > div:nth-of-type(2) > div > div")];

    let lastTimelineData = null;
    let backendLive = false;
    let isOpeningCropSheet = false;

    const setRingPct = (pct) => {
      if (!progressRing || typeof pct !== "number") return;
      const clamped = Math.max(0, Math.min(100, Math.round(pct)));
      progressRing.style.background = `conic-gradient(#DFF63B 0 ${clamped}%,rgba(255,255,255,.18) 0)`;
    };

    const syncLocalTasksCache = (tasksList) => {
      try {
        const nextMap = {};
        (tasksList || []).forEach((tk, idx) => {
          const k = tk.task_key || `t${idx}`;
          nextMap[k] = Boolean(tk.done);
        });
        localStorage.setItem("agriveda.tasks", JSON.stringify(nextMap));
      } catch (_) {}
    };

    const applyTimelineData = (data, lang) => {
      lastTimelineData = data;
      if (data && data.has_profile && data.crop_profile) {
        const cp = data.crop_profile;
        uiSet(titleEl, formatCropHeading(cp.crop_name, lang));
        const subParts = [cp.plot_label || "Plot 1"];
        if (cp.variety) subParts.push(cp.variety);
        if (cp.planted_date) subParts.push(`${msg(lang, "plantedPrefix")} ${cp.planted_date}`);
        uiSet(subEl, subParts.join(" · "));

        if (daysEl && typeof data.days_since_planting === "number") {
          uiSet(daysEl, String(data.days_since_planting));
        }
        if (stageEl && data.stage_label) {
          uiSet(stageEl, data.stage_label);
        }
        if (typeof data.stage_index === "number") {
          stageBars.forEach((bar, idx) => {
            bar.style.background = idx <= data.stage_index ? "#DFF63B" : "rgba(255,255,255,.2)";
          });
        }
        setRingPct(data.progress_pct);
      } else {
        // Honest empty crop state when live backend is connected (no hardcoded sample numbers/text)
        uiSet(titleEl, msg(lang, "emptyCropTitle"));
        uiSet(subEl, msg(lang, "emptyCropSub"));
        if (daysEl) uiSet(daysEl, "–");
        if (stageEl) uiSet(stageEl, msg(lang, "emptyCropStage"));
        stageBars.forEach((bar) => {
          bar.style.background = "rgba(255,255,255,.2)";
        });
        setRingPct(0);
      }

      if (data && Array.isArray(data.tasks) && data.tasks.length > 0) {
        syncLocalTasksCache(data.tasks);
        taskRows.forEach((row, rIdx) => {
          const serverTask = data.tasks.find((t) => t.task_key === `t${rIdx}`) || data.tasks[rIdx];
          if (!serverTask) return;
          const titleNode = row.querySelector(".task-title") || row.children[1]?.children[0];
          const subNode = row.children[1]?.children[1];
          uiSet(titleNode, serverTask.title);
          uiSet(subNode, serverTask.subtitle);
          const done = Boolean(serverTask.done);
          row.classList.toggle("task-done", done);
          row.setAttribute("aria-pressed", done ? "true" : "false");
        });
      } else if (data && !data.has_profile) {
        syncLocalTasksCache([]);
        taskRows.forEach((row) => {
          row.classList.remove("task-done");
          row.setAttribute("aria-pressed", "false");
        });
      }
    };

    const syncTimeline = async () => {
      const lang = currentLang();
      try {
        const data = await fetchJsonWithTimeout(
          `/api/timeline?language=${encodeURIComponent(lang)}`,
          { credentials: apiCredentials() },
          lang
        );
        backendLive = true;
        applyTimelineData(data, lang);
      } catch (err) {
        if (err && err.isNoBackend) {
          backendLive = false;
          return;
        }
      }
    };

    const openCropSetupSheet = async () => {
      if (!appRoot || isOpeningCropSheet) return;
      const lang = currentLang();
      const backdrop = ensureSharedSheet(appRoot);
      if (backdrop.classList.contains("open")) return;
      isOpeningCropSheet = true;

      let savedCrops = [];
      try {
        const listRes = await fetchJsonWithTimeout(
          `/api/crops?language=${encodeURIComponent(lang)}`,
          { credentials: apiCredentials() },
          lang
        );
        backendLive = true;
        if (listRes && Array.isArray(listRes.crops)) savedCrops = listRes.crops;
      } catch (_) {
      } finally {
        isOpeningCropSheet = false;
      }

      const titleNode = backdrop.querySelector(".sheet-title");
      const bodyNode = backdrop.querySelector(".sheet-body");
      if (titleNode) titleNode.textContent = msg(lang, "cropSheetTitle");

      const currentCp = (lastTimelineData && lastTimelineData.crop_profile) || {};
      const activeRow = savedCrops.find((s) => s.is_active) || null;
      let editingCropId =
        currentCp && currentCp.id
          ? Number(currentCp.id)
          : activeRow
          ? Number(activeRow.id)
          : null;
      let selectedCrop = (currentCp.crop_name || "tomato").toLowerCase();
      let selectedPlot = currentCp.plot_label || "Plot 1";

      const inputStyle =
        "width:100%;box-sizing:border-box;padding:11px 14px;border-radius:16px;border:1px solid rgba(255,255,255,.22);background:rgba(255,255,255,.09);color:#fff;font:400 14px Urbanist,'Noto Sans Telugu','Noto Sans Devanagari',sans-serif;outline:none";

      bodyNode.innerHTML = "";

      const syncSaveBtnLabel = () => {
        if (!saveBtn) return;
        saveBtn.textContent =
          editingCropId === null && savedCrops.length > 0
            ? msg(lang, "saveNewCropBtn")
            : msg(lang, "saveCropBtn");
      };

      const pickNextUnusedPlot = () => {
        const usedPlots = new Set(savedCrops.map((c) => String(c.plot_label || "").toLowerCase()));
        const free = PLOT_CHOICES.find((p) => !usedPlots.has(p.toLowerCase()));
        return free || `Plot ${savedCrops.length + 1}`;
      };

      let addNewChipBtn = null;
      const savedLbl = document.createElement("div");
      savedLbl.className = "sheet-label";
      savedLbl.textContent = msg(lang, "savedPlotsLabel");
      const savedWrap = document.createElement("div");
      savedWrap.className = "sheet-chips";

      const renderSavedChips = () => {
        savedWrap.innerHTML = "";
        savedCrops.forEach((sc) => {
          const itemWrap = document.createElement("div");
          itemWrap.style.cssText = "display:inline-flex;align-items:center;gap:4px";

          const b = document.createElement("button");
          b.type = "button";
          b.className = "sheet-chip" + (editingCropId === Number(sc.id) ? " on" : "");
          b.textContent = `${cropDisplayName(sc.crop_name, lang)} · ${sc.plot_label}`;
          b.addEventListener("click", async () => {
            try {
              const activated = await fetchJsonWithTimeout(
                `/api/crops/${sc.id}/activate?language=${encodeURIComponent(lang)}`,
                { method: "POST", credentials: apiCredentials() },
                lang
              );
              applyTimelineData(activated, lang);
              backdrop.classList.remove("open");
              if (typeof onProfileOrTaskUpdated === "function") onProfileOrTaskUpdated("crop");
            } catch (_) {}
          });

          const del = document.createElement("button");
          del.type = "button";
          del.setAttribute("aria-label", `${msg(lang, "deleteCropAria")} ${sc.plot_label}`);
          del.textContent = "×";
          del.style.cssText =
            "width:24px;height:24px;border-radius:50%;border:1px solid rgba(255,255,255,.22);background:rgba(255,255,255,.08);color:#fff;font-size:15px;line-height:1;padding:0;cursor:pointer";
          del.addEventListener("click", async (ev) => {
            ev.stopPropagation();
            try {
              const nextTl = await fetchJsonWithTimeout(
                `/api/crops/${sc.id}?language=${encodeURIComponent(lang)}`,
                { method: "DELETE", credentials: apiCredentials() },
                lang
              );
              savedCrops = savedCrops.filter((item) => Number(item.id) !== Number(sc.id));
              applyTimelineData(nextTl, lang);
              if (typeof onProfileOrTaskUpdated === "function") onProfileOrTaskUpdated("crop");
              if (nextTl && nextTl.crop_profile && nextTl.crop_profile.id) {
                editingCropId = Number(nextTl.crop_profile.id);
                selectedCrop = (nextTl.crop_profile.crop_name || "tomato").toLowerCase();
                selectedPlot = nextTl.crop_profile.plot_label || "Plot 1";
                varInput.value = nextTl.crop_profile.variety || "";
                dateInput.value = nextTl.crop_profile.planted_date || defaultPlantingDate(21);
              } else {
                editingCropId = null;
                selectedPlot = "Plot 1";
                varInput.value = "";
              }
              renderSavedChips();
              syncSaveBtnLabel();
            } catch (_) {}
          });

          itemWrap.append(b, del);
          savedWrap.appendChild(itemWrap);
        });

        if (savedCrops.length > 0) {
          addNewChipBtn = document.createElement("button");
          addNewChipBtn.type = "button";
          addNewChipBtn.className = "sheet-chip" + (editingCropId === null ? " on" : "");
          if (editingCropId !== null) {
            addNewChipBtn.style.cssText = "border-style:dashed;border-color:rgba(223,246,59,.55);color:#DFF63B";
          }
          addNewChipBtn.textContent = msg(lang, "addPlotBtn");
          addNewChipBtn.addEventListener("click", () => {
            editingCropId = null;
            selectedPlot = pickNextUnusedPlot();
            varInput.value = "";
            dateInput.value = defaultPlantingDate(14);
            [...plotChips.children].forEach((n) => {
              n.classList.toggle("on", n.textContent === selectedPlot);
            });
            renderSavedChips();
            syncSaveBtnLabel();
          });
          savedWrap.appendChild(addNewChipBtn);
        }
      };

      const cropLbl = document.createElement("div");
      cropLbl.className = "sheet-label";
      cropLbl.textContent = msg(lang, "cropLabel");
      const cropChips = document.createElement("div");
      cropChips.className = "sheet-chips";
      CROP_CHOICES.forEach((c) => {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "sheet-chip" + (selectedCrop === c.id ? " on" : "");
        chip.textContent = c.labels[lang] || c.labels.en;
        chip.addEventListener("click", () => {
          selectedCrop = c.id;
          [...cropChips.children].forEach((n) => n.classList.remove("on"));
          chip.classList.add("on");
        });
        cropChips.appendChild(chip);
      });

      const plotLbl = document.createElement("div");
      plotLbl.className = "sheet-label";
      plotLbl.textContent = msg(lang, "plotLabel");
      const plotChips = document.createElement("div");
      plotChips.className = "sheet-chips";
      PLOT_CHOICES.forEach((pl) => {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "sheet-chip" + (selectedPlot === pl ? " on" : "");
        chip.textContent = pl;
        chip.addEventListener("click", () => {
          selectedPlot = pl;
          // Picking a different plot not owned by current edit targets adding a plot cleanly
          if (editingCropId !== null && currentCp.plot_label && pl !== currentCp.plot_label) {
            const matchExisting = savedCrops.find(
              (c) => String(c.plot_label || "").toLowerCase() === pl.toLowerCase()
            );
            editingCropId = matchExisting ? Number(matchExisting.id) : null;
            renderSavedChips();
            syncSaveBtnLabel();
          }
          [...plotChips.children].forEach((n) => n.classList.remove("on"));
          chip.classList.add("on");
        });
        plotChips.appendChild(chip);
      });

      const varLbl = document.createElement("div");
      varLbl.className = "sheet-label";
      varLbl.textContent = msg(lang, "varietyLabel");
      const varInput = document.createElement("input");
      varInput.type = "text";
      varInput.maxLength = 60;
      varInput.placeholder = msg(lang, "varietyPh");
      varInput.value = currentCp.variety || "";
      varInput.style.cssText = inputStyle;

      const dateLbl = document.createElement("div");
      dateLbl.className = "sheet-label";
      dateLbl.textContent = msg(lang, "plantedDateLabel");
      const dateInput = document.createElement("input");
      dateInput.type = "date";
      const todayIso = localTodayIso(0);
      dateInput.max = todayIso;
      dateInput.value = currentCp.planted_date || defaultPlantingDate(21);
      dateInput.style.cssText = `${inputStyle};color-scheme:dark`;

      const errNote = document.createElement("div");
      errNote.style.cssText = "color:#FFB08A;font-size:13px;min-height:18px;margin-top:8px";

      const saveBtn = document.createElement("button");
      saveBtn.type = "button";
      saveBtn.style.cssText =
        "margin-top:8px;width:100%;height:50px;border:0;border-radius:25px;background:#DFF63B;color:#0B2214;font:500 16px Urbanist,sans-serif;cursor:pointer";
      syncSaveBtnLabel();

      saveBtn.addEventListener("click", async () => {
        errNote.textContent = "";
        if (!dateInput.value || dateInput.value > todayIso) {
          errNote.textContent = msg(lang, "networkError");
          return;
        }
        let savedSoil = "";
        try {
          const land = JSON.parse(localStorage.getItem("agriveda.land") || "null");
          if (land && land.soil) savedSoil = String(land.soil);
        } catch (_) {}

        saveBtn.disabled = true;
        saveBtn.textContent = msg(lang, "savingCropBtn");
        try {
          const payload = {
            crop_name: selectedCrop,
            planted_date: dateInput.value,
            variety: varInput.value.trim(),
            soil_type: savedSoil,
            plot_label: selectedPlot,
            language: lang,
          };
          if (editingCropId !== null) {
            payload.crop_id = editingCropId;
          }
          const saved = await fetchJsonWithTimeout(
            "/api/crop",
            {
              method: "POST",
              credentials: apiCredentials(),
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(payload),
            },
            lang
          );
          backendLive = true;
          applyTimelineData(saved, lang);
          backdrop.classList.remove("open");
          if (typeof onProfileOrTaskUpdated === "function") onProfileOrTaskUpdated("crop");
        } catch (err) {
          errNote.textContent = (err && err.message) || msg(lang, "networkError");
        } finally {
          saveBtn.disabled = false;
          syncSaveBtnLabel();
        }
      });

      if (savedCrops.length > 0) {
        renderSavedChips();
        bodyNode.append(savedLbl, savedWrap);
      }
      bodyNode.append(
        cropLbl,
        cropChips,
        plotLbl,
        plotChips,
        varLbl,
        varInput,
        dateLbl,
        dateInput,
        errNote,
        saveBtn
      );
      const sheetEl = backdrop.querySelector(".glass-sheet");
      if (sheetEl) sheetEl.scrollTop = 0;
      backdrop.classList.add("open");
    };

    [headerTapEl, ringCardEl].forEach((trigger) => {
      if (!trigger) return;
      trigger.style.cursor = "pointer";
      trigger.setAttribute("role", "button");
      trigger.setAttribute("tabindex", "0");
      trigger.addEventListener("click", openCropSetupSheet);
      trigger.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openCropSetupSheet();
        }
      });
    });

    taskRows.forEach((row, rIdx) => {
      const toggleWithBackend = async (ev) => {
        if (!backendLive) return;
        // Stop ui.js's private taskDone/syncRingProgress handler from racing with real SQLite state
        ev.stopImmediatePropagation();
        ev.stopPropagation();
        const prevDone = row.classList.contains("task-done");
        const nextDone = !prevDone;
        row.classList.toggle("task-done", nextDone);
        row.setAttribute("aria-pressed", nextDone ? "true" : "false");

        const key = `t${rIdx}`;
        try {
          const curMap = JSON.parse(localStorage.getItem("agriveda.tasks") || "{}") || {};
          curMap[key] = nextDone;
          localStorage.setItem("agriveda.tasks", JSON.stringify(curMap));
        } catch (_) {}

        try {
          const res = await fetchJsonWithTimeout(
            "/api/tasks/toggle",
            {
              method: "POST",
              credentials: apiCredentials(),
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                task_key: key,
                done: nextDone,
                language: currentLang(),
              }),
            },
            currentLang()
          );
          if (res && typeof res.progress_pct === "number") {
            setRingPct(res.progress_pct);
          }
          if (typeof onProfileOrTaskUpdated === "function") onProfileOrTaskUpdated("task");
        } catch (_) {
          row.classList.toggle("task-done", prevDone);
          row.setAttribute("aria-pressed", prevDone ? "true" : "false");
        }
      };

      row.addEventListener("click", toggleWithBackend, true);
      row.addEventListener(
        "keydown",
        (ev) => {
          if (!backendLive) return;
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            toggleWithBackend(ev);
          }
        },
        true
      );
    });

    document.addEventListener("screenchange", (ev) => {
      if (ev && ev.detail && ev.detail.to === "Timeline") {
        syncTimeline();
      }
    });

    syncTimeline();
    return syncTimeline;
  }

  const refreshMainPlan = initMainScreen();
  const refreshNotifications = initNotificationsBell();
  const refreshTimeline = initTimelineScreen((kind) => {
    if (kind === "crop" && typeof refreshMainPlan === "function") refreshMainPlan();
    if (typeof refreshNotifications === "function") refreshNotifications();
  });
  const refreshAskTexts = initAskScreen();
  const refreshScanTexts = initScanScreen();

  document.addEventListener("langchange", () => {
    if (typeof refreshMainPlan === "function") refreshMainPlan();
    if (typeof refreshTimeline === "function") refreshTimeline();
    if (typeof refreshNotifications === "function") refreshNotifications();
    if (typeof refreshAskTexts === "function") refreshAskTexts();
    if (typeof refreshScanTexts === "function") refreshScanTexts();
  });
})();

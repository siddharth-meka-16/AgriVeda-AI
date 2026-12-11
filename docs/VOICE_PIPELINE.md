# VOICE_PIPELINE.md

## 1. End-to-End Voice Flow (Preserved from Inspected `frontend/api.js`)

```text
[Farmer taps #mic]
   │  (Direct user gesture)
   ├──> Stop any active speechSynthesis & unlock mobile TTS with 0-volume primer
   ├──> navigator.mediaDevices.getUserMedia({ audio: true })
   ├──> MediaRecorder starts (250ms slices; webm/opus -> mp4 -> ogg)
   ├──> Web Audio API AnalyserNode (fftSize=512) polls RMS every 100ms
   │       ├── rms >= 3.5 -> speechDetected = true, reset silence timer
   │       └── speechDetected && pause >= 1500ms -> auto-stop recording
   │    (Or manual tap #mic / 30s MAX_RECORD_MS stops recording)
   ▼
[Client Pre-Checks]
   ├── duration < 600ms OR blob < 1500B OR !sawSound -> "I didn't catch that, please try again"
   ├── blob > 5 MB -> "Recording too large"
   └── Passes -> POST /api/transcribe (multipart: audio + language)
          │
          ▼
[Backend /api/transcribe]
   ├── Validate MIME/extension & <= 5 MB strictly in memory (never written to disk)
   ├── Call Groq Whisper Large V3 Turbo with language hint + agri vocabulary prompt
   ├── On failure / low-confidence -> accuracy fallback to Whisper Large V3
   ├── Filter Whisper hallucinations ("Thank you for watching.", repeated chars, no_speech_prob)
   └── Return { "text": "...", "language": "en|te|hi" }
          │
          ▼
[Client Chains to Chat & Auto-TTS]
   ├── Ensure >= 3 alphabetic/Indic chars -> put transcript in right-aligned .chat-q bubble
   ├── POST /api/chat { message: text, language: selectedLang }
   ├── Render reply in left-aligned .chat-a bubble + show .speak-btn
   └── Automatically call speakAnswer(..., currentACard) via browser Web Speech API
```

## 2. Language Hint & Vocabulary Prompt
- Pass `language` from `AgriUI.getLang()` (`en`, `te`, `hi`) as Whisper's `language` hint so Telugu/Hindi crop names aren't misrecognized as English phonetics.
- Provide a concise domain prompt to bias Whisper toward rural Indian terminology (`"crop, soil, irrigation, spray, fertiliser, disease, tomato, paddy, chilli, cotton"`).
- Note Whisper hallucination guards: reject common silent-audio artifacts (`"you"`, `"Thank you for watching"`, punctuation-only strings, `< 3` letters).

## 3. Mobile Playback & Hardware Caveats
- **HTTPS / `localhost` Requirement:** `getUserMedia` and `MediaRecorder` are blocked by Chrome/Safari on plain `http://192.168.x.x` LAN URLs; testing real mic capture on phones requires `adb reverse` (`http://localhost:8000`) or HTTPS deployment (Vercel/Render).
- **Leaving `#Ask`:** `script.js` dispatches `screenchange` on navigation, which triggers `stopSpeech()` in `api.js` so audio stops cleanly if the farmer switches screens mid-sentence.
- **Per-Card Replay:** Every answered `.chat-a` card stores `data-lang` and provides `.speak-btn` to replay or stop that turn anytime.

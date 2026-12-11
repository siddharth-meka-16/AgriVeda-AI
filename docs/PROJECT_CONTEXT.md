# PROJECT_CONTEXT.md

## 1. Product Purpose
AgriVeda helps Indian farmers make safer daily field decisions from an affordable smartphone browser without app-store downloads or complex forms. It combines:
1. **Live weather & 3 daily field actions** on the Home dashboard (`#Main`).
2. **My Crop growth tracking & daily checklist** (`#Timeline`) paired with **soil/season crop recommendations** (`#Recommend`).
3. **Visual crop/leaf/pest scanning** (`#Scan`) with hexagon scan feedback and step-by-step guidance.
4. **Multilingual voice & chat assistant** (`#Ask`) supporting English (`en`), Telugu (`te`), and Hindi (`hi`) with spoken audio playback.

## 2. Target User & Environment Constraints
- **Device Reality:** Entry-level Android smartphones (`360×800` to `412×915`), occasional older compact phones (`<= 740px` height), intermittent rural 3G/4G connectivity, and bright outdoor sunlight.
- **Accessibility:** Large touch targets (`>= 44–58px`), short scannable sentences, right-aligned farmer questions vs left-aligned assistant answers, automatic silence-stop voice capture, and native-script UI across English, Telugu, and Hindi.
- **Branch State:** Active development on branch `backend-design` created from `main` at commit `5b047d8` (clean working frontend UI finalized on `main`).

## 3. Non-Negotiable Domain Guardrails
- **Zero Dosages:** Never invent or print chemical pesticide/fertiliser dosages, spray concentrations, or mixing ratios.
- **Grounded Advice Only:** Cite agricultural guides (`Source: <friendly name>`) strictly when retrieved evidence supports the answer; otherwise give concise general hygiene advice and refer the farmer to a local agriculture officer.
- **Strict Language Respect:** The farmer's selected UI language (`en`, `te`, or `hi`) governs responses, plans, scan labels, and error messages cleanly without mixing scripts/languages.
- **UI Protection:** All visual design, layout, CSS tokens (`#0B2214` background, `#DFF63B` lime accents, glass cards), and HTML structure are locked.

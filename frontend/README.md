# Frontend – Förderdaten-System

Oberfläche der Beraterinnen: React 19, Vite, TypeScript, Tailwind, TanStack Query. Eine
Single-Page-App ohne Server-Rendering; das Backend ist die FastAPI unter `api/`.

## Starten und bauen

```powershell
cd frontend
& "C:\Program Files\nodejs\npm.cmd" ci            # Abhängigkeiten nach package-lock.json
& "C:\Program Files\nodejs\npm.cmd" run dev       # Entwicklung → http://localhost:5173
& "C:\Program Files\nodejs\npm.cmd" run build     # Produktion → frontend/dist/
```

- **API-Aufrufe** gehen an `/api/...`. In der Entwicklung leitet der Vite-Proxy (`vite.config.ts`)
  sie an `http://localhost:8000` weiter und entfernt dabei das Präfix `/api`.
- **Auf dem Server** (`https://foerder.example.org`) gibt es keinen eigenen Frontend-Container: Caddy
  (`docker-compose.server.yml`, `docker/caddy/Caddyfile`) liefert `frontend/dist` aus und reicht `/api` wie der
  Vite-Proxy ohne Präfix an das Backend weiter. Gebaut wird dort im Node-Container, siehe
  `documentation/uebergabe/gex45_einrichtung.md`, Schritt 11.
- **CORS:** Erlaubte Ursprünge stehen in `api/config.py` (`cors_origins`).

## Aufbau

- `src/pages/` – Seiten je Bereich. Der Fall-Workspace `anfragen/AnfrageWorkspace.tsx` bündelt die
  Prozess-Tabs einer Anfrage (Organisation, Suchprofil, Idee, Matching, Eignung).
- `src/api/` – ein Modul je Backend-Router, `client.ts` setzt Basis-URL und Token.
- `src/components/` – Layout, UI-Bausteine (z. B. `KiBadge`, `FristAnzeige`, `PruefalterBadge`).
- `src/constants/taxonomie.ts` – Spiegel der Wertelisten aus `utils/taxonomie.py`. Bei jeder Änderung
  beide Dateien anpassen; `tests/test_taxonomie.py` prüft, dass sie gleich sind.

## Prüfen

```powershell
& "C:\Program Files\nodejs\npx.cmd" tsc -b --noEmit   # Typprüfung, muss fehlerfrei sein
& "C:\Program Files\nodejs\npm.cmd" run lint
```

`npm run lint` meldet Stand 2026-11-18 sieben bekannte Befunde ohne Fehlverhalten: sechsmal
`react-refresh/only-export-components` (Hilfsfunktionen neben Komponenten exportiert; betrifft nur
das Hot-Reload) und einmal `react-hooks/set-state-in-effect` in `FoerderprogrammeListe.tsx`
(Zurücksetzen der Seitenzahl bei Filterwechsel, ein zusätzlicher Render).

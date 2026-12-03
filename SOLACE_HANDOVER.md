# SOLACE — Complete Technical Handover Document for Claude IDE

> **Handover Date:** 2026-12-03  
> **Project Root:** `c:\Users\Adhav\Downloads\quantum-disaster`  
> **Git Branch / HEAD:** `backend-optimization` @ `52eaf09` (`52eaf09aee5c382341cd613d3a0e7b82327ca8cc`)  
> **Security Notice:** All passwords, API keys, tokens, OTP secrets, personal email addresses, and phone numbers have been intentionally redacted or omitted from this document.

---

## PART 1 — PROJECT IDENTITY AND PURPOSE

### What Solace Is
**Solace** (internally packaged in `package.json` and early Python modules as **QDO — Quantum Disaster Resource Optimizer**) is a smart-campus emergency dispatch digital twin and multi-resource allocation platform modeled after the **Dayananda Sagar College of Engineering (DSCE)** campus layout.

It combines:
1. An interactive **3D WebGL Digital Twin Dashboard** built with Three.js (`index.html` / `QDO - Campus Emergency Dispatch.html`), featuring 12 named campus buildings, asphalt vehicle roads, pedestrian walkways, landscaping, emergency vehicle fleets, live incident beacons, and real-time Dijkstra vehicle routing with blocked-road detours.
2. A **Python Optimization & Simulation Engine** (`data/`, `simulation/`, `optimization/`, `utils/`) exposed over HTTP by a **FastAPI** service (`server.py`, port `8000`) and also paired with an alternate **Streamlit** command interface (`app.py`) secured via Twilio SMS OTP (`auth/`).

### Real-World Problem & Why Campus Resource Allocation Matters
During multi-hazard campus crises (simultaneous fires, medical emergencies, traffic accidents, or flooding/structural failures across academic, hostel, dining, and sports zones), emergency commanders face competing demands under tight physical resource caps (limited ambulances, fire/rescue teams, medical kits, and personnel) alongside blocked internal roadways. Manual first-come/severity-only dispatch often starves nearby high-leverage emergencies or ignores travel-time penalties.

### Intended Users
- **Campus Emergency Coordinators / Incident Commanders / Safety Officers** managing live response dispatch.
- **Disaster Response Specialists & Researchers** comparing deterministic priority heuristics against global combinatorial QUBO optimization and running scenario stress tests.

### Primary Objectives
1. Provide real-time situational awareness over a recognizable 12-building campus twin.
2. Compare **Greedy Baseline** vs. **QUBO (Classical CPU Simulated Annealing)** allocation decisions transparently on identical scenario inputs.
3. Visualize emergency vehicles driving along valid **vehicle-only roads** (never across lawns, buildings, or pedestrian footpaths), detouring around active roadblocks, and stopping at building road frontages.
4. Provide explainable metrics and per-incident allocation rationale (XAI) rather than opaque black-box scores.

### Complete User Journey (Primary Web Digital Twin)
1. **Startup & Health Check**: User launches FastAPI (`uvicorn`, port `8000`) and the static web frontend (port `3000`). The browser opens at `index.html` / `QDO - Campus Emergency Dispatch.html` and checks `GET /api/health`.
2. **Admin Sign-In**: `#authGateModal` gates interaction to Admin sign-in (Viewer mode was removed in commit `cabd402`). After verifying against `ADMIN_ACCOUNTS`, the main 3D campus loads in a calm all-green standby state (`0` active incidents).
3. **Scenario Dispatch or Incident Injection**:
   - Choosing `ALPHA`, `BETA`, `GAMMA`, or `STRESS` triggers `POST /api/solve`, receives backend allocations, blocked routes, and metrics, spawns color-coded 3D incidents + blocked-route road barricades, and animates fleet dispatch.
   - Alternatively, selecting `RANDOM`, any of the 8 local campus hub presets, or filling the Incident Reporting form runs the local in-browser solver (`solveGreedy` or `solveQUBO`) directly in JS.
4. **3D Inspection & Camera Control**: Users orbit, pan, zoom smoothly with mouse wheel or laptop touchpad, click buildings or floating pins to inspect telemetry and focus the camera, toggle 5 map layers, or switch solver modes.
5. **Benchmarking & Resolution**: Vehicles follow shortest unblocked Dijkstra paths, park at building frontages, work for 7 simulation seconds, trigger resolution effects (emerald perimeter markers + expanding shockwaves), return to depot, and users can inspect side-by-side **Compare Both** and **Explainability** reports in `#compareModal`.

### What Differentiates Solace from Conventional Dashboards
- Evaluates **combinatorial resource contention** using a Quadratic Unconstrained Binary Optimization (QUBO / BQM) formulation paired with classical Simulated Annealing (`dimod` + `dwave-neal`), alongside a fast-path in-browser JS SA solver.
- Links mathematical optimization outputs directly to a spatial 3D digital twin with distinct vehicle types, road-only Dijkstra detouring, and XAI rationales (`utils/explainability.py`).

### Current Scope vs. Intended Future Scope
- **Implemented Today**: Interactive 3D 12-building campus, client-side Admin auth modal + standalone Streamlit Twilio OTP portal, 5-endpoint FastAPI server, 4 backend scenarios (`ALPHA`, `BETA`, `GAMMA`, `STRESS`) + random generator, Greedy & QUBO solvers (both Python and JS), blocked-route 3D hazard overlays + road detours, benchmark comparison modal, and 5 map layer toggles.
- **Intended Future / Pending**: True persistent backend simulation session across `/api/inject` calls, full 12-building 1:1 mapping in backend `LOCATIONS` (currently 8 generic nodes collapsed into 5 3D buildings), server-side FastAPI auth parity, unified 3D dispatch directly obeying backend `AllocationRecord` unit counts, and remaining Stage B refinements (see Part 17).

---

## PART 2 — COMPLETE TECHNOLOGY STACK

*(Verified strictly against `package.json`, `requirements.txt`, `npm list --depth=0`, `pip list`, and source imports on host.)*

| Layer | Technology / Library | Configured Spec | Observed Installed Version | Where & Why Used |
|---|---|---|---|---|
| **Web Frontend** | HTML5 / CSS3 / Vanilla ES6+ JS | N/A | Browser native | Single-file web app (`index.html` & synced copy `QDO - Campus Emergency Dispatch.html`) |
| **3D Engine** | **Three.js** | `^0.128.0` (`package.json`) | `r128` via CDN (`cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js`) + `128` in `node_modules` | WebGL 3D campus rendering, custom procedural meshes, shaders (`ShaderMaterial`), raycasting, sprite labels |
| **Fonts** | Google Fonts (`Inter`, `JetBrains Mono`) | CSS `<link>` | Loaded from `fonts.googleapis.com` | UI typography (`Inter`) and tabular numeric readouts (`JetBrains Mono`) |
| **Node Tooling** | Node.js / npm | — | Node `v24.16.0`, npm `11.13.0` | Static frontend dev serving |
| **Static Dev Servers** | `serve`, `live-server` | `serve@^14.2.4`, `live-server@^1.2.2` | `serve@14.2.6`, `live-server@1.2.2` | `npm run serve` (`serve . -p 3000`) & `npm start` (`live-server`) |
| **Backend Runtime** | Python | `>=3.9` (`requirements.txt`) | `Python 3.14.4` | Simulation, optimization, FastAPI, Streamlit, auth, tests |
| **REST API** | **FastAPI** + **Uvicorn** + **Pydantic** | Not pinned in `requirements.txt` ⚠️ | `fastapi 0.136.1`, `uvicorn 0.46.0`, `pydantic 2.13.4` | `server.py` REST endpoints on port `8000` with CORS middleware |
| **Alt UI & Charts** | **Streamlit** + **Plotly** + **Pandas** | `streamlit>=1.28`, `plotly>=5.15`, `pandas>=2.0` | `streamlit 1.63.0`, `plotly 7.0.0`, `pandas 3.0.3` | `app.py` multi-tab dashboard + `auth/ui.py` login portal |
| **Graph Routing** | **NetworkX** | `networkx>=3.1` | `networkx 3.6.1` | `data/campus.py` campus road graph & Dijkstra shortest paths |
| **QUBO & SA** | **dimod** + **dwave-neal** | `dimod>=0.12`, `dwave-neal>=0.6` | `dimod 0.12.22`, `dwave-neal 0.6.0` (`dwave-samplers 1.8.0`) | `optimization/qubo.py` BQM creation & classical CPU Simulated Annealing |
| **PyQUBO** | `pyqubo` | `pyqubo>=1.4` (`requirements.txt`) | **NOT INSTALLED** in `pip list`; **NOT IMPORTED** anywhere | Legacy listing in `requirements.txt`; QUBO dictionary is built directly in `QUBOFormulator.formulate()` |
| **Numerics** | **NumPy**, **SciPy** | `numpy>=1.24`, `scipy>=1.11` | `numpy 2.4.4`, `scipy 1.17.1` | `simulation/simulation.py`, `utils/distance.py`, `utils/metrics.py` (`scipy` unused in current imports) |
| **Auth / SMS** | **Twilio** + **python-dotenv** | `twilio>=9.0`, `python-dotenv>=1.0` | `twilio 9.11.2`, `python-dotenv 1.2.3` | `auth/twilio_verify.py` SMS OTP (Programmable Messaging & Verify v2) for Streamlit UI |
| **Testing** | **pytest**, `unittest` | `stdlib unittest` | `pytest 8.4.2` | `test_auth.py`, `test_comprehensive.py`, `test_dynamic_simulation.py`, `test_optimization.py`, `test_simulation.py` |
| **Storage / DB** | Local JSON file (`data/responders.json`) | Built-in `json` | Built-in | Stores 3 responder records; **NO SQL database or ORM** is implemented (no SQLAlchemy/SQLite/PostgreSQL imports exist) |

> **Important Note on Missing Dependencies in `requirements.txt`**: `fastapi` and `uvicorn` are required by `server.py` and installed globally in Python `3.14.4`, but are **NOT yet listed in `requirements.txt`**. Conversely, `pyqubo>=1.4` is listed in `requirements.txt` even though it is unused and not installed under Python 3.14.4.

---

## PART 3 — COMPLETE PROJECT ARCHITECTURE

### Architectural Overview
Solace currently operates with **two parallel, decoupled presentation layers** atop a shared Python core:
1. **Primary Production/Demo Stack (Web 3D Digital Twin + REST API)**:
   - Browser loads `index.html` (or `QDO - Campus Emergency Dispatch.html`) on port `3000`.
   - Talks over `fetch()` (`API_BASE = 'http://localhost:8000'`) to `server.py` (FastAPI).
   - Also contains a self-contained JS Three.js engine, 20-node road graph (`ROAD_NODES`/`ROAD_ADJ`), and local JS `solveGreedy`/`solveQUBO` dispatch engine.
2. **Secondary Legacy/Research UI (`app.py` + `auth/`)**:
   - Standalone Streamlit dashboard importing `data/`, `simulation/`, `optimization/`, `utils/`, and `auth/` directly in Python without HTTP.

```mermaid
flowchart TB
    subgraph Client["Web Frontend (index.html / QDO - Campus Emergency Dispatch.html :3000)"]
        AuthJS["#authGateModal (Client ADMIN_ACCOUNTS)"]
        UI["Workspace UI: KPIs, Scenario Bar, Aside Tabs, Modals"]
        Three["Three.js r128 Engine: 12 Buildings, Fountain, Blocked Overlays"]
        JSNav["ROAD_NODES (20) + ROAD_ADJ (25) Dijkstra + Active Detours"]
        JSSolvers["Local solveGreedy() & solveQUBO() + assign()"]
    end

    subgraph API["FastAPI REST Bridge (server.py :8000)"]
        EHealth["GET /api/health"]
        ELocs["GET /api/locations"]
        EScens["GET /api/scenarios"]
        ESolve["POST /api/solve"]
        EInject["POST /api/inject"]
    end

    subgraph Core["Python Backend Core"]
        Campus["data/campus.py (8 LOCATIONS, 14 _EDGES, NetworkX)"]
        Scens["data/scenarios.py (ALPHA, BETA, GAMMA, STRESS, RANDOM)"]
        Sim["simulation/ (SimulationState, EmergencyManager, ResourceManager, DynamicSimulation)"]
        Opt["optimization/ (GreedyBaselineSolver, QUBOSolver via dimod+neal)"]
        Utils["utils/ (metrics.py, distance.py, explainability.py)"]
    end

    subgraph AltUI["Standalone Streamlit Dashboard (app.py)"]
        StAuth["auth/ (Twilio SMS OTP + session.py + data/responders.json)"]
        StTabs["Plotly 2D Network Map + Optimization Comparison + Dynamic Tab"]
    end

    UI -->|"Check health"| EHealth
    UI -->|"ALPHA/BETA/GAMMA/STRESS"| ESolve
    ESolve --> Scens & Sim & Opt & Utils
    EInject --> Scens & Sim & Opt
    ELocs --> Campus
    EScens --> Scens
    ESolve -->|"emergencies, blocked_routes, metrics, explanations"| UI
    UI -->|"LOC_TO_3D + addInc()"| Three
    Three -->|"Visual vehicle movement"| JSNav
    UI -->|"addInc() triggers assign()"| JSSolvers
    JSSolvers -->|"assignVehiclePath()"| Three
    StAuth --> StTabs --> Core
```

### Key Runtime Data Flows
1. **Startup**:
   - Web frontend initializes Three.js scene, builds 12 campus buildings, NRI fountain, roads, walkways, 3 dispatchable depot fleet counts (`3 Amb, 2 Fire, 2 Sec`), clears all incidents (`clearAll()` -> standby), injects `#backendStatusPill`, and calls `checkBackendHealth()` (`GET http://localhost:8000/api/health`).
2. **Backend Scenario Dispatch (`ALPHA`, `BETA`, `GAMMA`, `STRESS`)**:
   - Clicking a scenario calls `backendSolveAndDispatch(scenarioKey, mode)`.
   - Sends `POST /api/solve` with `{ scenario, solver, seed: 42, qubo_reads, ambulances, rescue_teams, medical_supplies: 100, medical_personnel: 25 }`.
   - `server.py` instantiates a fresh `Scenario` from `SCENARIO_REGISTRY`, wraps separate `SimulationState` copies for Greedy and QUBO, runs solvers (returning JSON metrics, allocations, metadata, and XAI text), and includes `scenario.blocked_routes`.
   - Frontend receives response, clears previous 3D state, calls `renderBlockedRoutes(data.scenario.blocked_routes)`, maps each emergency's `location_id` via `LOC_TO_3D` and severity (`Math.round(em.severity / 2)`), calls `addInc(...)`, updates KPI cards via `updateKpisFromBackend()`, and updates `#optBreakdownBody` via `renderOptBreakdown()`.
3. **Vehicle Assignment & 3D Execution**:
   - **Important Architectural Reality**: Even when `/api/solve` returns backend allocations, `addInc()` internally triggers local JS `assign()`, which runs **local JS** `solveGreedy()` or `solveQUBO()` against the 3D `fleet` (3 Ambulances, 2 Fire trucks, 2 Security units) using `ROAD_NODES`/`ROAD_ADJ` Dijkstra paths in `computeRoadWaypoints()`, avoiding `activeBlockedRoadKeys`, and stopping at road frontage outside target footprints.
   - Vehicles transition `"idle" -> "go" -> "work"` (7 seconds) `-> "return" -> "idle"`.
   - When all required units finish `"work"`, the incident flips to `"done"`, rings/beacons clean up, an emerald shockwave spawns, perimeter highlight switches to emerald, and local `kpis()` runs.

---

## PART 4 — COMPLETE FILE AND FOLDER STRUCTURE

```text
quantum-disaster/
├── .env.example                          # Twilio & session env var template (no secrets)
├── .gitignore                            # Ignores node_modules, .env*, .venv, cache, data/responders.json
├── package.json                          # npm scripts (serve, start, dev, python-serve) & three@^0.128.0
├── package-lock.json                     # Locked npm dependency tree
├── requirements.txt                      # Python deps (missing fastapi/uvicorn; lists unused pyqubo)
├── README.md                             # Older Stage 1-3 overview (partially outdated)
├── DEMO_GUIDE.md                         # Step-by-step walkthrough (describes removed Viewer mode)
│
├── index.html                            # ★ PRIMARY SOURCE OF TRUTH for Web 3D Digital Twin (4,697 lines)
├── QDO - Campus Emergency Dispatch.html  # Exact synced copy of index.html (used by `npm start`/`dev`)
├── server.py                             # FastAPI REST bridge (port 8000, 5 endpoints, 326 lines)
├── app.py                                # Standalone Streamlit dashboard + Plotly UI (~580+ lines)
│
├── auth/
│   ├── __init__.py                       # Exports TwilioVerifyClient, session helpers, Streamlit UI
│   ├── session.py                        # Streamlit session timeout, cooldown, attempt count, JSON profile I/O
│   ├── twilio_verify.py                  # E.164 normalization, OTP hashing (SHA-256 + salt), Twilio REST/Verify
│   └── ui.py                             # Split-column Streamlit Admin OTP login UI & authenticated navbar
│
├── data/
│   ├── __init__.py
│   ├── campus.py                         # 8-node NetworkX campus graph, 14 edges, 20 km/h speed, Dijkstra times
│   ├── scenarios.py                      # EMERGENCY_TYPES, Emergency, ResourcePool, Scenario, ALPHA/BETA/GAMMA/STRESS/RANDOM
│   └── responders.json                   # Runtime JSON store of 3 responder profiles (gitignored by pattern)
│
├── optimization/
│   ├── __init__.py
│   ├── baseline.py                       # GreedyBaselineSolver (priority-first heuristic, non-mutating)
│   ├── qubo.py                           # QUBOFormulator, get_candidate_levels, QUBOSolver (dimod + neal CPU SA)
│   └── solver.py                         # AllocationPlan dataclass & SolverRegistry
│
├── simulation/
│   ├── __init__.py
│   ├── emergencies.py                    # EmergencyStatus, AllocationRecord, EmergencyManager
│   ├── resources.py                      # RESOURCE_TYPES, Reservation, ResourceManager
│   ├── simulation.py                     # SimulationState & create_simulation() factory
│   └── dynamic.py                        # DynamicSimulation, EventType, DynamicEvent, DynamicStateSnapshot
│
├── utils/
│   ├── __init__.py
│   ├── distance.py                       # Euclidean helpers, shortest_path, build_distance_matrix, formatting
│   ├── explainability.py                 # generate_allocation_explanations() rule-based XAI text
│   └── metrics.py                        # OBJECTIVE_WEIGHTS, response times, unmet demand, coverage, weighted_objective
│
├── docs/
│   ├── BACKEND_ENDPOINTS_AND_FUNCTIONS.md # Reference doc (predates server.py; claims 0 HTTP endpoints)
│   └── dynamic_simulation.md             # Accurate reference for simulation/dynamic.py
│
├── scripts/
│   └── sync_backend.py                   # Opt-in CI-like test runner & git push helper to origin/backend-optimization
│
├── test_auth.py                          # unittest/pytest suite (27 tests collected) for auth/twilio_verify & auth/session
├── test_comprehensive.py                 # unittest audit suite (45 tests) for QUBO math, feasibility, edge cases
├── test_dynamic_simulation.py            # unittest suite (8 tests) for DynamicSimulation lifecycle
├── test_optimization.py                  # CLI side-by-side solver comparison script across ALPHA/BETA/GAMMA/STRESS
└── test_simulation.py                    # CLI Stage 1 printer/smoke check (no assert statements; minor docstring typo)
```

### Source of Truth for Duplicate HTML Files (Critical)
There are two large HTML files at the root (`242,440` bytes each):
- `index.html` (`package.json` `"main"`, served at `http://localhost:3000/` by `npm run serve` / `serve . -p 3000`)
- `QDO - Campus Emergency Dispatch.html` (opened automatically by `npm start` / `npm run dev` via `live-server`)

**True Source of Truth:** Always edit **`index.html`** first and mirror it directly to **`QDO - Campus Emergency Dispatch.html`** (`Copy-Item`). Both files currently match byte-for-byte with SHA-256 hash `3794C37D723998ACB10278D566F2BFCA23B2AFF5B377C4D1072708CBD0C82BD5`.

---

## PART 5 — CAMPUS 3D VISUALIZATION (`index.html`)

### Campus Layout — All 12 Existing Buildings
Coordinate mapping from key-map pixel units `(px, py)` (`index.html:1045–1059`) uses `S = 1/10`, `P(x, y) = [(x - 600) * 0.1, (y - 800) * 0.1]`:

| # | Exact Name | `(px, py)` | 3D `[x, z]` | Footprint (`w × h`) & Height (`ht`) | Builder Function / Transform | Backend `LOC_TO_3D` Keys Mapped Here |
|---|---|---|---|---|---|---|
| 1 | **Sagar Hospital** | `(600, 170)` | `[0, -63]` | `30 × 17`, `ht=5.8` | `buildHospital` (`s: 0.52, ry: 0`) | *(none)* |
| 2 | **Block 17** | `(150, 520)` | `[-45, -28]` | `14 × 22`, `ht=5` | `buildGlassBlock` (`s: 0.49, ry: Math.PI/2`) | Fallback default if unmapped |
| 3 | **Auditorium** | `(1050, 520)` | `[45, -28]` | `22 × 16`, `ht=4.6` | `buildAuditorium` (`s: 0.60, ry: 0`) | *(none)* |
| 4 | **Automobile Block** | `(-120, 770)` | `[-72, -3]` | `21 × 17`, `ht=5` | `buildAuto` (`s: 0.60, ry: 0`) | *(none)* |
| 5 | **Block 22** | `(150, 770)` | `[-45, -3]` | `20 × 18`, `ht=5.5` | `buildBlock22` (`s: 0.56, ry: 0`) | *(none)* |
| 6 | **Amenity Center** | `(600, 770)` | `[0, -3]` | `23 × 17`, `ht=5` | `buildAmenityCenter` (`s: 0.60, ry: 0`) | `sports_complex`, `cafeteria` |
| 7 | **Electronics Block** | `(1050, 770)` | `[45, -3]` | `24 × 16`, `ht=5.2` | `buildElectronicsBlock` (`s: 0.58, ry: 0`) *(incl. entry ramp `rampAng = 0.27` descending from 1st-floor door to plinth)* | *(none)* |
| 8 | **Heritage Block** | `(1530, 770)` | `[93, -3]` | `29 × 8`, `ht=4.2` | `buildHeritage` (`s: 0.55, ry: 0`) | `admin_block`, `main_gate` |
| 9 | **Block 13** | `(150, 1180)` | `[-45, 38]` | `27 × 9`, `ht=4` | `buildMech` (`s: 0.68, ry: 0`) | `academic_block` |
| 10 | **Library Block** | `(600, 1180)` | `[0, 38]` | `20 × 15.5`, `ht=5` | `buildLibrary` (`s: 0.60, ry: 0`) | `library` |
| 11 | **Management Block** | `(1050, 1180)` | `[45, 38]` | `17.5 × 15.5`, `ht=5.2` | `buildManagement` (`s: 0.60, ry: 0`) | *(none)* |
| 12 | **NRI Hostel** | `(600, 1530)` | `[0, 73]` | `27 × 8`, `ht=6.5` | `buildNRI` (`s: 0.44, ry: Math.PI * 1.5`) | `hostel_a`, `hostel_b` |

### Campus Environment
- **Ground & Boundaries**: Outer dark plane `ground` (`320 × 320` at `y = -0.03`), precinct base `campusPrecinct` (`BoxGeometry(218, 0.04, 180)` at `(8, -0.015, 6)` with procedural grid `CanvasTexture`), outer border `precinctBorder` (`220 × 182`), and subtle `GridHelper(260, 26)`.
- **Roads**: Constructed via `road()` (`index.html:1145–1164`) with curb shoulder (`y=0.015`), dark asphalt (`y=0.028`), dashed white centerline (`y=0.036`), animated GLSL cyan energy veins (`roadVeinMat`, `y=0.044`), 9 intersection pads, and zebra `addCrosswalk` instances (shared geometry + material).
- **Pedestrian Walkways & Aprons**: Raised pale walkways (`walkway()`, `y=0.045`), 12 per-building `addBuildingApron` concrete aprons, NRI fountain paths, and 2 fenced green **Central Academic Quads** (`addAcademicQuad` at `(-23.5, 19)` and `(23.5, 19)`).
- **Landscaping & Street Furniture** (`envPropsGroup`, toggleable via `env` layer): **28 `addTree`** instances, **4 `addQuadBench`** benches, **14 `addLamp`** avenue streetlights along the Spine, Row C, and Row D.
- **NRI Hostel Forecourt Fountain**: `buildNRIFountain(-9.8, 81.2)` (`index.html:1252–1300`) — circular granite plaza, turquoise water basin, two-tier bowls, glowing spire finial (earlier `PointLight` was removed for performance), 2 expanding `fountainRipples`, and 10 parabolic arcing `fountainJets` animated in `tick()`.

### Rendering Pipeline
- `THREE.Scene` (`0x090d16`) + `THREE.Fog(0x090d16, 140, 380)` + `PerspectiveCamera(50, aspect, 0.1, 2000)`.
- `THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' })`: `setPixelRatio(Math.min(devicePixelRatio || 1, 1.5))`, `PCFSoftShadowMap`, **`shadowMap.autoUpdate = false`** (baked once at startup line `2501`), `ACESFilmicToneMapping` (`toneMappingExposure = 1.08`).
- **Lights**: `HemisphereLight(0xbcd6ff, 0x1a263b, 0.85)`, `AmbientLight(0x94a9c9, 0.28)`, shadow-casting directional `sun` (`0xfff7ed, 1.16` at `(78, 136, 68)`, `1024×1024` shadow map covering `[-125, 125] × [-110, 110]`), and directional `rimLight` (`0x38bdf8, 0.28` at `(-85, 62, -75)`).
- **Single Animation Loop (`tick(now)`)**: Handles shader time uniform, camera damping/transitions, NRI fountain, vehicle strobe/motion/route ribbons, incident beacons/rings, resolved pulses, label pin cache checks (`pinsDirty`), and `rend.render(scene, cam)`.
- **Raycasting & Persistent Selection**: Raycasts only against the 12 invisible `hitboxMeshes` (`throttle = 32 ms` on hover; `pointerup` with `< 5 px` drag picks a building). `selectBuilding(name)` renders `selectionRingGroup` (cyan perimeter frame + 4 corner posts), persisting until ground click, `Esc`, another selection, or `clearAll()`.

### Camera Controls
Uses custom spherical orbit math (`th`, `ph`, `rad`, `camTarget` + target values `tTh`, `tPh`, `tRad`, `tCamTarget`) rather than `THREE.OrbitControls`:
- **Overview preset**: `OVERVIEW_CAM = { th: 0.62, ph: 0.78, rad: 160, tx: 0, ty: 0, tz: -6 }`.
- **Zoom / Touchpad Normalization (`normalizeWheelStep(e)`)**: Normalizes `deltaMode` (`1 -> *28`, `2 -> *320`), uses gain `0.0095` for `e.ctrlKey` (pinch-to-zoom) or `0.0022` for scroll/wheel, clamps step to `[-0.34, 0.34]`, scales `tRad *= Math.exp(step)`, clamped to `[16, 340]`. Listener uses `{ passive: false }`.
- **Damping**: Frame-rate independent exponential smoothing (`1 - Math.exp(-16 * dt)` for orbit/pan, `1 - Math.exp(-22 * dt)` for zoom).
- **Orbit / Pan**: Left-drag rotates (`tPh` clamped `[0.26, 1.38]`); right-drag or `Shift+drag` pans (`tCamTarget.x` clamped `[-95, 105]`, `z` `[-85, 95]`); `upd()` enforces `cam.position.y >= 2.5`.
- **Buttons & Focus**: `+`/`-` (`zoomBy`), `Reset` (`resetCameraOverview`), `Fit` (`fitEntireCampus` over all 12 buildings' bounding box), and building click (`focusBuilding(name)` via cubic ease-in-out `startCameraTransition`).
- **Known Camera Limitations**: Trackpad two-finger horizontal swipe does not pan (scroll only zooms); no dedicated touch pinch/single-finger mobile gesture handler beyond `PointerEvent` drag.

---

## PART 6 — ROAD NETWORK AND ROUTING

### Frontend 3D Road Graph vs. Pedestrian Walkways (`index.html:1418–1506`)
- **`ROAD_NODES` (20 junction nodes)** strictly trace asphalt vehicle avenues (center Spine, Left Col, Right Col, Far-Left Col, Far-Right Col, Rows A–F, and north spurs to Block 17 and Auditorium):
  `spine_a [0,-63]`, `spine_med [0,-45]`, `spine_b [0,-28]`, `spine_c [0,-3]`, `spine_d [0,38]`, `spine_f [0,73]`, `left_spur [-45,-38]`, `left_b [-45,-28]`, `left_c [-45,-3]`, `left_fire [-45,18]`, `left_d [-45,38]`, `right_spur [45,-38]`, `right_b [45,-28]`, `right_c [45,-3]`, `right_sec [45,18]`, `right_d [45,38]`, `farleft_b [-72,-28]`, `farleft_c [-72,-3]`, `farright_b [93,-28]`, `farright_c [93,-3]`.
- **`ROAD_ADJ` (25 undirected Euclidean-weighted edges)** connects those 20 nodes along paved vehicle streets.
- **Pedestrian Exclusion**: All `walkway()`, apron, quad path, and NRI plaza geometries are purely visual meshes and are **never** inserted into `ROAD_NODES` or `ROAD_ADJ`.
- **Algorithm (`computeRoadWaypoints`)**:
  1. Snaps origin and destination to nearest `ROAD_NODES`.
  2. Runs 3D JS Dijkstra (`runDijkstra(true)`) skipping any edge key in `activeBlockedRoadKeys`. If disconnected, falls back to `runDijkstra(false)`.
  3. Pulls the final destination node back along the incoming road vector by `|ux|*(bw/2 + 1.8) + |uz|*(bh/2 + 1.8)` so vehicles park on the street frontage outside the building footprint rather than inside meshes.
  4. `assignVehiclePath` adds lateral perpendicular offsets (`±0.68`, widening by `1 + floor(slotIdx/2)*0.45`) when multiple vehicles respond to the same incident.

### Blocked Routes Representation (`renderBlockedRoutes`, `index.html:2667–2756`)
- Triggered automatically by backend `data.scenario.blocked_routes` (`blocked_edges` fallback).
- Maps pairs via `BLOCKED_EDGE_COORDS` onto asphalt road segments:
  - `hostel_b|sports_complex` -> Spine South (`[0, 17.5]`, `edge: ['spine_c','spine_d']`)
  - `hostel_a|sports_complex` -> Spine South (`[0, 17.5]`, `edge: ['spine_c','spine_d']`)
  - `academic_block|cafeteria` -> Row C West (`[-22.5, -3]`, `edge: ['left_c','spine_c']`)
  - `cafeteria|main_gate` -> Row C East (`[69, -3]`, `edge: ['right_c','farright_c']`)
  - `academic_block|library` -> Row D West (`[-22.5, 38]`, `edge: ['left_d','spine_d']`)
  - `hostel_a|hostel_b` -> Row F South (`[10.5, 73]`, **`edge: null`** — visual hazard only; does not block a `ROAD_ADJ` edge!)
- Draws red/amber diagonal hazard deck strip, dual jersey barriers, 4 glowing cones, and floating `⛔ BLOCKED ROUTE` sprite without modifying static `ROAD_NODES`, `ROAD_ADJ`, or Python backend routing.

### Backend Road Network (`data/campus.py`) & Frontend Mismatch
- **Backend Graph**: 8 abstract nodes (`main_gate (0,400)`, `admin_block (200,250)`, `cafeteria (500,400)`, `academic_block (400,600)`, `library (600,700)`, `hostel_a (900,700)`, `hostel_b (900,300)`, `sports_complex (1100,500)`) and 14 undirected `_EDGES` with fixed metric distances (`230m`–`720m`), `VEHICLE_SPEED_KMH = 20.0` (`5.5556 m/s`).
- **CRITICAL DIFFERENCE**:
  1. Python backend uses the 8-node NetworkX graph + `"main_gate"` depot for travel times fed into Greedy & QUBO.
  2. Frontend 3D visualization maps those 8 IDs via `LOC_TO_3D` into 5 of the 12 buildings (`NRI Hostel`, `Amenity Center`, `Heritage Block`, `Block 13`, `Library Block`), while vehicles visually depart from 3 separate depots (`Medical bay`, `Fire station`, `Security post`) on the 20-node `ROAD_NODES` graph.
  3. **Backend Blocked-Edge Bug (`data/campus.py:179`)**: Blocked edges are given `effective_distance = dist * 1e6` instead of removed. If a node has no unblocked route, Dijkstra traverses the blocked edge and returns a massive finite travel time instead of `math.inf` / `NetworkXNoPath`.

---

## PART 7 — INCIDENT MANAGEMENT

### Generation & Reporting
- **Backend Scenarios**: `_make_emergency` & `Emergency` in `data/scenarios.py` (`severity: 1–10`, `priority_score = severity * 0.7 + (people_affected / 10.0) * 0.3`).
- **Backend API Injection**: `POST /api/inject` (`InjectRequest`) appends a synthetic `DYN_<epoch>` incident to a freshly instantiated scenario (not yet called by `index.html`).
- **Frontend UI Injection**: `#loc` (12 buildings), `#typ` (`Fire`, `Medical`, `Accident`, `Flood`), `#sev` (`1–5`), `#ppl` (`1–500`), `#add` ("Inject Incident"), or `#rnd` ("Random Emergency") -> calls `addInc(loc, type, sev, ppl)`.

### Resource Mapping (`NEED` in `index.html:1061` vs `EMERGENCY_TYPES` in `data/scenarios.py:25–66`)
| Type (UI / Backend) | Frontend Required Vehicles (`NEED`) | Backend `base_severity` & Demand Ranges |
|---|---|---|
| `Fire` / `fire` | `["Fire truck", "Ambulance"]` | `8` \| `10–50 ppl`, `1–3 amb`, `1–2 res`, `10–30 sup`, `2–6 per` |
| `Medical` / `medical_emergency` | `["Ambulance"]` | `7` \| `1–10 ppl`, `1–2 amb`, `0–1 res`, `5–20 sup`, `2–4 per` |
| `Accident` / `accident` | `["Ambulance", "Security"]` | `6` \| `2–15 ppl`, `1–2 amb`, `0–1 res`, `5–15 sup`, `1–3 per` |
| `Flood` / `flood_infrastructure` | `["Fire truck", "Security"]` | `9` \| `20–100 ppl`, `0–2 amb`, `2–3 res`, `15–40 sup`, `3–8 per` |

### Severity Scales & Colors
- **Backend**: `1–10` integer scale. Mapped to 3D via `Math.min(5, Math.max(1, Math.round(em.severity / 2)))`.
- **Frontend 3D Scene & Pins**: `1–5` scale:
  - **Moderate Active (`L1–L3`)**: Yellow (`#facc15` / `0xfacc15`) ground rings, vertical light beam, rotating octahedron beacon, building perimeter frame (`hl()`), and `.pin-warn` badge.
  - **Critical Active (`L4–L5`)**: Red (`#ef4444` / `0xef4444`) rings, beam, octahedron beacon, perimeter frame, and `.pin-crit` badge. Legend keeps red (`#ef4444`) as the canonical Incident category color.
  - **Resolved**: Emerald (`#10b981` / `0x10b981`) shockwave ring (`spawnResolvedPulse`), emerald perimeter frame (`resolvedMarkerMap`) on the building until `clearAll()` or a new active incident occurs there, and `#34d399` green pin (`Normal`).
- **Backend Lifecycle**: `EmergencyStatus` enum (`REPORTED`, `ACTIVE`, `RESOLVED`, `ESCALATED`). Frontend tracks `"open"` / `"done"`.

---

## PART 8 — EMERGENCY FLEET MANAGEMENT

- **Dispatchable Fleet (Frontend `BASES`, default `rebuildFleet(3, 2, 2)`)**:
  - **3 Ambulances** (`#38bdf8` cyan-blue) stationed at **Medical bay** `[0, -45]` (south of Sagar Hospital).
  - **2 Fire trucks** (`#f97316` orange) stationed at **Fire station** `[-45, 18]` (between Block 22 and Block 13).
  - **2 Security vehicles** (`#a78bfa` purple) stationed at **Security post** `[45, 18]` (between Electronics Block and Management Block).
  - *(User can edit `#cfgAmb`, `#cfgFire`, `#cfgSec` (`1..10`) and click Apply; note HTML attributes say `max="8"`/`max="6"` while JS clamps `1..10`.)*
- **Static Prop Vehicles**: Amenity Center displays 2 static buses, 1 static fire truck, 1 static ambulance; Block 22 displays 1 static shuttle van. These are decorative geometry only.
- **Distinct 3D Vehicle Models (`buildFleetVehicle(type, col)`, `index.html:2513–2604`)**:
  - **Ambulance**: 4 wheels, white cab + box body, front hood, windshield, blue medical cross decals, roof lightbar.
  - **Fire truck**: 6 wheels, elongated red cab, rear equipment shutter panels, extendable silver rooftop ladder + rungs, roof lightbar.
  - **Security**: 4 wheels, dark navy sedan body (`0x1e293b`), white doors, front push-bar bumper, rear whip antenna, lightbar.
- **Ground & Wheel Accuracy**: Vehicle meshes sit at road height `y = 0.03` (enforced during movement and `"work"`), wheels use `sharedWheelGeo` (`CylinderGeometry(0.22, 0.22, 0.16, 12)`) at `wy = 0.22`, so tires rest directly at `y = 0.03`.
- **Movement, Routes & Arrival**:
  - Active routes render via zero-allocation `BufferGeometry` triangle-strip ribbons (`ROUTE_MAX_PTS = 24`, width `0.56`, `y = 0.16`).
  - Speed `f.pathSpeed = Math.max(SPEED, pathLen / max(0.5, f.eta || 1))` where `SPEED = 14` scene units/sec.
  - Upon reaching final frontage waypoint (`l < 0.35`), vehicle enters `"work"` for `7s`, then transitions to `"return"` back to `f.home`, marks incident `"done"` once `i.fin >= i.need.length`, and calls `assign()` when back to `"idle"`.
- **Backend Pool vs. Frontend Fleet**: Backend `DEFAULT_RESOURCES` uses `5 ambulances, 3 rescue_teams, 100 medical_supplies, 25 medical_personnel` and does not simulate 3D coordinates or Security units explicitly (`rescue_teams` maps roughly to non-ambulance response; `#cfgAmb`/`#cfgFire` override `ambulances`/`rescue_teams` on scenario dispatch, **except** in `runBenchmarkComparisonBackend()`!).

---

## PART 9 — SCENARIOS

### Implemented Backend Scenarios (`data/scenarios.py`)
1. **`ALPHA`** (`get_scenario_alpha`, `seed=42`, `0` blocked routes):
   - `E001`: `hostel_a` — `fire`, sev `9`
   - `E002`: `cafeteria` — `medical_emergency`, sev `7`
   - `E003`: `admin_block` — `accident`, sev `5`
2. **`BETA`** (`get_scenario_beta`, `seed=42`, `blocked_routes=[("hostel_b", "sports_complex")]`):
   - `E001`: `sports_complex` — `flood_infrastructure`, sev `9`
   - `E002`: `hostel_b` — `medical_emergency`, sev `8`
   - `E003`: `library` — `fire`, sev `7`
   - `E004`: `academic_block` — `accident`, sev `4`
3. **`GAMMA`** (`get_scenario_gamma`, `seed=42`, `blocked_routes=[("academic_block", "cafeteria"), ("main_gate", "cafeteria")]`):
   - `E001`: `academic_block` — `flood_infrastructure`, sev `10`
   - `E002`: `cafeteria` — `fire`, sev `8`
   - `E003`: `hostel_a` — `fire`, sev `6`
   - `E004`: `main_gate` — `accident`, sev `5`
   - `E005`: `hostel_b` — `medical_emergency`, sev `7`
4. **`STRESS`** (`get_scenario_stress`, deterministic values ignoring `seed`, `blocked_routes=[("hostel_a", "sports_complex")]`):
   - `E001` (`sports_complex`, flood, sev `9`, `15 ppl`, `3 amb, 2 res, 25 sup, 4 per`)
   - `E002` (`admin_block`, medical, sev `8`, `25 ppl`, `2, 1, 15, 3`)
   - `E003` (`cafeteria`, fire, sev `8`, `25 ppl`, `2, 1, 20, 4`)
   - `E004` (`academic_block`, medical, sev `8`, `25 ppl`, `2, 1, 15, 3`)
   - `E005` (`hostel_a`, accident, sev `6`, `10 ppl`, `1, 0, 10, 2`)
5. **`RANDOM`** (`generate_random_scenario`, Python only — NOT in `SCENARIO_REGISTRY`; frontend `RANDOM` button calls local JS `dispatchRandomScenario()` sampling 3 random buildings from the 12).

### Frontend Local Hub Presets (`SC` in `index.html:3378–3391`)
Inside the Optimization tab `<details>`, 8 extra single/multi-hub presets run strictly locally in JS (not via `/api/solve`): `AUDITORIUM`, `AUTO`, `LIBRARY`, `MGMT`, `HOSPITAL`, `AMENITY`, `ELECTRONICS`, `BLOCK22`.

---

## PART 10 — OPTIMIZATION ENGINE

### A. Greedy Algorithm
- **Python (`optimization/baseline.py` — `GreedyBaselineSolver`)**:
  - Ranks active emergencies descending by:
    $$\text{score}(e) = 3.0 \cdot \text{sev}_e + 0.1 \cdot \text{people}_e - \text{tt\_penalty}_e - 0.05 \sum_r \text{req}_{e,r}$$
    where $\text{tt\_penalty}_e = 0$ if $\text{tt}=\infty$ else $\text{tt}/10$ (from `"main_gate"`).
  - Iterates once, assigning $\min(\text{available}[r], \text{req}[e,r])$ per resource type without mutating `SimulationState`.
  - Complexity: $O(E \log E + E \cdot R)$ after travel times ($R=4$).
  - Limitations: Myopic — allocates to high-severity distant sites (`STRESS E001`) even if nearby emergencies could maximize total utility/response speed; unreachable emergencies incur `tt_penalty = 0.0` (known bug).
- **Frontend JS (`solveGreedy`, `index.html:2808`)**:
  - Sorts unfilled vehicle slots by `(sev desc, ppl desc)` and picks nearest idle vehicle of matching type by straight-line Euclidean distance `dist(f, inc)`.

### B. QUBO Optimization
- **Important Fact**: Solace executes **classical CPU Simulated Annealing** (`neal.SimulatedAnnealingSampler`), **NOT quantum hardware / QPU**.
- **Python BQM Formulation (`optimization/qubo.py` — `QUBOFormulator` & `QUBOSolver`)**:
  - Binary variable $x_{i,r,k} \in \{0,1\}$ assigns discrete candidate quantity $q_{i,r,k}$ (`get_candidate_levels`) of resource $r$ to emergency $i$. If resource $r$ is uncontested ($\sum_i \text{req}_{i,r} \le \text{cap}_r$), only $[ \min(\text{req}, \text{cap}) ]$ is generated; if contested and $\text{req} \le 5$, $[0..\min(\text{req}, \text{cap})]$; else percentage steps $[0, 25\%, 50\%, 75\%, \min(\text{req}, \text{cap})]$.
  - Penalties (`QUBO_PENALTIES`): $P_{\text{cap}}=200$, $P_{\text{onehot}}=100$, $P_{\text{unmet}}=50$, $W_{\text{travel}}=10$, $W_{\text{util}}=2$.
  - **One-Hot Constraint** per $(i,r)$:
    $$P_{\text{onehot}}\left(\sum_k x_{i,r,k} - 1\right)^2 \implies -P_{\text{onehot}}\sum_k x_{i,r,k} + 2 P_{\text{onehot}}\sum_{j<k} x_{i,r,j}x_{i,r,k}$$
  - **Diagonal Linear Objective** for $x_{i,r,k}$:
    $$P_{\text{unmet}} \frac{\text{sev}_i}{10}\left(1 + \frac{\text{ppl}_i}{50}\right)\frac{\text{req}_{i,r} - q}{\text{req}_{i,r}} + W_{\text{travel}}\frac{\text{tt}_i}{15}\frac{q}{\max(1,\text{req}_{i,r})}\frac{\text{sev}_i}{10}\mathbb{I}[q>0] - W_{\text{util}}\frac{q}{\text{cap}_r}\mathbb{I}[q>0] + P_{\text{cap}}\frac{\max(0, q-\text{cap}_r)}{\max(1,\text{cap}_r)}$$
  - **Pairwise Capacity Penalty**: For pairs $(v_1, v_2)$ across different emergencies ($i_1 \ne i_2$) of same resource $r$ with $q_1, q_2 > 0$ and $q_1 + q_2 > \text{cap}_r$:
    $$+ P_{\text{cap}} \frac{q_1 + q_2 - \text{cap}_r}{\max(1, \text{cap}_r)} x_{v_1} x_{v_2}$$
  - **Decoding & Repair (`decode_solution`)**: Reads lowest-energy SA sample, records `raw_sample_feasible`, trims excess capacity from lowest-severity emergencies first (no secondary greedy fill!), and outputs `final_allocation_feasible` + millisecond phase timings (`qubo_formulation_time_ms`, `bqm_construction_time_ms`, `sampler_time_ms`, `decode_time_ms`).
- **Frontend JS QUBO (`solveQUBO`, `index.html:2845`)**:
  - Uses binary assignment variables $x_{f,s} \in \{0,1\}$ per compatible `(vehicle f, slot s)` pair (different formulation from backend!), warm-starts from `solveGreedy()`, runs `sweeps` (default `250`, $T_0=80 \to 0.08$) minimizing travel time + unmet cost ($w_{\text{unmet}} \cdot \text{sev}^2 \cdot \log_2(1+\text{ppl})$) + overload penalty (`12000`), and optionally applies a greedy feasibility repair pass (`#paramFeasRepair`).

### C. Comparison & Metrics (`utils/metrics.py`)
Both Python solvers receive independent `SimulationState` copies of identical scenarios (`test_optimization.py` & `server.py`). Computed metrics:
- `avg_response_time_min`, `max_response_time_min` (Depot `main_gate` -> served emergencies; unserved excluded)
- `unmet_demand_fraction`: $\frac{\sum \text{shortfall}}{\sum \text{required}}$
- `severity_weighted_unmet_demand_fraction`: weighted by $\text{sev}/10$
- `coverage_score` & `critical_coverage_score` ($\text{sev} \ge 7$)
- `resource_utilisation` & `avg_utilisation`
- `weighted_objective` (lower = better):
  $$0.40 \cdot \min\left(\frac{\text{avg\_rt}}{15.0}, 1.0\right) + 0.45 \cdot \text{unmet\_frac} - 0.15 \cdot \text{avg\_util}$$

---

## PART 11 — DASHBOARD AND USER INTERFACE

### Design Identity
- **Palette**: Dark navy command aesthetic (`--bg: #090d16`, `--panel: #0f172a`, `--panel-card: #131c31`, `--ink: #f1f5f9`, `--accent: #0284c7`, `--accent-cyan: #38bdf8`, `--warn: #f97316`, `--crit: #ef4444`, `--safe: #10b981`).
- **Layout**: Header + 8-card `.kpis` strip + `#scenarioBar` (`ALPHA`, `BETA`, `GAMMA`, `RANDOM`, status badge, `Clear All`) + responsive main split (`1fr 390px` grid: `#stage` 3D canvas + right `<aside>` with 3 tabs: **Operations**, **Optimization**, **Feed & Reports**).

### Functional vs. Partially Functional vs. Decorative Audit
- **Fully Functional**:
  - `#authGateModal` Admin sign-in, `switch/logout` (`#profSwitchBtn`), permission guard (`checkAdminPermission`).
  - Top `<nav>` links (`Overview`, `Incidents`, `Map`, `Optimization`, `Analytics`, `Reports`, `Settings`) switch `<aside>` tabs, scroll/focus canvas, open modals/details.
  - Camera HUD (`+`, `-`, `Reset`, `Fit`), 5 Map Layer toggles (`Labels`, `Routes`, `Road Glow`, `Blocked`, `Landscaping`), clickable 3D buildings & pins, hover card `#bldgMsgBox`.
  - Incident Reporting (`#add`, `#rnd`, `#clr`), Fleet Inventory (`#applyFleet`), `#scenSelector`, 12 Optimization tab presets (`[data-s]`), `#mode` (`Greedy`, `QUBO Solver`, `Compare Both`), `#quickCompareBtn`, `#openCompareReportBtn`, `#openExplainReportBtn`, `#compareModal`.
- **Partially Functional / Divergent**:
  - QUBO Parameters (`#paramWunmet`, `#paramWtime`, `#paramSweeps`, `#paramFeasRepair`): control the local JS `solveQUBO` directly, while backend `/api/solve` ONLY reads `qubo_reads` (mapped from `#paramSweeps`), ignoring `wUnmet`, `wTime`, and `feasRepair`!
  - Top `#applyFleet` sends `ambulances`/`rescue_teams` on scenario clicks, **but** `runBenchmarkComparisonBackend()` (`Compare Both`) omits fleet overrides and uses backend defaults (`5`/`3`).
  - Backend KPI values set by `updateKpisFromBackend()` get overwritten 7s later by local JS `kpis()` when vehicles complete `"work"`.
- **Decorative / Stubbed / Dead Code**:
  - `.live-pill` (`GRID ONLINE`) is static HTML.
  - `"Allocation Levels (Binary Variables): 0% · 33% · 66% · 100%"` static text describes 4 discrete levels (actual backend uses 0/25/50/75/100% when >5 or integers 0..req when <=5; JS QUBO uses 1 binary variable per pair).
  - Static parked buses/trucks inside Amenity Center & Block 22.
  - Dead JS references to non-existent DOM IDs `#viewerPresencePill` / `#adminPresencePill` (`updatePresenceBar()` hides them cleanly via optional/null guards).

---

## PART 12 — AUTHENTICATION AND ADMINISTRATION

### 1. Three.js Web Frontend (`index.html:800–858, 3177–3335`)
- **Admin-Only Gateway (`#authGateModal`)**: Commit `cabd402` removed the Viewer sign-in tab/form. Only Admin sign-in (`#aEmail`, `#aUsername`, `#aPhone`) is exposed.
- **Validation**: Checked client-side against hardcoded 3-entry `ADMIN_ACCOUNTS` array (`Incident Commander`, `Disaster Specialist`, `Emergency Responder`). Matches email & username case-insensitively, and normalizes phone digits (supporting exact match, `'91'` prefix, or trailing 10 digits).
- **Security Limitations**:
  - **Client-side only**: Credentials list lives in browser JS source; FastAPI `server.py` enforces **zero authentication or authorization headers** on `/api/solve` or `/api/inject`.
  - No password or server-side OTP verification is performed in the HTML frontend.

### 2. Streamlit Authentication (`auth/`)
- Passwordless **Twilio SMS OTP** strictly gated to E.164 phone numbers listed in `QDO_ADMIN_PHONE_NUMBERS` (loaded from `.env` via `python-dotenv` or `st.secrets`).
- Supports **Twilio Programmable Messaging** (`TWILIO_PHONE_NUMBER` -> 6-digit `secrets.randbelow` OTP, 16-byte random hex salt + SHA-256 hash stored 300s in session/memory, verified via `hmac.compare_digest`, 1-time use, 5 attempt max) and **Twilio Verify v2** (`TWILIO_VERIFY_SERVICE_SID`).
- `auth/session.py` manages session timeout (`QDO_SESSION_TIMEOUT_SECONDS=3600`), resend cooldown (`QDO_OTP_RESEND_COOLDOWN_SECONDS=60`), and responder metadata persistence in `data/responders.json` (`.gitignore`d).
- **Safe Setup**: Copy `.env.example` to `.env`, populate Twilio credentials and `QDO_ADMIN_PHONE_NUMBERS`, never commit `.env` or `data/responders.json`.
- **Minor Bug in `auth/ui.py` + `auth/session.py`**: `record_verification_attempt()` increments before checking `>= 5`, limiting the Streamlit UI to 4 attempts before rejecting; `st.session_state.is_admin` is set on login without cleanup on logout.

---

## PART 13 — BACKEND AND DATABASE

### FastAPI Endpoints (`server.py`, port `8000`)
| Method & Path | Request Schema | Response Fields | Frontend Usage |
|---|---|---|---|
| `GET /api/health` | — | `status`, `qubo_available`, `locations`, `scenarios` | Called on load (`checkBackendHealth`) |
| `GET /api/locations` | — | `nodes[]`, `edges[]` | Not called by `index.html` |
| `GET /api/scenarios` | — | List of scenario metadata + emergencies | Not called by `index.html` |
| `POST /api/solve` | `SolveRequest` (`scenario`, `solver`, `seed`, `qubo_reads`, optional `ambulances`, `rescue_teams`, `medical_supplies`, `medical_personnel`) | `scenario`, `emergencies[]`, `resource_capacity`, `greedy?`, `qubo?` (allocations, metrics, `solver_metadata`, `explanations`) | Called by `backendSolveAndDispatch()` & `runBenchmarkComparisonBackend()` |
| `POST /api/inject` | `InjectRequest` (`scenario`, `location_id`, `emergency_type`, `severity`, `people_affected`, 4 `*_required`, `seed`) | `injected_emergency`, `all_emergencies[]`, `greedy`, `qubo?` | Not called by `index.html` |

### Database
- **None.** There is no SQL/NoSQL database, migration tool, or ORM. Scenario/location state is instantiated in-memory per request, and responder profiles live in flat JSON (`data/responders.json`) used by Streamlit `auth/session.py`.

---

## PART 14 — CURRENT TESTING AND VALIDATION

### Repository Test Suites & Results Executed on 2026-12-03
| Test File | Framework / Type | Command Executed | Latest Observed Result | What It Verifies & Known Gaps |
|---|---|---|---|---|
| `test_auth.py` | `unittest` / `pytest` | `python -m pytest test_auth.py` | **27 passed, 1 warning (1.50s), exit 0** | Phone normalization, masking, admin allowlist, mocked Twilio Messaging OTP flow, error mapping, mocked Streamlit session. Gaps: Verify v2 branch, `auth/ui.py`, `st.secrets`, `responders.json` persistence, omitted from `sync_backend.py`. |
| `test_comprehensive.py` | `unittest` | `python test_comprehensive.py` | **Ran 45 tests in 0.968s — OK, exit 0** | QUBO candidate levels, one-hot & pairwise math, capacity trimming (3+ emergencies), edge cases, metadata timing/feasibility, state immutability, seed reproducibility, metric bounds, `DynamicSimulation` checks. Gap: `test_unreachable_location` doesn't assert `estimated_arrival_minutes is None`. |
| `test_dynamic_simulation.py` | `unittest` | `python test_dynamic_simulation.py` | **Ran 8 tests in 0.273s — OK, exit 0** | Dynamic add/duplicate emergency, block/reopen road, resource +/- deltas, resolution & release, 8-step timeline, Greedy/QUBO after changes. |
| `test_optimization.py` | Procedural CLI script | `python test_optimization.py` | **Passed, exit 0** | Runs Greedy vs QUBO across `ALPHA`, `BETA`, `GAMMA`, `STRESS`; asserts plan validity & bounds. Note: `pytest` cannot discover it (`run_comparison()`, not `test_*`). |
| `test_simulation.py` | Procedural CLI smoke script | `python test_simulation.py` | **Exited 0** (prints Stage 1 report) | Prints locations, travel times, resource/emergency manager flows. **No `assert` checks**; CLI choices omit `"stress"`; has unstaged docstring typo `>?l[p]` on line 15. |

> **Frontend Validation Gap**: There is no committed automated JS/Playwright/headless browser test suite in the repository. Visual, camera, touchpad, routing, login, and ramp fixes were checked during development via temporary conversation scratch scripts and user browser screenshots rather than repo tests.

---

## PART 15 — PERFORMANCE AND KNOWN BUGS

| Issue | File & Symbol / Lines | Cause | Reproduced? | Fix Status |
|---|---|---|---|---|
| **Touchpad / mouse wheel zoom lag** | `index.html` `normalizeWheelStep`, `tick()` (`3797–3808, 3997`) | Previously raw `deltaY` varied 10x across trackpad vs mouse and suffered excessive damping + unthrottled DOM layout work | Yes (user reported & profiled) | **Fixed** (`normWheel` + `zoomDamp=22` + `pinsDirty`/`stageW`/`stageH` cache) |
| **Draw calls, light & pixelRatio overhead** | `index.html` (`1067, 1300, 1350`) | High DPR, dynamic NRI fountain `PointLight`, unshared crosswalk geometries, every-frame pin DOM writes | Yes | **Fixed** (`pixelRatio<=1.5`, shared crosswalk geo/mat, `PointLight` removed, `pinsDirty`) |
| **Static shadow map (`autoUpdate=false`)** | `index.html:1067` | Shadows baked once on load for performance | Verified in code | Open trade-off: buildings cast shadows, moving vehicles do not cast dynamic ground shadows |
| **Vehicles entering buildings** | `index.html:1472–1502` `computeRoadWaypoints` | Vehicles drove to `ROAD_NODES` at building center / inside footprint | Yes | **Fixed** (frontage pullback along incoming road + lateral per-slot offset + `y=0.03`, `wheel wy=0.22`) |
| **Vehicles driving through blocked routes** | `index.html:1442–1464, 2698` | Initial blocked-route overlays were purely visual; Dijkstra ignored them | Yes (screenshot confirmed) | **Fixed** (`activeBlockedRoadKeys` detour filter in `computeRoadWaypoints`) |
| **`hostel_a\|hostel_b` blocked edge `null`** | `index.html:2675` `BLOCKED_EDGE_COORDS` | Mapped to Row F south with `edge: null` | Verified in code | **Open minor quirk**: renders hazard overlay without blocking a graph edge in `ROAD_ADJ` |
| **KPI overwrite race (~7s post-dispatch)** | `index.html:4057, 4181` `tick()` vs `updateKpisFromBackend()` | Backend metrics (`min`) get overwritten by local JS `kpis()` (`s`) once any vehicle finishes 7s work | Verified in code | **Open bug** (needs guard preserving backend metrics or syncing units) |
| **`LOC_TO_3D` collapses 8 nodes into 5 buildings** | `index.html:2711, 4155` | 8 backend IDs omit 7 of 12 campus buildings; `hostel_a`/`hostel_b` both stack on `NRI Hostel` | Verified in code | **Open architectural gap** |
| **Compare Both omits fleet UI counts** | `index.html:4522` `runBenchmarkComparisonBackend` | Sends `scenario`, `solver`, `seed`, `qubo_reads` without `#cfgAmb`/`#cfgFire` | Verified in code | **Open bug** |
| **`server.py` `0`-resource fallback** | `server.py:239–244` `solve()` | Uses `req.ambulances or DEFAULT_RESOURCES.ambulances`, ignoring `0` | Verified in code | **Open bug** |
| **`server.py` `/api/inject` bugs** | `server.py:280–325` | Unvalidated `emergency_type` -> 500 `KeyError`; stateless fresh scenario; timestamp ID collision; `qubo` omitted if unavailable | Verified in code | **Open bug** (also unused by frontend) |
| **`data/campus.py` blocked edge = `dist * 1e6`** | `data/campus.py:179` | Returns huge finite travel time instead of `math.inf` / `NetworkXNoPath` when isolated | Verified in code | **Open bug** |
| **`optimization/qubo.py` cap vs avail & diagonal inversion** | `optimization/qubo.py:153, 249, 347` | Formulates against total capacity, decodes against available; high `sev*ppl` can exceed `P_onehot=100` making `x=0` cheaper than `q=0` | Verified in code | **Open limitation** (mitigated by `raw_feasible` + repair pass) |
| **`app.py` Tab 3 `add_emergency` crash** | `app.py:555–564` | Passes kwargs instead of `Emergency(...)` object -> `TypeError`; `dyn_engine` recreated every rerun | Verified in code | **Open bug** (Streamlit UI only) |
| **Electronics Block entry ramp slope** | `index.html:2264–2272` `buildElectronicsBlock` | Previously sloped upward `-0.24` toward street | Yes (user screenshot) | **Fixed** (`rampAng = 0.27`, committed `52eaf09`) |

---

## PART 16 — PREVIOUS DEVELOPMENT DECISIONS (DO NOT REVERSE)

1. **Enhancement, not rebuild**: Solace is a live project; never discard the Three.js scene, FastAPI bridge, Streamlit UI, or optimization modules.
2. **All 12 buildings intact**: Exact names, `[x, z]` coordinates, footprints, heights, orientations, and NRI Hostel forecourt fountain must remain untouched unless explicitly requested.
3. **Strict road/pedestrian separation**: `ROAD_NODES` / `ROAD_ADJ` contain only asphalt vehicle lanes; pedestrian paths must never join vehicle routing.
4. **Canonical Scenarios & Solvers**: Preserve `ALPHA`, `BETA`, `GAMMA`, `STRESS`, `RANDOM`, Greedy baseline, and classical CPU QUBO Simulated Annealing (`dimod` + `neal`), never fabricating solver metrics or labeling SA as QPU hardware.
5. **Visual Identity & Legend Consistency**: Dark navy (`#090d16` / `#0f172a`) + cyan (`#38bdf8`) command UI; 6 legend categories matching 3D geometry; active L1–3 yellow `#facc15`, L4–5 red `#ef4444`, resolved emerald `#10b981`.
6. **Admin-only Web Login**: Viewer role login was explicitly removed in commit `cabd402`; retain 3 admin profiles unless asked otherwise.
7. **Dual HTML sync**: `index.html` and `QDO - Campus Emergency Dispatch.html` must stay byte-identical.

---

## PART 17 — PENDING & COMPLETED STAGE B IMPROVEMENTS

| Category | Item | Current Status | Notes |
|---|---|---|---|
| **Performance** | Touchpad responsiveness, wheel delta norm, pinch gain, proportional smooth zoom | **Completed** | `normalizeWheelStep`, `zoomDamp=22` (`aa0fc03`) |
| **Performance** | Caching (`pinsDirty`, `stageW`/`stageH`), shared geometries, DPR cap, remove fountain light | **Completed** | Shared crosswalks, cached pin status (`aa0fc03`) |
| **Vehicles** | Ground `y=0.03`, wheel `wy=0.22`, distinct Ambulance/Fire/Security models, frontage stops | **Completed** | `buildFleetVehicle`, `computeRoadWaypoints` (`aa0fc03`) |
| **Vehicles** | Visible real road route ribbons, zero fabricated off-road paths, detouring around blocks | **Completed** | `updateVehicleRouteRibbon`, `activeBlockedRoadKeys` (`aa0fc03`, `08c94f6`) |
| **Vehicles** | Drive 3D vehicle assignments directly from backend `AllocationRecord` + Dijkstra JS costs in `solveGreedy`/`solveQUBO` | **Not Started / Partial** | JS `solveGreedy`/`solveQUBO` still score via Euclidean `dist()` and run independently of backend unit counts |
| **Visual Polish** | `ACESFilmicToneMapping`, building material depth, Electronics ramp reverse slope, NRI fountain | **Completed** | Enhanced lighting & materials (`aa0fc03`); ramp fix (`52eaf09`) |
| **Incident / Map** | Persistent building selection, active L1–3/L4–5 vs resolved emerald, 5 working map layers | **Completed** | `selectBuilding`, `hl()`, `#mapLayerBar` (`aa0fc03`) |
| **Incident / Map** | Blocked-route 3D overlays synced to backend `blocked_routes` | **Completed** | Mapped onto asphalt roads only (`aa0fc03`, `08c94f6`) |
| **Integration** | Fix 7s backend KPI overwrite bug, wire Compare Both fleet counts, expand `LOC_TO_3D` / `/api/inject`, fix `hostel_a\|hostel_b` `edge: null` | **Not Started** | Identified in audit; clear next engineering tasks |

---

## PART 18 — RUNNING THE PROJECT

### Prerequisites
- **Python**: `3.9+` (observed: `3.14.4`) with `numpy`, `pandas`, `networkx`, `plotly`, `streamlit`, `dimod`, `dwave-neal`, `scipy`, `twilio`, `python-dotenv`, **plus `fastapi` and `uvicorn`** (used by `server.py`).
- **Node.js & npm**: Observed `v24.16.0` / `npm 11.13.0` (`npm install` installs `live-server`, `serve`, `three@0.128.0`).

### Exact Terminal Commands
1. **Install dependencies**:
   ```powershell
   # Optional Python venv
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   pip install fastapi uvicorn
   npm install
   ```
2. **Start FastAPI Backend (Terminal 1)**:
   ```powershell
   python -m uvicorn server:app --reload --port 8000
   ```
   - API Base: `http://localhost:8000`
   - Health: `http://localhost:8000/api/health`
   - Swagger UI / OpenAPI Docs: `http://localhost:8000/docs`
3. **Start Web 3D Frontend (Terminal 2)**:
   ```powershell
   npm run serve     # runs: serve . -p 3000 -> http://localhost:3000 (serves index.html)
   # OR
   npm start         # runs: live-server --entry-file="QDO - Campus Emergency Dispatch.html" --port=3000
   ```
4. **Optional — Start Standalone Streamlit UI**:
   ```powershell
   # First copy .env.example -> .env and configure Twilio + QDO_ADMIN_PHONE_NUMBERS
   streamlit run app.py
   ```
   - Default URL: `http://localhost:8501`

### Troubleshooting
- **Frontend shows Offline/Local 3D fallback**: Ensure `uvicorn server:app --port 8000` is running; reload browser.
- **UI edits not showing on `npm start`**: `npm start` serves `QDO - Campus Emergency Dispatch.html` while `npm run serve` serves `index.html`. Always keep them mirrored (`Copy-Item index.html "QDO - Campus Emergency Dispatch.html"`).
- **Windows Git push SSL error (`SEC_E_UNTRUSTED_ROOT`)**: Use `git -c http.sslBackend=openssl push ...` instead of modifying `sslVerify`.

---

## PART 19 — GITHUB AND COLLABORATION

### Inspected Git Configuration
- **Current Branch**: `backend-optimization`
- **Current `HEAD`**: `52eaf09` — *"Fix Electronics Block entry ramp slope to descend cleanly from doorway to plinth"*
- **Remotes**:
  - `disaster-optimizer`: `https://github.com/adhavsri123-alt/disaster-optimizer.git` (**matches `HEAD` at `52eaf09`**)
  - `origin`: `https://github.com/adhavsri123-alt/quantum-disaster-resource-optimizer.git` (`backend-optimization` is **20 commits ahead** of `origin/backend-optimization`; also has `origin/main`)
- **Recent History**:
  - `52eaf09` Fix Electronics Block entry ramp slope to descend cleanly from doorway to plinth
  - `08c94f6` Route 3D emergency vehicles via detours around active blocked routes
  - `cabd402` Remove viewer sign-in option (Admin-only gateway) and add pratik23 admin account
  - `aa0fc03` Enhance 3D campus digital twin: touchpad zoom optimization, vehicle frontage stops, route ribbons, blocked-route road overlays, selection highlights, and map layers
  - `c41aafe` Improve 3D campus workspace UI, camera controls, scenario selector, tabs, and admin profiles
  - `2b3cad7` Integrate Python backend via FastAPI...
- **Current Working Tree Status**:
  - `M test_simulation.py` (unstaged accidental keystroke `>?l[p]` in docstring line 15 — verify/revert cleanly before committing anything else).
  - Untracked (to be created only for this handover): `SOLACE_HANDOVER.md`.
- **Sync Script Note**: `scripts/sync_backend.py` pushes to `origin/backend-optimization` after running 4 Python tests (excluding `test_auth.py`), whereas recent commits were pushed to `disaster-optimizer/backend-optimization`. Confirm target remote with the user before pushing.

---

## PART 20 — CLAUDE IDE CONTINUATION INSTRUCTIONS

Read and obey every rule below without exception when continuing Solace development:

1. **Existing Project**: This is an existing, functioning project. Do not rebuild it from scratch.
2. **Inspect First**: Inspect the existing code before proposing modifications.
3. **Read Handover**: Read this entire handover document (`SOLACE_HANDOVER.md`) first.
4. **Verify Against Code**: Verify all claims against the actual source code.
5. **Source Wins Over Docs**: Never assume this handover document (or `README.md`, `DEMO_GUIDE.md`, `docs/`) is more accurate than the current implementation.
6. **Preserve Architecture**: Do not replace the current architecture without explicit approval.
7. **No Regressions**: Do not delete working functionality.
8. **Preserve All 12 Campus Buildings**: Preserve all 12 existing campus buildings, their coordinates, dimensions, orientations, and NRI Hostel fountain.
9. **Preserve Road Graph**: Preserve the existing `ROAD_NODES` / `ROAD_ADJ` road network and backend `data/campus.py` routing logic unless fixing an approved bug.
10. **Keep Paths Separate**: Keep pedestrian walkways separate from vehicle routing.
11. **Preserve Scenarios**: Preserve `ALPHA`, `BETA`, `GAMMA`, `STRESS`, `RANDOM`, and local preset scenario logic.
12. **Preserve Solvers**: Preserve Greedy and QUBO (`dimod` + `neal` classical CPU SA + JS SA) implementations; never misrepresent SA as QPU hardware.
13. **Never Fabricate Data**: Never fabricate solver results, routes, analytics, or simulation data.
14. **Work Incrementally**: Make changes incrementally; always mirror `index.html` <-> `QDO - Campus Emergency Dispatch.html`.
15. **Explain Before Editing**: Explain which files will be changed and why before substantial modifications.
16. **Stay Focused**: Avoid unrelated refactoring.
17. **Verify After Changes**: Test all affected functionality (`test_auth.py`, `test_optimization.py`, `test_dynamic_simulation.py`, `test_comprehensive.py`, `node --check`, browser check) after significant modifications.
18. **Honest Reporting**: Report failures, gaps, and unexecuted checks honestly.
19. **Preserve Design Identity**: Preserve the dark navy/black and cyan/blue command-center theme, legend colors, and 3D campus centerpiece.
20. **Protect Secrets**: Do not expose passwords, API keys, tokens, OTP secrets, personal emails, or phone numbers in docs, logs, or commits.
21. **Git Discipline**: Do not commit or push to GitHub without explicit user approval.
22. **Confirm Major Changes**: Ask before implementing major architectural or functional changes (such as backend-driven 3D dispatch sync or expanding `data/campus.py` from 8 to 12 nodes).

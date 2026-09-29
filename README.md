# CloudCAD-Copilot（prototype）: Context-Aware Standard Part Assistant

> An AI assistant (Demo) for automating standard part assembly on Onshape through natural language.
> Combines geometric analysis with engineering knowledge for intelligent recommendations.

## Overview
CloudCAD-Copilot is a "proof-of-concept" agent designed to bridge the gap between natural language commands and CAD geometric constraints. It leverages **LLMs for intent extraction and reasoning**, grounded in a **knowledge graph of the real assembly**, to intelligently identify, select, and insert standard parts (e.g., ISO Screws) into the correct locations within an Onshape assembly.

> **Status:** Prototype Complete
> **Goal:** Eliminate manual lookups for ISO/ASME standard parts in mold design.

## Project Aims
- Hole Detection: Find and measure hole features directly from real CAD geometry.
- Logic Engine: Ground engineering recommendations in ISO standards and the part's real data, not fixed rules.
- Integration: Connected end-to-end to the real Onshape API (no mock data).
- UI: A React web interface for entering commands and reviewing results.

## Core Capabilities(MVP)
One command box understands three different kinds of requests, and figures out which one you mean without you having to pick a mode:

**1. Insert a standard part** — say *"insert screw for top die shoe"* and it will find the part you mean, look only at that part's holes, tell dowel-pin holes (≈8mm) apart from screw-clearance holes (≈9mm) by their real measured diameter, recommend a fastener standard/size/length/material based on that specific part's real material and any standards it already conforms to, then clone an existing seed screw and batch-insert it into every detected hole.

**2. Check what's missing** — say *"which parts are missing data"* and it scans the whole assembly for parts that don't have a material or a standard recorded yet, the kind of gap that's easy to miss once an assembly has more than a handful of parts.

**3. Check the impact of a change** — say *"what happens if I change ISO 286"* and it traces every part that conforms to that standard, then checks which other parts are physically connected to those, since a connected part may need re-checking even if it doesn't carry the same standard.

All three are grounded in the same real assembly data, synced from Onshape into a small knowledge graph — so answers come from the actual document, not a guess.
  
---
## Demo
![Demo Video](./assets/demo.gif)

*(Watch the full HD video demonstration with technical explanation [Here on YouTube](https://youtu.be/XqpCQ5_nefo))*

![Semantic Filtering Success](assets/demo_ui.png)
This is the CAD Copilot UI Panel, when you input the promote: insert screw for top die shoe, the AI detects 6 M8 screw holes and 4 dowel pin holes on the Top Die Shoe, recommends ISO 4762 M8 x 65mm, and triggers batch insert.
Then click "Insert" button, it will insert screws assembly.
![Semantic Filtering Success](assets/demo_assembly.png)

## Progress Log
### Phase 10: One Command Box, Three Capabilities
**Objective:** Let the same input field handle more than one kind of request, without making the user pick a mode first.
* **Intent classification:** Before doing anything else, a quick LLM call reads the instruction and decides whether the user wants a part inserted, a data-completeness check, or an impact analysis, then hands off to whichever logic actually handles it.
* **One shared entry point:** `POST /assistant` ties the insert flow, the completeness check, and the impact analysis together behind a single endpoint, so the frontend never has to know these are three separate features underneath.
* **Frontend caught up:** `App.jsx` now shows a different result panel depending on which capability answered. The original insert flow looks exactly the same as before; the two new ones got their own panels in the same dark theme.

### Phase 9: Two New Questions the Assistant Can Answer
**Objective:** Use the same knowledge graph for two real questions that come up in mold design, not just picking a fastener.
* **Data completeness check:** `GET /data-completeness` looks through the graph and lists which parts are still missing a material or a recorded standard.
* **Change-impact analysis:** `POST /impact-analysis` answers "what does changing this standard actually touch?" — it finds every part conforming to a standard, then checks which other parts are physically connected to those, since a connected part might need a second look even if it doesn't carry the same standard.

### Phase 8: The Fastener Recommendation Actually Thinks Now
**Objective:** Stop guessing which part the user means from a fixed list of keywords, and stop recommending the same fastener regardless of what part it's for.
* **Matching real part names, not a fixed list:** Instead of a hand-maintained keyword dictionary, the assistant pulls the actual list of part names straight from the knowledge graph and checks whether the instruction mentions one of them directly — fast, and it never goes stale when parts get added or renamed.
* **LLM as a fallback, not the first guess:** Testing showed an LLM asked to do this matching on its own wasn't reliably consistent — it would sometimes get thrown off by action words like "insert" or "screw" and answer "no match" even when the part was clearly named. So the LLM only gets called when the direct match fails or is ambiguous between more than one part.
* **Recommendation grounded in the part's real data:** Before recommending a fastener, the backend looks up that part's actual material and any standards it already conforms to in the graph, and has the LLM reason from that — so a stainless part and a tool-steel part get different, appropriate answers instead of the same fixed one.

### Phase 7: Knowledge Graph + Natural-Language Querying
**Objective:** Add a real LLM reasoning layer on top of a persistent, queryable model of the assembly structure.
* **Neo4j Knowledge Graph:** `backend/graph_client.py` syncs assembly structure (parts, containment, quantities) from the Onshape API into a Neo4j property graph using `MERGE`-based upserts, exposed via `POST /sync-graph`.
* **Text-to-Cypher:** `POST /query-graph` uses GPT-4o-mini to translate natural-language questions (e.g. "which parts conform to ISO 286?") into Cypher queries, executed against the graph. This is the project's first real LLM reasoning step, as distinct from the rule-based matching in Phase 5.
* **Guardrail:** Generated queries are checked against a write-keyword blocklist (CREATE/MERGE/DELETE/SET/REMOVE/DROP/CALL) before execution, since LLM-generated Cypher is untrusted input.

### Phase 6: Batch Insert & Full Pipeline Closure
**Objective:** Close the loop from geometry detection to actual CAD modification.
* **Batch Insert Engine:**  scans the assembly for an existing M8 screw as a seed template, then clones and inserts it for each detected hole.
* **Assembly Scan:** The client queries GET /api/assemblies/.../ and searches rootAssembly.instances to locate the template part by name keywords (Hex, M8, ISO 4762).
* **Two-Step Insert Strategy:** Inserts via POST /instances, then attempts positional placement via POST /occurrences/transform.
* **Instruction Caching:** The backend caches the parsed part keyword and hole coordinates from auto-recommend so the subsequent insert-part call reuses them without re-scanning.
* **Deduplication:** Python-side deduplication groups cylindrical faces by coordinate (1e-4 m precision) to avoid double-counting top and bottom faces of the same hole.


### Phase 5: Semantic Filtering & Context Reasoning
**Objective:** Make part/hole targeting context-aware without requiring exact CAD names.
* **Keyword-Based Intent Matching (original version, superseded in Phase 8):** A hand-maintained `PART_NAME_MAP` in `main.py` mapped natural-language phrases (e.g. "top die", "punch backing") to exact Onshape part names — a rule-based matcher, not an LLM call. This was replaced once the knowledge graph existed to check names against instead of a fixed dictionary — see Phase 8.
* **Semantic Filtering:** Python-side pre-processor filters geometric data based on the matched part name (e.g. "Top" filters for "Top Die Shoe"), avoiding the problem of having to ask an LLM to count irrelevant holes.
* **Hybrid Architecture:** "Python Eyes + Rule Engine" workflow — Python handles precise measurement (Facts), the rule engine handles intent matching and ISO-standard mapping (Logic). See Phase 7 and Phase 8 for where LLM reasoning actually enters the project.

![Semantic Filtering Success](assets/demo_semantic_filtering.png)

### Phase 4: Full-Stack Integration & UI Guidance 
**Objective:** Upgrade from a data script to a user-facing application with "Hand-holding" guidance.
- **React Frontend:** Migrated to a modern web architecture using Vite + React.
- **Context-Aware Reasoning Engine:** The backend now performs real-time counting of features (e.g., "Detected 6x holes") and simulates stack-up analysis (Plate Thickness + Backing + Thread Depth) to calculate the precise Grip Length (e.g., 65mm).
- **Virtual Onshape Panel:** Developed a UI that mimics the Onshape "Standard Content" dialog. It highlights AI-calculated fields (like Length) to validate the engineer's choice.
- **Navigation Guidance:** Added step-by-step instructions (e.g., "Assembly Tab > Insert > Standard Content") to guide users to the correct tool location.
- 
### Phase 3: Intelligent Context Awareness 
- **Onshape API Integration:** Implemented a secure Python client (`backend/onshape_client.py`) with HMAC-SHA256 authentication to interact with the Onshape REST API.
- **Custom FeatureScript Protocol:** Designed a string-based protocol (`"PartName:::Diameter"`) to reliably extract geometry data, bypassing complex JSON nesting issues.
- **Semantic Filtering Engine:** The backend now parses natural language instructions (e.g., *"Insert pin for Top Die Shoe"*) and filters geometric features based on target part names.
 **Code:** [backend/main.py](backend/main.py)

### Phase 2: Geometric Analysis Kernel 
**Objective:** Enable Onshape to "see" and measure hole features natively then give the recommandation based on standards.

**Iteration 1: Basic Detection**
- Implemented B-Rep analysis to identify cylindrical topology.
- Achieved unit conversion awareness.

**Iteration 2: Edge-Side Inference (Current Version)**
- **Rule-Based RAG:** Embedded engineering logic directly into FeatureScript to map geometry to ISO standards.
- **Classification Engine:** Automatically categorizes features into "Dowel Pins" (<8.5mm) vs. "Screw Clearance" (>8.5mm).
- **Auto Calculating:** dynamic calculation of part lengths based on plate thickness (e.g., `Pin Length = Plate Thickness + 5mm`).

![Demo](assets/day2_featurescript_improvement.png)
*Figure: FeatureScript performing real-time inference, recommending ISO 8734 pins and ISO 4762 screws based on hole dimensions.*

📂 **Code:** [detectHoles.fs](featurescript/detectHoles.fs)

---

### Phase 1: API Connectivity & Data Retrieval
**Objective:** Establish secure communication with Onshape Cloud.
- Configured **REST API** client using Basic Auth (Access/Secret Keys).
- Successfully called `GET /api/assemblies` to retrieve the full hierarchical structure of a compound die.
- Parsed instance IDs (`elementId`, `partId`) needed for context-aware recommendations.

![Postman Test](assets/day1_postman_success.png)
*Figure: Validated API connection returning live assembly structure (Status 200 OK).*

📂 **Data Sample:** [assembly_data.json](api_tests/assembly_data.json)

## Future Roadmap
* **Spatial Transformation Matrix:** Enhance the FeatureScript to reliably extract 3D centroid coordinates of cylindrical faces.
* **Automated Mating:** Implement POST requests to the `/transforms` endpoint to automatically position and mate the batch-inserted fasteners directly into their respective target holes.
---

---

## Tech Stack
- **Frontend:** React, Vite, CSS3
- **Backend:** Python, FastAPI
- **Core Intelligence:** Onshape REST API, FeatureScript
- **Knowledge Graph:** Neo4j (assembly structure, materials, standards)
- **AI Engine:** OpenAI API (GPT-4o-mini)

| Component | Description |
| :--- | :--- |
| Core Intelligence | Geometric analysis + engineering rules, which analyzes spatial data. |
| Backend Logic | FastAPI server handling intent classification, semantic filtering, and context reasoning. |
| Knowledge Graph | Neo4j graph mirroring the real assembly, used to ground every recommendation in the part's actual data. |
| Frontend UI | React application providing a "Virtual Panel" and navigation steps. |
| Onshape Integration | Hybrid approach: Using FeatureScript for geometry extraction and REST API for data retrieval. |

---

## Project Structure

```text
CAD-Copilot/
├── backend/                # FastAPI Server (The Brain)
│   ├── main.py             # Context reasoning & API endpoints
│   ├── onshape_client.py   # Secure API wrapper (HMAC auth)
│   ├── graph_client.py     # Neo4j sync + text-to-Cypher querying
│   └── config.py           # Environment variables
├── frontend/               # React Application (The Face)
│   ├── src/App.jsx         # UI Logic & Virtual Panel component
│   └── src/App.css         # Styling
├── featurescript/          # Onshape Custom Features
│   └── detectHoles.fs      # Geometry extraction kernel
├── docs/                   # Documentation
│   └── README.md           # Project documentation
└── .env                    # Security keys (Excluded from Git)
```
---
##  How to Run

### Prerequisites
* Node.js & npm
* Python 3.x
* An Onshape account with API keys
* Neo4j Desktop (or any reachable Neo4j instance) — the knowledge-graph features won't work without one running

### Step 1: Start the Backend
```bash
cd backend
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
#Create a .env file in the backend directory and add your keys:
ONSHAPE_ACCESS_KEY=your_access_key
ONSHAPE_SECRET_KEY=your_secret_key
OPENAI_API_KEY=your_openai_key
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_neo4j_password
#Start the server:
python3 -m uvicorn main:app --reload
```
### Step 2: Sync the assembly into the graph (one-time, or whenever the CAD data changes)
With the backend running, call `POST /sync-graph` once (via the `/docs` page FastAPI generates automatically) with the document's `did`/`wid`/`eid` and an `assembly_name`. This pulls the current part list from Onshape into Neo4j — the completeness check, impact analysis, and part-matching all read from this synced copy, not live from Onshape on every request.

### Step 3: Start the Frontend 
```bash
cd frontend
# Install dependencies (First time only)
npm install
# Run the Vite dev server
npm run dev
```
App runs on: http://localhost:5173
Type something like "insert screw for top die shoe", "which parts are missing data", or "what happens if I change ISO 286" and click "Execute".
## Known Limitations

- **Screw positioning:** Inserted screws currently appear at the assembly origin. Positional placement via POST /occurrences/transform is implemented but depends on Onshape returning a valid occurrence path, which the /instances endpoint does not currently provide in the response body.
- **One assembly at a time:** `PART_STUDIO_EID`, `ASSEMBLY_EID`, and `ASSEMBLY_NAME` in `main.py` are hardcoded to one development document. The same code would work against a different mold's Onshape document, but only after those constants (and the matching ones in `App.jsx`) are changed — there's no way yet to point the assistant at a different assembly from the UI itself.
- **M8-only:** Fastener recommendation and batch insert currently assume M8 screws and a single seed template. A mold using a different screw size isn't handled yet.
- **Plate thickness is a placeholder:** Fastener length is calculated from a fixed nominal thickness (`PLATE_THICKNESS_MM = 35`), not a real measurement — the geometry analysis doesn't measure plate depth yet.
- **Seed template required:** One M8 screw must be manually inserted into the assembly before running batch insert — the system clones this instance.

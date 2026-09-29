import os
import json
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
from onshape_client import OnshapeClient
from graph_client import GraphClient, GRAPH_SCHEMA
from openai import OpenAI
from pydantic import BaseModel

load_dotenv()
app          = FastAPI()
client_cad   = OnshapeClient()
graph_client = GraphClient()
openai_client = OpenAI()

origins = ["http://localhost:5173", "http://localhost:8000"]
app.add_middleware(CORSMiddleware, allow_origins=origins,
                   allow_methods=["*"], allow_headers=["*"])

PART_STUDIO_EID  = "8b2be211d08ae2a28cf4a353"
ASSEMBLY_EID     = "c2048ce402c48fc44e04369a"
ASSEMBLY_NAME    = "Compound Die Assembly"   # must match the name used in /sync-graph
PLATE_THICKNESS_MM = 35  # Known limitation: nominal placeholder, not yet measured from real geometry

_cache = {"instruction": "", "part_keyword": "", "locations": []}


def _base_name(part_name: str) -> str:
    # Strips Onshape's numeric BOM prefix: "18 - Die Block" -> "Die Block"
    return part_name.split(" - ", 1)[-1] if " - " in part_name else part_name


def _ask_llm_to_pick(instruction: str, candidates: list, entity_label: str = "part") -> str | None:
    prompt = f"""Your job: identify which ONE {entity_label} from the list below (if any) the instruction is about.
Ignore action/verb words describing what to DO — only decide which {entity_label} in the list is meant.

{entity_label.capitalize()} names:
{chr(10).join(f"- {c}" for c in candidates)}

Instruction: "{instruction}"

Reply with ONLY the exact name from the list above.
Reply with exactly NONE only if the instruction does not refer to any {entity_label} in the list at all."""

    try:
        completion = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
        )
        answer = completion.choices[0].message.content.strip()
    except Exception as e:
        print(f"LLM part-matching call failed: {e}")
        return None

    return answer if answer in candidates else None


def identify_target_part(instruction: str) -> str:
    """Identify which real part (from the graph) an instruction refers to.

    Matching a mentioned name against a known, finite list of real names is
    a string-matching problem, not a judgment call — so try a direct,
    deterministic substring match first (fast, free, 100% reproducible).
    Only fall back to the LLM for paraphrases the direct match can't catch,
    or to disambiguate when more than one candidate matches directly.
    Testing showed the LLM alone is NOT reliably consistent on this narrow
    task (e.g. "insert screw for die block" -> NONE, even though "die block"
    alone matches fine) — so it should not be the first line of defense here.
    """
    if not instruction:
        return ""

    candidates = graph_client.get_part_names(ASSEMBLY_NAME)
    if not candidates:
        print("No parts found in graph. Have you run /sync-graph yet?")
        return ""

    instruction_lower = instruction.lower()
    direct_matches = [c for c in candidates if _base_name(c).lower() in instruction_lower]

    if len(direct_matches) == 1:
        print(f"Target part identified via direct match: '{direct_matches[0]}'")
        return direct_matches[0]

    if len(direct_matches) > 1:
        # Ambiguous — narrow the LLM's job to just these candidates instead
        # of the full list.
        picked = _ask_llm_to_pick(instruction, direct_matches)
        print(f"Ambiguous direct match {direct_matches} -> LLM picked: {picked!r}")
        return picked or ""

    # No direct substring match at all — fall back to the LLM against the
    # full candidate list, for paraphrases like "the plate under the punches".
    picked = _ask_llm_to_pick(instruction, candidates)
    if not picked:
        print(f"No matching part identified for instruction: '{instruction}'")
        return ""
    print(f"Target part identified via LLM fallback: '{picked}'")
    return picked


def identify_target_standard(instruction: str) -> str:
    """Same direct-match-first, LLM-fallback strategy as identify_target_part,
    but resolving to a Standard name (e.g. "ISO 286") instead of a Part."""
    if not instruction:
        return ""

    candidates = graph_client.get_standard_names(ASSEMBLY_NAME)
    if not candidates:
        print("No standards found in graph.")
        return ""

    instruction_lower = instruction.lower()
    direct_matches = [c for c in candidates if c.lower() in instruction_lower]

    if len(direct_matches) == 1:
        print(f"Target standard identified via direct match: '{direct_matches[0]}'")
        return direct_matches[0]

    picked = _ask_llm_to_pick(instruction, direct_matches or candidates, entity_label="standard")
    if not picked:
        print(f"No matching standard identified for instruction: '{instruction}'")
        return ""
    print(f"Target standard identified via LLM: '{picked}'")
    return picked


def classify_intent(instruction: str) -> str:
    """Which of the assistant's capabilities is this instruction asking for?
    Unlike matching a name against a known finite list (a string-matching
    problem — see identify_target_part), deciding what TYPE of request this
    is is a genuinely open-ended judgment call across varied phrasings, so
    an LLM classifier is the right tool here, not a keyword lookup."""
    if not instruction:
        return "unknown"

    prompt = f"""Classify what the user wants from a CAD engineering assistant.

Instruction: "{instruction}"

Reply with EXACTLY one word:
- INSERT        (wants a fastener/standard-part recommendation and inserted into a specific part)
- COMPLETENESS  (asking which parts are missing engineering data, like material or standards)
- IMPACT        (asking what would be affected if a standard/spec were changed)
- UNKNOWN       (anything else)"""

    try:
        completion = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
        )
        answer = completion.choices[0].message.content.strip().upper()
    except Exception as e:
        print(f"Intent classification failed: {e}")
        return "unknown"

    return answer.lower() if answer in ("INSERT", "COMPLETENESS", "IMPACT") else "unknown"


def generate_fastener_recommendation(part_name, part_context, m8_hole_count, pin_hole_count):
    """Ask the LLM to reason about which fastener standard/material fits THIS
    part, using its real material and existing standards from the graph —
    instead of always returning the same hard-coded ISO 4762 answer."""
    material  = part_context["material"] or "unknown"
    standards = part_context["standards"]

    prompt = f"""You are a mechanical design assistant choosing a fastener standard for a stamping die part.

Part: {part_name}
Material: {material}
Standards this part already conforms to: {", ".join(standards) if standards else "none recorded"}
Detected holes: {m8_hole_count} screw-clearance holes (~8-9mm dia, needs M8 screw), {pin_hole_count} dowel pin holes

Pick a hex socket head cap screw standard (e.g. ISO 4762) and a screw material, taking the part's own
material into account (e.g. prefer a corrosion-resistant screw material if the part is stainless steel).

Respond with ONLY this JSON shape, no other text:
{{"standard": "ISO 4762", "fastener_material": "...", "reasoning": "one sentence, referencing the part's actual material/standards"}}"""

    try:
        completion = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
            response_format={"type": "json_object"},
        )
        return json.loads(completion.choices[0].message.content)
    except Exception as e:
        print(f"Recommendation reasoning failed, using default: {e}")
        return {
            "standard": "ISO 4762",
            "fastener_material": "Steel Class 12.9",
            "reasoning": "Default recommendation (LLM reasoning unavailable).",
        }


def _recommend_fastener(did: str, wid: str, eid: str, instruction: str):
    """Core logic behind /auto-recommend, pulled out so /assistant can call
    it too without duplicating it."""
    part_kw = identify_target_part(instruction)

    _cache["instruction"]  = instruction
    _cache["part_keyword"] = part_kw

    try:
        raw = client_cad.analyze_geometry(did, wid, PART_STUDIO_EID, part_kw)
    except Exception as e:
        return {"found": False, "message": f"Connection failed: {e}"}

    if not raw:
        return {"found": False, "message": "No geometry detected."}

    m8_holes  = [h for h in raw if h.get('rec_size') == "M8"]
    pin_holes = [h for h in raw if h.get('rec_size') == "8mm"]
    count_m8  = len(m8_holes)

    _cache["locations"] = [{'x': h['x'], 'y': h['y'], 'z': h['z']} for h in m8_holes]

    part_display = part_kw or "All Parts"
    logic = [f"Detected {count_m8} M8 screw holes on [{part_display}] (deduped)"]
    if pin_holes:
        logic.append(f"Detected {len(pin_holes)} dowel pin holes (diameter 8mm) on [{part_display}]")

    # Pull the part's real material/standards from the graph, and let the LLM
    # reason about the fastener choice from that — instead of a fixed answer.
    part_context = graph_client.get_part_context(part_kw) if part_kw else {"material": None, "standards": []}
    rec = generate_fastener_recommendation(part_display, part_context, count_m8, len(pin_holes))
    length_mm = round(PLATE_THICKNESS_MM * 0.7)

    logic.append(
        f"Graph lookup: [{part_display}] material = {part_context['material'] or 'unknown'}, "
        f"existing standards = {part_context['standards'] or 'none recorded'}"
    )

    return {
        "found": True,
        "target_part": part_display,
        "analysis": {"logic": logic},
        "recommendation": {
            "title": f"{rec['standard']} M8 x {length_mm}mm",
            "subtitle": "Hex Socket Head Cap Screw",
            "purchase_link": "#"
        },
        "onshape_instruction": {
            "tool_name": "Batch Insert",
            "navigation_steps": [
                "1. Ensure you are in the Assembly Tab.",
                "2. Click Insert on the Top Toolbar (Cube with '+' icon).",
                "3. Select the Standard Content tab inside the dialog."
            ],
            "ui_panel": [
                {"label": "Standard",  "value": "ISO",                               "highlight": False},
                {"label": "Category",  "value": "Bolts & Screws",                    "highlight": False},
                {"label": "Type",      "value": "Socket head screws",                "highlight": False},
                {"label": "Component", "value": f"Hex socket head cap screw {rec['standard']}", "highlight": True},
                {"label": "Size",      "value": "M8",  "highlight": True, "note": "AI Calculated"},
                {"label": "Length",    "value": str(length_mm),  "highlight": True, "note": "AI Calculated"},
                {"label": "Material",  "value": rec["fastener_material"], "highlight": False, "note": "AI Reasoned"}
            ],
            "reasoning": rec["reasoning"],
            "final_action": f"Click 'Insert' to populate all {count_m8} holes automatically."
        }
    }


@app.get("/auto-recommend")
def auto_recommend(did: str, wid: str, eid: str, instruction: str = ""):
    print(f"\nUser instruction: {instruction}")
    return _recommend_fastener(did, wid, eid, instruction)


class InsertRequest(BaseModel):
    did: str
    wid: str
    eid: str
    part_spec: str = "M8"
    instruction: str = ""


@app.post("/insert-part")
def execute_insert(req: InsertRequest):
    instruction = req.instruction or _cache.get("instruction", "")
    part_kw     = identify_target_part(instruction) if instruction else _cache.get("part_keyword", "")

    print(f"\nExecuting insert | Part: '{part_kw or 'all'}' | Spec: {req.part_spec}")

    locations = _cache.get("locations", [])
    if not locations:
        print("Cache empty. Re-scanning holes...")
        raw = client_cad.analyze_geometry(req.did, req.wid, PART_STUDIO_EID, part_kw)
        if not raw:
            return {"status": "error", "msg": "Analysis failed. No holes found."}
        locations = [{'x': h['x'], 'y': h['y'], 'z': h['z']}
                     for h in raw if h.get('rec_size') == "M8"]

    if not locations:
        return {"status": "error", "msg": f"No M8 holes found on [{part_kw or 'all parts'}]."}

    print(f"Target hole count: {len(locations)}")

    result = client_cad.insert_parts_batch(req.did, req.wid, ASSEMBLY_EID, locations)

    _cache["locations"] = []

    if result["success"]:
        return {"status": "success", "msg": result["message"]}
    else:
        return {"status": "error", "msg": result["message"]}


class SyncRequest(BaseModel):
    did: str
    wid: str
    eid: str
    assembly_name: str


@app.post("/sync-graph")
def sync_graph(req: SyncRequest):
    assembly_json = client_cad.get_assembly_data(req.did, req.wid, req.eid)
    if not assembly_json:
        return {"status": "error", "msg": "Could not fetch assembly data from Onshape."}

    count = graph_client.sync_assembly_to_graph(assembly_json, req.assembly_name)
    return {"status": "success", "msg": f"Synced {count} instances into the graph."}


class GraphQueryRequest(BaseModel):
    question: str


@app.post("/query-graph")
def query_graph(req: GraphQueryRequest):
    prompt = f"""You translate natural-language questions into Cypher queries for a Neo4j graph.
{GRAPH_SCHEMA}
Rules:
- Output ONLY the Cypher query. No explanation, no markdown code fences.
- Only ever generate read queries (MATCH ... RETURN ...). Never CREATE, MERGE, DELETE, SET, or REMOVE.

Question: {req.question}
Cypher query:"""

    completion = openai_client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
    )
    cypher = completion.choices[0].message.content.strip()
    cypher = cypher.strip("`")
    if cypher.lower().startswith("cypher"):
        cypher = cypher[len("cypher"):].strip()

    try:
        results = graph_client.run_read_only_query(cypher)
    except ValueError as e:
        return {"status": "blocked", "msg": str(e), "generated_query": cypher}
    except Exception as e:
        return {"status": "error", "msg": f"Query execution failed: {e}", "generated_query": cypher}

    return {"status": "success", "generated_query": cypher, "results": results}


@app.get("/data-completeness")
def data_completeness(assembly_name: str = ASSEMBLY_NAME):
    """Direction 2: flag which parts are missing engineering data (material
    and/or a recorded standard), so gaps surface automatically instead of
    needing someone to notice them by eye."""
    report = graph_client.get_data_completeness(assembly_name)

    summary_prompt = f"""Summarize this engineering-data completeness report in one or two plain sentences.

Assembly: {assembly_name}
Total parts: {report['total_parts']}
Missing material: {report['missing_material'] or 'none'}
Missing standards: {report['missing_standards'] or 'none'}"""

    try:
        completion = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": summary_prompt}],
            temperature=0,
        )
        summary = completion.choices[0].message.content.strip()
    except Exception as e:
        print(f"Completeness summary failed: {e}")
        summary = (
            f"{len(report['missing_material'])} of {report['total_parts']} parts are missing material, "
            f"{len(report['missing_standards'])} are missing a recorded standard."
        )

    return {"assembly_name": assembly_name, "summary": summary, **report}


class ImpactAnalysisRequest(BaseModel):
    question: str


@app.post("/impact-analysis")
def impact_analysis(req: ImpactAnalysisRequest):
    """Direction 1: engineering-change impact — "if I change standard X,
    what does that touch?" Resolves the standard mentioned in the question,
    walks CONFORMS_TO to find directly affected parts, then CONNECTS_TO to
    find physically adjacent parts that may need re-checking too."""
    standard_name = identify_target_standard(req.question)
    if not standard_name:
        return {"status": "error", "msg": "Could not identify a known standard in that question."}

    impact = graph_client.get_standard_impact(standard_name)
    if not impact:
        return {"status": "success", "standard": standard_name, "directly_affected": [], "summary":
                 f"No parts currently conform to {standard_name}."}

    directly_affected = [row["part"] for row in impact]
    secondary_affected = sorted({c for row in impact for c in row["connected_parts"]} - set(directly_affected))

    prompt = f"""Summarize the engineering-change impact of modifying this standard, in 2-3 sentences.

Standard being changed: {standard_name}
Parts that directly conform to it: {impact}
Parts physically connected to those (may need re-checking even though they don't carry this standard): {secondary_affected or 'none'}"""

    try:
        completion = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0,
        )
        summary = completion.choices[0].message.content.strip()
    except Exception as e:
        print(f"Impact summary failed: {e}")
        summary = (
            f"Changing {standard_name} directly affects {len(directly_affected)} part(s): "
            f"{', '.join(directly_affected)}. {len(secondary_affected)} connected part(s) may need review."
        )

    return {
        "status": "success",
        "standard": standard_name,
        "directly_affected": impact,
        "secondary_affected": secondary_affected,
        "summary": summary,
    }


class AssistantRequest(BaseModel):
    did: str
    wid: str
    eid: str
    instruction: str


@app.post("/assistant")
def assistant(req: AssistantRequest):
    """Single entry point for the UI's command box. Classifies intent, then
    routes to whichever capability actually handles it, so the user never
    has to know these are three separate features under the hood."""
    intent = classify_intent(req.instruction)
    print(f"\nUser instruction: {req.instruction} | classified intent: {intent}")

    if intent == "insert":
        result = _recommend_fastener(req.did, req.wid, req.eid, req.instruction)
        result["response_type"] = "recommendation"
        return result

    if intent == "completeness":
        result = data_completeness()
        result["response_type"] = "completeness"
        return result

    if intent == "impact":
        result = impact_analysis(ImpactAnalysisRequest(question=req.instruction))
        result["response_type"] = "impact"
        return result

    return {
        "response_type": "unknown",
        "message": (
            "Couldn't tell what you're asking for. Try something like "
            "'insert screw for top die shoe', 'which parts are missing data', "
            "or 'what happens if I change ISO 286'."
        ),
    }


@app.on_event("shutdown")
def shutdown_event():
    graph_client.close()
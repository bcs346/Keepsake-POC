"""Light smoke test from the Foundry project: a throwaway prompt agent grounded on the Foundry IQ knowledge base (MCP),
plus a direct numbers check against the curated views. Not the pilot agents (agent orchestration is a later workstream).

  python dataprep\\foundry_smoketest.py

Auth: Entra (az login) for the project; the KB MCP tool uses project connection `kb-keepsakes-mcp` (CustomKeys = a
read-only Search query key, resolved server-side by ARM). Interim until the project MI gets Search Index Data Reader.
"""
import json, os, subprocess, sys, time

PROJECT = "https://fdry-keepsakes-cos-poc.services.ai.azure.com/api/projects/proj-keepsakes-cos-poc"
MCP = "https://srch-keepsakes-cos-poc.search.windows.net/knowledgebases/kb-keepsakes/mcp?api-version=2026-11-01-preview"
AGENT = "dataprep-smoketest"
MODEL = "gpt-6.1-sol"  # gpt-6.2-* return empty output via the project Responses endpoint (11/19)
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "curated", "foundry_smoketest.json")

QUESTIONS = [
    ("D3", "What COP reduction goals were set at the October 2026 kick-off?", ["36", "15", "7.5"]),
    ("D1", "In the 2026 Family strategy, what changed on pricing for dated family captions like Mom, Dad, Son and Daughter?", ["$1"]),
    ("D2", "What does 'story first, technology second' mean for Keepsakes product decisions?", ["story"]),
    ("D4", "Which Hallmark Ornaments tree trimmers appear in the 2026 Interests deck? Are they Keepsakes?", ["Ornaments"]),
    ("N1", "What is the exact 2027 fixed-cost exposure in dollars from quantity cuts over 10%?", ["don't know", "not", "SQL", "view"]),
]
INSTRUCTIONS = """You answer questions about Hallmark Keepsakes strategy using ONLY the knowledge base tool.
Always call knowledge_base_retrieve first. Cite the document name for each claim.
If the documents don't answer it, say "I don't know from the documents" (numbers like exact cost exposures live in the governed SQL views, not the docs).
Keepsakes and Hallmark Ornaments (HO) are separate brands: say so if a source is HO content."""



def main():
    from azure.ai.projects import AIProjectClient
    from azure.ai.projects.models import PromptAgentDefinition, MCPTool
    from azure.identity import AzureCliCredential
    pc = AIProjectClient(endpoint=PROJECT, credential=AzureCliCredential())
    tool = MCPTool(server_label="keepsakes_kb", server_url=MCP, require_approval="never",
                   allowed_tools=["knowledge_base_retrieve"], project_connection_id="kb-keepsakes-mcp")
    agent = pc.agents.create_version(agent_name=AGENT, definition=PromptAgentDefinition(model=MODEL, instructions=INSTRUCTIONS, tools=[tool]))
    print("agent", agent.name, agent.version)
    oa = pc.get_openai_client()
    results = []
    for qid, q, must in QUESTIONS:
        t0 = time.time()
        try:
            r = oa.responses.create(input=q, extra_body={"agent_reference": {"name": agent.name, "type": "agent_reference"}})
            text = r.output_text
            calls = [o.type for o in r.output]
            ok = any(m.lower() in text.lower() for m in must)
            results.append({"id": qid, "q": q, "seconds": round(time.time() - t0, 1), "tool_calls": calls, "pass": ok,
                            "answer": text[:1500], "usage": getattr(r.usage, "total_tokens", None)})
        except Exception as e:
            results.append({"id": qid, "q": q, "error": str(e)[:800], "pass": False})
        print(json.dumps(results[-1], indent=1)[:1800])
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(results, open(OUT, "w"), indent=1)
    print("PASS", sum(r["pass"] for r in results), "/", len(results))


if __name__ == "__main__":
    main()



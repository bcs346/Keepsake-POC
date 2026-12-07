"""Hosted agent 1: keepsakes-analyst (Responses protocol).

- Ask: a normal Responses request ("What share of COS is fixed cost?"). Multi-turn via previous_response_id / conversation.
- Weekly hunt: input starting with "HUNT ..." sent with background=true; poll GET /responses/{id}.
A fresh agent + RunState is built per request (cost ledger, caps and pilot.runs row are per run).
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from keepsakes import tracing  # noqa: E402

tracing.setup("keepsakes-analyst")

from agent_framework_foundry_hosting import ResponsesHostServer  # noqa: E402

from keepsakes import analyst  # noqa: E402


def make_agent():
    return analyst.build(analyst.RunState())


server = ResponsesHostServer(make_agent, history_source="agent")

if __name__ == "__main__":
    server.run()

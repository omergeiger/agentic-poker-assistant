# Cycle 8 - architect - increment 3 conformance review

Verdict: CHANGES-NEEDED (structure conforms; request settings need code change).

DESIGN.md amended (sections 4, 4.1, 7, 9; new ADR-13). Deviations 1-6 accepted.
Decisions: thinking={"type":"between_tools"} + output_config effort medium (both from config); keep 3 chars/token projection; cache tokens count toward input total, max_input_tokens_total raised 30000 -> 60000.

Required changes (developer, next cycle):
1. config.py + default.yaml: thinking_mode (PSA_THINKING), effort (PSA_EFFORT) with validation; max_input_tokens_total 60000.
2. llm.py/agent.py: pass thinking and output_config; verify SDK 2.17.0 accepts, else extra_body; add request-kwargs test in test_llm.py.
3. Update test_budget, test_agent_loop, test_config for new defaults/keys.
4. Replace LLM Union with typing.Protocol (before inc 4 approval).
Later: inc 5 memory param + list-valued user content in summarizer; inc 7 PSA_LLM=mock buildable without injection. Verify must check 400 behavior, real tokens_in, cache-read share from trace.

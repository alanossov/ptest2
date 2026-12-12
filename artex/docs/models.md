# Models (Featherless)

ARTEX takes one default model from the environment. Its LLM settings live in `secrets/artex.enc.env` (edit with `isops edit secrets/artex.enc.env`, then re-decrypt to `.env` and run `docker compose up -d artex`):

```sh
ARTEX_LLM_PROVIDER=openai
ARTEX_LLM_BASE_URL=https://api.featherless.ai/v1
ARTEX_LLM_MODEL=zai-org/GLM-5.3-Flash      # recommended; currently set: deepseek-ai/DeepSeek-V4.1-Flash
OPENAI_API_KEY=<featherless key>
```

`ARTEX_LLM_MODEL` must be the exact Featherless id, case-sensitive. You can add more profiles and give each role its own model in the UI: **System → LLM** for profiles, **System → Agents** for per-role models, and **LLM config chain** with worker rotation when creating a task.

## What matters for ARTEX

- **Tool calling.** ARTEX is a long agent loop: planner → workers → tools → facts → findings. A model that sends malformed or empty tool arguments stalls a task without raising an error.
- **Long context.** Tool output (nmap, HTTP bodies) fills the context quickly. Every candidate below has 262K.
- **Prompt-injection resistance.** Workers read attacker-controlled content from targets. ARTEX wraps tool output in untrusted-data markers, but the model still has to respect them.
- **Concurrency.** Every model below costs 4 Featherless concurrency units per request, except Qwen3.8-27B at 2. Concurrent workers × units must fit your plan.

## Candidates

Prices are in $/1M tokens, input / output, and come from the live `GET /v1/models` on 2026-12-12. **Tools** means Featherless's `tool_use` flag.

| `ARTEX_LLM_MODEL` | In / Out | Tools | Verdict |
|---|---|---|---|
| `zai-org/GLM-5.3-Flash` | 0.15 / 0.5 | ✓ | **Use this.** It's the cheapest model in the list, it's flagged for tools, and in the renako replay test it made correct tool calls on a long conversation where DeepSeek returned `{}`. It isn't the strongest reasoner, so a hard chain may need a step up. |
| `deepseek-ai/DeepSeek-V4.1-Flash` | 0.3 / 1.2 | – | **Currently set.** Worked "sort of ok" in Cairn. Featherless doesn't flag it for tools. Its DeepSeek-V4 tool parser produced empty `{}` arguments in long contexts on V4-Flash (renako `docs/models/README.md`), and V4.1 likely goes through the same parser. It costs 2× GLM-Flash on input and 2.4× on output. |
| `deepseek-ai/DeepSeek-V4.1-Flash-1017` | 0.225 / 0.9 | – | Same model class (`deepseek4-763b`), but a newer snapshot and **25% cheaper** than the id above. If you stay on DeepSeek, use this id. It has the same tool-parser risk. |
| `zai-org/GLM-5.3` | 1.4 / 4.4 | ✓ | Step up: full GLM, a strong agent. Set it as the **planner** model in System → Agents and keep workers on GLM-Flash. Too expensive for every worker. |
| `Qwen/Qwen3.8-Flash-Next` | 0.15 / 0.5 | ✓ | Alternative at GLM-Flash's price. Untested here. Use it as a second rotation profile, so workers alternate between two vendors. |
| `Qwen/Qwen3.8-27B` | 0.4 / 3 | ✓ | Only 2 units, so it still fits when the quota is full. A weak, pricey output fallback. |
| `moonshotai/Kimi-K3` | 3 / 15 | ✓ | Strong, but about 30× GLM-Flash on output. Only for one-off comparisons. `Kimi-K3.1-Pro` (2 / 10) isn't flagged for tools. |

`deepseek-ai/DeepSeek-V4-Flash` and `DeepSeek-V4-Pro` no longer appear in the live catalog.

### Not recommended: uncensored / abliterated finetunes

These would reduce refusals on offensive tasks, but on Featherless they're served with **32K context**, which is too small for ARTEX's loop. They're also weaker at tools and **easier to steer with instructions hidden in input**, which is exactly the threat when an agent reads target responses. If a mainstream model refuses, first narrow the scope or goal wording in the task. ARTEX's README also mentions offensive-security model gateways (e.g. NotHoly) as an OpenAI-compatible profile.

## Suggested setup

1. Env default: `ARTEX_LLM_MODEL=zai-org/GLM-5.3-Flash`.
2. Optional: in the UI, add a `zai-org/GLM-5.3` profile for the planner, plus a `Qwen/Qwen3.8-Flash-Next` profile for worker rotation and failover.
3. If tasks stall with workers repeating tool calls that do nothing, check the transcript in `data/` for `{}` arguments. That's the parser problem: switch models instead of retrying.

Re-check prices and availability before relying on this table:

```sh
curl -s https://api.featherless.ai/v1/models | jq '.data[] | select(.id|test("GLM-5|DeepSeek-V4|Qwen3.8|Kimi-K3")) | {id, pricing: .pricing|{input,output}, features}'
```

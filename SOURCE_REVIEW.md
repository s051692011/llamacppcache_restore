# Source inspection ledger and integration changes

Baseline: user-uploaded `llama.cpp-master.zip` (SHA-256 `9ec92f8fe3f938dd672a2524dca6d610f0b78d7a094eeaa8d3053b5ff28b9fa9`). Git commit cannot be independently established from this archive. All upstream paths below are relative to `llama.cpp/` and refer to this exact snapshot, not the moving master branch.

## VERIFIED FACTS / UPSTREAM → LOCAL mapping

| Upstream source / lines | Inspected behavior | Local integration |
|---|---|---|
| `CMakeLists.txt:129–147`, `tools/server/CMakeLists.txt`, `tools/server/main.cpp:1–5` | CMake targets; executable calls `llama_server`; optional UI provisioning | `build_cpu.bat` configures the bundled source and builds llama-server. No upstream modification. |
| `tools/server/server.cpp:186,219–220` | Chat and slot HTTP route registration | `Client.call()` sends requests to these routes. |
| `tools/server/server-context.cpp:6015–6032` | JSON chat body → `oaicompat_chat_params_parse` → `handle_completions_impl` with `TASK_RESPONSE_TYPE_OAI_CHAT` | `Session.run()` submits conversation, tool definitions and stage length; saves response, tool calls and messages before execution. |
| `tools/server/README.md:604–606,1479,1541` and `docs/function-calling.md` | Slot ID/cache reuse and OpenAI-style tools with Jinja | `start_server.bat` uses `--jinja`, single slot; Python supplies `id_slot`, `cache_prompt`, `tools`. |
| `common/arg.cpp:3683–3693` | `--slot-save-path` directory validation and trailing separator | `start_server.bat` creates the cache folder before launching. |
| `tools/server/server-context.cpp:5856–5882,6671–6742` | Slot actions dispatch; filename checked; path constructed; queued tasks | `Session.cache()` calls `save` and `restore` with unique stage filenames. |
| `tools/server/server-context.cpp:3208–3268` | Defer if slot busy; serialize prompt tokens; `llama_state_seq_save_file`; append context checkpoint/draft state; return token and byte counts | Save after a completed stage, not while the slot is processing; no reimplementation of native serialization. |
| `tools/server/server-context.cpp:3270–3342` | Defer if busy; load file header/payload; deserialize and validate token list; restore appended checkpoints/draft; return counts | Attempt restore on `resume`, with application-level messages retained even when native restore fails. |
| `src/llama-context.cpp:5082–5104,4009–4081,4129–4144` | Synchronize; sequence file magic/version/token array, memory state save/read; native file I/O | Delegate native disk state to upstream. Python never parses or modifies its binary format. |
| `tools/server/server-task.cpp:1687–1698`, `tools/server/server-common.cpp:149–151` | Saved/restored byte/token counts; `cache_n` and `prompt_n` | `live_cache_test.py` asserts disk size, restored token count, cold vs restored prompt evaluation. |
| `tools/server/tests/unit/test_slot_save.py:20–79,422–467` | Existing cross-slot and restart cache tests | Reference for live test approach. The upstream test suite itself was not executed. |
| `tools/rpc/README.md` | `GGML_RPC=ON`, remote `ggml-rpc-server`, coordinator `--rpc` | Python talks to coordinator HTTP interface; no changes to RPC transport. |

## Added files (all outside upstream)
- `cachebackup.py` — standard-library HTTP client, atomic JSON/file writes, Workspace CRUD + recovery, Session stage/pending tool journal and command-line entry point.
- `build_cpu.bat` — CMake configure/build for CPU, no optional UI asset fetch.
- `start_server.bat` — launch bundled build or user-supplied official binary, GGUF path, one slot, disk cache directory, localhost, Jinja; RAM prompt cache disabled for test isolation.
- `live_cache_test.py` — native cache test with a natural-language prompt and measured counts. `native_fixture_test.py` — native cache restart test with upstream-generated random-weight GGUF, actually executed.
- `tests/test_cachebackup.py`, `tests/test_http.py` — executable Python tests.
- `README.md`, `SOURCE_REVIEW.md`, `UPSTREAM_INTEGRITY.txt`, `TEST_RESULTS.txt`, `BUILD_STATUS.txt`, `evidence/` — deployment and verification records.

Upstream file changes: **none**. Upstream-to-local integration is HTTP API + command-line launch flags. Python is a new caller, not a port of DéjàVu or a change to llama.cpp C++.

## UNKNOWNS / NOT TESTED
- Trained instruction model tool selection, Windows build/runtime, and real RPC cluster failure/recovery not proven in the delivery environment. Native cache reuse and server restart are proven with the upstream-generated random-weight GGUF fixture. See test results for actual test scope.
- The provided source archive has no Git history. Do not claim an exact upstream commit or replace it with a newer snapshot without deliberate review.

## INFERENCES / design decisions
- A completed chat request is one checkpoint stage. Limit generation by max_tokens; retain prior messages/results and ask the model to continue if the output was length-limited. Unreturned output in a failed stage is not recoverable through this manager.
- Workspace and backup are separate so CRUD cannot erase the backup through the provided tools. OS access permissions still apply; arbitrary script execution is not implemented (only script generation/backup via file tools).
- Single session/slot at a time; manual `resume` after the coordinator becomes available. No additional UI, no change to the distributed runtime or underlying update scheme.

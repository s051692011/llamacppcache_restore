# llamacpp_cachebackup v0.0.1 — 完整原始碼整合包

## 交付狀態
本 ZIP 內 `llama.cpp/` 完整保留使用者上傳的 `llama.cpp-master.zip` 工作樹，未修改任何上游檔案；另外包含新增 Python 管理層、測試與 Windows 啟動腳本。原始 ZIP 未含 Git 歷史，不能取得確切 commit SHA；以 ZIP SHA-256 與逐檔比對辨識基線。未內含已編譯執行檔或 GGUF 權重（測試使用上游生成的隨機權重 fixture，可按第 3 節 B1 重建）。見 `SOURCE_REVIEW.md`、`UPSTREAM_INTEGRITY.txt`、`TEST_RESULTS.txt`、`BUILD_STATUS.txt`。

## 1. 安裝與編譯（Windows x64）
1. 安裝 Python 3.11 或更新版本、CMake、Visual Studio 2022 Build Tools 的 Desktop development with C++ 及 Windows SDK。Python 新增層僅使用標準函式庫，不需 pip。
2. 解壓本 ZIP，開啟 VS 2022 x64 Native Tools Command Prompt，cd 到專案根目錄。原始碼已包含，不需 Git clone。
3. 執行 `build_cpu.bat`。本版以 CPU 建立測試基準，關閉可選 UI 資產下載、UI 建置及非必要 targets；上游原始碼完整保留。編譯成功後應有 `llama.cpp\build\bin\Release\llama-server.exe`（或單組態 `bin\llama-server.exe`）及相關 DLL。不要只複製 exe 遺漏 DLL。
4. 若使用 CUDA，請依同版 `llama.cpp/docs/build.md` 安裝 CUDA Toolkit，將編譯命令 `-DGGML_CUDA=OFF` 改為 `-DGGML_CUDA=ON` 並使用新的 build 目錄，避免混用快取；若要使用 RPC 請依第 3 節 F。Windows 編譯尚未在交付環境測試。

## 2. 下載模型、載入與啟動
以下命令在專案根目錄的 CMD 執行，會下載大型 GGUF，由使用者在自己的機器執行。Qwen 1.5B Q4_K_M 約 1.12 GB（Hugging Face 官方檔案列表），由使用者自行下載；工具使用品質須實測。

```bat
mkdir models
curl.exe -L --fail --retry 3 "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf" -o models\qwen2.5-1.5b-instruct-q4_k_m.gguf
start_server.bat models\qwen2.5-1.5b-instruct-q4_k_m.gguf
```
另開 CMD 到同一目錄：
```bat
curl.exe http://127.0.0.1:8080/health
python cachebackup.py --session demo --stage-tokens 512 run "Create demo.py containing print('hello'). Read it, update it to print('hello world'), copy it to demo_copy.py, delete demo_copy.py, and report the result. Use the provided tools."
```
使用者指定自己的工作目錄：在 run 或 resume 之前加入 `--workspace "D:\LLM_Workspace" --backup "D:\LLM_Backup"`；兩者必須獨立且不能互相包含。若更改 backup 路徑，server 也要以 `start_server.bat models\qwen2.5-1.5b-instruct-q4_k_m.gguf "D:\LLM_Backup"` 啟動，兩者須一致。`--cache-ram 0` 用來隔離 RAM prompt cache，便於研究磁碟 Slot Cache 的效果。同一 session 使用相同 workspace、backup、模型及 URL。此原型只允許一個管理程序獨占 slot 0；不要同時使用官方 WebUI 發送其他請求。

## 3. 原始需求測試（本機真實模型）
### A. Python 層自動測試（不需模型）
`python -m unittest discover -s tests -v`。TEST_RESULTS.txt 是交付環境的實際輸出；Fake 及本機 HTTP mock 回覆不是 llama.cpp 推理證據。
### B. 真實 KV Cache 測試
在 server 空閒、沒有其他 session 時執行 `python live_cache_test.py`（若自訂備份目錄，加入 `--cache-dir "D:\LLM_Backup\cache"`）。它呼叫 /completion、slot save/erase/restore、再 /completion，將實際回覆寫入 LIVE_CACHE_RESULT.json。測試比較冷啟動與還原後的 prompt_n、cache_n，以及 n_saved/n_restored、磁碟檔案大小與 n_written/n_read，缺少有效證據即失敗。此腳本會清除 slot 0，所以不可與使用中的 session 混用。
### B1. 已實測的原生 Cache 重啟實驗（不需下載模型）
本環境已用上游 `tests/test-llama-archs.cpp` 生成小型隨機權重 GGUF，實際啟動編譯後的 Linux llama-server，保存 Cache、停止程序、確認斷線、重啟、還原並比較 Token 評估量。原始 JSON 和兩次 Server log 位於 `evidence/`。這不是已訓練模型的工具呼叫測試。

在 Windows x64 Native Tools CMD 可依下列步驟重做（Windows 這組命令未實測）：
```bat
cmake -S llama.cpp -B llama.cpp/build -DLLAMA_BUILD_TESTS=ON
cmake --build llama.cpp/build --config Release --target test-llama-archs --parallel
mkdir test_fixture
llama.cpp\build\bin\Release\test-llama-archs.exe -a "^llama$" -s 1 -o test_fixture
python native_fixture_test.py --server llama.cpp\build\bin\Release\llama-server.exe --model test_fixture\llama-dense.gguf
```
如果使用單組態生成器，執行檔可能在 `bin` 而非 `bin\Release`。測試程式自行啟停 server，使用獨立臨時 Cache 與本機 port，不會清除你的正式 Session。

### C. 真實模型 CRUD 與 Script 備份
執行第 2 節的 demo 指令。檢查 workspace/demo.py 內容為 print('hello world')（以模型實際產生內容為準）、demo_copy.py 已刪除；backup/versions/ 各階段應有前後檔案、backup/sessions/demo/responses/ 應有真實 server 回應與 tool_calls、state.json 應有 tool role 結果，並檢查 done 是否 true。模型若沒有呼叫工具或未完成上述動作，則此項未通過。
### D. 真實 server 中斷復原
1. 用新的 session：`python cachebackup.py --session outage --max-stages 1 run "Use the write tool to create progress.py with print('stage 1'). Then read it, change it to print('stage 2'), and finally explain what you did. Do not repeat completed steps."`
2. 確認 backup/sessions/outage/state.json 的 stage=1、done=false，workspace/progress.py 存在，並保存 state.json 供對照。若模型未完成第一個 tool call 或已結束，換新 session 重試或使用更有工具能力的模型；這不算通過。
3. 在 server 視窗按 Ctrl+C，執行 `python cachebackup.py --session outage resume`；應以 exit code 2 暫停，state.json 仍保留先前內容且 events 有 inference_error。
4. 以原本模型及相同 slot-save-path 重新執行 start_server.bat，確認 /health，再 `python cachebackup.py --session outage resume`。
5. 檢查 state.json 原有 messages、tool results 均存在且 stage 增加、responses 追加，確認未重複先前已完成的工具呼叫。檢查 cache_restore 的 n_restored，以及後續原始回覆是否報告 cache reuse；若沒有，僅證明應用層復原，不算 KV Cache 復原通過。
### E. 檔案遺失與寫入失敗
在第一個 write 完成但 session 未結束時，刪除測試 workspace 中 progress.py；保留 backup。可另開一個新 session 要求模型讀取 read_backup（version=saved）並用 recover 還原 progress.py，核對內容。對 write 權限失敗，請在獨立測試資料夾設定 Windows ACL（勿修改系統目錄）；備份區需仍可寫入。模型的 write 應得到錯誤，backup/intended 與 latest_intended 應保存擬寫內容；修復 ACL 後讓模型使用 read_backup（version=intended）與 write 重試。若模型未執行這些操作，測試未通過。
### F. RPC 叢集
依同一上游版本的 `llama.cpp/tools/rpc/README.md` 配置 RPC：主機及遠端節點編譯加入 `-DGGML_RPC=ON`，遠端執行 `ggml-rpc-server`，主機 llama-server 增加 `--rpc <節點IP>:50052`，同時保留 `--slot-save-path`、`--parallel 1` 與 `--cache-ram 0`。RPC 僅應於受信任的隔離網路運行。以 D 的流程替換為實際 RPC 通訊中斷，記錄 server 錯誤及復原結果；RPC 恢復方式由本地 server 管理，Python resume 不會自行重啟 RPC 節點。此環境未測試 RPC。

## 4. 新增與串接
- cachebackup.py: Client 透過 HTTP 呼叫 /v1/chat/completions 與 /slots/0?action=save、restore；Session 管理分階段回應、工具呼叫、持久化、復原；Workspace 實作 CRUD、檔案備份、待寫入內容備份、讀取備份及還原。
- build_cpu.bat / start_server.bat：編譯、啟動已內附的原版 llama.cpp；沒有修改原版 API 或 C++ 檔案。
- tests/：Python 行為測試及 mock HTTP 斷線/重連測試。
- live_cache_test.py：真實指令模型的文字 Prompt Cache 驗證腳本，未在本環境執行；native_fixture_test.py：已實測的原生重啟 Cache 驗證腳本。
- SOURCE_REVIEW.md / UPSTREAM_INTEGRITY.txt / TEST_RESULTS.txt / BUILD_STATUS.txt：原始碼串接證據、完整性檢查及實際測試紀錄。

資料流：使用者 task -> Session -> llama-server chat completion -> 保存 raw response/state -> slot save -> 執行工具 -> 保存工具結果與檔案 -> 下一階段。中斷後手動 resume，使用已保存的 messages（含工具結果）再次呼叫模型並嘗試 slot restore。

### 主要資料夾
- workspace/：模型透過 Python 工具自動 CRUD，不需逐次確認；權限仍受 Windows 帳號 ACL 管理，不能繞過 OS ACL。工具限定一般檔案、資料夾；不執行任意 Script 或 shell 指令。Script 可以寫入與備份。
- backup/cache/：由 llama-server 自身寫入 Slot Cache 與可能的附屬檔案。
- backup/sessions/<id>/state.json：最近狀態、完整已保存 messages、pending 工具及事件。
- backup/sessions/<id>/responses/：每階段原始 server 回覆。
- backup/sessions/<id>/checkpoints/：已完成階段狀態快照。
- backup/versions/、latest_files/、intended/、latest_intended/：檔案版本及待寫入內容。

## 5. 限制及來源
- 非串流，以每次完成的 chat completion 為備份階段；中斷於未完成階段時，該階段未回傳內容無法保存。對話續接不是底層運算完整還原。
- 僅保存實際回傳的模型資料；使用者提供的任務不要求逐 Token 相同。
- 備份需位於可用且有足夠容量的磁碟。恢復工具由模型決定是否呼叫。未完成的工具操作不盲目自動重放。
- CLI 方式為本版選擇；無自建 Web UI。官方 UI 未串接本 Python 管理層。
- Python 層已在 Linux 環境測試；完整上游合包已核對；Linux configure、完整編譯、使用上游生成的隨機權重 GGUF 之原生 Cache 重啟實驗均已實測。Windows、已訓練指令模型的 Tool Calling、實際 RPC 尚未測試。結果見 BUILD_STATUS.txt。
- 上游 API：https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md
- 上游工具呼叫：https://github.com/ggml-org/llama.cpp/blob/master/docs/function-calling.md
- 上游 Slot 測試：https://github.com/ggml-org/llama.cpp/blob/master/tools/server/tests/unit/test_slot_save.py
- 編譯：https://github.com/ggml-org/llama.cpp/blob/master/docs/build.md
- 模型：https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF
- 研究參考：DéjàVu https://proceedings.mlr.press/v235/strati24a.html （概念參考，未移植其程式碼）

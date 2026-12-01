---
name: pygreenbuild-workflow
description: 維護 pygreenbuild 的 Python 函數、R 介面、使用文件與 pytest 測試，或依專案規範撰寫 Git commit 和執行已授權的 GitHub 推送時使用。
---

# pygreenbuild 開發流程

## Codex 與 Claude Code 協同修改

- 兩個助理共用同一份開發規範。開始前檢查 `git status --short` 與目標檔案的差異，辨識使用者和另一個助理留下的變更。
- 同一任務有兩個助理參與時，先約定各自負責的檔案或工作範圍。同一檔案採依序交接，交接前確認最新 diff，避免覆蓋對方的修改。
- 交接時列出助理名稱、修改的檔案、已執行的檢查與結果，以及待處理事項。只有實際參與實作或審查的助理才列入協作紀錄。

## 實作與驗證

- 說明會影響實作的假設。遇到會改變需求或驗收結果的歧義時，向使用者確認。
- 優先採用符合現有架構的最小改動。保留周邊程式碼與既有格式，清掉本次修改造成的未使用項目。
- 將目標寫成可驗證的結果。修正錯誤時重現問題並驗證修正，重構時比對修改前後的行為。

### Python 函數

新增、修改或重構 `src/` 中的 Python 函數時，同步處理下列項目。

1. 更新參數與回傳值的型別標註及 docstring。識別字與 API 名稱使用英文，註解與 docstring 原則上使用台灣繁體中文，並遵循既有模組的語言慣例。
2. 更新 `docs/` 的對應說明，包含用途、參數與回傳值的型別、單位及意義、可執行的 Python 範例、例外與發生條件，以及資料前提和使用限制。無單位時標明「不適用」。
3. 在 `tests/test_*.py` 新增或更新 pytest 單元測試，涵蓋正常情況與重要錯誤。保留既有測試的驗證強度。
4. 同步更新 `scripts/python_functions.R` 中受影響的 R 呼叫介面，讓對外提供的函數可由 R 呼叫。
5. 執行相關測試並回報結果。若環境無法執行測試，交代原因與尚未驗證的範圍。

結束前清除專案中的 `__pycache__`、`.pytest_cache` 與 `*.pyc`。先確認解析後的路徑位於專案內，並略過虛擬環境、套件快取與其他助理正在使用的項目。

## Git commit 與 GitHub 推送

- Commit 格式為 `<type>(<scope>): <English summary>`。摘要使用 ASCII 英文描述實際變更，跨類型時採用主要目的。
- 可用類型為 `feat`、`fix`、`docs`、`test`、`refactor`、`perf`、`chore`、`build`、`ci`、`style`、`revert`。新增功能用 `feat`。常用範圍為 `chiller`、`weather`、`wrf`、`building`、`docs`、`ci`。
- 推送前確認目的分支與 `git remote -v`。此專案在 Windows 上可使用 `github.com-icdilucy` SSH 別名與 Windows OpenSSH。用 `ssh-add -l` 確認 ssh-agent 已載入對應金鑰。金鑰需解鎖時，由使用者在本機互動輸入。
- 已授權推送目前分支時，可執行 `git -c core.sshCommand="C:/Windows/System32/OpenSSH/ssh.exe" push origin HEAD`，再以 `git status -sb` 核對遠端追蹤分支。強制推送 `main` 需使用者明確要求。
- 憑證與私鑰密碼留在本機認證機制。清理本次建立的暫存認證檔和本次設定的 SSH 環境變數。

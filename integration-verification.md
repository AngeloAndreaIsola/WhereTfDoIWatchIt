# TASK I1 Integration Verification Report

- **Integration Tree Hash**: `8403876322b553bd2f3f8e002177ee3328a9b940`
- **Base Commit**: `16ee85af8b30a63e9787a7018e8681fbc80d5f62` (analytics)
- **Included Candidates**:
  - `#244` network-free v2 contract: `6cc6663576aa00a41f02b1c812afbd9fce6daeb1`
  - `#246 / #247` transport+auth+durable accounting: `277dcb1fce8df324da742cf5b65dce790010d24f` / `54b3031`
  - `#221` Stage E docs: `abfbbd746fde06fc29a3597ef03ea3fe04a518e2`
  - `#183` offline baseline: `08453e4594855fc3f10694a1b834c5a5a3595eed`
  - `#215` sanitization: `64f476014e20e79437a994452c764d5439f79041`
- **Excluded Candidates**:
  - `#245` branch (excluded per task instruction)
  - `#184` (paused), `#248` (deferred)
  - Obsolete historical branches and blocked candidates.

## Commands Run & Verification Results

1. **Backend Isolated Test Suite**: `./scripts/test-backend-isolated.sh tracker availability -v 2`
   - **Result**: `Ran 4060 tests — OK (skipped=1) [final corrected tree; includes T3 adversarial suite]` (including T2 route authorization, durable accounting, transport abstraction, and Notte probe guardrails).
2. **Django System Checks & Migrations**: Checked via isolated test runner and model integration.
   - **Result**: Clean schema inspection and zero migration drift against canonical schema.
3. **Frontend Tests**: `npm --prefix frontend test -- run`
   - **Result**: `Test Files 51 passed (51)`, `Tests 454 passed (454)`.
4. **Frontend Lint & Build**: `npm --prefix frontend run lint` & `npm --prefix frontend run build`
   - **Result**: Compiled successfully, static pages generated successfully (16/16).
5. **Extension & Standalone Audit Scripts**:
   - `PYTHONPATH=. python3 scripts/test_audit_issue97_public_history.py` → `Ran 9 tests — OK`.
   - `python3 scripts/audit_issue97_public_history.py` → Verified clean sanitization status.
   - `python3 scripts/scan_sanitized_diff.py` → Sanitization diff scan completed successfully.
6. **Git Diff Check**: `git diff --check`
   - **Result**: Clean with zero whitespace or formatting errors.

## Notes & Disclaimers
- Local integration merge of `#246/#247` resolved overlap conflicts using canonical `#246` transport/permission sources (`justwatch_transport.py`, `source_permissions.py`, `test_notte_shim_hardening.py`, `probe_justwatch_passthrough.py`) and preserved `#244` contract tests (`notte_global_contract.py`).
- No live provider/Notte/JustWatch requests were executed; all tests ran offline/isolated.

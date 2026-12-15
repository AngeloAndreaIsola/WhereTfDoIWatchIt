# Notte Architecture & Intermediary Dossier (HOLD_ARCHITECTURE_OWNER_DECISION)

This architectural dossier records the exact design state, file references, request lifecycles, and trade-offs across pull requests **#243, #244, #245, and #246** for Notte brokered egress and v2 extraction contracts.

---

## 1. Executive Summary & Status
- **Current Branch / State**: `HOLD_ARCHITECTURE_OWNER_DECISION`
- **Scope**: Comparative investigation of direct JustWatch transport vs. Notte intermediary brokered transport (`notte==1.10.20`), permission schemas, receipt provisioning commands, runtime configuration, and migration implications.
- **Strict Constraints**: 
  - Strict production permissions; open mode local/development-only; development opt-in.
  - JustWatch only; Netherlands (`NL`) only; search and seasons only; existing bounded request accounting.
  - Runtime authorization, observed transport evidence, request accounting, execution authority, and independent availability verification are strictly separated.

---

## 2. PR Overview & Feature Matrix

| PR | Title / Focus | Head Commit | Key Files Modified / Added | Core Responsibility |
|---|---|---|---|---|
| **#243** | Stage D Notte brokered egress and v2 global extraction contract | `cc86b48` | `backend/availability/services/notte_global_contract.py`, `backend/availability/services/source_permissions.py` | Introduces the v2 global extraction contract (`notte_global_contract.py`) and initial Notte brokered transport stubs. |
| **#244** | PR A: network-free v2 extraction contract | `1b5fad0` | `backend/availability/services/notte_global_contract.py`, `backend/availability/services/tests/test_notte_global_contract.py` | Hardens network-free v2 extraction with full-variant deduplication and unsupported market handling. |
| **#245** | PR B: Notte source, validator, permission command, and scoped receipt | `b9e08c8` | `backend/availability/management/commands/grant_notte_stage_d_permission.py`, `backend/availability/models.py`, `backend/availability/services/source_permissions.py`, migrations (`0021_seed_notte_intermediary_source.py`) | Adds management commands (`grant_notte_stage_d_permission`), scoped receipts (`attestation` vs `authorization`), database seeding migration, and reversal safety. |
| **#246** | Review open-mode JustWatch through pinned Notte egress (#97) | `4b12d8e` | `backend/availability/sources/justwatch_transport.py`, `backend/availability/management/commands/probe_justwatch_passthrough.py`, `docs/operations/phase17-notte-local-development.md` | Implements runtime `EGRESS_MODE=notte` fallback, pinned passthrough function IDs/versions, strict date parsing, and diagnostics probes. |

---

## 3. Function Identities, Versions, and Exact References

### A. Notte Function Pinned Identifiers (`justwatch_transport.py`)
- **Passthrough / Graphql Function ID**: `59ef1742-05e1-432d-94d3-cb459f3e0984` *(Reference: `backend/availability/sources/justwatch_transport.py`)*
- **Passthrough Function Version**: `v1.2.0` *(Reference: `backend/availability/sources/justwatch_transport.py`)*
- **Legacy / Country Offers Function ID (Pre-Stage D)**: `fe1b97b6-4d60-4371-ab9c-5a52f4f2d973` *(Reference: `backend/availability/sources/justwatch_transport.py`)*
- **Transport Endpoint**: `https://api.notte.cc/scrape` *(Reference: `backend/availability/services/source_permissions.py`)*
- **Destination Endpoint**: `https://apis.justwatch.com/graphql` *(Reference: `backend/availability/services/source_permissions.py`)*

---

## 4. Request Lifecycles: Direct vs. Brokered

### Direct JustWatch Transport (Default / Production)
1. Client/View invokes availability lookup for title/market.
2. `JustWatchTransport` constructs standard GraphQL payload with pinned search query document hash (`manifest_digest`).
3. HTTP POST directly to `https://apis.justwatch.com/graphql` via standard `requests` session.
4. Response parsed, cached in PostgreSQL (`Availability` table).

### Notte Brokered Egress (`EGRESS_MODE=notte` / `justwatch_transport.py`)
1. When `EGRESS_MODE == "notte"`, `post_once()` dispatches through `_post_once_notte()`.
2. Encapsulates the target URL (`https://apis.justwatch.com/graphql`), query, and variables into Notte browser execution wrapper.
3. Invokes Notte API (`https://api.notte.cc/scrape`) using pinned function ID/version (`59ef1742-...`).
4. Validates returned `{status, body}` payload.
5. Observed body treated as raw GraphQL response and processed identically to direct egress.

---

## 5. Permission, Receipt Schemas, and Validators

### Permission Check Structure (`source_permissions.py`)
- **Intermediary Seam**: Callers pass `slug="justwatch"` together with `intermediary="notte"`. 
- **Role separation**: JustWatch owns offer provenance; Notte is strictly transport evidence.
- **Receipt Schema**:
  - `status`: `"authorized"`
  - `authorization`: Verified timestamp & signature
  - `evidence`: Observed Notte run metadata (`probe_run_id`, `probe_function_id`, `probe_function_version`, `probe_tmdb_id`)
  - `countries`: `["NL"]`
  - `operations`: `["search"]`

### Validators and Provisioning (`grant_notte_stage_d_permission.py`)
- Command: `python manage.py grant_notte_stage_d_permission`
- Gates: `--dry-run` performs zero network and zero writes. `--probe` explicitly queries Notte API. `--no-probe` requires `--probe-run-id` or existing receipt.

---

## 6. Durable Request Accounting & Runtime Configuration
- **Request Accounting**: Empirical delta-based accounting rather than remote quota endpoint scraping.
- **Environment Variables**:
  - `EGRESS_MODE`: `"direct"` (default) vs `"notte"` (opt-in local development/diagnostics).
  - `NOTTE_API_KEY`: Required when executing Notte probes.
  - `NOTTE_GQL_FUNCTION_ID` / `_VERSION`: Overrides for pinned function identifiers.

---

## 7. Migration Implications & Reversals
- **Migration**: `backend/availability/migrations/0021_seed_notte_intermediary_source.py` seeds initial Notte intermediary `Source` record.
- **Reversal Safety**: Migration reversal deletes *only* rows created by the forward migration; pre-existing `Source(slug="notte")` records are preserved intact.

---

## 8. Diagnostic Tools & Test Coverage
- **Management Command**: `python manage.py probe_justwatch_passthrough`
- **Test Suites**:
  - `backend/availability/tests/test_notte_global_contract.py`
  - `backend/availability/tests/test_grant_notte_stage_d_permission.py`
  - `backend/availability/tests/test_notte_intermediary_permission.py`
  - `backend/availability/tests/test_notte_shim_hardening.py`
  - `backend/availability/tests/test_justwatch_reviewed_transport.py`

---

## 9. Conflicting Design Trade-offs & Unresolved Decisions
1. **Brokered Transport vs. Direct Egress**:
   - *Trade-off*: Direct egress relies on standard HTTPS requests, risking IP throttling or Cloudflare challenges on JustWatch. Notte brokered egress routes through real browser sessions (`notte.cc`) but introduces external SaaS dependency and API key management.
2. **Open Mode Confinement**:
   - *Trade-off*: Permitting `EGRESS_MODE=notte` simplifies local debugging but requires strict validation guards to prevent accidental leakage into production clusters.
3. **Receipt Provisioning Rigidity**:
   - *Trade-off*: Requiring explicit run-id verification ensures auditability but adds friction to automated pipeline bootstrapping.

*Final State Record*: `HOLD_ARCHITECTURE_OWNER_DECISION`

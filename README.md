# MXWIN Media (`agmxwinmedia`)

Sistem operasional **Multimedia Growth** otomatis berbasis agen AI dengan engine animasi 2D *reusable* tanpa Blender, tata kelola *non-bypassable hooks*, penyimpanan 3-tier (*Git + Scratch LRU + Google Drive Vault*), dan verifikasi kualitas anti-slop untuk pasar Amerika Serikat.

## Struktur Utama

- `AGENTS.md` — Konstitusi operasional, roster 9 agen, aturan eskalasi, dan matriks persetujuan pemilik.
- `.agents/skills/` — 7 SOP skill modular untuk seluruh tahap produksi.
- `.agents/hooks/` — 6 hook kode/shell non-bypassable (`budget_guard`, `provenance_ip_guard`, `qc_signature_guard`, `approval_gate`, `verify_before_prune`, `anti_mutation_guard`).
- `engine/schemas/` — Kontrak skema Pydantic v2 ketat untuk seluruh artefak pipeline.
- `pipelines/` — `state_machine.py` (SQLite DAG + *bounded retries* + *cost ledger*) dan `drive_sync.py` (Google Drive Vault + *LRU cache* + *verify-before-prune*).
- `brands/_template/` — Paket referensi brand siap pakai (`style_pack`, `narrative_pack`, `eeat_policy`, `character_bible`, `vault_manifest`).
- `tests/` — Suite pengujian *adversarial* untuk memverifikasi seluruh hook, state machine, dan skema.

## Menjalankan Uji Verifikasi

```bash
pytest -v
```

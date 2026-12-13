---
name: drive-vault-sync
description: Manajemen storage 3-tier — pull aset reusable dari Google Drive 01_Brand_Vault ke cache LRU lokal, push arsip publikasi ke 02_Published, dan verifikasi SHA-256 sebelum hapus scratch.
---

# Skill: Google Drive Vault & Verify-Before-Prune (`drive-vault-sync`)

## Tujuan
Menjaga storage lokal Mac mini dan container Cloud selalu ramping serta bebas overload tanpa risiko kehilangan aset *reusable* atau arsip episode yang telah terbit.

## Prosedur Eksekusi
1. **Pull Aset Reusable (`01_Brand_Vault`):**
   - Baca `brands/<brand_id>/vault_manifest.json`.
   - Unduh file dari Google Drive hanya jika belum ada di `MXWIN_LRU_CACHE_DIR` atau SHA-256 lokal tidak cocok.
   - Jalankan eviksi LRU otomatis jika ukuran cache melampaui `MXWIN_LRU_CACHE_MAX_GB`.
2. **Push Arsip Terpublikasi (`02_Published`):**
   - Unggah `master_9x16.mp4`, `master_16x9.mp4`, `thumbnails/`, `captions/`, `animatic_approved.mp4`, `qc_report.json`, `provenance.json`, `cost_summary.json`, dan `post_receipts.json` ke `/MXWIN_Media/02_Published/<brand_id>/<YYYY-MM>/<episode_id>/`.
3. **Verifikasi Sebelum Hapus (`verify_before_prune.py`):**
   - Ambil SHA-256/checksum remote dari Google Drive untuk setiap berkas yang diunggah.
   - Catat `drive_file_id` + `remote_sha256` ke `drive_archive_receipt.json` dan `pipeline_state.db`.
   - Hanya jalankan penghapusan scratch lokal/cloud setelah `verify_before_prune.py` mengembalikan exit code `0`.

## Larangan
- Dilarang merender atau menyimpan SQLite database di dalam folder sinkronisasi Google Drive Desktop.
- Dilarang menghapus file master/scratch sebelum verifikasi hash remote lulus.

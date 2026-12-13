---
name: engine-render
description: Eksekusi stateless 2D animation compiler (Skia/Cairo/Canvas -> FFmpeg pipe) secara deterministik di Mac mini maupun Cloud container untuk output 9:16 dan 16:9.
---

# Skill: Stateless 2D Engine Render (`engine-render`)

## Tujuan
Merender `storyboard.json` + `audio_visemes.json` menjadi master 24fps **9:16 (`1080x1920`)** dan **16:9 (`1920x1080`)** secara deterministik, cepat, tanpa tumpukan PNG di disk, dan identik di Mac mini maupun Cloud container.

## Prosedur Eksekusi
1. **Pra-Render Gate:** Jalankan `budget_guard.py` untuk memastikan biaya episode masih di bawah `max_episode_usd`.
2. **Pull Aset via LRU Cache:** Panggil `pipelines/drive_sync.py` untuk memastikan seluruh aset pada `vault_manifest.json` tersedia di cache lokal (tidak pernah menulis atau merender di dalam folder sinkronisasi Drive Desktop).
3. **Render Deterministik + FFmpeg Pipe:**
   - Validasi `storyboard.json` dan `style_pack.json` memakai Pydantic schema.
   - Render 24fps dengan menerapkan *variable-width stroke*, shader *line boil* deterministik (seeded per episode/frame), *cel shadow*, *smear frames*, dan kamera ganda (9:16 + 16:9).
   - Alirkan frame raw RGBA langsung ke `ffmpeg` via `stdin` (dilarang menulis ribuan PNG ke disk).
   - Terapkan normalisasi audio EBU R128 (`-14 LUFS`, *true peak* `<= -1 dBTP`), subtitle ASS/SRT ber-*safe-zone*, dan ekstraksi *contact sheet* + thumbnail.
4. **Provenance & Cost Logging:** Bangun `provenance.json` (SHA-256 semua input, `license_id` audio/musik/SFX/font, hash biner MP4 final) dan catat biaya komputasi/API ke `ledger/cost_ledger.jsonl`.
5. **Patch Shot-Level:** Jika QC menolak `shot_id` tertentu, render ulang **hanya shot yang gagal** lalu sambung ulang (*reassemble*) dalam hitungan detik (maks 2× retry).

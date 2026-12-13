---
name: dual-layer-qc
description: Inspeksi wajib 2 lapis (Deterministik CV/Audio/Safe-Zone/Originality + VLM Contact Sheet Rubric) dan penerbitan tanda tangan kriptografis qc_pass.sig.
---

# Skill: Dual-Layer Mandatory QC & Compliance (`dual-layer-qc`)

## Tujuan
Menjamin nol konten *slop*, nol pelanggaran *safe-zone* atau audio, nol pelanggaran hak cipta/kebijakan orisinalitas, dan menerbitkan `qc_pass.sig` terikat SHA-256 biner MP4.

## Prosedur Eksekusi
1. **Lapis 1 — Pemeriksaan Deterministik (Kode, tanpa LLM):**
   - Verifikasi `provenance_ip_guard.py` (100% aset punya `license_id`, nol entitas *clean-room denylist*).
   - Cek anomali *flicker*, frame hitam/beku, dan pergeseran skala karakter antar-frame.
   - Cek kepatuhan palet warna (Delta-E terhadap `character_bible.json`).
   - Cek tabrakan HUD *safe-zone* Reels/Shorts/TikTok pada `master_9x16.mp4`.
   - Cek audio via `ffprobe`/`ffmpeg ebur128`: target `-14 LUFS (±1.0)`, *true peak* `<= -1 dBTP`, *lip-sync offset* dalam toleransi, nol *dead air* tak disengaja.
   - Cek **skor entropi variasi struktural** terhadap 10 episode terakhir (pertahanan kebijakan *Inauthentic / Mass-Produced Content* YPP & Meta Originality).
2. **Lapis 2 — Evaluasi Perseptual (VLM Terstruktur):**
   - Kirim *contact sheet* keyframe tiap *shot* berdampingan dengan `turnaround_masters/` kanonik ke VLM.
   - VLM mengembalikan rubrik JSON ketat (`identity_consistency`, `expression_match`, `visual_clutter`, `clean_room_safety`) — ambang lulus `>= 95%` keyframe.
3. **Keputusan & Tanda Tangan:**
   - **LULUS:** Tulis `qc_report.json` (`status = "PASS"`) dan terbitkan `qc_pass.sig` via `qc_signature_guard.py --sign`.
   - **GAGAL:** Tulis daftar `shot_id` + kode error spesifik. Jika `retry_count >= 2`, panggil `pipelines/state_machine.py` untuk eskalasi `ESCALATED_OWNER`.

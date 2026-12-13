---
name: intent-storyboard
description: Alur 3-Pass Storyboard anti-slop — Kill-Gate 5-ke-1, naskah But/Therefore + E-E-A-T, storyboard acting verbs dual-camera, dan Animatic Gate (Silent-Watch + Audio-Only Test).
---

# Skill: Intent-First 3-Pass Storyboard (`intent-storyboard`)

## Tujuan
Mengubah `brief.json` menjadi `approved_script.json`, `storyboard.json` (`xsheet_timeline.json`), dan `animatic.mp4` yang teruji ritme dan visualnya sebelum masuk render penuh.

## Prosedur Eksekusi
1. **Pass 1 — Divergence & Kill-Gate (Writer → Critic):**
   - Writer menghasilkan **3–5 premis kontras** (`pitch_candidates.json`) yang mengincar `Viewer Intent Contract` yang sama dari sudut berbeda.
   - Critic Subagent membunuh 4 kandidat lemah berdasarkan: spesifisitas E-E-A-T, kausalitas *"But/Therefore"* (nol *"and then"*), pelunasan 100% janji *hook*, pemicu *share/comment*, dan nol klise AI.
   - Pemenang dikembangkan ke `approved_script.json` dengan `source_id` terikat pada setiap klaim faktual/observasi.
2. **Pass 2 — Visual Staging & Acting Verbs (`storyboard.json`):**
   - Terjemahkan tiap beat ke *shot* menggunakan aturan: *shot escalation* (`wide` → `medium` → `closeup` → `ecu`), aturan 180°, *eye-line match*, dan *visual interrupt* tiap 2,5–4 dtk (9:16) atau 5–8 dtk (16:9).
   - Gunakan hanya *acting verbs* (`speak`, `react`, `enter`, `literalize`, `camera`) dan aset yang terdaftar di `vault_manifest.json`.
   - Tentukan *9:16 re-blocking* eksplisit untuk setiap *two-shot* (dilarang *center-crop* merusak komposisi) serta cek zona aman HUD (`top>=260px`, `bottom>=420px`, `right>=180px`, `left>=60px`).
3. **Pass 3 — Audio Alignment & Animatic Gate:**
   - Generate TTS dengan `voice_id` kanonik, jalankan Rhubarb/WhisperX untuk `audio_visemes.json` (geser viseme 1–2 frame mendahului audio), pilih SFX/musik berlisensi dari Vault.
   - Rakit `animatic.mp4` ringan (<5 dtk) → Critic menjalankan **Silent-Watch Test** (emosi & konflik terbaca tanpa suara) dan **Audio-Only Test** (ritme & *payoff* kuat tanpa gambar).
   - Jalankan `provenance_ip_guard.py`. Batas perbaikan maksimal **2× retry**.

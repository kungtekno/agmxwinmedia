---
name: niche-research
description: Riset mentah pasar AS via treg + API platform, audit migrasi Facebook Page ID->AS, dan penyusunan brief.json dengan evidence_cards[] serta Viewer Intent Contract.
---

# Skill: Niche & Audience Intelligence (`niche-research`)

## Tujuan
Menghasilkan `brief.json` yang 100% berakar pada bukti permintaan mentah AS (bukan asumsi memori LLM) dan memisahkan unit ekonomi **9:16** (akuisisi & *share velocity*) dari **16:9** (RPM iklan & kedalaman).

## Input Wajib
- Akses CLI/MCP `treg` dan API platform (YouTube Data v3 / Meta Insights).
- Untuk Tahap 0: ekspor mentah 90 hari Facebook Page lama (sebaran negara, jangkauan follower vs non-follower Reels, 3s hold, status Originality/Content Monetization, RPM aktual).

## Prosedur Eksekusi
1. **Audit Migrasi Page (Tahap 0):** Evaluasi risiko *audience-signal poisoning*. Rancang uji A/B terkontrol (Reels non-follower di Page lama vs Page AS baru) dan keluarkan `migration_verdict.json` untuk persetujuan pemilik via `approval_gate.py`.
2. **Ekstraksi Dataset Mentah Kompetitor AS:** Tarik daftar video aktual kompetitor via `treg` + API: hitung `outlier_score = video_views / channel_median_views`, kepadatan suplai mingguan, format 9:16 vs 16:9, jejak sponsor, dan komentar teratas audiens AS.
3. **Pengumpulan Bukti E-E-A-T (`evidence_cards[]`):**
   - Niche edukasi/finansial/tech: minimal 2 sumber primer terverifikasi (data resmi, laporan keuangan, riset, berita primer) dengan URL & tanggal.
   - Niche komedi/satir: minimal 2 *observational specifics* nyata (friksi kehidupan AS yang spesifik dari komunitas/komentar/berita aktual).
4. **Penyusunan `Viewer Intent Contract`:** Isi `viewer_state_before`, `core_promise_0_3s`, `emotional_or_cognitive_shift`, `payoff_proof`, `share_trigger`, dan `comment_trigger`.
5. **Validasi Skema:** Validasi `brief.json` terhadap `EpisodeBrief` di `engine/schemas/episode.py` dan catat biaya `treg`/LLM ke `ledger/cost_ledger.jsonl`.

## Larangan
- Dilarang menulis angka statistik atau klaim faktual tanpa `source_id` primer.
- Dilarang mengusulkan topik generik tanpa skor *outlier* atau bukti friksi audiens AS.

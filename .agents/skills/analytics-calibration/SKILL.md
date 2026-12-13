---
name: analytics-calibration
description: Distribusi resmi multi-platform, sinkronisasi retensi detik-per-detik ke beat storyboard, perhitungan margin bersih per episode, dan usulan eksperimen berambang sampel statistik.
---

# Skill: Distribution & Beat-Level Analytics Calibration (`analytics-calibration`)

## Tujuan
Mendistribusikan episode secara aman lewat API resmi dan mengubah telemetri performa menjadi pembelajaran yang disiplin secara statistik—tanpa reaksi impulsif dari 1–2 video.

## Prosedur Eksekusi
1. **Distribusi API Resmi (Tahap 6):**
   - Wajib melewati `qc_signature_guard.py` (dan `approval_gate.py` selama fase kalibrasi 10–15 episode pertama).
   - Optimalkan judul, deskripsi, thumbnail, jam tayang prime-time AS (EST/PST), dan flag *Synthetic/Altered Content Disclosure* sesuai kebijakan YouTube, Meta, dan TikTok.
   - Unggah hanya via YouTube Data API v3, Meta Graph API, dan TikTok Content Posting API (nol *browser botting*). Simpan `post_receipts.json`.
2. **Penarikan Telemetri & Beat Alignment (Tahap 7):**
   - Tarik metrik pada jendela 24 jam, 72 jam, 7 hari, dan 30 hari: persentase audiens AS/Tier-1, *3s hold rate*, kurva retensi detik-per-detik, *share/save per 1k*, status Originality/copyright, dan RPM aktual.
   - Lakukan *join* stempel waktu penurunan retensi (*drop-off*) langsung ke `beat_id` pada `storyboard.json` untuk mengidentifikasi apakah kelemahan ada di *hook*, *escalation*, atau *payoff*.
3. **Unit Economics & Ambang Sampel Eksperimen:**
   - Hitung margin bersih per episode: `net_margin_usd = actual_revenue_usd - total_cost_ledger_usd`.
   - Dilarang mengusulkan perubahan `brand_config.json`, `style_pack.json`, atau `narrative_pack.json` sebelum sampel memenuhi **`N >= 10` episode atau `>= 50.000` tayangan**.
   - Jika sampel terpenuhi, susun `experiment_proposal.md` variabel tunggal dan ajukan ke pemilik lewat `approval_gate.py`.

---
name: brand-onboarding
description: Loop 1 — Membangun Brand Style Pack, Clean-Room Character Bible, pustaka pose/viseme/smear SVG reusable, menjalankan QC Fase A, dan mengunci aset ke Google Drive 01_Brand_Vault.
---

# Skill: Brand & Asset Architect (`brand-onboarding`)

## Tujuan
Membangun fondasi visual, naratif, dan pustaka aset reusable **sekali per brand/karakter** agar produksi episode (Loop 2) berjalan cepat, deterministik, anti-slop, dan bebas risiko hak cipta.

## Prosedur Eksekusi
1. **Dekonstruksi X-Sheet Referensi (24fps):** Ubah referensi gaya (*old cartoon*, sitkom dewasa) menjadi angka murni: durasi *shot* rata-rata, interval *hold* (`on 2s`/`on 4s`), *blink cadence*, rasio ketebalan garis, dan kurva *overshoot*.
2. **Audit Clean-Room & Saran Kritis:** Pastikan proporsi, siluet, warna, dan suara **100% orisinal** (tidak meniru IP/likeness *Family Guy* atau pihak lain). Berikan masukan kritis ke pemilik bila gaya berisiko jenuh atau kontras lemah di layar HP.
3. **Pembuatan Paket Konfigurasi Brand (`brands/<brand_id>/`):**
   - `brand_config.json` (target audiens, batas biaya, `voice_id`, format)
   - `style_pack.json` (hierarki stroke, tekanan ujung garis, shader *line boil* 2s/3s ala Grease Pencil, cel-shadow, grain)
   - `narrative_pack.json` (gramatika cerita per niche: *comedy_sitcom_us*, *explainer_eeat_us*, *story_doc_us*)
   - `eeat_policy.json` (aturan sitasi, daftar frasa klise AI terlarang, *clean-room denylist*)
   - `character_bible.json` (proporsi, palet hex + toleransi Delta-E, daftar pose & viseme kanonik)
4. **Pembangunan Component Bank (`assets_svg/`):** Kepala 5 sudut (`front`, `3/4_left`, `3/4_right`, `profile_left`, `profile_right`), 10–12 viseme Preston Blair, 8–12 pasang mata/alis, 20–40 pose tubuh/tangan, *smear frames*, dan latar *parallax* (`bg_far`, `bg_mid`, `fg_prop`).
5. **QC Fase A & Persetujuan Pemilik:** Jalankan `provenance_ip_guard.py`, validasi seluruh skema Pydantic, lalu ajukan paket ke pemilik via `approval_gate.py`. Setelah disetujui, unggah master ke Google Drive `01_Brand_Vault/<brand_id>/` dan kunci hash di `vault_manifest.json`.

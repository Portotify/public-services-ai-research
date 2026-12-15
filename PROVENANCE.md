# Provenance / Kaynak kaydı

**EN.** 86 files come from the original research folder or from the demonstration run. **51 are byte for byte identical.** 35 were changed for publication, only in the ways below. All datasets, catalogues, calibration results and signed records are among the identical files. [PROVENANCE.json](PROVENANCE.json) has the original name and both full SHA-256 values of every file.

**TR.** 86 dosya özgün araştırma klasöründen veya gösterim koşusundan gelir. **51 tanesi bayt bayt aynıdır.** 35 tanesi yayın için yalnız aşağıdaki biçimlerde değiştirildi. Bütün veri setleri, kataloglar, ayar sonuçları ve imzalı kayıtlar aynı kalan dosyalar arasındadır. [PROVENANCE.json](PROVENANCE.json) her dosyanın özgün adını ve iki tam SHA-256 değerini içerir.

## What was changed / Ne değişti

- The path of a local folder was removed from path values. / Yol değerlerinden yerel klasör yolu çıkarıldı.
- In the approval records a personal name was replaced by the role "research owner". / Onay kayıtlarında kişi adının yerine "research owner" yazıldı.
- No number, ranking, label, threshold, date or recorded hash was changed. / Hiçbir sayı, sıralama, etiket, eşik, tarih veya kayıtlı hash değişmedi.

**Effect on the hash chain / Hash zincirine etkisi.** The original files refer to each other by SHA-256. Those recorded values were left as they are, so a reference to one of the 35 changed files matches its *original* hash in PROVENANCE.json and not the published copy. / Özgün dosyalar birbirine SHA-256 ile bağlıdır. Bu kayıtlı değerler olduğu gibi bırakıldı; değişen 35 dosyadan birine yapılan atıf, yayın kopyasının değil PROVENANCE.json'daki *özgün* hash'in değeridir.

| File / Dosya | Change (places) / Değişiklik (yer sayısı) | Original SHA-256 | Published SHA-256 |
|---|---|---|---|
| `code/as_run/run_embedding_02.py` | local default folder replaced by the current folder (1) | `104e3e2039885853…` | `92e8b9bf1261df42…` |
| `code/as_run/run_embedding_03_municipal.py` | local default folder replaced by the current folder (1) | `6bc248714237073e…` | `bfe4f8c886874376…` |
| `code/as_run/run_embedding_04_legal.py` | local default folder replaced by the current folder (1) | `c3d6fafd295bb7ba…` | `a0a405bd79a6b8f9…` |
| `code/as_run/run_embedding_05_education.py` | local default folder replaced by the current folder (1) | `6c49ea9acccc3bc4…` | `a54810113c5eef61…` |
| `code/as_run/run_embedding_06_social_security.py` | local default folder replaced by the current folder (1) | `8d3f0f113501bf0f…` | `050aff7a1a980413…` |
| `code/as_run/run_embedding_07_combined.py` | local default folder replaced by the current folder (1) | `6b60e6345d2839a3…` | `ddf8c5cac48ff117…` |
| `data/combined/freeze_calibration.json` | personal name replaced by the role (1) | `5b508140fe8f716f…` | `0de950b308942c18…` |
| `data/combined/freeze_final.json` | personal name replaced by the role (1) | `77e76c360eed14ca…` | `e4c503d6e3523804…` |
| `data/combined/thresholds_policy_a.json` | personal name replaced by the role (1) | `4ca1aba7bcee4afa…` | `7689041335174818…` |
| `data/combined/thresholds_policy_b.json` | personal name replaced by the role (1) | `4a2b4070e4869906…` | `2661a0eaceaaccbd…` |
| `data/education/freeze_calibration.json` | personal name replaced by the role (1) | `5564361ad898d3a4…` | `9c8fd069b2688084…` |
| `data/education/freeze_final.json` | personal name replaced by the role (1) | `2b993d9307600df5…` | `e52a5f37769bb04a…` |
| `data/education/thresholds_policy_a.json` | personal name replaced by the role (1) | `aedb3747e8b2eeab…` | `626936f12e623eb9…` |
| `data/education/thresholds_policy_b.json` | personal name replaced by the role (1) | `5bd78c3beff5f045…` | `2386b04a8b086e40…` |
| `data/health/freeze_calibration.json` | personal name replaced by the role (1) | `3d9682fa4d287081…` | `f51b54fb7705b790…` |
| `data/health/freeze_final.json` | personal name replaced by the role (1) | `b11a4a2f4971ad53…` | `183815cee1deaf43…` |
| `data/health/thresholds_policy_a.json` | personal name replaced by the role (1) | `ce462b034274c24c…` | `b97871fd5b6d5cd4…` |
| `data/legal/freeze_calibration.json` | personal name replaced by the role (1) | `2baa506c855f3069…` | `801d1d5e8bde8b15…` |
| `data/legal/freeze_final.json` | personal name replaced by the role (1) | `9c10cc34f2a4b2d4…` | `acd199aca89778d2…` |
| `data/legal/thresholds_policy_a.json` | personal name replaced by the role (1) | `e57c465d819ed636…` | `903eb1bc36543a68…` |
| `data/legal/thresholds_policy_b.json` | personal name replaced by the role (1) | `903e81e786bb8f4f…` | `8502a6df29cfdeb3…` |
| `data/municipal/freeze_calibration.json` | personal name replaced by the role (1) | `389515aacaa314a6…` | `83ad35b3d40f99b3…` |
| `data/municipal/freeze_final.json` | personal name replaced by the role (1) | `e95209c79524d163…` | `34f56cdd942de754…` |
| `data/municipal/thresholds_policy_a.json` | personal name replaced by the role (1) | `000692c58526c5c5…` | `0dcaccbc94e5461f…` |
| `data/municipal/thresholds_policy_b.json` | personal name replaced by the role (1) | `c2231aa5c7fe85af…` | `4d6079bc0c617498…` |
| `data/social_security/freeze_calibration.json` | personal name replaced by the role (1) | `1e7c34d1debf55dd…` | `7a4070b81623a4e0…` |
| `data/social_security/freeze_final.json` | personal name replaced by the role (1) | `0065d2fccfc04af2…` | `461fb83ed9c8d593…` |
| `data/social_security/thresholds_policy_a.json` | personal name replaced by the role (1) | `2845191f2daffcff…` | `fab990c68cdac9d2…` |
| `data/social_security/thresholds_policy_b.json` | personal name replaced by the role (1) | `c477e8801aa4b226…` | `b39d7c4d30af8943…` |
| `results/raw/combined_final.json` | local folder removed from a path (3) | `43dbcd5ae1e772e4…` | `fd1a77194d717a7d…` |
| `results/raw/education_final.json` | local folder removed from a path (3) | `ef3a2f62dee3df34…` | `62347d3f562930d1…` |
| `results/raw/health_final.json` | local folder removed from a path (1) | `a7228737cd2643d4…` | `f499d7344fe70b08…` |
| `results/raw/legal_final.json` | local folder removed from a path (3) | `18e5ccf9c1eec2de…` | `190ce240dfdfc8da…` |
| `results/raw/municipal_final.json` | local folder removed from a path (3) | `aef1a0d5c9d60266…` | `79eea17594083ec9…` |
| `results/raw/social_security_final.json` | local folder removed from a path (3) | `006cd0d599fdab0f…` | `c54d6a91c7c70490…` |

## Renamed files / Yeniden adlandırma

Files were given shorter, regular names; the content is not affected. The status "DRAFT_NOT_OWNER_APPROVED" inside some datasets is the state in which they were written; the freeze records approve them by hash. / Dosyalara kısa ve düzenli adlar verildi, içerik etkilenmez. Bazı veri setlerindeki "DRAFT_NOT_OWNER_APPROVED" ifadesi yazıldıkları andaki durumdur; dondurma kayıtları onları hash ile onaylar.

## Added for publication / Yayın için eklenenler

`code/*.py` (not `as_run/`), `data/translations_en.json`, `results/metrics.json`, `results/cases.csv`, `figures/`, `report/`, `docs/`, `demonstration/outcomes.json`, `demonstration/example-excerpt.json`, `demonstration/verify_evidence.py`, `demonstration/screenshots/` and the files of the top folder. / ve üst klasördeki dosyalar.

## Not published / Yayımlanmayanlar

Internal working reports, earlier development of the demonstration, the tests of the original runner and intermediate copies of its code, and the source code of Portotify. / Dahili çalışma raporları, gösterimin önceki geliştirme aşamaları, ilk koşu kodunun testleri ve ara kopyaları, Portotify'ın kaynak kodu.

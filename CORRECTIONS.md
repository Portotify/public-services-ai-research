# Corrections / Düzeltmeler

The original research files are never corrected in place. Differences found later are listed here with their date. / Özgün araştırma dosyaları yerinde düzeltilmez. Sonradan bulunan farklar tarihiyle burada listelenir.

## 2026-12-15

Found when every number was recalculated from the raw rankings before publication. None of them changes a ranking, a threshold or a conclusion. / Yayından önce bütün sayılar ham sıralamalardan yeniden hesaplanırken bulundu. Hiçbiri bir sıralamayı, eşiği veya sonucu değiştirmez.

### 1. Health, word overlap, emergency cases: 4/6, not 6/6

**EN.** The internal result report of the health study (13 December 2026) said that word overlap had a correct service in the top three in 6/6 emergency cases. The raw result says 4/6 (`results/raw/health_final.json`, field `hit_at_3` = 0.6667), and the recalculation gives the same. **4/6 is correct** and is used everywhere here. The error was in the text of the report, not in the measurement. Emergency cases are reported separately and are in no main number. BİLGE and TF-IDF are 6/6 in both places.

**TR.** Sağlık çalışmasının iç sonuç raporu (13 Aralık 2026), kelime eşleşmesinin acil vakaların 6/6'sında doğru hizmeti ilk üçe koyduğunu yazmıştı. Ham sonuç 4/6 gösterir (`results/raw/health_final.json`, `hit_at_3` = 0.6667), yeniden hesaplama da aynı sonucu verir. **Doğrusu 4/6** ve burada her yerde bu değer kullanılır. Hata ölçümde değil, raporun metnindeydi. Acil vakalar ayrı raporlanır, hiçbir ana sayıya girmez. BİLGE ve TF-IDF iki yerde de 6/6'dır.

### 2. Combined study, threshold loss: last digit

**EN.** The code of the original run rounded an intermediate value. The raw file therefore stores 0.2072 for BİLGE and 0.2928 for TF-IDF; the exact values are 29/140 = 0.2071 and 41/140 = 0.2929. The exact values are used here. `verify_results.py` prints the four places (settings A and B).

**TR.** İlk koşunun kodu bir ara değeri yuvarladı. Bu yüzden ham dosyada BİLGE için 0.2072, TF-IDF için 0.2928 yazar; kesin değerler 29/140 = 0.2071 ve 41/140 = 0.2929. Burada kesin değerler kullanılır. `verify_results.py` dört yeri yazar (ayar A ve B).

### 3. Health freeze record: one character missing in a hash

**EN.** In `data/health/freeze_final.json` the SHA-256 of the model's `config.json` has 63 characters instead of 64. The raw result of the same run stores the full, correct value, and that value was checked before the model was loaded. The weights and the model code were recorded correctly.

**TR.** `data/health/freeze_final.json` içinde modelin `config.json` dosyasına ait SHA-256 değeri 64 yerine 63 karakterdir. Aynı koşunun ham sonucu tam ve doğru değeri taşır; model yüklenmeden önce kontrol edilen de o değerdir. Ağırlıklar ve model kodu doğru kaydedildi.

### 4. Case CE-65: result depends on the label

**EN.** The request concerns social assistance and a child's school transfer and registration. BİLGE ranked "School Registration and Student Placement" first, which the label does not accept. The label was kept as frozen, and the case counts as an error.

**TR.** Talep, sosyal yardım ile çocuğun okul nakil ve kayıt durumunu ilgilendirir. BİLGE ilk sıraya "Okul Kayıt ve Öğrenci Yerleştirme"yi koydu; etiket bunu kabul etmez. Etiket dondurulduğu gibi bırakıldı, vaka hata sayılır.

# Gösterim: imzalı kanıt

[English](README.md) | Türkçe

Tek bir bilgisayarda üç süreç aynı anda çalıştı: Bilge-embedding-1B, küçük bir uygulama ve değiştirilmemiş bir Portotify backend'i. Kişi, sipariş ve ödeme sentetiktir, para hareketi olmadı. Bu Portotify'ın gösterimidir; TÜBİTAK ürünü değildir ve araştırma ölçümlerinin parçası değildir.

**Model hatalı sonuçlar üretebilir. Bu çalışma araştırma amaçlıdır; uzman görüşünün veya resmî kamu hizmetlerinin yerine geçmez.**

| Dosya | İçeriği |
|---|---|
| `example-excerpt.json` | Dördüncü durumun iki kaydından seçilmiş alanlar, okumak için; imzalı değildir, doğrulanmaz |
| `outcomes.json` | Beş durumda ne olduğu; koşunun cevaplarından ve veritabanından alındı (14 Aralık 2026, UTC) |
| `evidence/*.json` | Portotify'ın dışa aktardığı imzalı kayıtlar, değiştirilmedi |
| `evidence/*.CHANGED-COPY.json` | Aynı dosyaların tutarı 0,01 TL değiştirilmiş kopyaları; doğrulanmamalıdır |
| `evidence/4-authority-revoked-later.after-revocation.json` | Yetki iptal edildikten sonra yeniden dışa aktarılan izin; imzası hâlâ doğrulanır |
| `evidence/research-test-key.TEST.pub` | Koşunun açık anahtarı |
| `verifier/verify_portotify_capsule.py` | Tek dosyalık bağımsız doğrulayıcı, değiştirilmedi |
| `screenshots/` | Dördüncü durumdan sonraki ekran; aynı gösterimin başka anahtarlı, sonraki bir koşusundan |

```
pip install -r requirements.txt
python demonstration/verify_evidence.py
python -I demonstration/verifier/verify_portotify_capsule.py demonstration/evidence/4-authority-revoked-later.json demonstration/evidence/research-test-key.TEST.pub
```

**Karar kapsülü değil, imzalı işlem kanıtı.** Bu kayıtlar bir işlemle ilgilidir: bir izin hakkındaki karar ve izni kullanma girişimleri. Portotify bir dil modelinin cevabını denetlerken başka türde bir kayıt imzalar: karar kapsülü. BİLGE burada cevap yazmaz, yalnız hizmetleri sıralar; bu yüzden bu çalışmada karar kapsülü yoktur.

Alanlar, dördüncü durumun gerçek değerleriyle [README](../README.tr.md#portotify-neyi-imzaladı) içinde açıklanır.

`SIGNATURES: VERIFIED (2)`: iki kayıt da bu anahtarla imzalandı ve değişmedi. `CHAIN: COMPLETE`: **sunulan** kayıtlar birbirine bağlı. `AUTHORITY: NOT_EVALUATED`: doğrulayıcı hiçbir zaman işleme izin olduğunu söylemez.

## Neyi göstermez

- **Production imzası değildir.** Anahtar bu koşu için bellekte üretildi, özel kısmı hiç saklanmadı. Portotify'ın production anahtarı değildir; kanıt, canlı bir hizmeti göstermez.
- **Modelle bağı yoktur.** BİLGE'nin cevabı ile imzalı kayıt arasında kriptografik bağ yoktur. Kayıtlar bunu kendileri söyler: `proposal_origin: NOT_BOUND`.
- İmza kanıttır, yetki değildir. Sunulmayan bir kaydı ortaya çıkarmaz, sipariş bilgisinin doğru olduğunu veya paranın gittiğini göstermez. Saatler koşunun veritabanından gelir.
- Bir kişinin onayı gösterilmedi, çünkü doğrulanmış bir kişinin oturumunu ister. Yetki, yönetim ekranından değil Portotify'ın kendi kayıt fonksiyonuyla iptal edildi.
- Anahtar dosyası kolaylık için kanıtın yanındadır. Gerçek kanıtta anahtarı ayrı ve güvenilir bir yerden alın.

Portotify kapalı kaynaklıdır ve bu depoda yer almaz; durumlar buradan kontrol edilebilir, yeniden çalıştırılamaz.

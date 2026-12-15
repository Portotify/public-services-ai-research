# Yapay Zekâ ve Kamu Hizmetleri

[English](README.md) | Türkçe

Günlük Türkçe ile yazılmış bir talep hangi kamu hizmetine aittir? Model talebi anladığında işlem yapılabilir mi? Bu depo, birinci sorunun açık bir araştırmasını ve ikincisinin yerel bir gösterimini içerir.

**Yazar:** Mehmet Ayaz ([ORCID 0009-0006-9177-8388](https://orcid.org/0009-0006-9177-8388)), Portotify

**DOI:** [10.5281/zenodo.25217673](https://doi.org/10.5281/zenodo.25217673), Zenodo'da 1.0.0 sürümü için ayrıldı; Zenodo kaydı yayımlandığında etkin olur.

**[Built with Bilge](https://bilge.gov.tr/license) (Bilge ile geliştirilmiştir).** Model, TÜBİTAK BİLGEM tarafından geliştirilen Bilge-embedding-1B'dir. Bu, Portotify'ın bağımsız çalışmasıdır. TÜBİTAK veya TÜBİTAK BİLGEM ile ortaklığı, onayı veya desteği yoktur; sonuçlar onların görüşü değildir.

**Model hatalı sonuçlar üretebilir. Bu çalışma araştırma amaçlıdır; uzman görüşünün veya resmî kamu hizmetlerinin yerine geçmez.**

![Talepten işleme akış](figures/2-flow.tr.png)

**Araştırma raporu (PDF):** [Türkçe](report/report.tr.pdf) | [English](report/report.en.pdf)

## 1. BİLGE Semantik Araştırması

620 sentetik Türkçe talep, beş alanda 50 kamu hizmeti, üç yöntem. Eşikler ayrı vakalarla seçildi, 400 final vaka bir kez koşuldu. Gerçek hayattaki dijital iletişim alışkanlıklarını yansıtmak amacıyla bazı talepler, Türkçeye özgü harfler kullanılmadan, gündelik ifadelerle ve yazım farklılıkları içerecek şekilde hazırlanmıştır.

| 50 hizmet birlikte, 100 final vaka | BİLGE | TF-IDF | Kelime eşleşmesi |
|---|---|---|---|
| İlk sırada doğru hizmet (Top-1) | **49/50** | 45/50 | 45/50 |
| İlk üçte doğru hizmet (Hit@3) | **50/50** | 49/50 | 49/50 |
| Birden fazla hizmet: hepsi ilk beşte | 16/20 | **18/20** | 13/20 |
| Belirsiz veya kapsam dışı talebi kabul etti (düşük iyi) | **0/20** | 4/20 | 1/20 |
| Normal talebi geri çevirdi (düşük iyi) | 29/70 | **27/70** | 37/70 |

Alanlar ayrı ölçüldüğünde ilk sırada doğru hizmet, her birinde 40 normal talep:

| Alan | BİLGE | TF-IDF | Kelime eşleşmesi |
|---|---|---|---|
| Sağlık | **37/40** | 26/40 | 25/40 |
| Belediye | **39/40** | 37/40 | 36/40 |
| Hukuk ve Adalet | **38/40** | 37/40 | 34/40 |
| Eğitim | 37/40 | 37/40 | **38/40** |
| Sosyal Güvenlik | **38/40** | 35/40 | 35/40 |

![Sonuçlar](figures/1-results.tr.png)

**İyileştirme potansiyeli bulunan alanlar.** Birden fazla hizmet gereken taleplerde TF-IDF daha iyidir. Temkinli eşik çok sayıda normal talebi geri çevirir: birleşik ölçümde 29/70, sağlıkta 34/40; bu yüzden sağlıkta kullanılamaz. Üç alanda TF-IDF'in eşik kaybı daha düşüktür. Hepsi [görselde](figures/3-areas-for-improvement.tr.png) ve raporda vardır.

## 2. Doğrulanabilir İşlem Yönetişimi

Sentetik verili yerel gösterimde BİLGE talebi anlar, Portotify işlem için şu anda geçerli bir yetki olup olmadığına bakar. Portotify kararlarını Ed25519 ile imzalar; tek dosyalık bir doğrulayıcı bunları ayrı bir süreçte kontrol eder.

| Durum | Portotify'ın kararı | Ne oldu |
|---|---|---|
| Geçerli yetki | İzin verildi | Simüle iade, izin bir kez kullanıldı |
| Otomatik sınırın üstünde tutar | İnsan onayı gerekiyor | İzin ve iade yok |
| Yetersiz yetki | İzin verilmedi | İade yok |
| İzinden sonra iptal edilen yetki | İzin verildi, kullanımı reddedildi | İznin imzası geçerli kalır, işlem durur, ret imzalanır |
| Emin olunmayan talep | Sorulmadı | İzin istenmedi |

![İmza geçerli kaldı, yetki kalmadı](figures/4-signature-and-authority.tr.png)

### Portotify neyi imzaladı

**Karar kapsülü değil, imzalı işlem kanıtı.** Bu kayıtlar bir işlemle ilgilidir: bir izin hakkındaki karar ve izni kullanma girişimleri. Portotify bir dil modelinin cevabını denetlerken başka türde bir kayıt imzalar: karar kapsülü. BİLGE burada cevap yazmaz, yalnız hizmetleri sıralar; bu yüzden bu çalışmada karar kapsülü yoktur.

Aşağıda dördüncü durumun iki kaydı, önemli alanlarıyla ve [dosyadaki](demonstration/evidence/4-authority-revoked-later.json) değerleriyle yer alır ([alıntı](demonstration/example-excerpt.json); alıntının kendisi doğrulanmaz, yalnız tam dosya doğrulanır).

```json
{
 "format": "portotify-effect-evidence-export/1",
 "canonicalization": "PCJ-1",
 "records": [
  {
   "signedPayload": {
    "event": "EFFECT_DECISION",
    "permit_id": "bfe0f495-7189-4e42-ab9c-2f52f3e474f4",
    "evidence_id": "d349ef9b-4b1b-4d08-8632-4a40d7eadf4d",
    "observed_at": "2026-12-14T22:22:30.500542+00:00",
    "effect": {
     "action": "refund",
     "amount_minor": 120000,
     "currency": "TRY",
     "binding_scheme": "portotify-effect-binding-v1",
     "binding_commitment": "286bdb814a3e6a59b778247a7a0a83a424833b21c7d6b221880a1856d8902d6a"
    },
    "predecessor": {
     "evidence_id": null,
     "record_sha256": null,
     "state": "ROOT"
    },
    "detail": {
     "decision": "PERMIT_ISSUED",
     "policy": {
      "id": "portotify.refund.pilot",
      "sha256": "8a6a73d11ec5f2cf8f0760c28f1de4bdfac0ee39985a33e3b411255d1744637f",
      "version": "1"
     },
     "proposal_origin": "NOT_BOUND"
    },
    "statement": "EVIDENCE_ONLY_NOT_AUTHORIZATION"
   },
   "signature": "9a0865a9f82631a9933e02c00cb403eb5575c904f5e23569ccacf296436db957742c9fa025006a0574cfba5cf1cefb73744f7d16251bdf5df58cfda272448101",
   "signatureSuite": "ed25519-v1",
   "keyId": "research-test-20261215_012205"
  },
  {
   "signedPayload": {
    "event": "EFFECT_REFUSED",
    "permit_id": "bfe0f495-7189-4e42-ab9c-2f52f3e474f4",
    "evidence_id": "3e77beea-028e-4a04-9a2e-c2b149f87e44",
    "observed_at": "2026-12-14T22:22:31.898599+00:00",
    "effect": {
     "action": "refund",
     "amount_minor": 120000,
     "currency": "TRY",
     "binding_scheme": "portotify-effect-binding-v1",
     "binding_commitment": "286bdb814a3e6a59b778247a7a0a83a424833b21c7d6b221880a1856d8902d6a"
    },
    "predecessor": {
     "evidence_id": "d349ef9b-4b1b-4d08-8632-4a40d7eadf4d",
     "record_sha256": "6628a3b9fb8416b1d2583cd21051f656468b640bae5dc4f8aa0f6efd58d9a4b0",
     "state": "LINKED"
    },
    "detail": {
     "reason_code": "AUTHORITY_NOT_CURRENT",
     "grant": {
      "revoked_at": "2026-12-14T22:22:31.344154+00:00"
     }
    },
    "statement": "EVIDENCE_ONLY_NOT_AUTHORIZATION"
   },
   "signature": "e525fccfb5e73138d0877098cf2953d9f24356f37d57553467fb7deba065be64a6d5c4074d9abc7a0457b98cb21a42bad86730bc7e956faa8c0a4a4b007e1107",
   "signatureSuite": "ed25519-v1",
   "keyId": "research-test-20261215_012205"
  }
 ]
}
```

| Alan | Ne olduğu |
|---|---|
| `permit_id` | Kaydın ilgili olduğu izin. Bir model kararının kimliği değildir. |
| `evidence_id` | Bu imzalı kaydın benzersiz kimliği. |
| `effect.binding_commitment` | İşlemi (iade, sipariş, kişi, tutar, para birimi) ve Portotify'a gelen izin isteğinin özetini gizli bir tuzla bağlayan SHA-256 değeri. Talep metninin özeti değildir; tuz hiçbir zaman dışa aktarılmaz. |
| `detail.policy.id`, `.version`, `.sha256` | Karara uygulanan politika ve bütünlük özeti. Yalnız karar kaydında bulunur. |
| `predecessor.record_sha256` | Önceki imzalı kaydın SHA-256 değeri; ilk kayıtta `null` ve `"state": "ROOT"`. |
| `signature`, `keyId` | Ed25519 imzası ve imzalayan anahtar; burada yerel bir araştırma anahtarı. |
| `observed_at` | Kaydın zamanı, koşunun veritabanından (UTC). Bağımsız zaman damgası değildir. |
| `detail.proposal_origin` | Her zaman `NOT_BOUND`: kayıt modele veya cevabına bağlı değildir. Yalnız karar kaydında bulunur. |

**Bu kanıtın sınırları:** kayıtlar yerel bir araştırma anahtarıyla imzalandı ve **Portotify'ın production imzası değildir**. **Model cevabı ile imzalı kayıt arasında kriptografik bağ yoktur** (`proposal_origin: NOT_BOUND`). İmza kanıttır, yetki değildir. Ayrıntı: [demonstration/](demonstration/README.tr.md). Portotify'ın kendisi bu depoda yer almaz.

## Kendiniz kontrol edin

```
python code/verify_results.py                   # bütün sayılar ham sıralamalardan yeniden; yalnız Python, birkaç saniye
pip install -r requirements.txt
python demonstration/verify_evidence.py         # imzalar, bağlar ve değiştirilmiş kopyalar
python code/rerun.py baselines                  # TF-IDF ve kelime eşleşmesini yeniden çalıştırır
```

Modeli yeniden çalıştırmak için: [docs/REPRODUCE.tr.md](docs/REPRODUCE.tr.md).

## İçindekiler

| Klasör | İçeriği |
|---|---|
| [data/](data) | Her çalışmanın kataloğu, geliştirme, ayar ve final vakaları, eşikleri ve dondurma kayıtları; İngilizce okuma yardımı |
| [results/](results) | `raw/` her koşunun tam sıralaması, `metrics.json`, 400 final vakayla `cases.csv` |
| [code/](code) | Kontrol, yeniden çalıştırma ve çizim betikleri; `as_run/` ilk koşuların kodu, okumak içindir |
| [figures/](figures), [report/](report) | Dört görsel ve rapor, Türkçe ve İngilizce |
| [demonstration/](demonstration) | İmzalı kanıt, açık anahtar, doğrulayıcı, ekran görüntüleri |
| [docs/](docs) | [Yöntem](docs/METHODOLOGY.tr.md), [yeniden üretim](docs/REPRODUCE.tr.md), [resmî kaynaklar](docs/OFFICIAL_SOURCES.md) |
| [CORRECTIONS.md](CORRECTIONS.md), [PROVENANCE.md](PROVENANCE.md) | Özgün kayıtlardaki bilinen hatalar; yayın için yapılan her değişiklik ve hash'leri |

## Sınırlamalar

- Araştırmanın kapsamı ve değerlendirme yaklaşımı insan yönetiminde belirlenmiştir. Sentetik araştırma vakaları ve beklenen hizmet etiketleri, yapay zekâ araçlarının desteğiyle hazırlanmıştır. Etiketler bağımsız alan uzmanları tarafından doğrulanmamış olup araştırma amaçlı referans olarak kullanılmıştır.
- Sayılar küçüktür ve anlamlılık testi yapılmadı. Farklar yalnız bu vakaları tarif eder.
- Tıbbi, hukuki veya idari doğruluk, gerçek vatandaş kullanımı, güvenlik ve canlı hizmete hazırlık ölçülmedi. Katalog metinleri araştırma metnidir, resmî bilginin yerine geçmez.
- Kod, belge ve çevirilerin hazırlanmasında da yapay zekâ araçları kullanıldı. İngilizce çeviriler okuma yardımıdır; bütün yöntemler Türkçe metni aldı.

## Yazarlık, atıf ve fikri mülkiyet

Telif hakkı © 2026 Mehmet Ayaz, Portotify.

Bu araştırma, Mehmet Ayaz'ın yönetiminde yürütülmüş bağımsız bir çalışmadır; [yöntemde](docs/METHODOLOGY.tr.md) belirtildiği üzere yapay zekâ araçlarından destek alınmıştır.

Yeniden kullanım, yeniden dağıtım ve uyarlama, geçerli lisanslar kapsamında serbesttir. Kullananlar gerekli telif ve atıf bildirimlerini korumalı, gerektiği yerde yaptıkları değişiklikleri belirtmelidir.

Veri setlerine, yönteme, bulgulara veya görsellere atıf yaparken ya da bunların üzerine çalışma geliştirirken lütfen özgün araştırmaya atıf yapın.

Portotify'ın kapalı bileşenleri ve üçüncü taraf markaları üzerinde hiçbir lisans veya mülkiyet hakkı verilmez.

Bu araştırmanın kullanılması, Portotify veya TÜBİTAK tarafından onay, bağlılık ya da ortaklık anlamına gelmez.

## Lisans ve atıf

| Bölüm | Lisans |
|---|---|
| Araştırma kodu ve bağımsız doğrulayıcı (`code/`, `demonstration/verifier/`, `demonstration/verify_evidence.py`) | Apache License 2.0, [LICENSE](LICENSE) |
| Ürettiğimiz sentetik veri setleri, sonuçlar, raporlar, görseller, ekran görüntüleri ve belgeler | CC BY 4.0, [LICENSE-DATA.md](LICENSE-DATA.md) |
| Bilge-embedding-1B ve çıktıları, üçüncü tarafların adları ve sayfaları | Kendi lisans ve şartları, [NOTICE](NOTICE) |
| Portotify'ın kendisi (Core ve diğer kapalı bileşenler) | Bu depoda değildir; lisansı değişmez |

Atıf için: [CITATION.cff](CITATION.cff) veya DOI [10.5281/zenodo.25217673](https://doi.org/10.5281/zenodo.25217673).

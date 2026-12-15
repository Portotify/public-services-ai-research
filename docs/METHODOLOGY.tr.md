# Yöntem

[English](METHODOLOGY.md) | Türkçe

## Görev

Türkçe bir talep, kamu hizmetleri kataloğuyla karşılaştırılır ve bütün hizmetler sıralanır. Araştırma yalnız bu sıralamayı ölçer. Teşhis koymaz, hukuki tavsiye vermez, yetkili kurumu seçmez, işlem başlatmaz.

## Çalışmalar ve vakalar

Her birinde 10 hizmet olan beş ayrı çalışma (sağlık, belediye, hukuk ve adalet, eğitim, sosyal güvenlik) ve 50 hizmeti tek havuzda birleştiren, kendi vakaları olan altıncı bir çalışma vardır. Her çalışmanın geliştirme, ayar ve final kümeleri ayrıdır: 70 + 150 + 400 = 620 vaka. Hepsi sentetiktir. Gerçek hayattaki dijital iletişim alışkanlıklarını yansıtmak amacıyla bazı talepler, Türkçeye özgü harfler kullanılmadan, gündelik ifadelerle ve yazım farklılıkları içerecek şekilde hazırlanmıştır.

Araştırmanın kapsamı ve değerlendirme yaklaşımı insan yönetiminde belirlenmiştir. Sentetik araştırma vakaları ve beklenen hizmet etiketleri, yapay zekâ araçlarının desteğiyle hazırlanmıştır. Etiketler bağımsız alan uzmanları tarafından doğrulanmamış olup araştırma amaçlı referans olarak kullanılmıştır.

Final vakalar dört gruptan birindedir: normal talepler; birden fazla hizmet gereken talepler (yalnız altıncı çalışma); belirsiz veya kapsam dışı talepler; acil vakalar ve kurum soruları. Son grup ayrı raporlanır ve başka hiçbir sayıya girmez. Sağlık çalışmasında birkaç branşa değen talepler, birden fazla kabul edilebilir hizmetle normal sayılır.

## Yöntemler

Üçü de aynı iki metni alır: talep ve her hizmetin adı ile açıklaması. Kataloğun diğer alanları ve etiketler hiçbir yönteme verilmez.

- **BİLGE:** `BILGEM-AI/Bilge-embedding-1B`, sürüm `fe3d333f21dca7dc28d62bffc9d9a8660f2efd16`, bfloat16, sentence-transformers ile ("ad: açıklama" için `encode_document`, talep için `encode_query`). Model dosyalarının SHA-256 değeri yüklemeden önce kontrol edilir.
- **TF-IDF:** 1-2 kelimelik ve 3-5 harflik parçalar, hem Türkçeye özgü harflerle hem sade karşılıklarıyla, kosinüs benzerliği; yalnız katalogdan öğrenir.
- **Kelime eşleşmesi:** kelimelerin ve beş harflik kelime başlarının Dice katsayısı, hem Türkçeye özgü harflerle hem sade karşılıklarıyla. Ortak kelimesi olmayan hizmet eşleşmemiş sayılır.

## Ölçüler

| Ölçü | Tanım |
|---|---|
| Top-1 | beklenen bir hizmet ilk sırada |
| Hit@3 | beklenen veya kabul edilebilir bir hizmet ilk üçte |
| MRR | ilk beklenen veya kabul edilebilir hizmet için 1 / sıra değerinin ortalaması, tam sıralamada |
| Birden fazla hizmet | gereken her hizmet grubu ilk beşte temsil ediliyor |
| Yanlış kabul | belirsiz veya kapsam dışı talep eşiği geçiyor |
| Geri çevirme | normal veya çok hizmetli talep eşiği geçemiyor |
| Eşik kaybı | yanlış kabul ve geri çevirme oranlarının ortalaması |

## Eşikler

İlk skor en az *s*, ikinciyle fark en az *m* ise talep kabul edilir. Değerler sabit bir ızgaradan (`code/verify_results.py` içinde) ve yalnız ayar vakalarından seçilir:

- **Ayar A, temkinli:** en düşük yanlış kabul, sonra en düşük geri çevirme.
- **Ayar B, dengeli:** en düşük eşik kaybı. Sağlık çalışmasında ayar B yoktu.

İkisi de normal ayar taleplerinin yarısından fazlasını geri çeviremez; eşitlikte önce yüksek skor, sonra yüksek fark seçilir. Birleşik çalışmada ayar A altında üç yöntem de ızgarasının en yüksek skorunu seçti; daha yüksek değerler denenmedi.

## Dondurma

Her final koşusundan önce veri, katalog, kod ve eşikler SHA-256 ile listelendi (`data/*/freeze_final.json`). Her final küme bir kez koşuldu. Bu kayıtlardaki saatler kendi bilgisayarımızındır, bağımsız zaman damgası değildir. Listelenen bazı dosyalar burada yayımlanmayan dahili belgelerdir.

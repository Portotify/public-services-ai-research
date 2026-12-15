# Kurulum, yeniden üretim ve doğrulama

[English](REPRODUCE.md) | Türkçe

Windows 11 üzerinde Python 3.12.10 ile denendi. Python 3.11 veya yenisi gerekir. Depoyu Git ile normal biçimde alın; `.gitattributes` her baytı korur, hash'ler geçerli kalır.

| Adım | Komut | Gereken |
|---|---|---|
| 1. Dosyalar tam ve değişmemiş mi? | `python code/check_files.py` | Python |
| 2. Sayılar doğru mu? | `python code/verify_results.py` | Python |
| 3. İmzalı kanıt geçerli mi? | `python demonstration/verify_evidence.py` | `requirements.txt` |
| 4. İki basit yöntem aynı sıralamayı veriyor mu? | `python code/rerun.py baselines` | `requirements.txt` |
| 5. Model aynı sıralamayı veriyor mu? | `python code/rerun.py model` | `requirements-model.txt`, yaklaşık 2,5 GB indirme, GPU önerilir |
| 6. Görselleri ve raporu yeniden üretmek | `python code/make_figures.py`, `python code/make_report.py` | `requirements.txt`, Google Chrome |

```
python -m venv .venv
.venv/Scripts/activate            # Linux, macOS: source .venv/bin/activate
pip install -r requirements.txt
```

**2. adım** her sayıyı ham sıralamalardan yeniden hesaplar, ilk koşunun kaydettiği sayıyla karşılaştırır ve eşikleri yayımlanan kuralla ayar sonuçlarından yeniden seçer. Bilinen dört yuvarlama farkını yazar; bkz. [CORRECTIONS.md](../CORRECTIONS.md).

**5. adım** modeli Hugging Face'ten indirir (`BILGEM-AI/Bilge-embedding-1B`, sabit sürüm). Modelin lisansı sizin için de geçerlidir; orada kabul etmeniz gerekebilir. Betik, modelle gelen kodu çalıştırmadan önce dosyaların SHA-256 değerini kontrol eder. Model sizde varsa `--model-dir` verin.

Yayından önce 1-6. adımlar ilk koşuların yapıldığı bilgisayarda çalıştırıldı (NVIDIA GeForce RTX 5070, torch 2.11.0+cu128). 550 ayar ve final vakasının hepsinde üç yöntemin sıralama ve skorları kayıtla birebir aynıydı. Başka donanımda skorlarda küçük farklar normaldir; varsayılan tolerans 0,02'dir.

**6. adım** aynı bilgisayarda görselleri bayt bayt aynı üretir. Yeni PDF'in içeriği aynı, hash'i farklıdır, çünkü oluşturulma saatini taşır; 1. adım bu durumda iki raporu değişmiş gösterir.

`code/as_run/` ilk koşuların kodudur ve okunmak içindir: özgün klasör düzenini bekler ve dondurma kayıtlarının yayın kopyalarıyla çalışmayı reddeder, çünkü hash'leri değişti (bkz. [PROVENANCE.md](../PROVENANCE.md)).

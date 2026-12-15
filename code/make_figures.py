"""Draws the four figures in Turkish and English -> figures/*.png (3200x1800). Every number is read from results/metrics.json or from the signed evidence files.

  python code/make_figures.py [--chrome <path to chrome>]

Needs Google Chrome or Chromium (turns a local page into a PNG) and `cryptography` (figure 4 shows the real output of the verifier). Drawn with the font Segoe UI;
another font gives the same content with other line breaks.
"""
import datetime
import html
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "figures"
M = json.loads((ROOT / "results/metrics.json").read_text(encoding="utf-8"))["metrics"]


def chrome():
    if "--chrome" in sys.argv:
        return sys.argv[sys.argv.index("--chrome") + 1]
    names = [shutil.which(n) for n in ("chrome", "google-chrome", "chromium", "chromium-browser")]
    usual = [r"C:\Program Files\Google\Chrome\Application\chrome.exe", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    return next((n for n in names if n), None) or next((u for u in usual if pathlib.Path(u).exists()), None) or sys.exit("Chrome not found; give its path with --chrome")


METHODS = [("bilge_embedding_1b", "#1d5fa8", ("BİLGE", "BİLGE")), ("tfidf", "#c98500", ("TF-IDF", "TF-IDF")),
           ("lexical", "#0f8a74", ("Kelime eşleşmesi", "Word Overlap (Lexical Baseline)"))]
DOMAINS = {"health": ("Sağlık", "Health"), "municipal": ("Belediye", "Municipality"), "legal": ("Hukuk ve Adalet", "Law and Justice"),
           "education": ("Eğitim", "Education"), "social_security": ("Sosyal Güvenlik", "Social Security")}
CSS = """*{box-sizing:border-box;margin:0} body{width:1600px;height:900px;background:#fff;color:#14202b;font:20px/1.35 "Segoe UI",system-ui,sans-serif;padding:44px 80px 0;position:relative;overflow:hidden}
h1{font-size:40px;line-height:1.15;letter-spacing:-.01em} .sub{font-size:21px;color:#4b5965;margin-top:8px} .foot{position:absolute;left:80px;right:80px;bottom:26px;font-size:16px;color:#4b5965;border-top:1px solid #d8dfe4;padding-top:12px}
.legend{display:flex;gap:34px;margin:18px 0 4px;font-size:19px} .legend i{display:inline-block;width:16px;height:16px;border-radius:4px;margin-right:9px;vertical-align:-2px}
.sec{font-size:17px;font-weight:600;color:#4b5965;margin:12px 0 4px;padding-top:10px;border-top:1px solid #d8dfe4} .g{display:grid;grid-template-columns:400px 1fr;align-items:center;padding:6px 0} .g b{font-size:20px;line-height:1.25;padding-right:24px;font-weight:600}
.b{display:flex;align-items:center;height:20px;margin:2px 0} .b s{height:18px;border-radius:0 4px 4px 0;display:block} .b span{margin-left:10px;font-size:17px;white-space:nowrap;font-variant-numeric:tabular-nums;color:#33424f} .b.me span{font-weight:700;color:#14202b}
.plot{border-left:1px solid #9fadb7;padding:1px 0}
.x{position:absolute;border-radius:12px;padding:16px 18px;border:2px solid #c5d0d8;background:#fff} .x h2{font-size:22px;line-height:1.2;margin-bottom:5px} .x p{font-size:18px;line-height:1.3;color:#33424f} .x small{display:block;font-size:15px;color:#4b5965;font-weight:600;margin-bottom:3px}
.bilge{border-color:#1d5fa8;background:#eef4fb} .gov{border-color:#0f6b5c;background:#eaf5f2} .ok{border-color:#11734b;background:#e3f4ea} .wait{border-color:#b98900;background:#fdf2d6} .no{border-color:#a52a1e;background:#fbe9e6}
svg{position:absolute;inset:0}"""


CREDIT = "© 2026 Mehmet Ayaz · Portotify · CC BY 4.0 · github.com/Portotify/public-services-ai-research"


def page(body, t):
    return f'<!DOCTYPE html><html lang="{("tr", "en")[t]}"><meta charset="utf-8"><style>{CSS}</style><body>{body}</body></html>'


def share(key, t):
    """(0..1, "49/50 · 98%") from the record; the percentage never stands without its count."""
    k, n = M[key]["count"], M[key]["of"]
    p = f"{100 * k / n:.1f}".removesuffix(".0")
    return k / n, f"{k}/{n} · " + (f"%{p.replace('.', ',')}" if t == 0 else f"{p}%")


def bars(groups, t):
    out = []
    for label, key in groups:
        if key is None:
            out.append(f'<div class="sec">{html.escape(label[t])}</div>')
            continue
        rows = ""
        for m, color, _ in METHODS:
            v, text = share(key.format(m), t)
            rows += f'<div class="b{" me" if m == METHODS[0][0] else ""}"><s style="width:{v * 860:.1f}px;background:{color}"></s><span>{text}</span></div>'
        out.append(f'<div class="g"><b>{html.escape(label[t])}</b><div class="plot">{rows}</div></div>')
    return "".join(out)


def legend(t):
    return '<div class="legend">' + "".join(f'<span><i style="background:{c}"></i>{n[t]}</span>' for _, c, n in METHODS) + "</div>"


ATTR = ("Model: Bilge-embedding-1B, TÜBİTAK BİLGEM. Built with Bilge. Bağımsız araştırma; TÜBİTAK ile ortaklık veya onay yoktur. Vakalar sentetiktir, doğru cevapları uzman onaylamamıştır; anlamlılık testi yapılmadı.",
        "Model: Bilge-embedding-1B, TÜBİTAK BİLGEM. Built with Bilge. Independent research; no partnership with or approval from TÜBİTAK. Synthetic cases; correct answers not validated by experts; no significance test.")


def results(t):
    k, n = M["combined.bilge_embedding_1b.top1"]["count"], M["combined.bilge_embedding_1b.top1"]["of"]
    title = (f"BİLGE, {n} talebin {k}'unda doğru hizmeti ilk sıraya koydu", f"BİLGE ranked the correct service first in {k} of {n} requests")[t]
    sub = ("İlk sırada doğru hizmet (Top-1). Türkçe kamu hizmeti talepleri, üç yöntem, aynı vakalar.", "Correct service ranked first (Top-1). Turkish public service requests, three methods, same cases.")[t]
    g = [(("Hangi alanda aranacağı modele söylenmeden, 50 normal talep", "Without telling the model which domain to search, 50 normal requests"), None), (("50 hizmet birlikte", "50 services together"), "combined.{}.top1"),
         (("Alanlar ayrı ayrı, her birinde 10 hizmet ve 40 normal talep (farklı vakalar)", "Domains measured separately, 10 services and 40 normal requests each (different cases)"), None)]
    return page(f"<h1>{title}</h1><p class=sub>{sub}</p>{legend(t)}{bars(g + [(n, d + '.{}.top1') for d, n in DOMAINS.items()], t)}<p class=foot>{ATTR[t]}<br>{CREDIT}</p>", t)


def improvement(t):
    title = ("İyileştirme potansiyeli bulunan alanlar", "Areas for Further Improvement")[t]
    sub = ("BİLGE'nin başka bir yöntemin gerisinde kaldığı veya çok sayıda normal talebi geri çevirdiği ölçümler.", "Measurements where BİLGE was behind another method or turned away many normal requests.")[t]
    g = [(("Yüksek olan daha iyi", "Higher is better"), None),
         (("Birden fazla hizmet: hepsi ilk beşte", "More than one service: all in the top five"), "combined.{}.multi5"),
         (("Eğitim: ilk sırada doğru hizmet", "Education: correct service ranked first"), "education.{}.top1"),
         (("Sosyal Güvenlik: ilk üçte doğru hizmet", "Social Security: correct service in the top three"), "social_security.{}.hit3"),
         (("Düşük olan daha iyi", "Lower is better"), None),
         (("50 hizmet: geri çevrilen normal talep", "50 services: normal requests turned away"), "combined.{}.a.false_rejection"),
         (("Sağlık: geri çevrilen normal talep", "Health: normal requests turned away"), "health.{}.a.false_rejection"),
         (("Belediye: kabul edilen belirsiz veya kapsam dışı talep", "Municipality: unclear or out-of-scope requests accepted"), "municipal.{}.a.false_acceptance")]
    extra = (" Geri çevirme ve kabul, temkinli eşikle (ayar A) ölçüldü. 70 talebin 20'si birden fazla hizmet gerektirir.", " Turned away and accepted: cautious threshold (setting A). 20 of the 70 requests need more than one service.")[t]
    return page(f"<h1>{title}</h1><p class=sub>{sub}</p>{legend(t)}{bars(g, t)}<p class=foot>{ATTR[t]}{extra}<br>{CREDIT}</p>", t)


def flow(t):
    def box(x, y, w, h, cls, small, head, text):
        s = f"<small>{small[t]}</small>" if small else ""
        return f'<div class="x {cls}" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px">{s}<h2>{head[t]}</h2><p>{text[t]}</p></div>'

    def arrow(*p):
        return f'<polyline points="{" ".join(f"{x},{y}" for x, y in p)}" fill="none" stroke="#4b5965" stroke-width="3" marker-end="url(#a)"/>'
    b = [box(80, 168, 250, 168, "", None, ("Vatandaşın talebi", "Citizen's request"), ("“Depozito iademi almak istiyorum.”", "“I want to get my deposit back.”")),
         box(396, 168, 280, 168, "bilge", ("BİLGE", "BİLGE"), ("Ne isteniyor?", "What is being asked?"), ("Talebi anlar, hizmeti bulur. Yetkisi yoktur.", "Understands the request and finds the service. Has no authority.")),
         box(742, 168, 778, 168, "gov", ("PORTOTIFY", "PORTOTIFY"), ("Bu işlem yapılabilir mi?", "May this action be taken?"), ("Vatandaş onayladıktan sonra bakar: bu kişi için, bu tutarı karşılayan, şu anda geçerli bir yetki var mı?", "After the citizen confirms, it checks: is there a currently valid authority that covers this person and this amount?")),
         box(396, 396, 280, 176, "wait", None, ("Emin değil", "Not sure enough"), ("Netleştirme istenir. İzin istenmez.", "Clarification is needed. No permit is requested.")),
         box(742, 396, 246, 176, "ok", None, ("İzin verildi", "Permit issued"), ("Tek kullanımlık ve kısa süreli.", "Single use, short-lived.")),
         box(1008, 396, 246, 176, "wait", None, ("İnsan onayı gerekiyor", "Human approval required"), ("Yetkili kişi karar vermeden izin oluşmaz.", "No permit until an authorised person decides.")),
         box(1274, 396, 246, 176, "no", None, ("İzin verilmedi", "Permit refused"), ("İşlem yapılmaz.", "The action is not taken.")),
         box(742, 640, 246, 152, "gov", ("PORTOTIFY", "PORTOTIFY"), ("Yetkiye yeniden bakar", "Checks authority again"), ("İzin kullanılırken.", "When the permit is used.")),
         box(1054, 640, 220, 152, "ok", None, ("Hâlâ geçerli", "Still valid"), ("İşlem bir kez yapılır.", "The action is taken once.")),
         box(1300, 640, 220, 152, "no", None, ("İptal edilmiş", "Revoked"), ("İşlem durdurulur.", "The action is stopped.")),
         f'<div class="x gov" style="left:80px;top:640px;width:596px;height:152px"><h2>{("İmzalı kanıt", "Signed evidence")[t]}</h2><p>'
         + ("Her karar, kullanım ve kullanım anındaki ret Ed25519 ile imzalanır. Portotify'dan ayrı bir doğrulayıcı kontrol edebilir. İmza kanıttır, yetki değildir.",
            "Every decision, use and refusal at the moment of use is signed with Ed25519 and can be checked by a verifier separate from Portotify. A signature is evidence, not authority.")[t] + "</p></div>"]
    a = [arrow((330, 253), (388, 253)), arrow((676, 253), (734, 253)), arrow((536, 336), (536, 388)), arrow((865, 336), (865, 388)), arrow((1131, 336), (1131, 388)), arrow((1397, 336), (1397, 388)),
         arrow((865, 572), (865, 632)), arrow((988, 716), (1046, 716)), arrow((1021, 716), (1021, 606), (1410, 606), (1410, 632))]
    title = ("Modelin anlaması, işlemin yapılabileceği anlamına gelmez", "Understanding a request does not mean the action may be taken")[t]
    sub = ("BİLGE ve Portotify ile doğrulanabilir işlem yönetişimi", "Verifiable action governance with BİLGE and Portotify")[t]
    foot = ("Yerel gösterim: sentetik veri, para hareketi yok. Portotify'ın gösterimidir, TÜBİTAK ürünü veya ortaklığı değildir. Model: Bilge-embedding-1B, TÜBİTAK BİLGEM. Built with Bilge. İmzalı kayıt, önerinin hangi modelden geldiğini kanıtlamaz.",
            "Local demonstration: synthetic data, no money moves. A Portotify demonstration, not a TÜBİTAK product or partnership. Model: Bilge-embedding-1B, TÜBİTAK BİLGEM. Built with Bilge. The signed record does not prove which model made the proposal.")[t]
    svg = '<svg width="1600" height="900"><defs><marker id="a" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0L10 5L0 10z" fill="#4b5965"/></marker></defs>' + "".join(a) + "</svg>"
    return page(f"<h1>{title}</h1><p class=sub>{sub}</p>{svg}{''.join(b)}<p class=foot>{foot}<br>{CREDIT}</p>", t)


def signature(t):
    demo = ROOT / "demonstration"
    issued, refused = [r["signedPayload"] for r in json.loads((demo / "evidence/4-authority-revoked-later.json").read_text(encoding="utf-8"))["records"]]
    clock = lambda x: f"{datetime.datetime.fromisoformat(x):%H:%M:%S.%f}"[:-3] + " UTC"  # noqa: E731

    def verifier(name):
        return subprocess.run([sys.executable, "-I", "-B", str(demo / "verifier/verify_portotify_capsule.py"), str(demo / f"evidence/{name}.json"), str(demo / "evidence/research-test-key.TEST.pub")],
                              capture_output=True, text=True, encoding="utf-8").stdout.strip()
    good, changed = verifier("4-authority-revoked-later"), verifier("4-authority-revoked-later.CHANGED-COPY")
    assert good.startswith("SIGNATURES: VERIFIED (2)") and changed == "FAILED: signature_mismatch"

    def box(x, cls, time, head, text, w=420):
        return f'<div class="x {cls}" style="left:{x}px;top:168px;width:{w}px;height:162px"><small>{time}</small><h2>{head[t]}</h2><p>{text[t]}</p></div>'

    def lane(y, name, parts):
        return f'<b style="position:absolute;left:80px;top:{y + 7}px;font-size:20px">{name[t]}</b>' + "".join(
            f'<div style="position:absolute;left:{x}px;top:{y}px;width:{w}px;height:40px;border-radius:8px;background:{bg};border:2px solid {line};padding:5px 14px;font-size:18px;font-weight:600;white-space:nowrap">{text[t]}</div>' for x, w, bg, line, text in parts)

    def panel(x, w, head, body):
        return f'<div class="x" style="left:{x}px;top:566px;width:{w}px;height:224px"><h2>{head[t]}</h2>{body}</div>'
    code = lambda x: f'<pre style="font:18px/1.5 Consolas,monospace;background:#f4f7f8;border-radius:6px;padding:10px 12px;margin-top:8px">{html.escape(x)}</pre>'  # noqa: E731
    green, red = ("#e3f4ea", "#11734b"), ("#fbe9e6", "#a52a1e")
    body = box(80, "ok", clock(issued["detail"]["issued_at"]), ("İzin verildi", "Permit issued"), ("1. imzalı kayıt. Portotify kararı Ed25519 ile imzaladı.", "Signed record 1. Portotify signed the decision with Ed25519."))
    body += box(590, "wait", clock(refused["detail"]["grant"]["revoked_at"]), ("Yetki iptal edildi", "Authority revoked"), ("Yönetici yetkiyi kapattı. İzni kimse geri çekmedi.", "The administrator closed the authority. Nobody withdrew the permit."))
    body += box(1100, "no", clock(refused["observed_at"]), ("Kullanım reddedildi", "Use refused"), ("2. imzalı kayıt. Portotify yetkiye yeniden baktı ve işlemi durdurdu.", "Signed record 2. Portotify checked the authority again and stopped the action."))
    body += lane(366, ("İznin imzası", "Permit signature"), [(290, 1230, *green, ("Geçerli", "Valid"))])
    body += lane(424, ("İznin süresi", "Permit period"), [(290, 1230, *green, (f"Dolmadı, bitişi {clock(issued['detail']['expires_at'])}", f"Not expired, until {clock(issued['detail']['expires_at'])}"))])
    body += lane(482, ("Yetki", "Authority"), [(290, 506, *green, ("Geçerli", "Valid")), (800, 720, *red, ("İptal edilmiş: işlem yapılmaz", "Revoked: the action is not taken"))])
    body += panel(80, 470, ("Bağımsız doğrulayıcı, ayrı süreçte", "Independent verifier, separate process"), code(good))
    body += panel(570, 440, ("Aynı dosya, tutarı 0,01 TL değişik", "Same file, amount changed by TRY 0.01"), code(changed) + "<p style='margin-top:10px'>" + ("Tek bir değişiklik imzayı geçersiz kılar.", "One change makes the signature invalid.")[t] + "</p>")
    body += panel(1030, 490, ("İmza neyi göstermez", "What a signature does not show"), "<p>" + ("Yetki verildiğini, paranın gittiğini, öneriyi hangi modelin yaptığını veya eksik bir kayıt olup olmadığını göstermez. Model cevabı ile imzalı kayıt arasında kriptografik bağ yoktur.",
             "It does not show that there is authority, that money moved, which model made the proposal or whether a record is missing. There is no cryptographic link between the model's answer and the signed record.")[t] + "</p>")
    arrows = "".join(f'<polyline points="{a},249 {b},249" fill="none" stroke="#4b5965" stroke-width="3" marker-end="url(#a)"/>' for a, b in ((500, 582), (1010, 1092)))
    svg = '<svg width="1600" height="900"><defs><marker id="a" viewBox="0 0 10 10" refX="7" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0L10 5L0 10z" fill="#4b5965"/></marker></defs>' + arrows + "</svg>"
    title = ("İmza geçerli kaldı, yetki kalmadı", "The signature stayed valid. The authority did not.")[t]
    sub = ("Yerel gösterimin dördüncü durumu. Saatler imzalı kayıtlardan okundu; çubuklar ölçekli değildir.", "Situation 4 of the local demonstration. Times are read from the signed records; the bars are not to scale.")[t]
    foot = ("Yerel araştırma anahtarıyla imzalandı; Portotify'ın production imzası değildir. Sentetik veri, para hareketi yok. Portotify'ın gösterimidir, TÜBİTAK ürünü veya ortaklığı değildir. Model: Bilge-embedding-1B, TÜBİTAK BİLGEM. Built with Bilge.",
            "Signed with a local research key, not a Portotify production signature. Synthetic data, no money moved. A Portotify demonstration, not a TÜBİTAK product or partnership. Model: Bilge-embedding-1B, TÜBİTAK BİLGEM. Built with Bilge.")[t]
    return page(f"<h1>{title}</h1><p class=sub>{sub}</p>{svg}{body}<p class=foot>{foot}<br>{CREDIT}</p>", t)


OUT.mkdir(exist_ok=True)
browser = chrome()
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
    for name, draw in (("1-results", results), ("2-flow", flow), ("3-areas-for-improvement", improvement), ("4-signature-and-authority", signature)):
        for t, lang in enumerate(("tr", "en")):
            src, png = pathlib.Path(tmp) / f"{name}.{lang}.html", OUT / f"{name}.{lang}.png"
            src.write_text(draw(t), encoding="utf-8")
            subprocess.run([browser, "--headless=new", f"--user-data-dir={tmp}/profile", "--no-first-run", "--hide-scrollbars", "--force-device-scale-factor=2", "--window-size=1600,900",
                            f"--screenshot={png}", src.as_uri()], check=True, capture_output=True, timeout=90)
            print(png.name)

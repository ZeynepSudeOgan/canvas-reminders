# canvas-reminders

**Canvas** ödevlerini, quizlerini ve sınav duyurularını otomatik olarak **macOS Anımsatıcılar ve Takvim** uygulamalarına ekler.

Her şey kendi Mac'inde çalışır ve sadece kendi Canvas'ınla konuşur. Sunucu yok, üçüncü taraf servis yok, bağımlılık yok (sadece Python standart kütüphanesi).

## Ne yapar?

- Canvas planlayıcısındaki yaklaşan ödevleri, quizleri ve tartışmaları okur. Her birini bitiş tarihiyle bir hatırlatıcı ve bir takvim etkinliği olarak ekler.
- **Duyuruları da okur.** Hoca "Quiz this Friday at 10:30" ya da "Midterm exam on December 18" yazdığında etkinliği bulur, tarihi hesaplar ve ekler.
- Duyuru bir quiz/sınav/son tarihten bahsediyor ama kullanılabilir bir tarih vermiyorsa, duyuruya bağlantı veren (tarihsiz) bir hatırlatıcı bırakır. Böylece hiçbir şey gözden kaçmaz.
- Teslim ettiğin ödevleri, *cancelled / postponed* (iptal / ertelendi) yazan duyuruları ve geçmiş tarihleri atlar.
- Aynı şeyi iki kez eklemez (yerel SQLite dosyası: `~/.canvas_sync.db`).

## Gereksinimler

- Python 3.9 veya üzeri olan bir macOS (`python3 --version`)
- Bir Canvas hesabı ve erişim token'ı oluşturma izni (bazı üniversiteler bunu kapatır)

## Hızlı başlangıç

```bash
git clone https://github.com/ZeynepSudeOgan/canvas-reminders.git ~/canvas-reminders
cd ~/canvas-reminders
./install.sh
```

Kurulum scripti Canvas adresini ve token'ı sorar, token'ı **macOS Anahtar Zinciri'ne (Keychain)** kaydeder, bağlantıyı kuru çalıştırmayla (dry run) test eder ve her 15 dakikada bir senkronize eden bir arka plan işi kurar.

Token'ı Canvas'ta şuradan oluştur: **Account → Settings → Approved Integrations → New Access Token**.

Klasörü Downloads, Desktop ve Documents dışında tut. Arka plan işleri ekstra izin olmadan bu klasörleri okuyamaz.

### Önce elle dene

```bash
export CANVAS_URL=https://canvas.university.edu
export CANVAS_TOKEN=...                  # ya da Keychain'e koy, aşağıya bak
python3 canvas_sync.py --dry-run         # neyi ekleyeceğini yazdırır, hiçbir şeyi değiştirmez
python3 canvas_sync.py                   # gerçekten ekler
```

Token önce `CANVAS_TOKEN` değişkeninden, tanımlı değilse Keychain'deki `canvas_sync` kaydından okunur:

```bash
security add-generic-password -a "$USER" -s canvas_sync -w   # token'ı sorar
```

## Duyuru tespiti nasıl çalışır?

Sadece İngilizce. Son 7 günün her duyurusunda şu kelimeleri arar: `quiz`, `midterm`, `final exam`, `exam`, `test`, `presentation`, `demo / defense / viva`, `deadline`, `due`, `submit / submission`.

Tarihler, duyurunun **yayınlandığı güne göre** hesaplanır:

| Metin | Sonuç (Perşembe 10 Aralık 2026'da yayınlandıysa) |
|---|---|
| "Quiz on Friday" | Cum 11 Aralık, tüm gün |
| "Quiz this Friday at 10:30" | Cum 11 Aralık, 10:30 |
| "Midterm next Monday, 14:00" | Pzt 14 Aralık, 14:00 |
| "Final exam is on December 28 at 2 pm" | Pzt 28 Aralık, 14:00 |
| "Project due 20 December" | Paz 20 Aralık, tüm gün |
| "Presentations on 18/12" | Cum 18 Aralık, tüm gün |
| "Quiz tomorrow" | Cum 11 Aralık, tüm gün |
| "Don't forget the deadline" | tarihsiz hatırlatıcı |
| "Friday quiz is cancelled" | atlanır |

Temel kurallar: Yalın bir gün adı ("Friday") bir *sonraki* o günü anlatır, hiçbir zaman bugünü değil. "next Friday" bir sonraki haftanın Cuma'sıdır. Sayısal tarihler gün/ay olarak okunur (`--mdy` ay/gün yapar). Tüm gün etkinliklerinin hatırlatıcısı 09:00'a kurulur.

Bu yapay zekâ değil, anahtar kelime eşleştirmesidir. Nadiren alışılmadık bir ifadeyi kaçırabilir ya da yanlış tarih seçebilir, bu yüzden Anımsatıcılar'a düşenlere göz at. Neyi yakaladığını tam olarak görmek için `--dry-run` çalıştır.

## Yapılandırma

| Ortam değişkeni | Varsayılan | Anlamı |
|---|---|---|
| `CANVAS_URL` | zorunlu | örn. `https://canvas.university.edu` |
| `CANVAS_TOKEN` | Keychain'deki `canvas_sync` kaydı | erişim token'ın |
| `CANVAS_REMINDERS_LIST` | `Canvas` | eklenecek Anımsatıcılar listesi (yoksa oluşturulur) |
| `CANVAS_CALENDAR` | `Canvas` | eklenecek Takvim (yoksa oluşturulur) |
| `CANVAS_SYNC_DB` | `~/.canvas_sync.db` | eklenen öğelerin hatırlandığı dosya |
| `CANVAS_SYNC_INTERVAL` | `900` | çalışmalar arası saniye (sadece kurulum scripti) |

Seçenekler: `--dry-run`, `--no-announcements`, `--announcement-days N`, `--mdy`.

## Gizlilik ve güvenlik

- Token Keychain'de saklanır, hiçbir dosyada durmaz ve sadece senin Canvas adresine HTTPS üzerinden gönderilir.
- Script `http://` adreslerini reddeder ve sayfalama bağlantılarını başka bir sunucuya takip etmez.
- Duyuru metni sadece desenlerle eşleştirilir, hiçbir zaman çalıştırılmaz. Başlıklar AppleScript'e koda eklenerek değil, argüman olarak geçirilir.
- Token'ını asla commit'leme. `.gitignore` dosyası `.env`, `*.db` ve logları dışarıda tutar. Bir token sızarsa Canvas'ta sil (Account → Settings) ve yenisini oluştur.

Her şeyi kaldırmak için: `./uninstall.sh`.

## Sorun giderme

- **`CERTIFICATE_VERIFY_FAILED`**: python.org'dan kurulan Python sertifikaları varsayılan olarak yüklemez. `/Applications/Python*/Install\ Certificates.command` komutunu ya da `python3 -m pip install certifi` komutunu çalıştır (certifi varsa script otomatik kullanır).
- **`401`**: token yanlış ya da süresi dolmuş. Canvas'ta yeni bir tane oluştur.
- **Kurulumdan sonra hiçbir şey görünmüyor**: `~/Library/Logs/canvas-reminders.log` dosyasına bak. macOS isterse Anımsatıcılar/Takvim erişimine izin ver (Sistem Ayarları → Gizlilik ve Güvenlik → Otomasyon).
- **Token oluşturamıyorum**: bazı okullar bunu kapatır. Bu araç yerine Canvas'ın takvim akışını (Calendar → Calendar Feed) Takvim uygulamasına abone olarak ekleyebilirsin.

## Sınırlamalar

- Bir öğretmen öğe eklendikten sonra bitiş tarihini değiştirirse güncellenmez.
- Sadece öğrenci olarak kayıtlı olduğun derslerin duyuruları ve planlayıcı öğeleri okunur.
- Google Classroom desteği planlanıyor.

## Geliştirme

```bash
python3 -m unittest discover -s tests -v
```

## Lisans

MIT

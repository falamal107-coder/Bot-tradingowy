import os, time, sys, json, requests, threading
from datetime import datetime
from dotenv import load_dotenv
from utils import wczytaj_json, zapisz_json_atomic, setup_logger, FOLDER_RAM, ZarzadcaStanu
from requests.adapters import HTTPAdapter

# ============================================================
# 🐕 WATCHDOG V61.0.4 | SOLANA DEFI EDITION (HEARTBEAT FIX 💓)
# ============================================================
INTERWAL_SPRAWDZENIA = 30    

katalog_skryptu  = os.path.dirname(os.path.abspath(__file__))

PLIK_STANU_RYNKU = os.path.join(FOLDER_RAM, 'stan_rynku.json')
PLIK_WYTYCZNYCH  = os.path.join(FOLDER_RAM, 'wytyczne_wywiadu.json')
PLIK_LOGU        = os.path.join(katalog_skryptu, 'watchdog_defi.log')
PLIK_LOGU_WYWIAD = os.path.join(katalog_skryptu, 'wywiad_defi.log') # <--- NOWY CEL NASŁUCHU
PLIK_BUNTU       = os.path.join(katalog_skryptu, 'bunt_maszyn.json')

load_dotenv(os.path.join(katalog_skryptu, '.ola.env')) 
load_dotenv(os.path.join(katalog_skryptu, '.defi.env')) 

log = setup_logger('WATCHDOG', PLIK_LOGU)

TELEGRAM_TOKEN   = os.getenv('TELEGRAM_TOKEN') or os.getenv('TELEGRAM_TOKEN_SNAJPER')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID') or os.getenv('TELEGRAM_CHAT_ID_SNAJPER')

telegram_session = requests.Session()
adapter = HTTPAdapter(pool_connections=10, pool_maxsize=10)
telegram_session.mount('https://', adapter)

stan_buntu = ZarzadcaStanu(PLIK_BUNTU, 5.0, {})

ostatnie_alerty: dict = {}
COOLDOWN_ALERTU = 600  
MAX_WIEK_BUNTU_SEC = 43200 

def wyslij_telegram(wiadomosc: str, klucz_alertu: str = ""):
    if klucz_alertu:
        ostatni = ostatnie_alerty.get(klucz_alertu, 0)
        if time.time() - ostatni < COOLDOWN_ALERTU:
            return
        ostatnie_alerty[klucz_alertu] = time.time()

    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID: 
        return

    def _send():
        try:
            telegram_session.post(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
                data={"chat_id": TELEGRAM_CHAT_ID, "text": wiadomosc.replace('_', '\\_'), "parse_mode": "Markdown"}, 
                timeout=10
            )
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True).start()

def sprawdz_proces(plik_logu: str, zapasowy: str, max_wiek: int):
    plik = os.path.join(katalog_skryptu, plik_logu)
    plik_zap = os.path.join(katalog_skryptu, zapasowy) if zapasowy else None
    sciezka = plik_zap if not os.path.exists(plik) and plik_zap and os.path.exists(plik_zap) else plik

    if not os.path.exists(sciezka):
        return False, f"Brak logu"
    try:
        wiek = time.time() - os.path.getmtime(sciezka)
        if wiek > max_wiek:
            return False, f"Nieaktywny od {int(wiek)}s"
        return True, f"Aktywny ({int(wiek)}s temu)"
    except OSError as e:
        return False, f"Błąd: {e}"

def sprawdz_wywiad():
    # 🛠️ NOWY SYSTEM PULSU: Sprawdzamy główny log Wywiadu, a nie ciężkie pliki danych
    if not os.path.exists(PLIK_LOGU_WYWIAD):
        return False, "Brak logu pulsacyjnego (wywiad_defi.log)"
    try:
        wiek = time.time() - os.path.getmtime(PLIK_LOGU_WYWIAD)
        if wiek > 120:
            return False, f"Wywiad zawieszony (Brak pulsu od {int(wiek)}s)"
        return True, f"Aktywny (Puls {int(wiek)}s temu)"
    except OSError:
        return False, "Błąd odczytu pulsu"

def patrol():
    wyslij_telegram("🐕 *WATCHDOG uruchomiony*\nMonitoruję sztab bojowy SOLANA DEFI.", "watchdog_start")
    while True:
        teraz = datetime.now().strftime('%H:%M:%S')
        problemy = []
        os.system('clear')
        print(f"\033[96m🐕 WATCHDOG V61.0.4 (Solana DeFi) | HEARTBEAT FIX 💓 | {teraz}\033[0m")
        print("=" * 65)

        teraz_ts = time.time()
        stare_klucze = [k for k, v in ostatnie_alerty.items() if teraz_ts - v > 3600]
        for k in stare_klucze:
            del ostatnie_alerty[k]

        boty = [
            ("SNAJPER",  "snajper_activity.lock", "snajper_defi.log",      60),
            ("GENERAŁ",  "general_defi.log",      None,                   120),
            ("ANALITYK", "analityk_defi.log",     None,                   120),
            ("SOKÓŁ",    "sokol_defi.log",        None,                   120),
            ("WYROCZNIA","wyrocznia_defi.log",    None,                   120),
        ]
        for nazwa, log_plik, zap, max_w in boty:
            zyje, m = sprawdz_proces(log_plik, zap, max_w)
            print(f" {'✅' if zyje else '⚠️'} {nazwa:<9} | {m}")
            if not zyje:
                problemy.append(f"{nazwa}: {m}")
                wyslij_telegram(f"⚠️ *ALERT: {nazwa} nieaktywny*\n`{m}`", f"bot_martwy_{nazwa}")

        wywiad_zyje, msg_wywiad = sprawdz_wywiad()
        print(f" {'✅' if wywiad_zyje else '⚠️'} WYWIAD    | {msg_wywiad}")
        if not wywiad_zyje:
            problemy.append(f"WYWIAD: {msg_wywiad}")
            wyslij_telegram(f"⚠️ *ALERT: WYWIAD ZAWIÓDŁ*\n`{msg_wywiad}`", "bot_martwy_wywiad")

        try:
            bunt = stan_buntu.pobierz()
            czas_buntu = float(bunt.get('ts', 0))
            wiek_buntu = time.time() - czas_buntu
            if czas_buntu > 0 and wiek_buntu < MAX_WIEK_BUNTU_SEC:
                if wiek_buntu > (MAX_WIEK_BUNTU_SEC - 1800):
                    print(f" 🚨 BUNT MASZYN | Aktywny od {int(wiek_buntu/3600)}h — utknął!")
                    wyslij_telegram("🚨 *BUNT MASZYN (KILLSWITCH) utknął!*\nSprawdź system.", "bunt_za_dlugi")
                else:
                    print(f" ⚠️  BUNT MASZYN | Aktywny (~{int((MAX_WIEK_BUNTU_SEC - wiek_buntu)/3600)} godzin do końca)")
            else:
                print(f" ✅ BUNT MASZYN  | Nieaktywny (System odblokowany)")
        except Exception as e:
            pass

        print("=" * 65)
        if not problemy:
            print(f" 💚 SYSTEM ZDROWY — Wszystkie boty aktywne on-chain")
        else:
            print(f" 🔴 PROBLEMY ({len(problemy)}):")
            for p in problemy:
                print(f"   • {p}")
        print(f"\n⏳ Sprawdzam za {INTERWAL_SPRAWDZENIA}s")
        time.sleep(INTERWAL_SPRAWDZENIA)

if __name__ == "__main__":
    try:
        patrol()
    except KeyboardInterrupt:
        sys.exit(0)

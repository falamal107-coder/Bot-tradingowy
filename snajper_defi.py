import os, time, sys, requests, threading, asyncio, gc, random, shutil, re, itertools
from datetime import datetime, timedelta
from dotenv import load_dotenv
from utils import wczytaj_json, zapisz_json_atomic, setup_logger, FOLDER_RAM, ZarzadcaStanu
import zmq
from requests.adapters import HTTPAdapter
from solders.keypair import Keypair
import base58

try:
    if sys.stdout.encoding != 'utf-8':
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

# ============================================================
# 🔫 SNAJPER V61.1.0 | SOLANA DEFI EDITION (LIVE CLOCK ⏱️)
# ============================================================
TRYB_DRY_RUN = True  

MAX_LONG = 3
CZAS_COOLDOWN = 5.3
PROWIZJA_PROC = 0.005 
DOMYSLNA_WALUTA_QUOTE = 'USDC' 

katalog_skryptu = os.path.dirname(os.path.abspath(__file__))
PLIK_SYGNALOW = os.path.join(FOLDER_RAM, 'sygnaly.json')
PLIK_ROZKAZOW = os.path.join(FOLDER_RAM, 'rozkazy.json')
PLIK_STANU_RYNKU = os.path.join(FOLDER_RAM, 'stan_rynku.json')
PLIK_FILTROW = os.path.join(FOLDER_RAM, 'filtry_taktyczne.json')
PLIK_ML_PREDYKCJI = os.path.join(FOLDER_RAM, 'ml_predykcja.json')
PLIK_TARCZY = os.path.join(FOLDER_RAM, 'tarcza_generala.json')  
PLIK_CEN_ZAKUPU = os.path.join(katalog_skryptu, 'ceny_zakupu.json')
PLIK_HISTORII = os.path.join(katalog_skryptu, 'historia_zamknieta.json')
FOLDER_HISTORII = os.path.join(katalog_skryptu, 'historia_transakcji')
FOLDER_ARCHIWUM_ODRZUTOW = os.path.join(katalog_skryptu, 'archiwum_odrzutow')
FOLDER_CHLODNI = os.path.join(katalog_skryptu, 'archiwum_optymalizatora')
PLIK_BLOKAD = os.path.join(katalog_skryptu, 'blokady.json')
PLIK_LOGU = os.path.join(katalog_skryptu, 'snajper_defi.log')
PLIK_AKTYWNOSCI = os.path.join(katalog_skryptu, 'snajper_activity.lock')
PLIK_BUNTU = os.path.join(katalog_skryptu, 'bunt_maszyn.json')

load_dotenv(os.path.join(katalog_skryptu, '.ola.env'))
load_dotenv(os.path.join(katalog_skryptu, '.defi.env'))
log = setup_logger('SNAJPER', PLIK_LOGU)

TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN') or os.getenv('TELEGRAM_TOKEN_SNAJPER')
TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID') or os.getenv('TELEGRAM_CHAT_ID_SNAJPER')
_telegram_session = requests.Session()
_t_adapter = HTTPAdapter(pool_connections=5, pool_maxsize=5)
_telegram_session.mount('https://', _t_adapter)

def wyslij_telegram(w):
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        return
    def _send():
        try:
            _telegram_session.post(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
                data={"chat_id": TELEGRAM_CHAT_ID, "text": w.replace('_', '\\_'), "parse_mode": "Markdown"},
                timeout=5
            )
        except Exception:
            pass
    threading.Thread(target=_send, daemon=True).start()

stan_zakupow = ZarzadcaStanu(PLIK_CEN_ZAKUPU, 1.0, {})
stan_rozkazow = ZarzadcaStanu(PLIK_ROZKAZOW, 1.0, [])
stan_stanu_rynku = ZarzadcaStanu(PLIK_STANU_RYNKU, 5.0, {})
stan_filtrow = ZarzadcaStanu(PLIK_FILTROW, 5.0, {})
stan_ml = ZarzadcaStanu(PLIK_ML_PREDYKCJI, 5.0, {})
stan_tarczy = ZarzadcaStanu(PLIK_TARCZY, 5.0, {})
stan_blokad = ZarzadcaStanu(PLIK_BLOKAD, 2.0, {})
stan_buntu = ZarzadcaStanu(PLIK_BUNTU, 5.0, {})

PORTFEL_KLUCZ = None
PORTFEL_ADRES = None

def zainicjuj_portfel():
    global PORTFEL_KLUCZ, PORTFEL_ADRES
    secret_key_base58 = os.getenv("SOLANA_PRIVATE_KEY")
    if secret_key_base58:
        try:
            PORTFEL_KLUCZ = Keypair.from_bytes(base58.b58decode(secret_key_base58))
            PORTFEL_ADRES = str(PORTFEL_KLUCZ.pubkey())
        except Exception:
            pass

def safe_float(val, domyslny=0.0):
    if val is None:
        return domyslny
    try:
        return float(val)
    except Exception:
        return domyslny

def zapisz_odrzut_radarowy(sygnal, powod):
    try:
        teraz = time.time()
        dt = datetime.fromtimestamp(teraz)
        sciezka = os.path.join(FOLDER_ARCHIWUM_ODRZUTOW, dt.strftime("%Y-%m-%d"), dt.strftime("%H_00"))
        os.makedirs(sciezka, exist_ok=True)
        plik = os.path.join(sciezka, 'odrzuty.json')
        sygnal['analiza_analityka'] = {'powod_odrzucenia': f"RADAR SNAJPERA: {powod}"}
        sygnal['timestamp'] = teraz 
        obecne = wczytaj_json(plik, domyslny=[])
        obecne.append(sygnal)
        zapisz_json_atomic(plik, obecne[-3000:]) 
    except Exception:
        pass

def zapisz_historie(transakcja):
    teraz = time.time()
    historia = wczytaj_json(PLIK_HISTORII, domyslny=[])
    historia.append(transakcja)
    historia = [t for t in historia if t.get('ts_sprzedazy', teraz) >= (teraz - 172800)]
    zapisz_json_atomic(PLIK_HISTORII, historia)
    try:
        dt = datetime.fromtimestamp(teraz)
        sciezka = os.path.join(FOLDER_HISTORII, dt.strftime("%Y-%m-%d"), dt.strftime("%H_00"))
        os.makedirs(sciezka, exist_ok=True)
        plik_hist = os.path.join(sciezka, 'zamkniete.json')
        obecne = wczytaj_json(plik_hist, domyslny=[])
        obecne.append(transakcja)
        zapisz_json_atomic(plik_hist, obecne)
    except Exception:
        pass

def zarzadzaj_archiwum_transakcji():
    if not os.path.exists(FOLDER_HISTORII):
        return
    teraz = datetime.now()
    limit_48h = teraz - timedelta(hours=48)
    os.makedirs(FOLDER_CHLODNI, exist_ok=True)
    try:
        for nazwa_dnia in os.listdir(FOLDER_HISTORII):
            sciezka_dnia = os.path.join(FOLDER_HISTORII, nazwa_dnia)
            if not os.path.isdir(sciezka_dnia):
                continue
            for nazwa_godziny in os.listdir(sciezka_dnia):
                sciezka_godziny = os.path.join(sciezka_dnia, nazwa_godziny)
                if not os.path.isdir(sciezka_godziny):
                    continue
                godzina_str = nazwa_godziny.split('_')[0] 
                try:
                    data_folderu = datetime.strptime(f"{nazwa_dnia} {godzina_str}", "%Y-%m-%d %H")
                except Exception:
                    continue
                if data_folderu <= limit_48h.replace(minute=0, second=0, microsecond=0):
                    docelowy_dzien = os.path.join(FOLDER_CHLODNI, f"transakcje_{nazwa_dnia}")
                    os.makedirs(docelowy_dzien, exist_ok=True)
                    docelowa_godzina = os.path.join(docelowy_dzien, nazwa_godziny)
                    if not os.path.exists(docelowa_godzina):
                        shutil.move(sciezka_godziny, docelowa_godzina)
                    else:
                        shutil.rmtree(sciezka_godziny, ignore_errors=True)
    except Exception:
        pass

def serce_snajpera():
    ostatnie_sprzatanie = 0
    while True:
        try:
            now = time.time()
            if not os.path.exists(PLIK_LOGU):
                open(PLIK_LOGU, 'a').close()
            os.utime(PLIK_LOGU, None)
            if not os.path.exists(PLIK_AKTYWNOSCI):
                open(PLIK_AKTYWNOSCI, 'a').close()
            os.utime(PLIK_AKTYWNOSCI, None)
            if now - ostatnie_sprzatanie > 3600:
                zarzadzaj_archiwum_transakcji()
                ostatnie_sprzatanie = now
        except Exception:
            pass
        time.sleep(5)

zakup_lock = threading.Lock()
aktywne_radary = set()
badane_lock = threading.Lock()
konsola_lock = threading.Lock()

def log_konsola(wiadomosc):
    czas_str = datetime.now().strftime('%d-%m %H:%M:%S')
    with konsola_lock:
        sys.stdout.write(f"\r\033[2K\033[90m[{czas_str}]\033[0m {wiadomosc}\n")
        sys.stdout.flush()

def aktualizuj_blokady():
    blokady = stan_blokad.pobierz()
    nowe = {s: t for s, t in blokady.items() if time.time() < t}
    if len(blokady) != len(nowe):
        stan_blokad.aktualizuj(nowe)
    return nowe

def czy_zablokowany(symbol):
    b = aktualizuj_blokady()
    if symbol in b:
        return True, int(b[symbol] - time.time())
    return False, 0

def dodaj_do_kwarantanny(symbol, minuty=CZAS_COOLDOWN):
    blokady = stan_blokad.pobierz()
    blokady[symbol] = time.time() + (minuty * 60)
    stan_blokad.aktualizuj(blokady)

def pobierz_cene_jupiter(symbol):
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        url_v2 = f"https://api.jup.ag/price/v2?ids={symbol}"
        odpowiedz = requests.get(url_v2, headers=headers, timeout=5)
        if odpowiedz.status_code == 200:
            dane = odpowiedz.json().get('data', {}).get(symbol, {})
            cena = float(dane.get('price', 0))
            if cena > 0:
                return cena

        url_v3 = f"https://api.jup.ag/price/v3?ids={symbol}"
        odpowiedz_v3 = requests.get(url_v3, headers=headers, timeout=5)
        if odpowiedz_v3.status_code == 200:
            dane = odpowiedz_v3.json().get(symbol, {})
            cena = float(dane.get('usdPrice', 0))
            if cena > 0:
                return cena
    except Exception:
        pass
    return 0.0

def oblicz_kwote_wejscia(score=0.0, sl_docelowy=-1.50):
    sila = abs(float(score))
    if sila > 80:
        procent_kapitalu = 0.45
    elif sila > 40:
        procent_kapitalu = 0.30
    else:
        procent_kapitalu = 0.15

    bezpieczny_sl = abs(sl_docelowy) if abs(sl_docelowy) > 0 else 1.50
    mnoznik_ryzyka = min(1.0, 1.50 / bezpieczny_sl)
    procent_kapitalu = round(procent_kapitalu * mnoznik_ryzyka, 3)
    if TRYB_DRY_RUN:
        return round(100.0 * procent_kapitalu, 2)
    return 10.0 

def watek_smart_entry(sygnal, symbol, kierunek, score, ikona, docelowy_timeout, pullback_docelowy=-0.60, cel_tp_dyn=0.60, czas_weryfikacji=30, sl_docelowy=-1.50):

    try:
        jest_to_kontratak_vip = 'judo_flip' in sygnal
        cena_startowa = pobierz_cene_jupiter(symbol)

        if cena_startowa <= 0:
            log_konsola(f"⏳ \033[93m[POCZEKALNIA]\033[0m: {symbol[:8]}... brak ceny w Jupiterze. Czekam do 60s...")
            oczekiwanie_start = time.time()
            while time.time() - oczekiwanie_start < 60:
                time.sleep(2.0)
                cena_startowa = pobierz_cene_jupiter(symbol)
                if cena_startowa > 0:
                    log_konsola(f"✅ \033[92m[CENA ODNALEZIONA]\033[0m: {symbol[:8]}... Jupiter podał cenę! Wznawiam radar.")
                    break
            if cena_startowa <= 0:
                log_konsola(f"   └─ 🚫 Odrzucono: Minął czas oczekiwania (60s). {symbol[:8]}... wciąż bez ceny. Kwarantanna.")
                dodaj_do_kwarantanny(symbol)
                return

        ostateczna_cena_radaru = cena_startowa
        prog_odbicia_lokalny = 0.15
        prog_ucieczki_lokalny = 1.20 

        if abs(float(score)) > 80 and not jest_to_kontratak_vip:
            prog_ucieczki_lokalny = 0.60

        log_konsola(f"⚡ {'[DRY RUN] ' if TRYB_DRY_RUN else ''}{ikona} RADAR: {symbol[:8]}... | Czekam na zjazd: {pullback_docelowy}%")

        start_czas = time.time()
        cel_osiagniety = False
        poziom_pullback = cena_startowa * (1 + (pullback_docelowy / 100.0))
        poziom_ucieczki = cena_startowa * (1 + (prog_ucieczki_lokalny / 100.0))

        wykonano = False
        powod_ws = "TIMEOUT"
        cena_odbicia = cena_startowa

        while time.time() - start_czas < docelowy_timeout:
            try:
                c_fb = pobierz_cene_jupiter(symbol)
                if c_fb <= 0:
                    time.sleep(1.0)
                    continue
                ostateczna_cena_radaru = c_fb

                if c_fb >= poziom_ucieczki:
                    wykonano = True
                    powod_ws="BREAKOUT_CATCH"
                    break
                if c_fb < cena_odbicia:
                    cena_odbicia = c_fb
                if not cel_osiagniety and cena_odbicia <= poziom_pullback:
                    cel_osiagniety = True
                if cel_osiagniety and ((c_fb - cena_odbicia) / cena_odbicia) * 100 >= prog_odbicia_lokalny: 
                    wykonano = True
                    powod_ws="PULLBACK_CATCH"
                    break
            except Exception:
                pass
            time.sleep(2.0)

        if not wykonano:
            log_konsola(f"⏳ {symbol[:8]}...: Brak wymaganego zjazdu ({pullback_docelowy}%). Zamykam siatkę.")
            zapisz_odrzut_radarowy(sygnal, f"TIMEOUT RADARU (Zjazd > {pullback_docelowy}%)")
            return

        if powod_ws == "PULLBACK_CATCH":
            log_konsola(f"⏳ \033[93m[WERYFIKACJA]\033[0m: {symbol[:8]}... - Wstrzymuję strzał na {czas_weryfikacji}s.")
            time.sleep(czas_weryfikacji) 
            cena_weryfikacji = pobierz_cene_jupiter(symbol)
            if cena_weryfikacji > 0:
                ostateczna_cena_radaru = cena_weryfikacji
                zmiana_od_radaru = ((cena_weryfikacji - cena_odbicia) / cena_odbicia) * 100
                if zmiana_od_radaru < -1.0:
                    log_konsola(f"🛑 \033[91m[ZMIANA TRENDU]\033[0m: {symbol[:8]}... spadł o {zmiana_od_radaru:.2f}%. Odrzucam!")
                    dodaj_do_kwarantanny(symbol, 2.0)
                    zapisz_odrzut_radarowy(sygnal, "ZMIANA TRENDU (-1.0%) W TRAKCIE WERYFIKACJI")
                    return
                if cena_weryfikacji < cena_odbicia:
                    ghost_delay = random.randint(12, 28)
                    log_konsola(f"👻 \033[93m[AWARYJNY RADAR]\033[0m: {symbol[:8]}... - Ghost Delay: {ghost_delay}s...")
                    time.sleep(ghost_delay)
                    cena_weryfikacji2 = pobierz_cene_jupiter(symbol)
                    if cena_weryfikacji2 > 0:
                        ostateczna_cena_radaru = cena_weryfikacji2
                    if cena_weryfikacji2 < cena_weryfikacji:
                        log_konsola(f"🛑 {symbol[:8]}... - Odrzucam. Rynek krwawi.")
                        zapisz_odrzut_radarowy(sygnal, "RYNEK KRWAWI NA GHOST DELAY")
                        return
                    else:
                        log_konsola(f"✅ \033[92m[POTWIERDZONO]\033[0m: {symbol[:8]}... - Ustabilizowano!")
                else:
                    log_konsola(f"✅ \033[92m[POTWIERDZONO]\033[0m: {symbol[:8]}... - WCHODZĘ!")

        slot_znaleziony = False
        for proba in range(12): 
            zablokowany, _ = czy_zablokowany(symbol)
            if zablokowany:
                return
            with zakup_lock:
                pos = stan_zakupow.pobierz()
                if symbol in pos:
                    return
                longs = sum(1 for p in pos.values() if p.get('kierunek') == 'LONG')
                if longs < MAX_LONG:
                    pos[symbol] = {'status': 'PENDING', 'kierunek': kierunek, 'timestamp': time.time()}
                    stan_zakupow.aktualizuj(pos)
                    slot_znaleziony = True
                    break
            time.sleep(2)

        if not slot_znaleziony: 
            zapisz_odrzut_radarowy(sygnal, "BRAK WOLNYCH SLOTÓW MAX_LONG")
            return

        cena_wejscia_docelowa = pobierz_cene_jupiter(symbol)
        if cena_wejscia_docelowa <= 0:
            cena_wejscia_docelowa = ostateczna_cena_radaru

        kwota_wejscia_dyn = oblicz_kwote_wejscia(score, sl_docelowy)
        notka = f"[🥷 VIP: KONTRATAK]" if jest_to_kontratak_vip else ("[ŁOWCA DOŁKÓW]" if powod_ws == "PULLBACK_CATCH" else "[POŚCIG RAKIETY]")
        tryb_taktyczny_val = 'INWERSJA_SNAJPERA' if jest_to_kontratak_vip else ('HIT_AND_RUN' if powod_ws == "PULLBACK_CATCH" else 'STANDARD')

        if TRYB_DRY_RUN:
            c_ost = cena_wejscia_docelowa
            if c_ost <= 0:
                with zakup_lock:
                    p = stan_zakupow.pobierz()
                    p.pop(symbol, None)
                    stan_zakupow.aktualizuj(p)
                return

            i_ost = kwota_wejscia_dyn / c_ost
            with zakup_lock:
                pos2 = stan_zakupow.pobierz()
                pos2[symbol] = {
                    'cena': c_ost, 'ilosc': i_ost, 'timestamp': time.time(), 'score_kupna': score, 
                    'kierunek': kierunek, 'features': sygnal.get('features', []), 
                    'ml_pewnosc_kupna': safe_float(sygnal.get('ml_pewnosc', 0.5)), 
                    'vol_24h_usd': safe_float(sygnal.get('vol_24h_usd', 0.0)), 
                    'status': 'OPEN',
                    'tryb_taktyczny': tryb_taktyczny_val,  
                    'cel_tp': cel_tp_dyn
                }
                stan_zakupow.aktualizuj(pos2)
            log_konsola(f"🎰 \033[93m[DRY RUN] JUPITER SWAP\033[0m {notka}: {symbol[:8]}... | Cena: {c_ost:.8f} | Kwota: {kwota_wejscia_dyn:.2f}$")

            czas_str = datetime.now().strftime('%H:%M:%S')
            flash_tp_proc = float(sygnal.get('flash_tp_proc', 0.0))
            trap_msg = f"\n🪤 Pułapka (LIMIT): `+{flash_tp_proc}%`" if 'judo_flip' in sygnal and flash_tp_proc > 0.0 else ""
            wyslij_telegram(f"[{czas_str}] 🟡 *[DRY RUN] OTWARTO {kierunek}: `{symbol}`* {notka}\nScore: `{score:.1f}` | Zjazd: `{pullback_docelowy}%` | TP: `{cel_tp_dyn}%`\nKwota: `~{kwota_wejscia_dyn}$`{trap_msg}")
            return

        log_konsola("Błąd: Tryb LIVE wyłączony. Włącz DRY RUN.")
    finally:
        with badane_lock:
            aktywne_radary.discard(symbol)

def kupuj(sygnal):
    symbol = sygnal['symbol']
    now = time.time()
    kierunek = sygnal.get('kierunek', 'LONG')
    score_val = float(sygnal.get('score', 0))
    short_sym = symbol[:8] + "..."

    with zakup_lock:
        if symbol in stan_zakupow.pobierz():
            return
    wiek_sygnalu = now - safe_float(sygnal.get('timestamp', 0))
    if wiek_sygnalu > 60:
        return

    with zakup_lock:
        bunt = stan_buntu.pobierz()
        if bunt.get('wymus_odwrot') and (now - bunt.get('ts', 0)) < bunt.get('ttl', 3600):
            return
        zablokowany, czas_blokady = czy_zablokowany(symbol)
        if zablokowany:
            return

    with badane_lock:
        if symbol in aktywne_radary:
            return
        if len(aktywne_radary) >= 15:
            return
        aktywne_radary.add(symbol)
        gc.collect() 

    log_konsola(f"   └─ ✅ \033[92mAKCEPTACJA\033[0m: Przekazuję do radaru Snajpera...")

    dyn_timeout = 28800
    filtry_dane = stan_filtrow.pobierz()
    b_key = 100 if score_val >= 100 else (-100 if score_val <= -100 else 10 * int(score_val / 10))
    m_key = f"{kierunek}_{b_key}"

    tarcza_dane = stan_tarczy.pobierz()
    sl_docelowy = tarcza_dane.get('matryca_percentyli', {}).get(m_key, {}).get('sl', -1.50)
    cel_tp_dyn = tarcza_dane.get('matryca_percentyli', {}).get(m_key, {}).get('cel_tp', 0.60)
    pullback_docelowy = sygnal.get('dyn_pullback', tarcza_dane.get('matryca_percentyli', {}).get(m_key, {}).get('pullback', -0.60))
    czas_weryfikacji = sygnal.get('dyn_czas_wer', tarcza_dane.get('czas_weryfikacji_baza', 30))

    threading.Thread(target=watek_smart_entry, args=(sygnal, symbol, kierunek, score_val, "🎯", dyn_timeout, pullback_docelowy, cel_tp_dyn, czas_weryfikacji, sl_docelowy), daemon=True).start()

def sprzedawaj(rozkaz):
    symbol = rozkaz['symbol']
    with zakup_lock:
        pos = stan_zakupow.pobierz()
        if symbol not in pos:
            return True
        dane = pos[symbol]
        kierunek = dane.get('kierunek', 'LONG')

    try:
        if TRYB_DRY_RUN:
            c_zam = pobierz_cene_jupiter(symbol)
            if c_zam <= 0:
                return False

            if kierunek == 'SHORT':
                zysk_z_rynku = ((float(dane['cena']) - c_zam) / float(dane['cena'])) * 100 - (PROWIZJA_PROC * 100)
            else:
                zysk_z_rynku = ((c_zam - float(dane['cena'])) / float(dane['cena'])) * 100 - (PROWIZJA_PROC * 100)

            with zakup_lock:
                p2 = stan_zakupow.pobierz()
                p2.pop(symbol, None)
                stan_zakupow.aktualizuj(p2)

            zysk = zysk_z_rynku

            if zysk < 0 and dane.get('tryb_taktyczny') == 'INWERSJA_SNAJPERA':
                dodaj_do_kwarantanny(symbol, 30.0)
            else:
                dodaj_do_kwarantanny(symbol, CZAS_COOLDOWN)

            transakcja = {
                'data': datetime.now().strftime('%Y-%m-%d %H:%M:%S'), 'symbol': symbol, 'kierunek': kierunek, 
                'cena_kupna': float(dane['cena']), 'cena_sprzedazy': c_zam, 'profit_proc': round(zysk, 4), 
                'ts_zakupu': float(dane.get('timestamp', time.time())), 'ts_sprzedazy': time.time(), 
                'powod': rozkaz['powod'], 'max_spadek_w_trakcie': float(rozkaz.get('max_spadek', 0.0)), 
                'max_zysk_w_trakcie': float(rozkaz.get('max_zysk', 0.0)), 'features': dane.get('features', []), 
                'score': float(dane.get('score_kupna', 0)), 
                'vol_24h_usd': float(dane.get('vol_24h_usd', 0.0))
            }
            zapisz_historie(transakcja)

            log_konsola(f"🔴 \033[93m[DRY RUN] ZAMKNIĘTO SWAP\033[0m: {symbol[:8]}... | Wynik: {zysk:+.2f}% | Powód: {rozkaz['powod']}")
            czas_str = datetime.now().strftime('%H:%M:%S')
            msg = f"[{czas_str}] 🔴 *[DRY RUN] ZAMKNIĘTO {kierunek}: `{symbol}`*\nWynik: *{zysk:+.2f}%*\nPowód: {rozkaz['powod']}\nMax zysk: {float(rozkaz.get('max_zysk', 0.0)):.2f}% | Max dołek: {float(rozkaz.get('max_spadek', 0.0)):.2f}%"
            wyslij_telegram(msg)
            return True
        return False
    except Exception:
        return False

def patrol():
    zainicjuj_portfel()
    os.system('clear')
    print("\033[96m🔫 SNAJPER DEFI V61.1.0 | LIVE CLOCK ⏱️\033[0m")
    print("-" * 65)
    ctx = zmq.Context()
    sub_analityk = ctx.socket(zmq.SUB)
    sub_analityk.connect("tcp://127.0.0.1:5556")
    sub_analityk.setsockopt_string(zmq.SUBSCRIBE, "")
    sub_general = ctx.socket(zmq.SUB)
    sub_general.connect("tcp://127.0.0.1:5557")
    sub_general.setsockopt_string(zmq.SUBSCRIBE, "")

    spinner = itertools.cycle(['|', '/', '-', '\\'])

    while True:
        try:
            now = time.time()

            # --- ZEGAR I SPINNER NASŁUCHU ---
            czas_str = datetime.now().strftime('%H:%M:%S')
            with konsola_lock:
                sys.stdout.write(f"\r\033[90m[{czas_str}] 📡 Czekam na rozkazy i sygnały ZMQ... {next(spinner)}\033[K")
                sys.stdout.flush()

            try:
                rozkazy_zmq = sub_general.recv_json(flags=zmq.NOBLOCK)
                for r in rozkazy_zmq:
                    sprzedawaj(r)
            except zmq.Again:
                pass

            rozkazy_wejsciowe = stan_rozkazow.pobierz()
            for r in rozkazy_wejsciowe:
                if r.get('status') == 'NEW':
                    sprzedawaj(r)

            sig_zmq = None
            try:
                sig_zmq = sub_analityk.recv_json(flags=zmq.NOBLOCK)
            except zmq.Again:
                pass

            if sig_zmq:
                for s in (sig_zmq if isinstance(sig_zmq, list) else [sig_zmq]):
                    kupuj(s)

            time.sleep(1) # Oddech 1 sekunda dla ładnej animacji zegara
        except Exception:
            time.sleep(2)

if __name__ == "__main__":
    threading.Thread(target=serce_snajpera, daemon=True).start()
    patrol()

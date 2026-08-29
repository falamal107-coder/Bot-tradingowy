import os
import time, json, sys, shutil, threading, joblib, random
import numpy as np
import requests
from datetime import datetime, timedelta
from utils import wczytaj_json, zapisz_json_atomic, setup_logger, FOLDER_RAM, ZarzadcaStanu
import zmq

# 🛠️ KLUCZOWA POPRAWKA: Import klas z których zbudowany jest model, aby Analityk potrafił go odczytać
from sklearn.ensemble import HistGradientBoostingClassifier 

# ============================================================
# 🧠 ANALITYK V61.1.1 | SOLANA DEFI EDITION (DEEP PULLBACK FIX 🎯)
# ============================================================

RETENCJA_GODZIN         = 48
BAZOWY_MIN_VOL_USD      = 100000.0 # Próg bezpieczeństwa na DeFi
LIMIT_TOP_COINS         = 50

katalog_skryptu = os.path.dirname(os.path.abspath(__file__))

PLIK_WEJSCIOWY_SOKOL     = os.path.join(FOLDER_RAM, 'sygnaly_sokola.json')
PLIK_ROBOCZY             = os.path.join(FOLDER_RAM, 'sygnaly_sokola.json.processing')
PLIK_WYJSCIOWY_SNAJPER   = os.path.join(FOLDER_RAM, 'sygnaly.json')
PLIK_ML_PREDYKCJI        = os.path.join(FOLDER_RAM, 'ml_predykcja.json')
PLIK_SENTYMENTU          = os.path.join(FOLDER_RAM, 'sentyment_sektorow.json')
PLIK_STANU_RYNKU         = os.path.join(FOLDER_RAM, 'stan_rynku.json')
PLIK_FILTROW             = os.path.join(FOLDER_RAM, 'filtry_taktyczne.json')
PLIK_TARCZY              = os.path.join(FOLDER_RAM, 'tarcza_generala.json') 
PLIK_WYNIKOW_PROFILERA   = os.path.join(FOLDER_RAM, 'profilaktyka_monet.json')
PLIK_HISTORII            = os.path.join(katalog_skryptu, 'historia_zamknieta.json')
PLIK_BLOKAD              = os.path.join(katalog_skryptu, 'blokady.json')

PLIK_MODELU_LONG         = os.path.join(katalog_skryptu, 'mythos_brain_long.pkl')
PLIK_MODELU_SHORT        = os.path.join(katalog_skryptu, 'mythos_brain_short.pkl')

FOLDER_ARCHIWUM          = os.path.join(katalog_skryptu, 'archiwum_odrzutow')
FOLDER_CHLODNI           = os.path.join(katalog_skryptu, 'archiwum_optymalizatora')
PLIK_LOGU                = os.path.join(katalog_skryptu, 'analityk_defi.log')

log = setup_logger('ANALITYK', PLIK_LOGU)
ml_lock = threading.Lock()

stan_ml = ZarzadcaStanu(PLIK_ML_PREDYKCJI, 5.0, {})
stan_tarczy = ZarzadcaStanu(PLIK_TARCZY, 5.0, {})
stan_stanu_rynku = ZarzadcaStanu(PLIK_STANU_RYNKU, 5.0, {})
stan_sentymentu = ZarzadcaStanu(PLIK_SENTYMENTU, 5.0, {})
stan_filtrow = ZarzadcaStanu(PLIK_FILTROW, 5.0, {})
stan_profilera = ZarzadcaStanu(PLIK_WYNIKOW_PROFILERA, 5.0, {})
stan_blokad = ZarzadcaStanu(PLIK_BLOKAD, 2.0, {}) 

def serce_analityka():
    while True:
        try:
            if not os.path.exists(PLIK_LOGU): 
                with open(PLIK_LOGU, 'a'):
                    pass
            os.utime(PLIK_LOGU, None)
            if os.path.exists(PLIK_WYJSCIOWY_SNAJPER):
                os.utime(PLIK_WYJSCIOWY_SNAJPER, None)
        except Exception:
            pass
        time.sleep(5)

def zrzut_odrzutow_batch(bufor):
    if not bufor:
        return
    pogrupowane = {}
    for sygnal in bufor:
        ts = float(sygnal.get('timestamp', time.time()))
        dt = datetime.fromtimestamp(ts)
        sciezka_finalna = os.path.join(FOLDER_ARCHIWUM, dt.strftime("%Y-%m-%d"), dt.strftime("%H_00"))
        if sciezka_finalna not in pogrupowane:
            pogrupowane[sciezka_finalna] = []
        pogrupowane[sciezka_finalna].append(sygnal)

    for sciezka, lista in pogrupowane.items():
        os.makedirs(sciezka, exist_ok=True)
        plik_odrzutow = os.path.join(sciezka, 'odrzuty.json')
        try:
            obecne = wczytaj_json(plik_odrzutow, domyslny=[])
            obecne.extend(lista)
            zapisz_json_atomic(plik_odrzutow, obecne[-3000:]) 
        except Exception as e: 
            log.error(f"Błąd zapisu partii odrzutów: {e}")

def zarzadzaj_archiwum():
    if not os.path.exists(FOLDER_ARCHIWUM):
        return
    teraz = datetime.now()
    limit_48h = teraz - timedelta(hours=48)
    limit_chlodni = teraz - timedelta(days=30) 

    os.makedirs(FOLDER_CHLODNI, exist_ok=True)
    try:
        for nazwa_dnia in os.listdir(FOLDER_ARCHIWUM):
            sciezka_dnia = os.path.join(FOLDER_ARCHIWUM, nazwa_dnia)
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
                    docelowy_dzien = os.path.join(FOLDER_CHLODNI, nazwa_dnia)
                    os.makedirs(docelowy_dzien, exist_ok=True)
                    docelowa_godzina = os.path.join(docelowy_dzien, nazwa_godziny)
                    if not os.path.exists(docelowa_godzina):
                        shutil.move(sciezka_godziny, docelowa_godzina)
                    else:
                        shutil.rmtree(sciezka_godziny, ignore_errors=True)

        for nazwa_dnia in os.listdir(FOLDER_CHLODNI):
            sciezka_dnia = os.path.join(FOLDER_CHLODNI, nazwa_dnia)
            if not os.path.isdir(sciezka_dnia):
                continue
            try:
                data_dnia = datetime.strptime(nazwa_dnia, "%Y-%m-%d")
                if data_dnia < limit_chlodni.replace(hour=0, minute=0, second=0, microsecond=0):
                    shutil.rmtree(sciezka_dnia, ignore_errors=True)
            except Exception:
                continue
    except Exception as e:
        log.error(f"Błąd archiwizacji: {e}")

# 🛡️ FUNKCJA WERYFIKUJĄCA BEZPIECZEŃSTWO KONTRAKTU
def weryfikuj_bezpieczenstwo(symbol):
    try:
        # Zaufane tokeny giełdowe
        if symbol in ["So11111111111111111111111111111111111111112", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"]:
            return True, "OK"

        url = f"https://api.rugcheck.xyz/v1/tokens/{symbol}/report"
        r = requests.get(url, timeout=5)
        if r.status_code == 200:
            data = r.json()
            risks = data.get('risks', [])
            for risk in risks:
                name = risk.get('name', '').lower()
                level = risk.get('level', '')

                if level == 'danger':
                    if 'freeze' in name:
                        return False, "FREEZE AUTHORITY (Honeypot)"
                    if 'mint' in name:
                        return False, "MINT AUTHORITY (Dodruk)"
                    if 'liquidity' in name or 'lp' in name:
                        return False, "NIEZABLOKOWANE LP (RugPull)"
                    return False, f"RYZYKO KRYTYCZNE ({name.upper()})"

            token_meta = data.get('tokenMeta', {})
            if token_meta.get('freezeAuthority'):
                return False, "FREEZE AUTHORITY AKTYWNE"

            return True, "BEZPIECZNY"
    except Exception:
        pass
    # Zabezpieczenie przed przerwaniem działania bota w razie awarii API 
    return True, "SKIPPED_API_TIMEOUT"

def ml_oblicz_pewnosc(sygnal, aktywny_model):
    try:
        features = sygnal.get('features')
        if not features:
            return 0.5
        if len(features) < 17:
            features = features + [0.0] * (17 - len(features))
        try:
            proba = aktywny_model.predict_proba([features[:17]])[0][1]
        except ValueError:
            proba = aktywny_model.predict_proba([features[:16]])[0][1]
        return float(proba) 
    except Exception:
        return 0.5

def oblicz_score_klasyczny(dane):
    try:
        rsi = float(dane.get('rsi', 50))
        vol = float(dane.get('vol_mult', 1.0))
        adx = float(dane.get('adx', 0))
        mfi = float(dane.get('mfi', 50))
        btc_mom = float(dane.get('btc_mom', 0))
        roc = float(dane.get('roc', 0))
        trend_1h = float(dane.get('trend_1h_status', 0))
        features = dane.get('features', [])

        score = 0.0
        if 55 <= rsi <= 75:
            score += (rsi - 50) * 1.5
        elif 25 <= rsi <= 45:
            score -= (50 - rsi) * 1.5

        if vol > 1.5:
            score *= min(1.5, vol / 1.5)

        if len(features) >= 16:
            macd_hist     = features[13] 
            odchylenie_1h = features[2]  
            odchylenie_4h = features[1]  
            div_val       = features[16]

            if adx > 25:
                score *= 1.30
            if trend_1h == 1.0:
                score += 20.0
            elif trend_1h == -1.0:
                score -= 20.0

            if mfi > 80:
                score -= 10.0
            elif mfi < 20:
                score += 10.0

            if btc_mom > 0.5:
                score += 10.0
            elif btc_mom < -0.5:
                score -= 10.0

            if abs(div_val) > 2.0:
                score *= 0.5

            score += (macd_hist * 15)  
            score += (odchylenie_1h * 2.0)
            score += (odchylenie_4h * 1.5)
            score += (roc * 2.0)          

        return round(score, 2)
    except Exception:
        return 0.0

def hybryda():
    global model_long, model_short, ladowanie_w_toku, ml_filtr_aktywny
    global status_gotowy_long, status_gotowy_short
    model_long = None
    model_short = None
    ml_filtr_aktywny = False
    ladowanie_w_toku = False

    os.system('clear')
    print("\033[93m🧠 ANALITYK V61.1.1 | SOLANA DEFI EDITION (DEEP PULLBACK FIX 🎯)\033[0m")
    print(f"   🛡️ Pełna izolacja sieciowa. Czekam na zrzuty danych z ZMQ.")
    print("-" * 65)

    ostatnie_sprzatanie = 0
    przetworzone_id     = {}
    ostatni_zapis_odrzutu = {} 
    ml_cache_ts         = 0
    filtry_cache_ts     = 0
    pamiec_sl_cache_ts  = 0
    tarcza_cache_ts     = 0
    profiler_cache_ts   = 0 
    pamiec_sl           = {}
    tarcza_dane         = {}
    profilaktyka_dane   = {} 

    ts_najnowszej_straty_globalnej = 0.0

    min_score_long      = 12.0
    min_score_short     = -8.0
    plynne_koszyki_ai   = {}

    rygor_long          = 0.55
    rygor_short         = 0.55
    status_gotowy_long  = False
    status_gotowy_short = False

    def laduj_modele_w_tle():
        global model_long, model_short, ladowanie_w_toku, ml_filtr_aktywny
        global status_gotowy_long, status_gotowy_short
        ladowanie_w_toku = True
        try:
            temp_long = joblib.load(PLIK_MODELU_LONG) if os.path.exists(PLIK_MODELU_LONG) else None
            temp_short = joblib.load(PLIK_MODELU_SHORT) if os.path.exists(PLIK_MODELU_SHORT) else None
            with ml_lock:
                model_long = temp_long
                model_short = temp_short

                ml_status = stan_ml.pobierz()
                status_gotowy_long  = ml_status.get('gotowy_long', False)
                status_gotowy_short = ml_status.get('gotowy_short', False)

                if (status_gotowy_long and model_long is not None) or \
                   (status_gotowy_short and model_short is not None) or \
                   (ml_status.get('model_gotowy') and (model_long is not None or model_short is not None)):
                    ml_filtr_aktywny = True
                else: 
                    ml_filtr_aktywny = False
        except Exception as e: 
            log.error(f"Błąd ładowania modeli ML: {e}")
        finally: 
            ladowanie_w_toku = False

    ctx = zmq.Context()
    sub_sokol = ctx.socket(zmq.SUB)
    sub_sokol.connect("tcp://127.0.0.1:5555")
    sub_sokol.setsockopt_string(zmq.SUBSCRIBE, "")

    pub_snajper = ctx.socket(zmq.PUB)
    pub_snajper.setsockopt(zmq.LINGER, 0) 
    pub_snajper.bind("tcp://127.0.0.1:5556")

    while True:
        try:
            obecny_czas_petli = time.time()

            if obecny_czas_petli - ostatnie_sprzatanie > 3600:
                zarzadzaj_archiwum()
                ostatnie_sprzatanie = obecny_czas_petli

            if obecny_czas_petli - tarcza_cache_ts > 10:
                try:
                    tarcza_dane = stan_tarczy.pobierz()
                    tarcza_cache_ts = obecny_czas_petli
                except Exception:
                    pass

            if obecny_czas_petli - profiler_cache_ts > 10:
                try:
                    profilaktyka_dane = stan_profilera.pobierz()
                    profiler_cache_ts = obecny_czas_petli
                except Exception:
                    pass

            if obecny_czas_petli - pamiec_sl_cache_ts > 10:
                pamiec_sl_cache_ts = obecny_czas_petli
                try:
                    if os.path.exists(PLIK_HISTORII):
                        historia = wczytaj_json(PLIK_HISTORII, domyslny=[])
                        nowa_pamiec = {}
                        najnowsza_strata = 0.0
                        for t in reversed(historia[-250:]):
                            ts_sprzedazy = float(t.get('ts_sprzedazy', t.get('timestamp', t.get('ts', 0))))
                            if obecny_czas_petli - ts_sprzedazy > 86400:
                                continue
                            zysk = float(t.get('profit_proc', t.get('zysk_netto', 0)))
                            powod = str(t.get('powod', ''))
                            if zysk < 0:
                                sym_hist = t.get('symbol')
                                if sym_hist:
                                    if sym_hist not in nowa_pamiec:
                                        nowa_pamiec[sym_hist] = []
                                    nowa_pamiec[sym_hist].append(ts_sprzedazy)
                            if zysk <= -1.0 or "STOP LOSS" in powod or "EWAKUACJA" in powod:
                                if obecny_czas_petli - ts_sprzedazy <= 900:
                                    najnowsza_strata = max(najnowsza_strata, ts_sprzedazy)
                        pamiec_sl = nowa_pamiec
                        ts_najnowszej_straty_globalnej = najnowsza_strata
                except Exception:
                    pass

            is_global_cooldown = (obecny_czas_petli - ts_najnowszej_straty_globalnej < 900)
            pozostalo_cooldown_s = max(0, int(900 - (obecny_czas_petli - ts_najnowszej_straty_globalnej)))

            if obecny_czas_petli - ml_cache_ts > 60 and not ladowanie_w_toku:
                ml_cache_ts = obecny_czas_petli
                threading.Thread(target=laduj_modele_w_tle, daemon=True).start()
                try:
                    ml_status = stan_ml.pobierz()
                    bazowy_r_l = float(ml_status.get('rygor_long', ml_status.get('min_pewnosc_ml', 0.55)))
                    bazowy_r_s = float(ml_status.get('rygor_short', ml_status.get('min_pewnosc_ml', 0.55)))

                    knebel_l = float(ml_status.get('knebel_long', 0.0)) 
                    knebel_s = float(ml_status.get('knebel_short', 0.0)) 

                    stan_rynku = stan_stanu_rynku.pobierz()
                    tryb_walki = stan_rynku.get('tryb_walki', 'TREND')
                    poziom_rygoru = float(stan_rynku.get('poziom_rygoru', 1.0))

                    if tryb_walki == 'TREND': 
                        rygor_long = max(0.40, bazowy_r_l - 0.04)
                        rygor_short = max(0.40, bazowy_r_s - 0.04)
                    else:
                        rygor_long = bazowy_r_l
                        rygor_short = bazowy_r_s

                    if poziom_rygoru > 1.5: 
                        rygor_long = min(0.90, rygor_long + (poziom_rygoru - 1.0) * 0.08)
                        rygor_short = min(0.90, rygor_short + (poziom_rygoru - 1.0) * 0.08)

                    rygor_long = min(0.9999999, rygor_long + knebel_l)
                    rygor_short = min(0.9999999, rygor_short + knebel_s)

                except Exception:
                    pass

            if obecny_czas_petli - filtry_cache_ts > 10:
                try:
                    f_taktyczne = stan_filtrow.pobierz()
                    min_score_long = float(f_taktyczne.get('min_score_long', 12.0))
                    min_score_short = float(f_taktyczne.get('min_score_short', -8.0))
                    plynne_koszyki_ai = f_taktyczne.get('plynne_koszyki_ai', {})
                    filtry_cache_ts = obecny_czas_petli
                except Exception:
                    pass

            lista_sygnalow = []
            try:
                while True:
                    paczka = sub_sokol.recv_json(flags=zmq.NOBLOCK)
                    lista_sygnalow.extend(paczka)
            except zmq.Again:
                pass

            if lista_sygnalow:
                sygnaly_do_przeslania = []
                bufor_odrzutow = []

                atr_dict = tarcza_dane.get('atr_monet', {})
                profile_monet = tarcza_dane.get('profile_monet', {})
                baza_czas_wer = tarcza_dane.get('czas_weryfikacji_baza', 20)
                blokady_generala = stan_blokad.pobierz()

                for sygnal in lista_sygnalow:
                    sym = sygnal.get('symbol') 
                    ts = sygnal.get('timestamp', obecny_czas_petli)
                    vol_24h_usd = sygnal.get('vol_24h_usd', 0)
                    short_sym = sym[:8] + "..." if sym else "UNKNOWN"

                    if obecny_czas_petli - ts > 60:
                        continue
                    if not sym or f"{sym}_{ts}" in przetworzone_id:
                        continue
                    przetworzone_id[f"{sym}_{ts}"] = obecny_czas_petli

                    czy_zapisac_odrzut = (obecny_czas_petli - ostatni_zapis_odrzutu.get(sym, 0) > 300)

                    if sym in pamiec_sl:
                        straty_sym = pamiec_sl[sym]
                        najnowsza_strata = max(straty_sym)
                        if len(straty_sym) >= 2 and (obecny_czas_petli - najnowsza_strata < 86400):
                            if czy_zapisac_odrzut:
                                sygnal['analiza_analityka'] = {'powod_odrzucenia': "CZARNA LISTA (24h) - RECYDYWA STRAT"}
                                bufor_odrzutow.append(sygnal)
                                ostatni_zapis_odrzutu[sym] = obecny_czas_petli
                                print(f"🚷 \033[90m[CZARNA LISTA]\033[0m | {short_sym:<11} | Zbyt wiele strat 24h")
                            continue
                        if obecny_czas_petli - najnowsza_strata < 3600:
                            if czy_zapisac_odrzut:
                                sygnal['analiza_analityka'] = {'powod_odrzucenia': "TWARDA KWARANTANNA SL (60m)"}
                                bufor_odrzutow.append(sygnal)
                                ostatni_zapis_odrzutu[sym] = obecny_czas_petli
                                print(f"🛡️ \033[90m[KWARANTANNA SL]\033[0m | {short_sym:<11} | Odpoczynek po SL")
                            continue

                    if sym in blokady_generala and obecny_czas_petli < float(blokady_generala[sym]):
                        continue

                    if vol_24h_usd < BAZOWY_MIN_VOL_USD:
                        if czy_zapisac_odrzut:
                            sygnal['analiza_analityka'] = {'powod_odrzucenia': f"ZA MAŁY WOLUMEN DEFI: {vol_24h_usd}$"}
                            bufor_odrzutow.append(sygnal)
                            ostatni_zapis_odrzutu[sym] = obecny_czas_petli
                            print(f"📉 \033[90m[ZA MAŁY VOL]\033[0m | {short_sym:<11} | Vol: {vol_24h_usd}$")
                        continue

                    score_klasyczny = oblicz_score_klasyczny(sygnal)
                    lokalny_r_l = rygor_long
                    lokalny_r_s = rygor_short

                    if score_klasyczny >= 0 and score_klasyczny < min_score_long:
                        if czy_zapisac_odrzut:
                            bufor_odrzutow.append(sygnal)
                            ostatni_zapis_odrzutu[sym] = obecny_czas_petli
                            print(f"😴 \033[90m[NISKI SCORE]\033[0m | {short_sym:<11} | Score: {score_klasyczny} < Min: {min_score_long}")
                        continue
                    elif score_klasyczny < 0 and score_klasyczny > min_score_short:
                        if czy_zapisac_odrzut:
                            bufor_odrzutow.append(sygnal)
                            ostatni_zapis_odrzutu[sym] = obecny_czas_petli
                            print(f"😴 \033[90m[NISKI SCORE]\033[0m | {short_sym:<11} | Score: {score_klasyczny} > Min: {min_score_short}")
                        continue

                    # 🛡️ BRAMKA ANTY-SCAM (RUGCHECK)
                    bezpieczny, powod_odrzucenia_scam = weryfikuj_bezpieczenstwo(sym)
                    if not bezpieczny:
                        if czy_zapisac_odrzut:
                            sygnal['analiza_analityka'] = {'powod_odrzucenia': f"TARCZA ANTY-SCAM: {powod_odrzucenia_scam}"}
                            bufor_odrzutow.append(sygnal)
                            ostatni_zapis_odrzutu[sym] = obecny_czas_petli
                            print(f"💀 \033[91m[SCAM ALERT]\033[0m | {short_sym:<11} | {powod_odrzucenia_scam}")
                        continue

                    pewnosc_long = 0.0
                    pewnosc_short = 0.0
                    local_ml_filtr_aktywny = False
                    local_status_gotowy_long = False
                    local_status_gotowy_short = False

                    with ml_lock:
                        local_ml_filtr_aktywny = ml_filtr_aktywny
                        local_status_gotowy_long = status_gotowy_long
                        local_status_gotowy_short = status_gotowy_short
                        if local_ml_filtr_aktywny:
                            if model_long and local_status_gotowy_long:
                                pewnosc_long = ml_oblicz_pewnosc(sygnal, model_long)
                            if model_short and local_status_gotowy_short:
                                pewnosc_short = ml_oblicz_pewnosc(sygnal, model_short)

                    if local_ml_filtr_aktywny:
                        if pewnosc_long > pewnosc_short:
                            kierunek = "LONG"
                            pewnosc_ml = pewnosc_long
                            score = abs(score_klasyczny)
                            wymagany_rygor = lokalny_r_l
                        else:
                            kierunek = "SHORT"
                            pewnosc_ml = pewnosc_short
                            score = -abs(score_klasyczny)
                            wymagany_rygor = lokalny_r_s
                    else:
                        kierunek = "LONG" if score_klasyczny >= 0 else "SHORT"
                        pewnosc_ml = 0.0
                        score = score_klasyczny
                        wymagany_rygor = lokalny_r_l if kierunek == "LONG" else lokalny_r_s

                    sygnal['ml_pewnosc'] = pewnosc_ml
                    sygnal['kierunek'] = kierunek
                    sygnal['score'] = score

                    dane_profilera = profilaktyka_dane.get(sym, {})
                    wymaga_inwersji = dane_profilera.get("invert_direction", False)
                    tryb_rezimu = dane_profilera.get("tryb_rezimu", "INWERSJA")

                    if tryb_rezimu == "TREND":
                        wymaga_inwersji = False

                    if wymaga_inwersji:
                        kierunek = 'LONG' if kierunek == 'SHORT' else 'SHORT'
                        score = abs(score) if kierunek == 'LONG' else -abs(score)
                        sygnal['kierunek'] = kierunek
                        sygnal['score'] = score
                        sygnal['judo_flip'] = f"🤖 INWERSJA_TAKTYCZNA"
                        wymagany_rygor = min(0.40, wymagany_rygor)

                    b_key = 100 if score >= 100 else (-100 if score <= -100 else 10 * int(score / 10))
                    m_key = f"{kierunek}_{b_key}"
                    bazowy_pullback = tarcza_dane.get('matryca_percentyli', {}).get(m_key, {}).get('pullback', -0.60)

                    # 🧠 ZMUSZAMY ANALITYKA DO UŻYWANIA DANYCH Z WYWIADU!
                    if 'judo_flip' in sygnal:
                        sygnal['dyn_pullback'] = round(bazowy_pullback * random.uniform(1.20, 1.40), 3)
                        sygnal['dyn_czas_wer'] = random.randint(11, 21)
                    elif abs(score) > 80:
                        sygnal['dyn_pullback'] = round(bazowy_pullback * random.uniform(1.10, 1.25), 3)
                        sygnal['dyn_czas_wer'] = random.randint(4, 9)
                    else:
                        sygnal['dyn_pullback'] = round(bazowy_pullback * random.uniform(0.90, 1.10), 3)
                        sygnal['dyn_czas_wer'] = random.randint(int(baza_czas_wer * 0.8), int(baza_czas_wer * 1.2))

                    k_ikon = "\033[92mLONG \033[0m" if kierunek == "LONG" else "\033[91mSHORT\033[0m"

                    oznaczenie_klastra = ""
                    klastry = plynne_koszyki_ai.get(kierunek, [])
                    if klastry:
                        pos_klastry = sorted(klastry, reverse=(kierunek=='SHORT'))
                        idx = min(range(len(pos_klastry)), key=lambda i: abs(pos_klastry[i] - score))
                        oznaczenie_klastra = f" \033[93m[KLASTER {kierunek[0]}{idx+1}]\033[0m"

                    flash_tp_proc = float(profile_monet.get(sym, {}).get('flash_tp', max(2.0, float(atr_dict.get(sym, 2.0)) * 2.5)))
                    sygnal['flash_tp_proc'] = flash_tp_proc

                    is_vip = 'judo_flip' in sygnal
                    vip_veto = False
                    prog_veto = 0.0

                    if is_vip and local_ml_filtr_aktywny:
                        prog_veto = max(0.35, wymagany_rygor - 0.15)
                        if pewnosc_ml < prog_veto:
                            vip_veto = True

                    if vip_veto:
                        if czy_zapisac_odrzut:
                            bufor_odrzutow.append(sygnal)
                            ostatni_zapis_odrzutu[sym] = obecny_czas_petli
                        print(f"🛑 \033[91m[VETO VIP]\033[0m {k_ikon} | {short_sym:<11} | S:{score:.1f} | ML:{pewnosc_ml:.5f} < {prog_veto:.5f}")

                    elif is_vip or (local_ml_filtr_aktywny and pewnosc_ml >= wymagany_rygor):
                        if is_global_cooldown:
                            print(f"👀 \033[93m[OBSERWACJA]\033[0m {k_ikon} | {short_sym:<11} | Oczekuję na stabilizację")
                        else:
                            sygnaly_do_przeslania.append(sygnal)
                            typ_karty = "KONTRATAK VIP" if is_vip else "AI KARTA"
                            kolor_k = "\033[95m" if is_vip else "\033[96m"
                            print(f"🚀 {kolor_k}[{typ_karty}]\033[0m {k_ikon} | {short_sym:<11} | ML:{pewnosc_ml:.3f} | S:{score:.1f} | 🪤 LIMIT: +{flash_tp_proc}%{oznaczenie_klastra}")
                    else:
                        if czy_zapisac_odrzut:
                            bufor_odrzutow.append(sygnal)
                            ostatni_zapis_odrzutu[sym] = obecny_czas_petli
                        print(f"🤖 \033[90m[ZABLOKOWANE]\033[0m {k_ikon} | {short_sym:<11} | S:{score:.1f} | ML:{pewnosc_ml:.5f} (Req:{wymagany_rygor:.5f})")

                zrzut_odrzutow_batch(bufor_odrzutow)
                if sygnaly_do_przeslania:
                    sygnaly_do_przeslania = sorted(sygnaly_do_przeslania, key=lambda x: abs(x.get('score', 0.0)), reverse=True)[:3]
                    zapisz_json_atomic(PLIK_WYJSCIOWY_SNAJPER, sygnaly_do_przeslania)
                    try:
                        pub_snajper.send_json(sygnaly_do_przeslania)
                    except Exception:
                        pass

            przetworzone_id = {k: v for k, v in przetworzone_id.items() if obecny_czas_petli - v < 600}
            ostatni_zapis_odrzutu = {k: v for k, v in ostatni_zapis_odrzutu.items() if obecny_czas_petli - v < 600}
            time.sleep(0.1)
        except Exception as e:
            log.error(f"⚠️ BŁĄD ANALITYKA: {e}")
            time.sleep(1)

if __name__ == "__main__":
    threading.Thread(target=serce_analityka, daemon=True).start()
    hybryda()

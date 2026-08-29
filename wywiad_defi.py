import os
# --- KAGANIEC NA CPU (Ochrona Snajpera przed zacięciami) ---
os.environ['OMP_NUM_THREADS'] = '1'
os.environ['OPENBLAS_NUM_THREADS'] = '1'
os.environ['MKL_NUM_THREADS'] = '1'
os.environ['VECLIB_MAXIMUM_THREADS'] = '1'
os.environ['NUMEXPR_NUM_THREADS'] = '1'
os.environ['LOKY_MAX_CPU_COUNT'] = '1'
# -----------------------------------------------------------

import gc  
import shutil 
import warnings
import json, time, threading, requests, sys, math, joblib, random
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from collections import Counter

from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import balanced_accuracy_score
from sklearn.cluster import KMeans
from dotenv import load_dotenv
from utils import wczytaj_json, zapisz_json_atomic, FOLDER_RAM, setup_logger, ZarzadcaStanu

warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=UserWarning, module="sklearn.cluster")

# ============================================================
# 🧠 WYWIAD V61.0.8 | SOLANA DEFI EDITION (KEY ERROR FIX 🛠️)
# ============================================================

katalog_skryptu = os.path.dirname(os.path.abspath(__file__))
PLIK_WYTYCZNYCH      = os.path.join(FOLDER_RAM, 'wytyczne_wywiadu.json')
PLIK_TARCZY          = os.path.join(FOLDER_RAM, 'tarcza_generala.json')
PLIK_STANU_RYNKU     = os.path.join(FOLDER_RAM, 'stan_rynku.json')
PLIK_FILTROW         = os.path.join(FOLDER_RAM, 'filtry_taktyczne.json')
PLIK_ML_PREDYKCJI    = os.path.join(FOLDER_RAM, 'ml_predykcja.json')
PLIK_KOREKTY_SL      = os.path.join(FOLDER_RAM, 'korekta_sl.json')
PLIK_RAKIET          = os.path.join(FOLDER_RAM, 'rakiety_stat.json')

PLIK_HISTORII        = os.path.join(katalog_skryptu, 'historia_zamknieta.json')
FOLDER_HISTORII_TRANSAKCJI = os.path.join(katalog_skryptu, 'historia_transakcji')
PLIK_BUNTU           = os.path.join(katalog_skryptu, 'bunt_maszyn.json')
PLIK_ML_ODRZUTY      = os.path.join(katalog_skryptu, 'ml_odrzuty_ocenione.json')
PLIK_KOREKTY_FILTROW = os.path.join(FOLDER_RAM, 'korekty_filtrow.json')
PLIK_REZIMU          = os.path.join(katalog_skryptu, 'rezim_rynkowy.json') 

PLIK_ML_MODEL_LONG   = os.path.join(katalog_skryptu, 'mythos_brain_long.pkl')
PLIK_ML_MODEL_SHORT  = os.path.join(katalog_skryptu, 'mythos_brain_short.pkl')
PLIK_ML_MODEL_BIN    = os.path.join(katalog_skryptu, 'mythos_brain.pkl')

FOLDER_CHLODNI       = os.path.join(katalog_skryptu, 'archiwum_optymalizatora')
FOLDER_ARCHIWUM_MOZGOW = os.path.join(katalog_skryptu, 'archiwum_mozgow') 

PLIK_LOGU_PULS       = os.path.join(katalog_skryptu, 'wywiad_defi.log')
log = setup_logger('WYWIAD', PLIK_LOGU_PULS)

load_dotenv(os.path.join(katalog_skryptu, '.ola.env'))

stan_ml = ZarzadcaStanu(PLIK_ML_PREDYKCJI, 5.0, {})
stan_rynku = ZarzadcaStanu(PLIK_STANU_RYNKU, 5.0, {})
stan_tarczy = ZarzadcaStanu(PLIK_TARCZY, 5.0, {})
stan_wytycznych = ZarzadcaStanu(PLIK_WYTYCZNYCH, 5.0, {})
stan_filtrow = ZarzadcaStanu(PLIK_FILTROW, 5.0, {})
stan_korekty_sl = ZarzadcaStanu(PLIK_KOREKTY_SL, 5.0, {})
stan_rakiet = ZarzadcaStanu(PLIK_RAKIET, 5.0, {})
stan_rezimu = ZarzadcaStanu(PLIK_REZIMU, 5.0, {})
stan_buntu = ZarzadcaStanu(PLIK_BUNTU, 5.0, {})

DOMYSLNY_SPADEK = -1.20
PROG_ZAROBKU = 0.50
MAX_AKCEPTOWALNY_SPADEK = -99.00
PROG_PANIKI_ODRZUTY = 100
KARA_PANIKI_PROC = -0.20

aktywne_okno_czasowe = 86400  
OKNO_30_DNI = 2592000

ML_MIN_PROBEK = 100
ML_MAX_PROBEK = 25000  
MAX_FIT_SAMPLES = 15000
ML_INTERWAL = 1800  

ml_lock = threading.Lock()
HEADERS = {'Accept': 'application/json', 'User-Agent': 'Mozilla/5.0'}

SOL_USDC_POOL = "58oQChx4yWmvKdwLLZzBi4ChoCc2fqCUv4wjbMA22ceJ" 

miner_info = {'aktywnosc': 'Inicjalizacja...', 'total': 0, 'aktualny': 0, 'symbol': '', 'doradca': 'Brak danych Weteranów w archiwum.'}

def pobierz_ohlcv_defi(pool_address, timeframe='minute', limit=100, before_timestamp=None):
    try:
        url = f"https://api.geckoterminal.com/api/v2/networks/solana/pools/{pool_address}/ohlcv/{timeframe}?limit={limit}"
        if before_timestamp:
            url += f"&before_timestamp={int(before_timestamp)}"

        odpowiedz = requests.get(url, headers=HEADERS, timeout=10)
        if odpowiedz.status_code != 200:
            return None

        lista_swiec = odpowiedz.json().get('data', {}).get('attributes', {}).get('ohlcv_list', [])
        lista_swiec.reverse()
        return lista_swiec
    except Exception:
        return None

def bezpieczny_zapis_modelu(model, sciezka):
    sciezka_tmp = sciezka + ".tmp"
    joblib.dump(model, sciezka_tmp)
    os.replace(sciezka_tmp, sciezka)

def serce_wywiadu():
    while True:
        try:
            if not os.path.exists(PLIK_LOGU_PULS):
                with open(PLIK_LOGU_PULS, 'a'):
                    pass
            os.utime(PLIK_LOGU_PULS, None)

            with ml_lock:
                ml_dane = stan_ml.pobierz()
                ml_dane['timestamp'] = time.time()
                stan_ml.aktualizuj(ml_dane)
        except Exception as e:
            log.error(f"Błąd w serce_wywiadu: {e}")
        time.sleep(5)

def pobierz_kategorie(cena):
    if cena is None:
        cena = 0
    if cena < 0.50:
        return 'tanie'
    if cena <= 5.0:
        return 'srednie'
    return 'drogie'

def pobierz_pelna_historie(limit_okna=None):

    wszystkie = []
    unikalne_id = set()
    if limit_okna is None:
        limit_okna = aktywne_okno_czasowe
    limit_czasowy_historii = time.time() - limit_okna

    hist_biezaca = wczytaj_json(PLIK_HISTORII, domyslny=[])
    if isinstance(hist_biezaca, dict):
        hist_biezaca = [hist_biezaca]

    if isinstance(hist_biezaca, list):
        for t in hist_biezaca:
            if not isinstance(t, dict):
                continue
            tid = f"{t.get('symbol')}_{t.get('ts_zakupu', t.get('timestamp', 0))}"
            if tid not in unikalne_id:
                wszystkie.append(t)
                unikalne_id.add(tid)

    if os.path.exists(FOLDER_HISTORII_TRANSAKCJI):
        for podfolder_dnia in os.listdir(FOLDER_HISTORII_TRANSAKCJI):
            try:
                data_folderu = datetime.strptime(podfolder_dnia, "%Y-%m-%d").timestamp()
                if data_folderu < limit_czasowy_historii - 86400:
                    continue
            except Exception:
                continue

            sciezka_dnia = os.path.join(FOLDER_HISTORII_TRANSAKCJI, podfolder_dnia)
            if os.path.isdir(sciezka_dnia):
                for podfolder_godziny in os.listdir(sciezka_dnia):
                    sciezka_godziny = os.path.join(sciezka_dnia, podfolder_godziny)
                    if os.path.isdir(sciezka_godziny):
                        for plik in os.listdir(sciezka_godziny):
                            if plik.endswith('.json'):
                                try:
                                    dane_dzienne = wczytaj_json(os.path.join(sciezka_godziny, plik), domyslny=[])
                                    if isinstance(dane_dzienne, dict):
                                        dane_dzienne = [dane_dzienne]
                                    if isinstance(dane_dzienne, list):
                                        for t in dane_dzienne:
                                            if not isinstance(t, dict):
                                                continue
                                            ts = float(t.get('ts_zakupu', t.get('timestamp', 0)))
                                            if ts >= limit_czasowy_historii:
                                                tid = f"{t.get('symbol')}_{ts}"
                                                if tid not in unikalne_id:
                                                    wszystkie.append(t)
                                                    unikalne_id.add(tid)
                                except Exception:
                                    pass

    wszystkie.sort(key=lambda x: float(x.get('ts_sprzedazy', x.get('ts_zakupu', 0))))
    return wszystkie

def ml_ekstraktuj_cechy(t):
    try:
        f = list(t.get('features', []))
        if len(f) >= 17:
            return f[:17]
        elif len(f) < 17:
            return f + [0.0] * (17 - len(f))
        return None
    except Exception:
        return None

def watek_makro_sol():
    time.sleep(5)
    while True:
        try:
            ohlcv = pobierz_ohlcv_defi(SOL_USDC_POOL, 'minute', 100) 

            if ohlcv and len(ohlcv) > 20:
                df = pd.DataFrame(ohlcv, columns=['ts', 'open', 'high', 'low', 'close', 'vol'])
                df['ts'] = pd.to_datetime(df['ts'], unit='s')
                df.set_index('ts', inplace=True)
                df_15m = df['close'].resample('15T').last().dropna()

                if len(df_15m) > 10:
                    delta = df_15m.diff()
                    gain = (delta.where(delta > 0, 0)).ewm(span=14, adjust=False).mean()
                    loss = (-delta.where(delta < 0, 0)).ewm(span=14, adjust=False).mean()
                    rs = gain / loss
                    rsi = 100 - (100 / (1 + rs))
                    akt_rsi = float(rsi.iloc[-1])
                    zmiana_makro = ((float(df_15m.iloc[-1]) - float(df_15m.iloc[-10])) / float(df_15m.iloc[-10])) * 100

                    stan = stan_rynku.pobierz()
                    if zmiana_makro < -1.5 and akt_rsi < 40:
                        stan['btc_macro'] = 'CRASH'
                    elif zmiana_makro > 1.5 and akt_rsi > 60:
                        stan['btc_macro'] = 'BULL'
                    else:
                        stan['btc_macro'] = 'NEUTRAL'

                    stan['btc_rsi_15m'] = round(akt_rsi, 2)
                    stan['btc_zmiana'] = round(zmiana_makro, 2)
                    stan_rynku.aktualizuj(stan)
        except Exception as e:
            log.error(f"Makro Error: {e}")
        time.sleep(120)

def watek_kopalni_danych():

    time.sleep(10)
    SYMULOWANY_SPREAD = 0.15
    while True:
        try:
            with ml_lock:
                miner_info['aktywnosc'] = 'Skanowanie archiwów...'
            teraz = time.time()

            ocenione_temp = wczytaj_json(PLIK_ML_ODRZUTY, domyslny=[])
            if len(ocenione_temp) > ML_MAX_PROBEK:
                ocenione_temp = ocenione_temp[-ML_MAX_PROBEK:]
            przetworzone_id = set([f"{x['symbol']}_{x['ts']}" for x in ocenione_temp])
            del ocenione_temp
            gc.collect()

            do_metody_kopalnia = []
            katalogi_do_skanu = [os.path.join(katalog_skryptu, 'archiwum_odrzutow'), FOLDER_CHLODNI]

            for catalog_baza in katalogi_do_skanu:
                if not os.path.exists(catalog_baza):
                    continue
                dni_w_katalogu = sorted(os.listdir(catalog_baza), reverse=True)[:30]
                for dni in dni_w_katalogu:
                    sciezka_dni = os.path.join(catalog_baza, dni)
                    if not os.path.isdir(sciezka_dni):
                        continue
                    for godz in os.listdir(sciezka_dni):
                        plik_odr = os.path.join(sciezka_dni, godz, 'odrzuty.json')
                        if os.path.exists(plik_odr) and os.path.getsize(plik_odr) > 0:
                            try:
                                d = wczytaj_json(plik_odr, domyslny=[])
                                for o in d:
                                    ts = float(o.get('timestamp', 0))
                                    if 1800 < (teraz - ts) < OKNO_30_DNI: 
                                        oid = f"{o['symbol']}_{ts}"
                                        if oid not in przetworzone_id and 'features' in o:
                                            do_metody_kopalnia.append(o)
                                del d
                            except Exception:
                                pass
            gc.collect()

            if not do_metody_kopalnia:
                with ml_lock:
                    miner_info['aktywnosc'] = 'Brak nowych odrzutów.'
                    miner_info['total'] = 0
                time.sleep(120)
                continue

            partia = do_metody_kopalnia[:500] 
            del do_metody_kopalnia
            gc.collect()

            pogrupowane = {}
            for o in partia:
                sym = o['symbol']
                if sym not in pogrupowane:
                    pogrupowane[sym] = []
                pogrupowane[sym].append(o)

            with ml_lock:
                miner_info['aktywnosc'] = 'Analiza RAM'
                miner_info['total'] = len(pogrupowane)
                miner_info['aktualny'] = 0

            nowe_ocenione = []
            for sym, lista in pogrupowane.items():
                with ml_lock:
                    miner_info['aktualny'] += 1
                    miner_info['symbol'] = sym[:8]+"..."
                try:
                    p_addr = lista[0].get('pool_address', sym)
                    master_ohlcv = []
                    partia_swiec = pobierz_ohlcv_defi(p_addr, 'minute', 1000)

                    if not partia_swiec: 
                        time.sleep(1)
                        continue
                    master_ohlcv = partia_swiec

                    for o in lista:
                        ts = float(o.get('timestamp', 0))
                        cena_start = float(o.get('cena', o.get('price', 0)))
                        if cena_start <= 0:
                            continue
                        kierunek = o.get('kierunek', "SHORT" if float(o.get('score', 0)) < 0 else "LONG")

                        swiece_po = [x for x in master_ohlcv if x[0] > ts]
                        wynik = 0
                        max_ruch_realny = 0.0
                        max_zjazd_realny = 0.0
                        uderzyl_w_sl = False
                        uderzyl_w_tp = False

                        for sw in swiece_po[:800]:
                            high = float(sw[2])
                            low = float(sw[3])
                            if kierunek == 'LONG':
                                r_dodatni = ((high - cena_start)/cena_start)*100
                                r_ujemny = ((low - cena_start)/cena_start)*100
                            else:
                                r_dodatni = ((cena_start - low)/cena_start)*100
                                r_ujemny = ((cena_start - high)/cena_start)*100

                            if r_dodatni > max_ruch_realny:
                                max_ruch_realny = r_dodatni
                            if r_ujemny < max_zjazd_realny:
                                max_zjazd_realny = r_ujemny

                            if not uderzyl_w_sl and not uderzyl_w_tp:
                                if r_ujemny <= MAX_AKCEPTOWALNY_SPADEK and r_dodatni >= (PROG_ZAROBKU + SYMULOWANY_SPREAD):
                                    uderzyl_w_sl = True
                                elif r_ujemny <= MAX_AKCEPTOWALNY_SPADEK:
                                    uderzyl_w_sl = True
                                elif r_dodatni >= (PROG_ZAROBKU + SYMULOWANY_SPREAD):
                                    uderzyl_w_tp = True

                        wynik = 1 if uderzyl_w_tp else 0
                        nowe_ocenione.append({
                            'ts': ts, 'symbol': sym, 'pool_address': p_addr, 'features': o['features'], 
                            'wynik': wynik, 'kierunek': kierunek, 'score': float(o.get('score', 0)),
                            'max_ruch': round(max_ruch_realny, 2), 'max_zjazd': round(max_zjazd_realny, 2)
                        })
                    time.sleep(60.0)
                except Exception:
                    time.sleep(5)

            if nowe_ocenione:
                ocenione_zapis = wczytaj_json(PLIK_ML_ODRZUTY, domyslny=[])
                ocenione_zapis.extend(nowe_ocenione)

                limit_kroczacy = time.time() - OKNO_30_DNI
                ocenione_zapis = [o for o in ocenione_zapis if float(o.get('ts', 0)) >= limit_kroczacy]

                longs = [o for o in ocenione_zapis if o.get('kierunek', 'LONG') == 'LONG']
                shorts = [o for o in ocenione_zapis if o.get('kierunek', 'LONG') == 'SHORT']

                if len(longs) > MAX_FIT_SAMPLES:
                    longs = longs[-MAX_FIT_SAMPLES:]
                if len(shorts) > MAX_FIT_SAMPLES:
                    shorts = shorts[-MAX_FIT_SAMPLES:]

                ocenione_zapis = longs + shorts
                ocenione_zapis.sort(key=lambda x: float(x.get('ts', 0)))

                zapisz_json_atomic(PLIK_ML_ODRZUTY, ocenione_zapis)
                del ocenione_zapis, longs, shorts
                gc.collect()

        except Exception as e:
            pass

        with ml_lock:
            miner_info['aktywnosc'] = 'Odpoczynek procesora'
            miner_info['total'] = 0
        time.sleep(60)

def pobierz_model_bazowy():
    return HistGradientBoostingClassifier(max_iter=250, max_depth=3, learning_rate=0.02, l2_regularization=2.0, min_samples_leaf=40, random_state=42)

def ewaluacja_modelu_oos_surowa(X_data, y_data, cv_splitter):
    accuracies = []
    fps = []
    for train_idx, test_idx in cv_splitter.split(X_data):
        X_tr, X_te = np.array(X_data)[train_idx], np.array(X_data)[test_idx]
        y_tr, y_te = np.array(y_data)[train_idx], np.array(y_data)[test_idx]
        if len(np.unique(y_tr)) < 2:
            continue
        clf_oos = pobierz_model_bazowy()
        try:
            clf_oos.fit(X_tr, y_tr)
            preds = clf_oos.predict(X_te)
            accuracies.append(balanced_accuracy_score(y_te, preds))
            probs = clf_oos.predict_proba(X_te)
            high_conf = [i for i, p in enumerate(probs) if p[1] > 0.70]
            if high_conf:
                fps.append(sum(1 for i in high_conf if y_te[i] == 0) / len(high_conf))
            else:
                fps.append(0.0)
        except Exception:
            pass
    return round(float(np.mean(accuracies)), 4) if accuracies else 0.5, round(float(np.mean(fps)), 4) if fps else 0.0

def ewolucja_wag_ai():
    try:
        teraz = time.time()
        with ml_lock:
            ml_status = stan_ml.pobierz()
            zmieniono_bezpiecznik = False
            if float(ml_status.get('rygor_short', 0.5)) > 0.85:
                ml_status['rygor_short'] = 0.85
                zmieniono_bezpiecznik = True
            if float(ml_status.get('rygor_long', 0.5)) > 0.85:
                ml_status['rygor_long'] = 0.85
                zmieniono_bezpiecznik = True

            acc_l = float(ml_status.get('dokladnosc_long', 0.5))
            acc_s = float(ml_status.get('dokladnosc_short', 0.5))

            if acc_l > 0.65 and float(ml_status.get('rygor_long', 0.5)) > 0.70:
                ml_status['rygor_long'] = 0.60
                zmieniono_bezpiecznik = True
            if acc_s > 0.65 and float(ml_status.get('rygor_short', 0.5)) > 0.70:
                ml_status['rygor_short'] = 0.60
                zmieniono_bezpiecznik = True

            if zmieniono_bezpiecznik:
                stan_ml.aktualizuj(ml_status)

        historia = pobierz_pelna_historie(28800) 
        if len(historia) < 5:
            return

        with ml_lock:
            ml_status = stan_ml.pobierz()
            limit_knebla = teraz - 7200

            probki_l = [t for t in historia if float(t.get('ts_sprzedazy', 0)) >= limit_knebla and t.get('kierunek', 'LONG').upper() == 'LONG']
            probki_s = [t for t in historia if float(t.get('ts_sprzedazy', 0)) >= limit_knebla and t.get('kierunek', 'LONG').upper() == 'SHORT']

            straty_l = sum(1 for t in probki_l if float(t.get('profit_proc', 0)) < 0)
            zyski_l = sum(1 for t in probki_l if float(t.get('profit_proc', 0)) > 0)

            straty_s = sum(1 for t in probki_s if float(t.get('profit_proc', 0)) < 0)
            zyski_s = sum(1 for t in probki_s if float(t.get('profit_proc', 0)) > 0)

            aktualny_knebel_l = float(ml_status.get('knebel_long', 0.0))
            aktualny_knebel_s = float(ml_status.get('knebel_short', 0.0))

            if straty_l >= 4 and straty_l > zyski_l:
                if aktualny_knebel_l < 0.15:
                    aktualny_knebel_l = 0.15
            elif straty_l >= 2 and straty_l > zyski_l and len(probki_l) <= 3:
                if aktualny_knebel_l < 0.08:
                    aktualny_knebel_l = 0.08
            else:
                if aktualny_knebel_l > 0.0:
                    aktualny_knebel_l = max(0.0, aktualny_knebel_l - 0.005)

            if straty_s >= 4 and straty_s > zyski_s:
                if aktualny_knebel_s < 0.15:
                    aktualny_knebel_s = 0.15
            elif straty_s >= 2 and straty_s > zyski_s and len(probki_s) <= 3:
                if aktualny_knebel_s < 0.08:
                    aktualny_knebel_s = 0.08
            else:
                if aktualny_knebel_s > 0.0:
                    aktualny_knebel_s = max(0.0, aktualny_knebel_s - 0.005)

            ml_status['knebel_long'] = aktualny_knebel_l
            ml_status['knebel_short'] = aktualny_knebel_s

            wynik_long = sum(float(t.get('profit_proc', 0)) for t in historia if t.get('kierunek', 'LONG').upper() == 'LONG')
            wynik_short = sum(float(t.get('profit_proc', 0)) for t in historia if t.get('kierunek', 'LONG').upper() == 'SHORT')

            r_l = float(ml_status.get('rygor_long', 0.5))
            r_s = float(ml_status.get('rygor_short', 0.5))

            if wynik_short < wynik_long:
                ml_status['rygor_short'] = min(0.85, r_s + 0.005)
                ml_status['rygor_long'] = max(0.0000001, r_l - 0.002)
            elif wynik_long < wynik_short:
                ml_status['rygor_long'] = min(0.85, r_l + 0.005)
                ml_status['rygor_short'] = max(0.0000001, r_s - 0.002)

            stan_ml.aktualizuj(ml_status)
    except Exception as e:
        pass

def zarchiwizuj_mozgi():
    try:
        teraz = datetime.now()
        katalog_dzien = os.path.join(FOLDER_ARCHIWUM_MOZGOW, teraz.strftime('%Y-%m-%d'))
        katalog_godzina = os.path.join(katalog_dzien, f"{teraz.hour}:00")
        os.makedirs(katalog_godzina, exist_ok=True)

        if os.path.exists(PLIK_ML_MODEL_LONG):
            shutil.copy2(PLIK_ML_MODEL_LONG, os.path.join(katalog_godzina, 'mythos_brain_long.pkl'))
        if os.path.exists(PLIK_ML_MODEL_SHORT):
            shutil.copy2(PLIK_ML_MODEL_SHORT, os.path.join(katalog_godzina, 'mythos_brain_short.pkl'))
        if os.path.exists(PLIK_ML_MODEL_BIN):
            shutil.copy2(PLIK_ML_MODEL_BIN, os.path.join(katalog_godzina, 'mythos_brain.pkl'))

        stan = stan_rynku.pobierz()
        tarcza = stan_tarczy.pobierz()
        ml = stan_ml.pobierz()

        pogoda = {
            "timestamp": time.time(),
            "btc_macro": stan.get("btc_macro", "NEUTRAL"),
            "btc_zmiana_proc": stan.get("btc_zmiana", 0.0),
            "btc_rsi_15m": stan.get("btc_rsi_15m", 50.0),
            "skutecznosc_bota_wr": tarcza.get("skutecznosc_48h", 50.0),
            "aktywne_okno_nauki": tarcza.get("aktywne_okno_pamieci", 86400),
            "dokladnosc_modelu_long": ml.get("dokladnosc_long", 0.5),
            "dokladnosc_modelu_short": ml.get("dokladnosc_short", 0.5)
        }
        zapisz_json_atomic(os.path.join(katalog_godzina, 'pogoda.json'), pogoda)
    except Exception as e:
        pass

def przeprowadz_turniej_doradcow():
    try:
        stan = stan_rynku.pobierz()
        akt_macro = stan.get("btc_macro", "NEUTRAL")
        akt_rsi = float(stan.get("btc_rsi_15m", 50.0))

        kandydaci = []
        if not os.path.exists(FOLDER_ARCHIWUM_MOZGOW): 
            with ml_lock:
                miner_info['doradca'] = "Brak danych Weteranów w archiwum."
            return

        for root, dirs, files in os.walk(FOLDER_ARCHIWUM_MOZGOW):
            if 'pogoda.json' in files:
                try:
                    p = wczytaj_json(os.path.join(root, 'pogoda.json'))
                    if p.get('btc_macro') != akt_macro:
                        continue
                    dystans = abs(akt_rsi - float(p.get('btc_rsi_15m', 50.0)))
                    kandydaci.append({'sciezka_folderu': root, 'dystans': dystans, 'pogoda': p})
                except Exception:
                    pass

        if not kandydaci:
            with ml_lock:
                miner_info['doradca'] = "Szukam odpowiednich Weteranów..."
            return

        kandydaci.sort(key=lambda x: x['dystans'])
        top_kandydaci = kandydaci[:10]

        odrzuty = wczytaj_json(PLIK_ML_ODRZUTY, domyslny=[])
        limit_czasowy = time.time() - 14400 
        probki_arena = [o for o in odrzuty if float(o.get('ts', 0)) >= limit_czasowy]

        if len(probki_arena) < 20: 
            with ml_lock:
                miner_info['doradca'] = "Czekam na próbki z rynku do turnieju..."
            return

        X_long = []
        y_long_wynik = []
        X_short = []
        y_short_wynik = []
        for o in probki_arena:
            feat = ml_ekstraktuj_cechy(o)
            if not feat:
                continue
            w = int(o.get('wynik', 0))
            if o.get('kierunek', 'LONG') == 'LONG':
                X_long.append(feat)
                y_long_wynik.append(w)
            else:
                X_short.append(feat)
                y_short_wynik.append(w)

        najlepszy_doradca_folder = None
        najlepszy_pnl = -9999.0
        v_tp = 0.60
        v_sl = -1.50

        for kandydat in top_kandydaci:
            folder = kandydat['sciezka_folderu']
            symulowany_zysk = 0.0

            if os.path.exists(os.path.join(folder, 'mythos_brain_long.pkl')) and len(X_long) > 0:
                try:
                    clf = joblib.load(os.path.join(folder, 'mythos_brain_long.pkl'))
                    for i, p in enumerate(clf.predict(X_long)):
                        if p == 1:
                            symulowany_zysk += v_tp if y_long_wynik[i] == 1 else v_sl
                except Exception:
                    pass

            if os.path.exists(os.path.join(folder, 'mythos_brain_short.pkl')) and len(X_short) > 0:
                try:
                    clf_s = joblib.load(os.path.join(folder, 'mythos_brain_short.pkl'))
                    for i, p in enumerate(clf_s.predict(X_short)):
                        if p == 1:
                            symulowany_zysk += v_tp if y_short_wynik[i] == 1 else v_sl
                except Exception:
                    pass

            if symulowany_zysk > najlepszy_pnl:
                najlepszy_pnl = symulowany_zysk
                najlepszy_doradca_folder = folder

        if najlepszy_doradca_folder and najlepszy_pnl > 0:
            docelowy_l = os.path.join(katalog_skryptu, 'mythos_doradca_long.pkl')
            docelowy_s = os.path.join(katalog_skryptu, 'mythos_doradca_short.pkl')
            src_l = os.path.join(najlepszy_doradca_folder, 'mythos_brain_long.pkl')
            src_s = os.path.join(najlepszy_doradca_folder, 'mythos_brain_short.pkl')
            symbioza_udana = False

            try:
                if os.path.exists(src_l) and len(X_long) >= 10 and len(set(y_long_wynik)) > 1:
                    clf_l = joblib.load(src_l)
                    clf_l.set_params(warm_start=True, max_iter=clf_l.max_iter + 20)
                    clf_l.fit(X_long, y_long_wynik)
                    bezpieczny_zapis_modelu(clf_l, docelowy_l)
                    symbioza_udana = True
                elif os.path.exists(src_l):
                    shutil.copy2(src_l, docelowy_l)

                if os.path.exists(src_s) and len(X_short) >= 10 and len(set(y_short_wynik)) > 1:
                    clf_s = joblib.load(src_s)
                    clf_s.set_params(warm_start=True, max_iter=clf_s.max_iter + 20)
                    clf_s.fit(X_short, y_short_wynik)
                    bezpieczny_zapis_modelu(clf_s, docelowy_s)
                    symbioza_udana = True
                elif os.path.exists(src_s):
                    shutil.copy2(src_s, docelowy_s)

                nazwa_doradcy = os.path.basename(os.path.dirname(najlepszy_doradca_folder)) + " / " + os.path.basename(najlepszy_doradca_folder)
                with ml_lock: 
                    if symbioza_udana:
                        miner_info['doradca'] = f"\033[96m{nazwa_doradcy} (Est. zysk 4h: +{najlepszy_pnl:.2f}%) [🧬 ZMODYFIKOWANO]\033[0m"
                    else:
                        miner_info['doradca'] = f"\033[92m{nazwa_doradcy} (Est. zysk 4h: +{najlepszy_pnl:.2f}%)\033[0m"

            except Exception as e:
                if os.path.exists(src_l):
                    shutil.copy2(src_l, docelowy_l)
                if os.path.exists(src_s):
                    shutil.copy2(src_s, docelowy_s)
                nazwa_doradcy = os.path.basename(os.path.dirname(najlepszy_doradca_folder)) + " / " + os.path.basename(najlepszy_doradca_folder)
                with ml_lock:
                    miner_info['doradca'] = f"\033[92m{nazwa_doradcy} (Est. zysk 4h: +{najlepszy_pnl:.2f}%)\033[0m"
        else:
            with ml_lock:
                miner_info['doradca'] = "\033[93mWszyscy Weterani na Arenie straciliby pieniądze.\033[0m"
    except Exception as e:
        pass

def watek_uczenia_ml():

    time.sleep(15)
    tscv = TimeSeriesSplit(n_splits=3)
    while True:
        try:
            teraz = time.time()
            limit_czasowy = teraz - aktywne_okno_czasowe 

            historia = pobierz_pelna_historie(aktywne_okno_czasowe)
            n_real_long, n_real_short = 0, 0
            for t in historia:
                if float(t.get('ts_sprzedazy', t.get('ts_zakupu', 0))) < limit_czasowy:
                    continue
                if t.get('kierunek', 'LONG').upper() == 'LONG':
                    n_real_long += 1
                else:
                    n_real_short += 1
            del historia
            gc.collect()

            krotki_long, krotki_short = [], []
            odrzuty_ocenione = wczytaj_json(PLIK_ML_ODRZUTY, domyslny=[])
            uzyte_odrzuty = [o for o in odrzuty_ocenione if float(o.get('ts', 0)) >= limit_czasowy][-ML_MAX_PROBEK:]
            del odrzuty_ocenione
            gc.collect()

            n_sim_long, n_sim_short = 0, 0
            for o in uzyte_odrzuty:
                feat = ml_ekstraktuj_cechy(o)
                if not feat:
                    continue
                kier = o.get('kierunek', "SHORT" if float(o.get('score', 0)) < 0 else "LONG")
                if kier == 'LONG':
                    krotki_long.append((float(o.get('ts', 0)), feat, o.get('wynik', 0)))
                    n_sim_long += 1
                else:
                    krotki_short.append((float(o.get('ts', 0)), feat, o.get('wynik', 0)))
                    n_sim_short += 1
            del uzyte_odrzuty
            gc.collect()

            krotki_long.sort(key=lambda x: x[0])
            krotki_short.sort(key=lambda x: x[0])
            X_long = [k[1] for k in krotki_long]
            y_long = [k[2] for k in krotki_long]
            X_short = [k[1] for k in krotki_short]
            y_short = [k[2] for k in krotki_short]
            del krotki_long, krotki_short
            gc.collect()

            gotowy_l = False
            acc_long = 0.5
            fp_long = 0.0
            if len(X_long) >= ML_MIN_PROBEK:
                acc_long, fp_long = ewaluacja_modelu_oos_surowa(X_long[-100000:], y_long[-100000:], tscv)
                clf_l = pobierz_model_bazowy()
                clf_l.fit(X_long[-MAX_FIT_SAMPLES:], y_long[-MAX_FIT_SAMPLES:])
                bezpieczny_zapis_modelu(clf_l, PLIK_ML_MODEL_LONG)
                bezpieczny_zapis_modelu(clf_l, PLIK_ML_MODEL_BIN)
            if os.path.exists(PLIK_ML_MODEL_LONG):
                gotowy_l = True

            gotowy_s = False
            acc_short = 0.5
            fp_short = 0.0
            if len(X_short) >= ML_MIN_PROBEK:
                acc_short, fp_short = ewaluacja_modelu_oos_surowa(X_short[-100000:], y_short[-100000:], tscv)
                clf_s = pobierz_model_bazowy()
                clf_s.fit(X_short[-MAX_FIT_SAMPLES:], y_short[-MAX_FIT_SAMPLES:])
                bezpieczny_zapis_modelu(clf_s, PLIK_ML_MODEL_SHORT)
            if os.path.exists(PLIK_ML_MODEL_SHORT):
                gotowy_s = True

            with ml_lock:
                ml_dane_zapis = stan_ml.pobierz()
                ml_dane_zapis.update({
                    "gotowy_long": gotowy_l, "dokladnosc_long": acc_long, "n_real_long": n_real_long, "n_sim_long": n_sim_long,
                    "gotowy_short": gotowy_s, "dokladnosc_short": acc_short, "n_real_short": n_real_short, "n_sim_short": n_sim_short,
                    "model_gotowy": True, "wersja": "61.0.8 (KEY ERROR FIX 🛠️)",
                    "fp_rate_long": fp_long, "fp_rate_short": fp_short,
                    "wymuszony_retrain_long": False, "wymuszony_retrain_short": False,
                    "wymuszony_retrain": False, "feedback_ts": time.time()
                })
                if "min_pewnosc_ml" not in ml_dane_zapis:
                    ml_dane_zapis["min_pewnosc_ml"] = 0.45 if (acc_long > 0.55 or acc_short > 0.55) else 0.55
                stan_ml.aktualizuj(ml_dane_zapis)

            if gotowy_l or gotowy_s:
                zarchiwizuj_mozgi()
            del X_long, y_long, X_short, y_short
            gc.collect()
        except Exception as e:
            pass
        time.sleep(ML_INTERWAL)

def watek_post_mortem():

    while True:
        time.sleep(120)
        try:
            historia = pobierz_pelna_historie(aktywne_okno_czasowe)
            teraz = time.time()
            analizowane = [t for t in historia if (teraz - aktywne_okno_czasowe) <= float(t.get('ts_sprzedazy') or 0) <= (teraz - 7200) and t.get('kierunek', 'LONG').upper() == 'LONG']
            if not analizowane: 
                stan_korekty_sl.aktualizuj({})
                time.sleep(900)
                continue

            do_badania = analizowane[-30:]
            wyniki = {'tanie': {'w': 0, 't': 0}, 'srednie': {'w': 0, 't': 0}, 'drogie': {'w': 0, 't': 0}}
            ominiete_rakiety = 0

            for t in do_badania:
                try:
                    symbol = t['symbol']
                    kierunek = t.get('kierunek', 'LONG')
                    p_addr = t.get('pool_address', symbol) 

                    cena_sprzedazy = float(t.get('cena_sprzedazy') or t.get('cena') or 0)
                    cena_kupna = float(t.get('cena_kupna') or t.get('cena') or 0)
                    if cena_sprzedazy <= 0:
                        continue
                    ts_zakupu = float(t.get('ts_zakupu') or t.get('ts_sprzedazy') or 0)
                    kat = pobierz_kategorie(cena_kupna)

                    ohlcv = pobierz_ohlcv_defi(p_addr, 'minute', 288) 
                    if not ohlcv or len(ohlcv) < 2:
                        continue

                    najgorszy_zjazd_od_kupna = 0.0
                    najwyzszy_wzrost_po_sell = 0.0
                    ts_sprzedazy_sec = float(t.get('ts_sprzedazy') or 0)

                    for swieca in ohlcv:
                        sw_ts = swieca[0]
                        high = float(swieca[2])
                        low = float(swieca[3])
                        if kierunek == 'LONG':
                            spadek_kupno = ((low - cena_kupna) / cena_kupna) * 100
                            if sw_ts <= ts_sprzedazy_sec and spadek_kupno < najgorszy_zjazd_od_kupna:
                                najgorszy_zjazd_od_kupna = spadek_kupno
                            if sw_ts > ts_sprzedazy_sec:
                                ruch_po_sell = ((high - cena_sprzedazy) / cena_sprzedazy) * 100
                                if ruch_po_sell > najwyzszy_wzrost_po_sell:
                                    najwyzszy_wzrost_po_sell = ruch_po_sell
                        else:
                            spadek_kupno = ((cena_kupna - high) / cena_kupna) * 100
                            if sw_ts <= ts_sprzedazy_sec and spadek_kupno < najgorszy_zjazd_od_kupna:
                                najgorszy_zjazd_od_kupna = spadek_kupno
                            if sw_ts > ts_sprzedazy_sec:
                                ruch_po_sell = ((cena_sprzedazy - low) / cena_sprzedazy) * 100
                                if ruch_po_sell > najwyzszy_wzrost_po_sell:
                                    najwyzszy_wzrost_po_sell = ruch_po_sell

                    if 'STOP LOSS' in t.get('powod', '').upper():
                        wyniki[kat]['t'] += 1
                        if najwyzszy_wzrost_po_sell >= PROG_ZAROBKU and najgorszy_zjazd_od_kupna <= MAX_AKCEPTOWALNY_SPADEK:
                            wyniki[kat]['w'] += 1
                    if najwyzszy_wzrost_po_sell >= 4.0:
                        ominiete_rakiety += 1
                    time.sleep(60.0)
                except Exception:
                    time.sleep(60.0) 

            korekty = {}
            for kat, dane in wyniki.items():
                ratio = dane['w'] / dane['t'] if dane['t'] > 0 else 0
                kor = 0.0
                if ratio >= 0.50:
                    kor = -0.30
                elif ratio >= 0.30:
                    kor = -0.15
                korekty[kat] = {"korekta": kor, "whipsaw": dane['w'], "total": dane['t']}
            stan_korekty_sl.aktualizuj(korekty)
            stan_rakiet.aktualizuj({"ilosc_rakiet": ominiete_rakiety, "ts": time.time()})
        except Exception as e:
            pass

def wczytaj_komunikat_odrzuty(minuty=15):
    folder = os.path.join(katalog_skryptu, 'archiwum_odrzutow')
    if not os.path.exists(folder):
        return []
    limit = time.time() - (minuty * 60)
    odrzuty = []
    try:
        for d in [datetime.now(), datetime.now()-timedelta(hours=1)]:
            godzina_str = d.strftime("%H_00")
            p = os.path.join(folder, d.strftime('%Y-%m-%d'), godzina_str, 'odrzuty.json')
            if os.path.exists(p) and os.path.getsize(p) > 0:
                dane = wczytaj_json(p, domyslny=[])
                odrzuty.extend([x for x in dane if float(x.get('timestamp') or 0) >= limit])
    except Exception:
        pass
    return odrzuty

def symuluj_scenariusze_przyszlosci(sym, atr_proc):
    try:
        bazowa_cena = 1.0
        zmiennosc = atr_proc / 100.0
        if zmiennosc <= 0:
            return 0.5
        ruchy = np.random.normal(0, zmiennosc / np.sqrt(60), (1000, 60))
        sciezki = bazowa_cena * np.prod(1 + ruchy, axis=1) 
        return round(float(np.mean(sciezki > bazowa_cena)), 2)
    except Exception:
        return 0.5

def znajdz_optymalne_okno(historia_pelna):
    okna_do_testu = [14400, 28800, 43200, 86400, 172800] 
    teraz = time.time()
    najlepsze_okno = 86400
    najlepszy_wynik = -9999.0
    for okno in okna_do_testu:
        probki = [t for t in historia_pelna if (teraz - okno) <= float(t.get('ts_sprzedazy', 0)) <= teraz]
        if len(probki) < 5:
            continue
        wynik = sum(float(t.get('profit_proc', 0)) for t in probki) * (sum(1 for t in probki if float(t.get('profit_proc', 0)) > 0) / len(probki))
        if wynik > najlepszy_wynik:
            najlepszy_wynik = wynik
            najlepsze_okno = okno
    return najlepsze_okno

def watek_siatki():

    ostatni_turniej_ts = 0  

    def oblicz_plynne_koszyki_ai(odrzuty, min_probek=15):
        try:
            if not odrzuty or len(odrzuty) < 50:
                return 12.0, -8.0, {}
            zyskowne_long = [float(o.get('score', 0)) for o in odrzuty if o.get('wynik', 0) == 1 and o.get('kierunek', 'LONG') == 'LONG']
            zyskowne_short = [float(o.get('score', 0)) for o in odrzuty if o.get('wynik', 0) == 1 and o.get('kierunek', 'LONG') == 'SHORT']
            plynne_koszyki = {"LONG": [], "SHORT": []}

            if len(zyskowne_long) >= min_probek:
                kmeans_l = KMeans(n_clusters=min(3, len(set(zyskowne_long))), random_state=42, n_init=10)
                kmeans_l.fit(np.array(zyskowne_long).reshape(-1, 1))
                plynne_koszyki["LONG"] = [round(float(c[0]), 2) for c in kmeans_l.cluster_centers_]

            if len(zyskowne_short) >= min_probek:
                kmeans_s = KMeans(n_clusters=min(3, len(set(zyskowne_short))), random_state=42, n_init=10)
                kmeans_s.fit(np.array(zyskowne_short).reshape(-1, 1))
                plynne_koszyki["SHORT"] = [round(float(c[0]), 2) for c in kmeans_s.cluster_centers_]

            dyn_min_long = max(4.0, min(plynne_koszyki["LONG"])) if plynne_koszyki["LONG"] else 12.0
            dyn_max_short = min(-2.0, max(plynne_koszyki["SHORT"])) if plynne_koszyki["SHORT"] else -8.0
            return dyn_min_long, dyn_max_short, plynne_koszyki
        except Exception:
            return 12.0, -8.0, {}

    while True:
        try:
            mnoznik_mutatora = 1.0
            try:
                rezim_dane = stan_rezimu.pobierz()
                tryb_mutatora = rezim_dane.get('tryb', '')
                if "PANIC" in tryb_mutatora:
                    mnoznik_mutatora = 2.0
                elif "MOMENTUM" in tryb_mutatora:
                    mnoznik_mutatora = 1.5
                elif "AGGRESSIVE" in tryb_mutatora:
                    mnoznik_mutatora = 0.8
            except Exception:
                pass

            mikro_odrzuty = wczytaj_komunikat_odrzuty(15)
            kara_za_panike = KARA_PANIKI_PROC if len(mikro_odrzuty) >= PROG_PANIKI_ODRZUTY else 0.0

            historia_max = pobierz_pelna_historie(172800)

            limit_24h = time.time() - 86400
            historia_24h = [t for t in historia_max if float(t.get('ts_sprzedazy', 0)) >= limit_24h and t.get('kierunek', 'LONG').upper() == 'LONG']
            calkowity_wynik_24h = sum(float(t.get('profit_proc', 0)) for t in historia_24h)
            MAX_STRATA_24H = -12.0 

            bunt_dane = stan_buntu.pobierz()
            if calkowity_wynik_24h <= MAX_STRATA_24H:
                if not bunt_dane.get('wymus_odwrot') or (time.time() - float(bunt_dane.get('ts', 0))) > float(bunt_dane.get('ttl', 43200)):
                    bunt_dane = {
                        'wymus_odwrot': True,
                        'powod': f"SOS_KILLSWITCH: Strata skumulowana LONG 24h: {calkowity_wynik_24h:.2f}%. Wymuszona hibernacja na 12h.",
                        'ts': time.time(),
                        'ttl': 43200 
                    }
                    stan_buntu.aktualizuj(bunt_dane)
            else:
                if bunt_dane.get('wymus_odwrot') and (time.time() - float(bunt_dane.get('ts', 0))) > float(bunt_dane.get('ttl', 43200)):
                    stan_buntu.aktualizuj({})

            aktywne_okno_czasowe = znajdz_optymalne_okno(historia_max)
            historia = pobierz_pelna_historie(aktywne_okno_czasowe)

            hist_long = [t for t in historia if t.get('kierunek', 'LONG').upper() == 'LONG']
            straty_long = len([t for t in hist_long[-20:] if float(t.get('profit_proc', 0)) < 0])

            hist_short = [t for t in historia if t.get('kierunek', 'LONG').upper() == 'SHORT']
            straty_short = len([t for t in hist_short[-20:] if float(t.get('profit_proc', 0)) < 0])

            with ml_lock:
                ml = stan_ml.pobierz()

            bazowy_prog_l = 0.45 if ml.get('dokladnosc_long', 0.5) > 0.6 else 0.55
            nowy_prog_l = min(0.95, round(bazowy_prog_l + 0.08, 2) if straty_long >= 12 else (round(bazowy_prog_l + 0.04, 2) if straty_long >= 8 else bazowy_prog_l))

            bazowy_prog_s = 0.45 if ml.get('dokladnosc_short', 0.5) > 0.6 else 0.55
            nowy_prog_s = min(0.95, round(bazowy_prog_s + 0.08, 2) if straty_short >= 12 else (round(bazowy_prog_s + 0.04, 2) if straty_short >= 8 else bazowy_prog_s))

            nowy_prog_globalny = max(nowy_prog_l, nowy_prog_s)

            if not math.isclose(ml.get('min_pewnosc_ml', 0.0), nowy_prog_globalny, abs_tol=1e-4):
                with ml_lock:
                    ml_dane_zapis = stan_ml.pobierz()
                    ml_dane_zapis['min_pewnosc_ml'] = nowy_prog_globalny
                    stan_ml.aktualizuj(ml_dane_zapis)

            stan_rynku_dane = stan_rynku.pobierz()
            btc_macro = stan_rynku_dane.get('btc_macro', 'NEUTRAL')
            btc_rsi = float(stan_rynku_dane.get('btc_rsi_15m', 50.0))

            wskaznik_paniki = len(mikro_odrzuty) / PROG_PANIKI_ODRZUTY
            sentyment = "EXTREME_FEAR" if wskaznik_paniki > 1.5 else ("FEAR" if wskaznik_paniki > 0.8 else ("GREED" if btc_rsi > 65 else "NEUTRAL"))
            stan_rynku_dane['market_fingerprint'] = f"{btc_macro}_{sentyment}"

            if btc_macro == 'CRASH':
                market_bias = "CRASH_MODE (SHORT ONLY)"
            elif btc_macro == 'BULL':
                market_bias = "BULL_MODE (LONG ONLY)"
            else:
                if ml.get('dokladnosc_long', 0.5) > ml.get('dokladnosc_short', 0.5) + 0.05:
                    market_bias = f"LONG_DOMINANT | {sentyment}"
                elif ml.get('dokladnosc_short', 0.5) > ml.get('dokladnosc_long', 0.5) + 0.05:
                    market_bias = f"SHORT_DOMINANT | {sentyment}"
                else:
                    market_bias = f"NEUTRAL | {sentyment}"

            stan_rynku_dane['market_bias'] = market_bias
            stan_rynku.aktualizuj(stan_rynku_dane)

            odrzuty_do_ai = wczytaj_json(PLIK_ML_ODRZUTY, domyslny=[])
            dyn_min_long, dyn_max_short, mapa_klastrow = oblicz_plynne_koszyki_ai(odrzuty_do_ai[-15000:])

            if btc_macro == 'CRASH' or sentyment == "EXTREME_FEAR":
                dyn_min_long = 999.0
                dyn_max_short = min(-2.0, dyn_max_short + 2.0)
            elif btc_macro == 'BULL':
                dyn_max_short = -999.0
                dyn_min_long = max(4.0, dyn_min_long - 2.0)

            if btc_macro == 'BULL':
                spread_baza = 0.20
                spread_mnoznik = 0.004
                spread_max = 1.00
            elif btc_macro == 'CRASH':
                spread_baza = 0.10
                spread_mnoznik = 0.002
                spread_max = 0.60
            else:
                spread_baza = 0.15
                spread_mnoznik = 0.003
                spread_max = 0.85

            filtry_taktyczne = stan_filtrow.pobierz()
            filtry_taktyczne.update({
                'min_score_long': dyn_min_long, 'min_score_short': dyn_max_short,
                'plynne_koszyki_ai': mapa_klastrow, 'ts_aktualizacji': time.time(),
                'spread_baza': spread_baza,
                'spread_mnoznik': spread_mnoznik,
                'spread_max': spread_max
            })
            stan_filtrow.aktualizuj(filtry_taktyczne)

            tarcza = stan_tarczy.pobierz()
            stara_matryca = tarcza.get('matryca_percentyli', {})
            atr_monet = tarcza.get('atr_monet', {})
            matryca_percentyli = {}

            try:
                if odrzuty_do_ai:
                    _koszyki = {}
                    for _vo in odrzuty_do_ai[-15000:]:
                        _s = float(_vo.get('score', 0))
                        _b = 10 * int(_s / 10)
                        _k = _vo.get('kierunek', 'LONG')
                        _key = f"{_k}_{_b}"
                        if _key not in _koszyki:
                            _koszyki[_key] = {'ruchy': [], 'zjazdy': [], 'wyniki': []}
                        _koszyki[_key]['ruchy'].append(float(_vo.get('max_ruch', 0)))
                        _koszyki[_key]['zjazdy'].append(float(_vo.get('max_zjazd', 0.0)))
                        _koszyki[_key]['wyniki'].append(int(_vo.get('wynik', 0)))

                    for _key, _dane in _koszyki.items():
                        _ruchy = _dane['ruchy']
                        _zjazdy = _dane['zjazdy']
                        if len(_ruchy) >= 5:
                            _mediana_zjazd = np.percentile(_zjazdy, 50) 
                            _ekstremum_zjazd = np.percentile(_zjazdy, 10) 
                            _mediana_ruch = np.percentile(_ruchy, 50)
                            _sl = max(-4.00, min(-1.50, _ekstremum_zjazd * 1.40))
                            _pullback_val = min(0.0, _mediana_zjazd * 0.85)
                            _cel_tp = max(0.60, _mediana_ruch * 0.65)
                            _trigger = max(0.50, _cel_tp * 0.50)
                            _trail = max(0.20, _trigger * 0.30)
                            _stare_dane = stara_matryca.get(_key, {})

                            matryca_percentyli[_key] = {
                                "sl": round((_stare_dane.get('sl', _sl) * 0.3) + (_sl * 0.7), 2),
                                "pullback": round((_stare_dane.get('pullback', _pullback_val) * 0.3) + (_pullback_val * 0.7), 2),
                                "cel_tp": round((_stare_dane.get('cel_tp', _cel_tp) * 0.3) + (_cel_tp * 0.7), 2),
                                "trigger": round((_stare_dane.get('trigger', _trigger) * 0.3) + (_trigger * 0.7), 2),
                                "trail": round((_stare_dane.get('trail', _trail) * 0.3) + (_trail * 0.7), 2),
                                "is_dirty_rocket": True if _mediana_zjazd < -2.5 else False
                            }
            except Exception:
                pass

            transakcje_z_okna = [t for t in historia_max if float(t.get('ts_sprzedazy') or 0) >= (time.time() - aktywne_okno_czasowe)]
            kategorie = {'tanie': [], 'srednie': [], 'drogie': []}
            zyskowne_okno = len([t for t in transakcje_z_okna if float(t.get('profit_proc', 0)) > 0])
            wr_okno = round((zyskowne_okno / len(transakcje_z_okna)) * 100, 2) if len(transakcje_z_okna) > 0 else 50.0

            for t in transakcje_z_okna:
                spadek = float(t.get('max_spadek_w_trakcie') or 0)
                if spadek < 0:
                    kategorie[pobierz_kategorie(float(t.get('cena_kupna') or 0))].append(spadek)

            unikalne_pule = list(set([t.get('pool_address', t.get('symbol')) for t in historia[-100:] if 'symbol' in t]))
            for sym in unikalne_pule[:20]:  
                try:
                    ohlcv = pobierz_ohlcv_defi(sym, 'minute', 200)
                    if ohlcv and len(ohlcv) >= 15:
                        df = pd.DataFrame(ohlcv, columns=['ts', 'open', 'high', 'low', 'close', 'vol'])
                        df['prev_close'] = df['close'].shift(1)
                        df['tr'] = df[['high', 'low', 'prev_close']].apply(lambda x: max(x['high'] - x['low'], abs(x['high'] - x['prev_close']), abs(x['low'] - x['prev_close'])), axis=1)
                        atr_proc = (df['tr'].mean() / df['close'].iloc[-1]) * 100
                        atr_monet[sym] = round((atr_monet.get(sym, atr_proc) * 0.70) + (atr_proc * 0.30), 2)
                    time.sleep(60.0) 
                except Exception:
                    pass

            limit_szpilek = time.time() - 604800 
            szpilki_monet = {}
            for o in odrzuty_do_ai:
                if float(o.get('ts', 0)) < limit_szpilek:
                    continue
                _sym = o.get('symbol')
                _ruch = float(o.get('max_ruch', 0))
                if _sym and _ruch > 1.5: 
                    szpilki_monet.setdefault(_sym, []).append(_ruch)

            teraz_data = datetime.now()
            czy_weekend = (teraz_data.weekday() == 4 and teraz_data.hour >= 18) or (teraz_data.weekday() >= 5)

            profile_monet = tarcza.get('profile_monet', {})
            nowe_profile = {}
            grupowanie_symbole = {}
            for t in transakcje_z_okna:
                sym = t.get('symbol')
                if sym:
                    grupowanie_symbole.setdefault(sym, []).append(t)

            for sym, atr_val in atr_monet.items():
                stary_profil = profile_monet.get(sym, {})
                szpilki_dla_sym = szpilki_monet.get(sym, [])

                if len(szpilki_dla_sym) >= 3:
                    hist_tp = np.percentile(szpilki_dla_sym, 80)
                    if czy_weekend:
                        flash_tp = (hist_tp * 0.70) + (atr_val * 2.5 * 0.30)
                    else:
                        flash_tp = (hist_tp * 0.30) + (atr_val * 2.0 * 0.70)
                    flash_tp = round(flash_tp * 0.85, 2) 
                else:
                    mnoznik = 3.0 if czy_weekend else 2.0
                    flash_tp = round(max(2.0, atr_val * mnoznik), 2)

                flash_tp = min(25.0, max(1.5, flash_tp))

                nowe_profile[sym] = {
                    'chciwosc': float(stary_profil.get('chciwosc', 1.0)),
                    'opt_sl': float(stary_profil.get('opt_sl', -1.50)),
                    'opt_tp': float(stary_profil.get('opt_tp', 0.60)),
                    'symulowany_zysk': float(stary_profil.get('symulowany_zysk', 0.0)),
                    'probki': int(stary_profil.get('probki', 0)),
                    'prawd_przyszlosci': symuluj_scenariusze_przyszlosci(sym, float(atr_val)),
                    'zombie_ttl': max(600, min(7200, int((1.5 / max(0.1, atr_val)) * 1200))),
                    'flash_tp': flash_tp
                }

            for sym, transakcje in grupowanie_symbole.items():
                if len(transakcje) >= 3:
                    najlepszy_pnl = -9999.0
                    optymalny_sl = -1.50
                    optymalny_tp = 0.60
                    for test_sl in np.arange(-0.3, -4.0, -0.2):
                        for test_tp in np.arange(0.3, 3.0, 0.2):
                            symulowany_pnl = sum(test_sl if float(tr.get('max_spadek_w_trakcie', tr.get('profit_proc', 0))) <= test_sl else (test_tp if float(tr.get('najwyzszy_wzrost_po_sell', tr.get('profit_proc', 0))) >= test_tp else float(tr.get('profit_proc', 0))) for tr in transakcje)
                            if symulowany_pnl > najlepszy_pnl:
                                najlepszy_pnl = symulowany_pnl
                                optymalny_sl = test_sl
                                optymalny_tp = test_tp

                    wyliczona_chciwosc = max(0.5, min(2.0, optymalny_tp / 0.60))
                    nowa_chciwosc = round((float(profile_monet.get(sym, {}).get('chciwosc', 1.0)) * 0.70) + (wyliczona_chciwosc * 0.30), 2)

                    zyskowny_czas = []
                    for tr in transakcje:
                        if float(tr.get('profit_proc', 0)) > 0:
                            czas_trwania = float(tr.get('ts_sprzedazy', 0)) - float(tr.get('ts_zakupu', 0))
                            if czas_trwania > 0:
                                zyskowny_czas.append(czas_trwania)

                    if len(zyskowny_czas) >= 2:
                        czas_bazowy = np.percentile(zyskowny_czas, 80)
                        zombie_ttl = max(600, min(7200, int(czas_bazowy * 2.5))) 
                    else:
                        atr_sym = float(atr_monet.get(sym, 2.0))
                        zombie_ttl = max(600, min(7200, int((1.5 / max(0.1, atr_sym)) * 1200)))

                    if sym not in nowe_profile:
                        nowe_profile[sym] = {'chciwosc': 1.0, 'opt_sl': -1.50, 'opt_tp': 0.60, 'symulowany_zysk': 0.0, 'probki': 0, 'prawd_przyszlosci': 0.50, 'zombie_ttl': 1800, 'flash_tp': 2.0}

                    nowe_profile[sym].update({
                        'chciwosc': nowa_chciwosc, 
                        'opt_sl': round(optymalny_sl, 2), 
                        'opt_tp': round(optymalny_tp, 2),
                        'symulowany_zysk': round(najlepszy_pnl, 2), 
                        'probki': len(transakcje),
                        'zombie_ttl': zombie_ttl
                    })

            wytyczne = {}
            korekty_sl = stan_korekty_sl.pobierz()
            suma_total_sl = sum([d.get('total', 0) for d in korekty_sl.values()])
            globalny_ratio_szarpania = (sum([d.get('whipsaw', 0) for d in korekty_sl.values()]) / suma_total_sl) if suma_total_sl > 0 else 0.10

            if btc_macro == 'CRASH' or globalny_ratio_szarpania > 0.40:
                baza_czas_wer = 45
                tryb_weryf = "BUNKIER"
            elif btc_macro == 'BULL' and globalny_ratio_szarpania < 0.20:
                baza_czas_wer = 8
                tryb_weryf = "AGRESJA"
            else:
                baza_czas_wer = 20
                tryb_weryf = "STANDARD"

            nowy_mnoznik_smyczy = round(((max(0.80, min(1.30, wr_okno / 50.0)) + max(0.80, 1.00 - (globalny_ratio_szarpania * 0.5)) + (1.00 / float(stan_rynku_dane.get('poziom_rygoru', 1.0)))) / 3.0) * mnoznik_mutatora, 2)
            skala_prog = max(0.60, min(2.00, nowy_mnoznik_smyczy * 1.10))

            stare_wytyczne = stan_wytycznych.pobierz()
            for kat, lista in kategorie.items():
                nowy_sl_kat = max(-99.0, min(-0.10, ((sum(lista) / len(lista)) if len(lista) >= 3 else DOMYSLNY_SPADEK) + kara_za_panike + float(korekty_sl.get(kat, {}).get('korekta', 0.0))) * mnoznik_mutatora)
                wytyczne[kat] = round((stare_wytyczne.get(kat, DOMYSLNY_SPADEK) * 0.70) + (nowy_sl_kat * 0.30), 2)

            if not wytyczne:
                wytyczne = {'tanie': DOMYSLNY_SPADEK, 'srednie': DOMYSLNY_SPADEK, 'drogie': DOMYSLNY_SPADEK}

            tarcza.update({
                'dynamiczny_sl': wytyczne, 'sl_wielka_trojka': -0.70, 'ai_mnoznik_smyczy': nowy_mnoznik_smyczy, 'skutecznosc_48h': wr_okno,
                'aktywne_okno_pamieci': aktywne_okno_czasowe, 
                'ai_progi_wejscia': {"prog_rakieta": round(0.70 * skala_prog, 2), "start_b2": round(1.20 * skala_prog, 2), "start_b3": round(2.00 * skala_prog, 2), "start_b4": round(3.50 * skala_prog, 2), "start_b5": round(6.00 * skala_prog, 2), "start_b6": round(10.00 * skala_prog, 2)},
                'matryca_percentyli': matryca_percentyli, 'atr_monet': atr_monet, 'profile_monet': nowe_profile,
                'czas_weryfikacji_baza': baza_czas_wer, 'tryb_weryfikacji': tryb_weryf
            })
            stan_tarczy.aktualizuj(tarcza)
            stan_wytycznych.aktualizuj(wytyczne)

            ewolucja_wag_ai()
            if time.time() - ostatni_turniej_ts > 1800:
                przeprowadz_turniej_doradcow()
                ostatni_turniej_ts = time.time()

        except Exception as e:
            log.error(f"Błąd siatki rygoru: {e}")
        time.sleep(120)

def watek_zwiadu():

    while True:
        try:
            os.system('clear')
            print("\033[96m🚀 WYWIAD V61.0.8 | SOLANA DEFI EDITION (KEY ERROR FIX 🛠️)\033[0m")
            print("-" * 65)
            try: 
                stan = stan_rynku.pobierz()
                b = stan.get('market_bias', 'NEUTRAL')
                btc_mac = stan.get('btc_macro', 'NEUTRAL')
                btc_rsi = stan.get('btc_rsi_15m', 50)
            except Exception:
                b = "NEUTRAL"
                btc_mac = "NEUTRAL"
                btc_rsi = 50

            try:
                tarcza_dane = stan_tarczy.pobierz()
                czas_wer = tarcza_dane.get('czas_weryfikacji_baza', 20)
                tryb_wer = tarcza_dane.get('tryb_weryfikacji', 'STANDARD')
                wer_txt = f"⏱️ BAZA WERYF.: ~{czas_wer}s [{tryb_wer}] (Losowana per-signal)"

                dyn_sl = tarcza_dane.get('dynamiczny_sl', {})
                t_sl = dyn_sl.get('tanie', DOMYSLNY_SPADEK) if isinstance(dyn_sl, dict) else dyn_sl
                s_sl = dyn_sl.get('srednie', DOMYSLNY_SPADEK) if isinstance(dyn_sl, dict) else dyn_sl
                d_sl = dyn_sl.get('drogie', DOMYSLNY_SPADEK) if isinstance(dyn_sl, dict) else dyn_sl
                smycz = tarcza_dane.get('ai_mnoznik_smyczy', 1.0)
                tarcza_sl_txt = f"🛡️ BAZA SL: T:{t_sl}% | S:{s_sl}% | D:{d_sl}% (Mnożnik Smyczy: {smycz}x)"
            except Exception: 
                wer_txt = "⏱️ WERYFIKACJA: BAZA [STANDARD]"
                tarcza_sl_txt = "🛡️ BAZA SL: Brak danych"

            try:
                bunt_dane = stan_buntu.pobierz()
                if bunt_dane.get('wymus_odwrot'):
                    pozostalo_h = max(0.0, (float(bunt_dane.get('ttl', 43200)) - (time.time() - float(bunt_dane.get('ts', 0)))) / 3600)
                    wer_txt += f"\n └─ 🚨 \033[91mKILLSWITCH AKTYWNY: Handel zablokowany (Kwarantanna: {pozostalo_h:.1f}h)\033[0m"
            except Exception:
                pass

            godziny_okna = int(aktywne_okno_czasowe / 3600)
            print(f"🎯 WNIOSKI TAKTYCZNE:\n └─ Market Bias: \033[1;93m{b}\033[0m (SOL Makro: {btc_mac} | RSI: {btc_rsi})\n └─ Pamięć AI: Zoptymalizowana do ostatnich \033[95m{godziny_okna} godzin\033[0m.\n └─ {wer_txt}\n └─ {tarcza_sl_txt}\n" + "-" * 65)

            odrzuty_cnt = len(wczytaj_komunikat_odrzuty(15))
            rakiety_dane = stan_rakiet.pobierz().get('ilosc_rakiet', 0)

            for _ in range(15):
                with ml_lock:
                    ml = stan_ml.pobierz()
                n_l, n_s = ml.get('n_real_long', 0) + ml.get('n_sim_long', 0), ml.get('n_real_short', 0) + ml.get('n_sim_short', 0)
                gotowy_l, gotowy_s = ml.get('gotowy_long', False), ml.get('gotowy_short', False)
                rygor_l_disp = ml.get('rygor_long', ml.get('min_pewnosc_ml', 0.55))
                rygor_s_disp = ml.get('rygor_short', ml.get('min_pewnosc_ml', 0.55))

                status_l_hud = "\033[92m✅ ONLINE\033[0m" if gotowy_l else ("\033[91m⚠️ RETRAIN\033[0m" if ml.get('wymuszony_retrain_long', False) else "\033[93m🟡 STANDBY\033[0m")
                status_s_hud = "\033[92m✅ ONLINE\033[0m" if gotowy_s else ("\033[91m⚠️ RETRAIN\033[0m" if ml.get('wymuszony_retrain_short', False) else "\033[93m🟡 STANDBY\033[0m")

                knebel_l_val = float(ml.get('knebel_long', 0.0))
                knebel_s_val = float(ml.get('knebel_short', 0.0))
                knebel_txt = ""
                if knebel_l_val > 0.0 or knebel_s_val > 0.0:
                    knebel_txt = f" | \033[95m🥷 KNEBEL L:+{knebel_l_val:.2f} S:+{knebel_s_val:.2f}\033[0m"

                ml_txt = f"🎯 SKUTECZNOŚĆ AI : L: {ml.get('dokladnosc_long', 0)*100:.0f}% | S: {ml.get('dokladnosc_short', 0)*100:.0f}%" if (gotowy_l or gotowy_s or ml.get('model_gotowy')) else "🎯 SKUTECZNOŚĆ AI : Czekam na przeliczenie matrycy..."
                rygor_txt = f"⚖️ RYGORY WEJŚCIA : LONG: \033[92m{rygor_l_disp:.2f}\033[0m | SHORT: \033[91m{rygor_s_disp:.2f}\033[0m{knebel_txt}"

                with ml_lock:
                    m_akt, m_tot, m_cur, m_sym = miner_info['aktywnosc'], miner_info['total'], miner_info['aktualny'], miner_info['symbol']
                    doradca_txt = miner_info.get('doradca', 'Szukam Weterana w Archiwum...')
                miner_txt = f"[{'█' * int((m_cur / m_tot) * 10) + '░' * (10 - int((m_cur / m_tot) * 10))}] {m_cur}/{m_tot} ({m_sym})" if (m_tot > 0 and m_cur <= m_tot and m_akt == 'Analiza RAM') else m_akt

                wiedza_l_txt = f"🧠 PRÓBKI LONG (Ost. {godziny_okna}H) : {n_l}"
                wiedza_s_txt = f"🧠 PRÓBKI SHORT (Ost. {godziny_okna}H) : {n_s}"

                dynamiczny_cel = max(200, godziny_okna * 300) 
                suma_probek = n_l + n_s
                proc_tarcza = min(100, int((suma_probek / dynamiczny_cel) * 100)) if dynamiczny_cel > 0 else 0

                if gotowy_l or gotowy_s:
                    tarcza_status = "\033[92mAKTYWNA (ML ONLINE)\033[0m"
                    if proc_tarcza < 100:
                        proc_tarcza = 100
                else:
                    tarcza_status = "\033[93mZBIERAM...\033[0m"

                tarcza_txt = f"🛡️ TARCZA RISK-OFF: \033[94m[{'█' * int(proc_tarcza / 10)}{'░' * (10 - int(proc_tarcza / 10))}]\033[0m {suma_probek}/{dynamiczny_cel} ({tarcza_status})"

                sys.stdout.write(f"\r🕒 {datetime.now().strftime('%H:%M:%S')} | 🚀Ominięte:{rakiety_dane} | Odrzuty:{odrzuty_cnt}\033[K\n ⛏️ KOPALNIA : \033[93m{miner_txt}\033[0m\033[K\n {ml_txt}\033[K\n {rygor_txt}\033[K\n {wiedza_l_txt}\033[K\n {wiedza_s_txt}\033[K\n {tarcza_txt}\033[K\n 🔁 STATUS MODELU : L: {status_l_hud} | S: {status_s_hud}\033[K\n ⚖️ GŁOS WETERANA : {doradca_txt}\033[K\033[8A")
                sys.stdout.flush()
                time.sleep(1)
        except Exception:
            time.sleep(5)

if __name__ == "__main__":
    for tgt in [serce_wywiadu, watek_post_mortem, watek_siatki, watek_uczenia_ml, watek_kopalni_danych, watek_makro_sol]:
        threading.Thread(target=tgt, daemon=True).start()
    watek_zwiadu()

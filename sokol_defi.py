import time, os, requests, threading
import talib
import numpy as np
from datetime import datetime
from utils import zapisz_json_atomic, wczytaj_json, setup_logger, FOLDER_RAM
import zmq
from requests.adapters import HTTPAdapter

# ============================================================
# 🦅 SOKÓŁ V71.4 | LIVE COUNTER + OHLCV ENGINE 🚀 (POPRAWKA MINT 🎯)
# ============================================================

SLEEP_TIME          = 2.0         
MIN_SLEEP           = 0.5         
MAX_SLEEP           = 10.0        
TOP_PUL_DO_SKANU    = 80          

katalog_skryptu = os.path.dirname(os.path.abspath(__file__))
PLIK_SYGNALOW_ANALITYK = os.path.join(FOLDER_RAM, 'sygnaly_sokola.json')
PLIK_LOGU = os.path.join(katalog_skryptu, 'sokol_defi.log')
PLIK_PAMIECI_OHLCV = os.path.join(FOLDER_RAM, 'ohlcv_memory.json')

log = setup_logger('SOKOL', PLIK_LOGU)

context_zmq = zmq.Context()
publisher = context_zmq.socket(zmq.PUB)
publisher.setsockopt(zmq.LINGER, 0)
publisher.bind("tcp://127.0.0.1:5555")

HEADERS = {'Accept': 'application/json', 'User-Agent': 'Mozilla/5.0'}

_http_session = requests.Session()
_http_adapter = HTTPAdapter(pool_connections=10, pool_maxsize=10)
_http_session.mount('https://', _http_adapter)

katalog_wskaznikow = {}
adresy_do_sledzenia = []
katalog_surowych_swiec = {} 

def adjust_throttle(success):
    global SLEEP_TIME
    if success: SLEEP_TIME = max(MIN_SLEEP, SLEEP_TIME - 0.1)
    else: SLEEP_TIME = min(MAX_SLEEP, SLEEP_TIME + 2.0)

def oblicz_wskazniki_talib(ohlcv_list):
    if not ohlcv_list or len(ohlcv_list) < 15:
        return None
        
    ohlcv_list = sorted(ohlcv_list, key=lambda x: x[0])
    is_newborn = len(ohlcv_list) < 50
    
    try:
        close_prices = np.array([float(x[4]) for x in ohlcv_list])
        high_prices = np.array([float(x[2]) for x in ohlcv_list])
        low_prices = np.array([float(x[3]) for x in ohlcv_list])
        volumes = np.array([float(x[5]) for x in ohlcv_list])

        rsi = talib.RSI(close_prices, timeperiod=14)[-1]
        adx = talib.ADX(high_prices, low_prices, close_prices, timeperiod=14)[-1]
        mfi = talib.MFI(high_prices, low_prices, close_prices, volumes, timeperiod=14)[-1]
        roc = talib.ROC(close_prices, timeperiod=14)[-1]
        
        if len(close_prices) >= 35:
            macd, macdsignal, macdhist = talib.MACD(close_prices, fastperiod=12, slowperiod=26, signalperiod=9)
            macd_val = macdhist[-1]
        else:
            macd_val = 0.0
        
        if not is_newborn:
            ema50 = talib.EMA(close_prices, timeperiod=50)[-1]
            odchylenie_1h = ((close_prices[-1] - ema50) / ema50) * 100 if ema50 > 0 else 0.0
        else:
            srednia = np.mean(close_prices)
            odchylenie_1h = ((close_prices[-1] - srednia) / srednia) * 100 if srednia > 0 else 0.0

        if len(close_prices) >= 200:
            ema200 = talib.EMA(close_prices, timeperiod=200)[-1]
            odchylenie_4h = ((close_prices[-1] - ema200) / ema200) * 100 if ema200 > 0 else 0.0
        else:
            odchylenie_4h = odchylenie_1h
        
        vol_sma = talib.SMA(volumes, timeperiod=10)[-1] if len(volumes) >= 10 else np.mean(volumes)
        div_val = (volumes[-1] / vol_sma) if vol_sma > 0 else 1.0

        features = [0.0] * 17
        features[1] = float(odchylenie_4h if not np.isnan(odchylenie_4h) else 0.0)
        features[2] = float(odchylenie_1h if not np.isnan(odchylenie_1h) else 0.0)
        features[13] = float(macd_val if not np.isnan(macd_val) else 0.0)
        features[16] = float(div_val if not np.isnan(div_val) else 0.0)

        return {
            'rsi': float(rsi if not np.isnan(rsi) else 50.0),
            'adx': float(adx if not np.isnan(adx) else 25.0),
            'mfi': float(mfi if not np.isnan(mfi) else 50.0),
            'roc': float(roc if not np.isnan(roc) else 0.0),
            'ema_50_odchylenie_proc': float(odchylenie_1h if not np.isnan(odchylenie_1h) else 0.0),
            'features': features,
            'is_newborn': is_newborn
        }
    except Exception as e:
        log.error(f"Błąd obliczania TA-Lib: {e}")
        return None

def watek_silnika_ohlcv():
    global katalog_wskaznikow, adresy_do_sledzenia, katalog_surowych_swiec
    print("🦅 Zwiad w tle (OHLCV Engine) uruchomiony...")
    
    if os.path.exists(PLIK_PAMIECI_OHLCV):
        try:
            pamiec = wczytaj_json(PLIK_PAMIECI_OHLCV, domyslny={})
            if pamiec:
                katalog_surowych_swiec = pamiec
                for addr, ohlcv in pamiec.items():
                    wskazniki = oblicz_wskazniki_talib(ohlcv)
                    if wskazniki:
                        katalog_wskaznikow[addr] = wskazniki
                print(f"✅ Bunkier wczytał Pamięć Mięśniową! Gotowe: {len(katalog_wskaznikow)} monet.")
        except Exception as e: log.error(f"Błąd odczytu pamięci mięśniowej: {e}")

    ostatni_zapis_ts = time.time()

    while True:
        aktualne_adresy = list(adresy_do_sledzenia)
        for addr in aktualne_adresy:
            try:
                obecne_swiece = katalog_surowych_swiec.get(addr, [])
                
                limit_zapyta = 100
                if obecne_swiece:
                    ostatni_timestamp = obecne_swiece[-1][0]
                    sekundy_od_ostatniej = time.time() - ostatni_timestamp
                    brakujace_minuty = int(sekundy_od_ostatniej / 60)
                    if brakujace_minuty < 100:
                        limit_zapyta = max(2, brakujace_minuty + 2) 
                
                url = f"https://api.geckoterminal.com/api/v2/networks/solana/pools/{addr}/ohlcv/minute?limit={limit_zapyta}"
                r = _http_session.get(url, headers=HEADERS, timeout=5)
                
                if r.status_code == 200:
                    nowe_swiece = r.json().get('data', {}).get('attributes', {}).get('ohlcv_list', [])
                    nowe_swiece.reverse()
                    
                    if not obecne_swiece or limit_zapyta == 100:
                        polaczone_swiece = nowe_swiece
                    else:
                        najstarszy_nowy_ts = nowe_swiece[0][0] if nowe_swiece else 0
                        odfiltrowane_stare = [s for s in obecne_swiece if s[0] < najstarszy_nowy_ts]
                        polaczone_swiece = odfiltrowane_stare + nowe_swiece
                        
                        if len(polaczone_swiece) > 200: polaczone_swiece = polaczone_swiece[-200:]
                    
                    katalog_surowych_swiec[addr] = polaczone_swiece
                    wskazniki = oblicz_wskazniki_talib(polaczone_swiece)
                    if wskazniki:
                        katalog_wskaznikow[addr] = wskazniki
                        
                elif r.status_code == 429:
                    log.warning(f"Ostrzeżenie 429 od GeckoTerminal. Chłodzenie 60s...")
                    time.sleep(60) 
            except Exception: pass
            
            if time.time() - ostatni_zapis_ts > 180:
                try: zapisz_json_atomic(PLIK_PAMIECI_OHLCV, katalog_surowych_swiec)
                except Exception: pass
                ostatni_zapis_ts = time.time()
                
            time.sleep(6.5)
        
        if not aktualne_adresy:
            time.sleep(5)

def pobierz_masowy_radar():
    unikalne_pule = {}
    mints = ["So11111111111111111111111111111111111111112", "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB"]
    for mint in mints:
        try:
            r = _http_session.get(f"https://api.dexscreener.com/latest/dex/tokens/{mint}", headers=HEADERS, timeout=5)
            if r.status_code == 200:
                for p in r.json().get('pairs', []):
                    if p.get('dexId') in ['raydium', 'orca', 'meteora']:
                        addr = p.get('pairAddress')
                        if addr and addr not in unikalne_pule:
                            unikalne_pule[addr] = {'addr': addr, 'vol': float(p.get('volume', {}).get('h24', 0))}
        except Exception: pass
    return sorted(unikalne_pule.values(), key=lambda x: x['vol'], reverse=True)[:TOP_PUL_DO_SKANU]

def zbadaj_rynek_hft():
    global SLEEP_TIME, adresy_do_sledzenia, katalog_wskaznikow
    pule = pobierz_masowy_radar()
    adresy_do_sledzenia = [p['addr'] for p in pule]
    
    licznik_tickow = 0
    print(f"🦅 SOKÓŁ V71.4 STARTUJĘ ({len(adresy_do_sledzenia)} PAR)...")

    threading.Thread(target=watek_silnika_ohlcv, daemon=True).start()

    while True:
        try:
            licznik_tickow += 1
            if not os.path.exists(PLIK_LOGU): open(PLIK_LOGU, 'a').close()
            os.utime(PLIK_LOGU, None)
            
            results = []
            for i in range(0, len(adresy_do_sledzenia), 30):
                url = f"https://api.dexscreener.com/latest/dex/pairs/solana/{','.join(adresy_do_sledzenia[i:i+30])}"
                r = _http_session.get(url, headers=HEADERS, timeout=5)
                
                if r.status_code == 200:
                    adjust_throttle(True)
                    data = r.json().get('pairs', []) if 'pairs' in r.json() else [r.json().get('pair')]
                    for p in data:
                        sym = p.get('pairAddress')
                        token_mint = p.get('baseToken', {}).get('address', sym) # KRYTYCZNA ZMIANA: Pobranie adresu Tokena!
                        cena = float(p.get('priceUsd', 0))
                        vol = float(p.get('volume', {}).get('h24', 0))
                        
                        wsk_prawdziwe = katalog_wskaznikow.get(sym, {
                            'rsi': 50.0, 'adx': 25.0, 'mfi': 50.0, 'roc': 0.0,
                            'ema_50_odchylenie_proc': 0.0, 'features': [0.1] * 17,
                            'is_newborn': False
                        })
                        
                        results.append({
                            'symbol': token_mint, # PRZEKAZUJEMY TOKEN DO SNAJPERA
                            'pool_address': sym,
                            'cena': cena, 
                            'timestamp': time.time(),
                            'status': 'NEW',
                            'sektor': 'DeFi',
                            'vol_mult': 1.0,
                            'rsi': wsk_prawdziwe['rsi'],
                            'adx': wsk_prawdziwe['adx'],
                            'mfi': wsk_prawdziwe['mfi'],
                            'roc': wsk_prawdziwe['roc'],
                            'btc_mom': 0.0,
                            'trend_1h_status': 1.0 if wsk_prawdziwe['ema_50_odchylenie_proc'] > 0 else -1.0,
                            'ema_50_odchylenie_proc': wsk_prawdziwe['ema_50_odchylenie_proc'],
                            'tdo_val': 0.0,
                            'features': wsk_prawdziwe['features'],
                            'vol_24h_usd': vol,
                            'is_newborn': wsk_prawdziwe.get('is_newborn', False)
                        })
                else:
                    adjust_throttle(False)
            
            if results:
                zapisz_json_atomic(PLIK_SYGNALOW_ANALITYK, results)
                try: publisher.send_json(results)
                except Exception: pass
                
                os.system('clear')
                czas_str = datetime.now().strftime('%H:%M:%S')
                ilosc_cached = len(katalog_wskaznikow)
                
                print(f"\033[96m🦅 SOKÓŁ V71.4 | 🕒 {czas_str} | TICK #{licznik_tickow} | SLEEP: {SLEEP_TIME:.1f}s | PAR: {len(results)}\033[0m")
                print(f"📊 OHLCV CACHE ENGINE: Gotowe dane dla \033[92m{ilosc_cached}/{len(adresy_do_sledzenia)}\033[0m pul płynności")
                print("-" * 65)
                for r in results[:8]:
                    wsk_hud = f"RSI: {r['rsi']:.1f}" if r['rsi'] != 50.0 else "\033[93mPobieram historię...\033[0m"
                    tag = "👶 NEW " if r.get('is_newborn') else "🔥 TICK: "
                    print(f"   {tag}{r['symbol'][:8]}... | Cena: {r['cena']:<10.6f} | Vol: ${r['vol_24h_usd']:,.0f} | {wsk_hud}")
            
            time.sleep(SLEEP_TIME)
        except Exception as e:
            adjust_throttle(False)
            time.sleep(SLEEP_TIME)

if __name__ == "__main__":
    zbadaj_rynek_hft()

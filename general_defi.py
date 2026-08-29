import os
# --- KAGANIEC NA CPU (Ochrona Snajpera przed zacięciami) ---
os.environ['LOKY_MAX_CPU_COUNT'] = '2'
import warnings
warnings.filterwarnings('ignore')
import time, json, sys, itertools, threading, joblib, traceback
import zmq
import asyncio
import requests
from datetime import datetime
from dotenv import load_dotenv
from utils import wczytaj_json, zapisz_json_atomic, pobierz_stan_rynku, setup_logger, FOLDER_RAM, ZarzadcaStanu

# ============================================================
# 🎖️ GENERAŁ V61.0.7 | SOLANA DEFI EDITION (FLASH SCALP DELETED 🗑️)
# ============================================================

BAZOWY_STOP_LOSS = -1.50 
PROWIZJA_PROC = 0.005 
PROG_KRWAWIENIA_ALARM = -0.50
KROK_RYGORU = 0.15
MAX_RYGOR = 2.0

DEFAULT_GEARS = {"prog_1": 0.25, "prog_2": 0.40, "prog_3": 0.70, "prog_4": 1.10, "prog_5": 1.70, "prog_6": 2.50, "prog_7": 4.00}

katalog_skryptu = os.path.dirname(os.path.abspath(__file__))
PLIK_ROZKAZOW = os.path.join(FOLDER_RAM, 'rozkazy.json')
PLIK_STANU_RYNKU = os.path.join(FOLDER_RAM, 'stan_rynku.json')
PLIK_TARCZY = os.path.join(FOLDER_RAM, 'tarcza_generala.json')
PLIK_CEN_ZAKUPU = os.path.join(katalog_skryptu, 'ceny_zakupu.json')
PLIK_PAMIECI_SZCZYTOW = os.path.join(katalog_skryptu, 'pamiec_szczytow_margin.json')
PLIK_PAMIECI_DOLKOW = os.path.join(katalog_skryptu, 'pamiec_dolkow_margin.json')
PLIK_PAMIECI_EWAKUACJI = os.path.join(katalog_skryptu, 'pamiec_ewakuacji_margin.json')
PLIK_BUNTU = os.path.join(katalog_skryptu, 'bunt_maszyn.json')
PLIK_BLOKAD = os.path.join(katalog_skryptu, 'blokady.json') 
PLIK_LOGU = os.path.join(katalog_skryptu, 'general_defi.log')
PLIK_SYGNALOW_SOKOLA = os.path.join(FOLDER_RAM, 'sygnaly_sokola.json')
PLIK_ML_MODEL_BIN = os.path.join(katalog_skryptu, 'mythos_brain.pkl')
PLIK_SENTYMENTU = os.path.join(FOLDER_RAM, 'sentyment_sektorow.json')
PLIK_OMINIETYCH = os.path.join(FOLDER_RAM, 'ominiete_rakiety.json')
PLIK_WYROCZNI = os.path.join(FOLDER_RAM, 'stan_wyroczni.json') 

load_dotenv(os.path.join(katalog_skryptu, '.ola.env'))
log = setup_logger('GENERAL_DEFI', PLIK_LOGU)

stan_rozkazow = ZarzadcaStanu(PLIK_ROZKAZOW, 1.0, [])
stan_stanu_rynku = ZarzadcaStanu(PLIK_STANU_RYNKU, 5.0, {})
stan_tarczy = ZarzadcaStanu(PLIK_TARCZY, 5.0, {})
stan_cen_zakupu = ZarzadcaStanu(PLIK_CEN_ZAKUPU, 2.0, {})
stan_buntu = ZarzadcaStanu(PLIK_BUNTU, 5.0, {})
stan_blokad = ZarzadcaStanu(PLIK_BLOKAD, 2.0, {})
stan_szczytow = ZarzadcaStanu(PLIK_PAMIECI_SZCZYTOW, 5.0, {})
stan_dolkow = ZarzadcaStanu(PLIK_PAMIECI_DOLKOW, 5.0, {})
stan_ewakuacji = ZarzadcaStanu(PLIK_PAMIECI_EWAKUACJI, 5.0, {})
stan_sygnalow_sokola = ZarzadcaStanu(PLIK_SYGNALOW_SOKOLA, 5.0, {})
stan_sentymentu = ZarzadcaStanu(PLIK_SENTYMENTU, 5.0, {})
stan_ominietych = ZarzadcaStanu(PLIK_OMINIETYCH, 5.0, {})
stan_wyroczni = ZarzadcaStanu(PLIK_WYROCZNI, 2.0, {}) 

context_zmq = zmq.Context()
pub_rozkazy = context_zmq.socket(zmq.PUB)
pub_rozkazy.bind("tcp://127.0.0.1:5557")

model_ml = None
ostatni_czas_modelu = 0

SUSTAIN_CACHE: dict = {}
SL_COOLDOWN_CACHE: dict = {}
CENY_CACHE = {}

def dodaj_do_kwarantanny(symbol):
    blokady = stan_blokad.pobierz()
    blokady[symbol] = time.time() + (2 * 3600)
    stan_blokad.aktualizuj(blokady)

def zaladuj_model_ai():
    global model_ml, ostatni_czas_modelu
    try:
        if os.path.exists(PLIK_ML_MODEL_BIN):
            czas_mod = os.path.getmtime(PLIK_ML_MODEL_BIN)
            if czas_mod > ostatni_czas_modelu:
                model_ml = joblib.load(PLIK_ML_MODEL_BIN)
                ostatni_czas_modelu = czas_mod
    except Exception as e:
        pass

async def serce_generala():
    while True:
        try:
            if not os.path.exists(PLIK_LOGU):
                open(PLIK_LOGU, 'a').close()
            os.utime(PLIK_LOGU, None)
            if os.path.exists(PLIK_ROZKAZOW):
                os.utime(PLIK_ROZKAZOW, None)
        except Exception:
            pass
        await asyncio.sleep(5)

def pobierz_rozkazy_obronne():
    dane = stan_tarczy.pobierz()
    if not dane:
        return {
            "dynamiczny_sl": BAZOWY_STOP_LOSS, "sl_wielka_trojka": -1.50, "tarcza_prog": -1.50, 
            "rygor_alarm": PROG_KRWAWIENIA_ALARM, "ai_mnoznik_smyczy": 1.0, "skutecznosc_48h": 50.0, 
            "ai_biegi": DEFAULT_GEARS, "matryca_percentyli": {}, "profile_monet": {} 
        }
    return dane

def zapisz_rozkaz(symbol: str, powod: str, aktualny_score: float = 0.0, max_spadek: float = 0.0, max_zysk: float = 0.0):
    rozkaz = {
        "symbol": symbol, "akcja": "SELL", "status": "NEW", "powod": powod, 
        "ts": time.time(), "score": aktualny_score, "max_spadek": max_spadek, "max_zysk": max_zysk
    }
    try:
        pub_rozkazy.send_json([rozkaz])
    except Exception:
        pass

    rozkazy = stan_rozkazow.pobierz()
    if any(r['symbol'] == symbol and r['status'] == 'NEW' for r in rozkazy):
        return
    rozkazy.append(rozkaz)
    stan_rozkazow.aktualizuj(rozkazy)

def oblicz_zysk_netto(cena_aktualna, cena_kupna, kierunek):
    if cena_kupna <= 0:
        return 0.0
    if kierunek == 'SHORT':
        z = ((cena_kupna - cena_aktualna) / cena_kupna) * 100
    else:
        z = ((cena_aktualna - cena_kupna) / cena_kupna) * 100
    return z - (PROWIZJA_PROC * 100)

def ocena_taktyczna(symbol, zysk_netto, max_zysk, tryb_kryzysowy, dynamiczny_sl, mnoznik_smyczy, biegi, progi_wejscia, ai_prob, kierunek, score, matryca_percentyli, tryb_taktyczny=None, cel_tp=0.60, prawd_przyszlosci=0.50, ewakuacja_vacuum=False, wymus_rotacje=False, wymus_zombie=False, wiek_s=0.0):
    if score >= 100:
        b_score = 100
    elif score <= -100:
        b_score = -100
    else:
        b_score = 10 * int(score / 10)

    koszyk_key = f"{kierunek}_{b_score}"

    twardy_sl = dynamiczny_sl
    trigger_smyczy = 1.50 
    odleglosc_smyczy = 0.50 * mnoznik_smyczy

    if matryca_percentyli and koszyk_key in matryca_percentyli:
        ustawienia = matryca_percentyli[koszyk_key]
        twardy_sl = ustawienia.get("sl", dynamiczny_sl)
        trigger_smyczy = ustawienia.get("trigger", trigger_smyczy)
        odleglosc_smyczy = ustawienia.get("trail", 0.50) * mnoznik_smyczy

    if wymus_zombie:
        return "SELL", f"🧟 ZOMBIE TRADE (Przeterminowanie) ({zysk_netto:+.2f}%)"
    if wymus_rotacje:
        return "SELL", f"🔄 ROTACJA KAPITAŁU (Brak płynności) ({zysk_netto:+.2f}%)"
    if zysk_netto <= twardy_sl:
        return "SELL", f"🔻 STOP LOSS ({zysk_netto:+.2f}%)"
    if tryb_kryzysowy and max_zysk > 0.3 and (max_zysk - zysk_netto) >= 0.15:
        return "SELL", f"🚨 EWAKUACJA! (Max: {max_zysk:.2f}%)"

    if kierunek == 'LONG' and prawd_przyszlosci > 0.65 and zysk_netto > 0.0:
        return "HOLD", f"🔮 MONTE CARLO: WZROST ({zysk_netto:+.2f}%) | Prawd: {prawd_przyszlosci*100:.0f}%"

    if tryb_taktyczny == 'HIT_AND_RUN':
        if max_zysk >= cel_tp:
            ciasna_smycz = 0.30 * mnoznik_smyczy
            punkt_odciecia = max(0.15, max_zysk - ciasna_smycz)
            if zysk_netto <= punkt_odciecia:
                return "SELL", f"💎 TRAILING SCALP ({punkt_odciecia:+.2f}%) | Zjazd z: {max_zysk:.2f}%"
            return "HOLD", f"📈 SMYCZ SCALP | Max: {max_zysk:.2f}% | Ścina na: {punkt_odciecia:.2f}%"

        if max_zysk >= (cel_tp * 0.70) and zysk_netto <= 0.10:
            return "SELL", f"💰 B/E OCHRONA ({zysk_netto:+.2f}%) | Zjazd z: {max_zysk:.2f}%"

        ai_info = f" | 🧠 AI({ai_prob*100:.0f}%)" if ai_prob else ""
        return "HOLD", f"🎯 ŁOWCA ({zysk_netto:+.2f}%) | Cel: {cel_tp:.2f}%{ai_info}"

    dynamiczny_trigger = max(0.70, cel_tp * 1.5)
    if trigger_smyczy == 1.50:
        trigger_smyczy = dynamiczny_trigger

    if max_zysk >= trigger_smyczy:
        punkt_odciecia = max(0.15, max_zysk - odleglosc_smyczy)
        if zysk_netto <= punkt_odciecia:
            return "SELL", f"💎 TRAILING STOP ({punkt_odciecia:+.2f}%) | Zjazd z: {max_zysk:.2f}%"
        return "HOLD", f"📈 SMYCZ AKTYWNA | Max: {max_zysk:.2f}% | Ścina na: {punkt_odciecia:.2f}%"

    prog_be = max(0.40, cel_tp)
    if max_zysk >= prog_be and zysk_netto <= 0.15:
        return "SELL", f"💰 B/E POŚCIG ({zysk_netto:+.2f}%) | Zjazd z: {max_zysk:.2f}%"
    if max_zysk >= 0.70 and zysk_netto <= 0.10:
        return "SELL", f"💰 B/E OCHRONA ({zysk_netto:+.2f}%) | Zjazd z: {max_zysk:.2f}%"

    ai_info = f" | 🧠 AI({ai_prob*100:.0f}%)" if ai_prob else ""
    return "HOLD", f"🛡️ POŚCIG ({zysk_netto:+.2f}%) | Cel Smyczy: {trigger_smyczy:.2f}%{ai_info}"

async def pobierz_ceny_jupiter(symbole):
    if not symbole:
        return {}
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        loop = asyncio.get_running_loop()

        try:
            url_v2 = f"https://api.jup.ag/price/v2?ids={','.join(symbole)}"
            odpowiedz = await loop.run_in_executor(None, lambda: requests.get(url_v2, headers=headers, timeout=5))
            if odpowiedz.status_code == 200:
                dane = odpowiedz.json().get('data', {})
                wyniki = {}
                for sym, info in dane.items():
                    cena = float(info.get('price', 0))
                    if cena > 0:
                        wyniki[sym] = cena
                if wyniki:
                    return wyniki
        except Exception:
            pass

        url_v3 = f"https://api.jup.ag/price/v3?ids={','.join(symbole)}"
        odpowiedz_v3 = await loop.run_in_executor(None, lambda: requests.get(url_v3, headers=headers, timeout=5))
        if odpowiedz_v3.status_code == 200:
            dane = odpowiedz_v3.json()
            wyniki = {}
            for sym in symbole:
                cena = float(dane.get(sym, {}).get('usdPrice', 0))
                if cena > 0:
                    wyniki[sym] = cena
            return wyniki

        return {}
    except Exception:
        return {}

async def patrol_ws():


    os.system('clear')
    print("\033[93m┌──────────────────────────────────────────────────────────────┐\033[0m")
    print("\033[93m│ GENERAŁ DEFI V61.0.7 SMART | FLASH SCALP DELETED 🗑️          │\033[0m")
    print("\033[93m└──────────────────────────────────────────────────────────────┘\033[0m")
    await asyncio.sleep(2)
    os.system('clear')

    spinner = itertools.cycle(['|', '/', '-', '\\'])

    while True:
        try:
            zaladuj_model_ai()
            pozycje = stan_cen_zakupu.pobierz()
            symbole = list(pozycje.keys())
            obecny_czas = time.time()

            # 🧹 GHOST ORDER FIX: Czyścimy rozkazy, jeśli pozycja nie jest już aktywna
            aktualne_rozkazy = stan_rozkazow.pobierz()
            aktywne_sym = set(pozycje.keys())
            oczyszczone_rozkazy = [r for r in aktualne_rozkazy if r.get('symbol') in aktywne_sym and (obecny_czas - r.get('ts', 0)) < 300]

            if len(oczyszczone_rozkazy) != len(aktualne_rozkazy):
                stan_rozkazow.aktualizuj(oczyszczone_rozkazy)
                aktualne_rozkazy = oczyszczone_rozkazy

            rozkazy_w_toku = [r.get('symbol') for r in aktualne_rozkazy if isinstance(r, dict) and r.get('status') == 'NEW']

            if not symbole:
                out = "\033[H\033[93m┌──────────────────────────────────────────────────────────────┐\033[0m\033[K\n"
                out += f"\033[93m│ GENERAŁ DEFI V61.0.7 SMART | {next(spinner)} | {datetime.now().strftime('%H:%M:%S'):<27} │\033[0m\033[K\n"
                out += "\033[93m└──────────────────────────────────────────────────────────────┘\033[0m\033[K\n"
                out += " \033[90m💤 Radar czysty. Brak aktywnych pozycji...\033[0m\033[K\n\033[J"
                sys.stdout.write(out)
                sys.stdout.flush()
                await asyncio.sleep(2)
                continue

            nowe_ceny = await pobierz_ceny_jupiter(symbole)
            if nowe_ceny:
                CENY_CACHE.update(nowe_ceny)

            pamiec_szczytow = stan_szczytow.pobierz()
            pamiec_dolkow = stan_dolkow.pobierz()
            pamiec_ewakuacji = stan_ewakuacji.pobierz()
            bunt_dane = stan_buntu.pobierz()
            dane_sokola = stan_sygnalow_sokola.pobierz()

            if isinstance(dane_sokola, dict):
                dane_sokola = [dane_sokola]
            cechy_sokola = {s.get('symbol'): s.get('features') for s in dane_sokola if isinstance(s, dict) and s.get('symbol')}

            sentyment_sek = stan_sentymentu.pobierz()
            ominiete_dane = stan_ominietych.pobierz()

            rozkazy_ai = pobierz_rozkazy_obronne()
            ai_sl_data = rozkazy_ai.get('dynamiczny_sl', BAZOWY_STOP_LOSS)
            ai_mnoznik_smyczy = rozkazy_ai.get('ai_mnoznik_smyczy', 1.0)
            ai_rygor_alarm = rozkazy_ai.get('rygor_alarm', PROG_KRWAWIENIA_ALARM)
            ai_biegi = rozkazy_ai.get('ai_biegi', DEFAULT_GEARS)
            ai_progi = rozkazy_ai.get('ai_progi_wejscia', {})
            matryca_percentyli = rozkazy_ai.get('matryca_percentyli', {}) 
            profile_monet = rozkazy_ai.get('profile_monet', {})

            stan_rynku_dane = stan_stanu_rynku.pobierz()
            aktualny_tryb = stan_rynku_dane.get('tryb_walki', 'TRYB AI')
            aktualny_rygor = stan_rynku_dane.get('poziom_rygoru', 1.0)

            zmieniono_pamiec = False
            aktywne = set(pozycje.keys())

            for s in list(pamiec_szczytow.keys()):
                if s not in aktywne:
                    del pamiec_szczytow[s]
                    zmieniono_pamiec = True
            for s in list(pamiec_dolkow.keys()):
                if s not in aktywne:
                    del pamiec_dolkow[s]
                    zmieniono_pamiec = True
            for s in list(pamiec_ewakuacji.keys()):
                if s not in aktywne:
                    del pamiec_ewakuacji[s]
                    zmieniono_pamiec = True
            for s in list(SL_COOLDOWN_CACHE.keys()):
                if s not in aktywne:
                    del SL_COOLDOWN_CACHE[s]

            liczba_krwawiacych = 0
            ai_sl_str = f"GLOBALNY: {ai_sl_data}%" if not isinstance(ai_sl_data, dict) else f"T:{ai_sl_data.get('tanie', BAZOWY_STOP_LOSS)}% | S:{ai_sl_data.get('srednie', BAZOWY_STOP_LOSS)}%"

            ominiete_cnt = ominiete_dane.get('liczba', 0) if isinstance(ominiete_dane, dict) else 0
            ominiete_str = f"{ominiete_cnt} rakiet LOW_VOL (24h)"
            header_text = f"GENERAŁ DEFI V61.0.7 SMART | {next(spinner)} | {datetime.now().strftime('%H:%M:%S')}"

            out = f"\033[H\033[93m┌──────────────────────────────────────────────────────────────┐\033[0m\033[K\n"
            out += f"\033[93m│ {header_text:<60} │\033[0m\033[K\n"
            out += f"\033[93m│ ⚔️ REŻIM RYNKOWY: \033[1;96m{aktualny_tryb:<42}\033[93m │\033[0m\033[K\n"
            out += f"\033[93m│ 🧠 AI PERCENTYLE: \033[1;92m{'AKTYWNE (DeFi ON)' if matryca_percentyli else 'Oczekuję na dane Wywiadu...':<42}\033[93m │\033[0m\033[K\n"
            out += f"\033[93m│ 🛡️ BAZOWY SL    : \033[1;96m{ai_sl_str:<42}\033[93m │\033[0m\033[K\n"
            out += f"\033[93m│ 🚀 OMN.RAKIETY  : \033[1;93m{ominiete_str:<42}\033[93m │\033[0m\033[K\n"
            out += f"\033[93m└──────────────────────────────────────────────────────────────┘\033[0m\033[K\n"

            raporty_pozycji = ""

            for sym in symbole:
                dane_poz = pozycje[sym]
                kierunek = dane_poz.get('kierunek', 'LONG')
                score = float(dane_poz.get('score', 0))
                ikona = "\033[92m🔥 LONG \033[0m" if kierunek == 'LONG' else "\033[91m🩸 SHORT\033[0m"
                short_sym = sym[:8] + "..."

                chciwosc = float(profile_monet.get(sym, {}).get('chciwosc', 1.0))
                prawd_przyszlosci = float(profile_monet.get(sym, {}).get('prawd_przyszlosci', 0.50))
                mnoznik_info = f" \033[90m[Greed: {chciwosc}x | MC: {prawd_przyszlosci*100:.0f}%]\033[0m"

                if sym in rozkazy_w_toku:
                    raporty_pozycji += f" ┌─ {ikona} | \033[1m{short_sym:<10}\033[0m \033[93m[⏳ Oczekuje na strzał Snajpera]\033[0m\033[K\n"
                    continue
                if 'cena' not in dane_poz or dane_poz.get('status') == 'PENDING':
                    raporty_pozycji += f" ┌─ {ikona} | \033[1m{short_sym:<10}\033[0m \033[93m[⏳ Jupiter Route Pending...]\033[0m\033[K\n"
                    continue

                cena_aktualna = CENY_CACHE.get(sym, 0.0)
                if cena_aktualna <= 0:
                    continue

                wiek_s = (obecny_czas - float(dane_poz.get('timestamp', dane_poz.get('ts', obecny_czas))))
                wiek_h = wiek_s / 3600.0

                zysk_realny = oblicz_zysk_netto(cena_aktualna, float(dane_poz['cena']), kierunek)

                if zysk_realny <= ai_rygor_alarm:
                    liczba_krwawiacych += 1

                max_dotychczas = pamiec_szczytow.get(sym, zysk_realny)
                if zysk_realny > max_dotychczas or sym not in pamiec_szczytow:
                    max_dotychczas = zysk_realny
                    pamiec_szczytow[sym] = max_dotychczas
                    zmieniono_pamiec = True

                min_dotychczas = pamiec_dolkow.get(sym, zysk_realny)
                if zysk_realny < min_dotychczas or sym not in pamiec_dolkow:
                    min_dotychczas = zysk_realny
                    pamiec_dolkow[sym] = min_dotychczas
                    zmieniono_pamiec = True

                c = float(dane_poz['cena'])
                ai_sl = ai_sl_data.get('tanie' if c < 0.5 else ('srednie' if c <= 5.0 else 'drogie'), BAZOWY_STOP_LOSS) if isinstance(ai_sl_data, dict) else float(ai_sl_data)

                ai_prob = None
                if model_ml and sym in cechy_sokola:
                    try:
                        ai_prob = float(model_ml.predict_proba([cechy_sokola[sym]])[0][1])
                    except Exception:
                        pass

                vol_24h = float(dane_poz.get('vol_24h_usd', 0.0))
                lokalny_mnoznik = ai_mnoznik_smyczy
                if vol_24h > 0:
                    if vol_24h < 1000000:
                        lokalny_mnoznik *= 0.50
                    elif vol_24h < 5000000:
                        lokalny_mnoznik *= 0.75
                if wiek_h < 0.25 and max_dotychczas > 2.0:
                    lokalny_mnoznik *= 0.80

                lokalny_mnoznik = round(max(0.15, lokalny_mnoznik * chciwosc), 2)
                wymus_odwrot = bunt_dane.get('wymus_odwrot', False)

                zombie_ttl = float(profile_monet.get(sym, {}).get('zombie_ttl', 1800)) 
                wymus_rotacje = (wiek_s > zombie_ttl and max_dotychczas < 0.25 and -0.40 <= zysk_realny <= 0.15)
                wymus_zombie = (wiek_s > (zombie_ttl * 1.5) and max_dotychczas < 0.30 and zysk_realny < 0.10)

                cel_tp = round(float(dane_poz.get('cel_tp', 0.60)) * chciwosc, 2)
                tryb_taktyczny = dane_poz.get('tryb_taktyczny')

                akcja, decyzja = ocena_taktyczna(sym, zysk_realny, max_dotychczas, wymus_odwrot, ai_sl, lokalny_mnoznik, ai_biegi, ai_progi, ai_prob, kierunek, score, matryca_percentyli, tryb_taktyczny, cel_tp, prawd_przyszlosci, False, wymus_rotacje, wymus_zombie, wiek_s)

                if "STOP LOSS" in decyzja:
                    if sym not in SL_COOLDOWN_CACHE:
                        SL_COOLDOWN_CACHE[sym] = obecny_czas
                        akcja = "HOLD"
                        decyzja = f"\033[93m⏳ WERYFIKACJA SL ({zysk_realny:+.2f}%) | Jup Price Check\033[0m"
                    elif obecny_czas - SL_COOLDOWN_CACHE[sym] < 2.0:
                        akcja = "HOLD"
                        decyzja = f"\033[93m⏳ WERYFIKACJA SL ({zysk_realny:+.2f}%) | Czekam...\033[0m"
                else:
                    if sym in SL_COOLDOWN_CACHE:
                        del SL_COOLDOWN_CACHE[sym]

                raporty_pozycji += f" ┌─ {ikona} | \033[1m{short_sym:<10}\033[0m \033[{'92m' if zysk_realny >= 0 else '91m'}{zysk_realny:>+7.2f}%\033[0m{mnoznik_info}\033[K\n"
                raporty_pozycji += f" │ \033[90mMax: {max_dotychczas:>+5.2f}% | Status:\033[0m \033[93m{decyzja}\033[0m\033[K\n"

                if akcja == "SELL":
                    zapisz_rozkaz(sym, decyzja, float(dane_poz.get('score', 0)), min_dotychczas, max_dotychczas)
                    if "STOP LOSS" in decyzja or "EWAKUACJA" in decyzja or "ZOMBIE" in decyzja:
                        dodaj_do_kwarantanny(sym)

            docelowy_rygor = round(min(1.0 + (liczba_krwawiacych * KROK_RYGORU), MAX_RYGOR), 2)
            if aktualny_rygor != docelowy_rygor:
                swiezy_stan = stan_stanu_rynku.pobierz()
                swiezy_stan['poziom_rygoru'] = docelowy_rygor
                stan_stanu_rynku.aktualizuj(swiezy_stan)

            if bunt_dane.get('wymus_odwrot') and "SOS" in bunt_dane.get('powod', ''):
                if liczba_krwawiacych == 0:
                    stan_buntu.aktualizuj({})

            out += raporty_pozycji + "\033[J"

            if zmieniono_pamiec:
                stan_szczytow.aktualizuj(pamiec_szczytow)
                stan_dolkow.aktualizuj(pamiec_dolkow)
                stan_ewakuacji.aktualizuj(pamiec_ewakuacji)

            sys.stdout.write(out)
            sys.stdout.flush()
            await asyncio.sleep(2.0)

        except Exception as e:
            log.error(f"Krytyczny blad w petli Generala: {e}")
            await asyncio.sleep(5.0)

def main():
    threading.Thread(target=lambda: asyncio.run(serce_generala()), daemon=True).start()
    try:
        asyncio.run(patrol_ws())
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()

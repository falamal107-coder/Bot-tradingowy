import os
import time
import json
from datetime import datetime, timedelta
from utils import wczytaj_json, zapisz_json_atomic, FOLDER_RAM, ZarzadcaStanu

# =================================================================
# 🧬 PROFILER KLASTROWY V61.0.2 | SOLANA DEFI EDITION 🦠
# =================================================================

KATALOG = os.path.dirname(os.path.abspath(__file__))
PLIK_HISTORII = os.path.join(KATALOG, 'historia_zamknieta.json')
FOLDER_ARCHIWUM = os.path.join(KATALOG, 'archiwum_odrzutow')
PLIK_OPTYMALIZACJI = os.path.join(FOLDER_RAM, 'optymalne_parametry_monet.json')
PLIK_WYNIKOW_PROFILERA = os.path.join(FOLDER_RAM, 'profilaktyka_monet.json')
PLIK_REZIMU = os.path.join(FOLDER_RAM, 'rezim_rynkowy_defi.json')

stan_profilera = ZarzadcaStanu(PLIK_WYNIKOW_PROFILERA, 5.0, {})
stan_rezimu = ZarzadcaStanu(PLIK_REZIMU, 5.0, {})

GLOBALNY_SEKTOR = 'DEFI_MEME'

def czy_bardzo_swieza_probka(ts, minuty=30): 
    if ts is not None:
        try:
            if isinstance(ts, (int, float)) or (isinstance(ts, str) and ts.replace('.', '', 1).isdigit()):
                dt = datetime.fromtimestamp(float(ts))
            else:
                ts_str = str(ts).strip()
                dt = None
                for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
                    try:
                        dt = datetime.strptime(ts_str.split('.')[0].replace('/', '-'), fmt)
                        break
                    except ValueError:
                        continue
                if dt is None:
                    return False
            granica = datetime.now() - timedelta(minutes=minuty)
            return dt >= granica
        except Exception:
            pass
    return False

def pobierz_odrzuty_z_archiwum(max_godzin=12):
    wszystkie_odrzuty = []
    if not os.path.exists(FOLDER_ARCHIWUM):
        return wszystkie_odrzuty
    teraz = datetime.now()
    limit_czasowy = teraz - timedelta(hours=max_godzin)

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

                if data_folderu >= limit_czasowy.replace(minute=0, second=0, microsecond=0):
                    plik_odrzutow = os.path.join(sciezka_godziny, 'odrzuty.json')
                    if os.path.exists(plik_odrzutow):
                        dane = wczytaj_json(plik_odrzutow, domyslny=[])
                        if isinstance(dane, list):
                            wszystkie_odrzuty.extend(dane)
    except Exception:
        pass
    return wszystkie_odrzuty

def buduj_profile_rynkowe():
    try:
        historia = wczytaj_json(PLIK_HISTORII, domyslny=[])
        surowe_odrzuty = pobierz_odrzuty_z_archiwum(max_godzin=6) 
        baza_optymalizacji = wczytaj_json(PLIK_OPTYMALIZACJI, domyslny={})
        rezimy = stan_rezimu.pobierz()

        wszystkie_probki = []
        zakazone_pule = {} 

        for t in historia:
            if 'symbol' in t:
                ts = t.get('ts_sprzedazy') or t.get('timestamp') or t.get('ts')
                if czy_bardzo_swieza_probka(ts, minuty=30):
                    zysk = float(t.get('profit_proc', t.get('zysk_netto', 0)))
                    score = float(t.get('score', 0))
                    sym = t['symbol'] 
                    sektor = sym 

                    if zysk <= -1.0: 
                        ostatni_flip = rezimy.get(f"{sektor}_last_flip", 0)
                        if float(ts) > ostatni_flip + 1800: 
                            # ZMIANA: Domyślnie badamy z TREND na INWERSJĘ
                            obecny_rezim = rezimy.get(sektor, "TREND")
                            nowy_rezim = "INWERSJA" if obecny_rezim == "TREND" else "TREND"
                            rezimy[sektor] = nowy_rezim
                            rezimy[f"{sektor}_last_flip"] = float(ts)
                            rezimy[f"{sektor}_powod"] = f"BÓL SL ({zysk:.2f}%). Przełączono na: {nowy_rezim}"

                    if zysk <= -1.5 and abs(score) >= 50:
                        zakazone_pule[sektor] = f"RUGPULL/SPOOFING (SL: {zysk}%)"

                    wszystkie_probki.append({
                        'symbol': sym,
                        'sektor': sektor,
                        'score': score,
                        'kierunek': str(t.get('kierunek', 'LONG')).upper(),
                        'sukces': 1 if zysk > 0 else 0,
                    })

        stan_rezimu.aktualizuj(rezimy)

        for o in surowe_odrzuty:
            if 'symbol' in o and 'score' in o:
                ts = o.get('timestamp') or o.get('ts')
                if czy_bardzo_swieza_probka(ts, minuty=15): 
                    sym = o['symbol']
                    wszystkie_probki.append({
                        'symbol': sym,
                        'sektor': sym,
                        'score': float(o.get('score', 0)),
                        'kierunek': str(o.get('kierunek', 'LONG')).upper(),
                        'sukces': int(o.get('wynik', 0))
                    })

        mapa_symboli = {}
        for p in wszystkie_probki:
            sym = p['symbol']
            if sym not in mapa_symboli:
                mapa_symboli[sym] = {'short_total': 0, 'short_fail': 0, 'long_total': 0, 'long_fail': 0, 'ostatni_zly_score': 0.0, 'sektor': p['sektor']}

            if p['kierunek'] == 'SHORT' and p['score'] < -20:
                mapa_symboli[sym]['short_total'] += 1
                if p['sukces'] == 0:
                    mapa_symboli[sym]['short_fail'] += 1
                    mapa_symboli[sym]['ostatni_zly_score'] = p['score']
            elif p['kierunek'] == 'LONG' and p['score'] > 20:
                mapa_symboli[sym]['long_total'] += 1
                if p['sukces'] == 0:
                    mapa_symboli[sym]['long_fail'] += 1
                    mapa_symboli[sym]['ostatni_zly_score'] = p['score']

        wytyczne_profilera = {}
        szczegoly_inwersji = []

        for sym, stat in mapa_symboli.items():
            sektor_tej_monety = stat['sektor']
            # ZMIANA: Domyślny start systemu to TREND (czyli brak szaleńczego wysyłania VIP)
            tryb_rezimu = rezimy.get(sektor_tej_monety, "TREND") 
            powod_rezimu = rezimy.get(f"{sektor_tej_monety}_powod", "Zwiad taktyczny (Domyślny TREND)")

            inwersja = (tryb_rezimu == "INWERSJA")
            powod = f"🚂 PODĄŻANIE ZA TRENDEM ({powod_rezimu})" if tryb_rezimu == "TREND" else f"🔄 CHAOS/INWERSJA ({powod_rezimu})"
            fail_ratio = 0.0

            if stat['long_total'] >= 3:
                fail_ratio = stat['long_fail'] / stat['long_total']

            profil_opt = baza_optymalizacji.get(sym, {})
            wytyczne_profilera[sym] = {
                "invert_direction": inwersja,
                "tryb_rezimu": tryb_rezimu,
                "stat_fail_ratio": round(fail_ratio, 2),
                "total_samples": stat['short_total'] + stat['long_total'],
                "ostatni_zly_score": stat['ostatni_zly_score'],
                "powod": powod,
                "optymalny_prog": profil_opt.get('optymalny_prog_score', 30.0),
                "przewidywany_win_rate": profil_opt.get('przewidywany_win_rate', 50.0),
                "status_predykcji": tryb_rezimu,
                "ts": time.time()
            }

            szczegoly_inwersji.append((sym, sektor_tej_monety, powod))

        stan_profilera.aktualizuj(wytyczne_profilera)

        os.system('clear')
        print(f"\033[96m🧠 MÓZG ZARZĄDCY (REGIME FLIP & HISTORIA 30M) | {datetime.now().strftime('%H:%M:%S')}\033[0m")
        print("-" * 75)
        print(f"   🔍 Analiza unikalnych pul płynności: \033[1m{len(wytyczne_profilera)}\033[0m")
        print("-" * 75)
        print(f"   \033[1m{'PULA (ADRES)':<14} | {'AKTUALNY REŻIM RYNKOWY (STAN)':<40}\033[0m")
        print("   " + "-" * 71)

        for sym, sek, powod in szczegoly_inwersji:
            short_sym = sym[:11] + "..."
            if "TREND" in powod:
                print(f"   \033[92m{short_sym:<14}\033[0m | {powod}")
            else:
                print(f"   \033[95m{short_sym:<14}\033[0m | {powod}")

        print("-" * 75)

    except Exception as e:
        print(f"Błąd w Profilerze klastrowym: {e}")

if __name__ == "__main__":
    while True:
        buduj_profile_rynkowe()
        time.sleep(30)

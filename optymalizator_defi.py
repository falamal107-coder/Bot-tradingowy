import os
import json
import time
import numpy as np
from multiprocessing import Pool, cpu_count
from datetime import datetime, timedelta
from utils import wczytaj_json, zapisz_json_atomic, FOLDER_RAM

# =================================================================
# 🧬 OPTYMALIZATOR KWANTOWY V61.0.1 | SOLANA DEFI EDITION 🔮
# =================================================================

KATALOG = os.path.dirname(os.path.abspath(__file__))
PLIK_HISTORII = os.path.join(KATALOG, 'historia_zamknieta.json')
FOLDER_ARCHIWUM = os.path.join(KATALOG, 'archiwum_odrzutow')
PLIK_WYNIKOW = os.path.join(FOLDER_RAM, 'optymalne_parametry_monet.json')

def pobierz_odrzuty_z_archiwum(max_godzin=48):
    """
    Wyciąga próbki odrzutów z archiwum analityka.
    W DeFi skracamy okno do 48h, bo cykl życia tokenów jest ekstremalnie szybki.
    """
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
                        dane_pliku = wczytaj_json(plik_odrzutow, domyslny=[])
                        if isinstance(dane_pliku, list):
                            wszystkie_odrzuty.extend(dane_pliku)
    except Exception as e:
        print(f"Błąd podczas czytania archiwum: {e}")

    return wszystkie_odrzuty

def symuluj_kombinacje(dane_symboiu, prog_score):
    sukcesy = 0
    porazki = 0
    
    for p in dane_symboiu:
        score = p['score']
        sukces_historyczny = p['sukces']
        
        if abs(score) >= prog_score:
            if p.get('wymaga_inwersji', False):
                wynik_symulacji = 1 if sukces_historyczny == 0 else 0
            else:
                wynik_symulacji = sukces_historyczny
                
            if wynik_symulacji == 1:
                sukcesy += 1
            else:
                porazki += 1

    total = sukcesy + porazki
    if total < 5: 
        return 0.0, 0, 0
        
    win_rate = sukcesy / total
    return win_rate, sukcesy, porazki

def optymalizuj_dla_monety(args):
    sym, probki = args
    najlepszy_wr = 0.0
    najlepszy_prog = 20.0
    najlepszy_wynik = (0, 0)
    
    # Progi dla DeFi: Często sygnały są ekstremalne (powyżej 80)
    progi_testowe = [15, 25, 40, 55, 75, 90, 110, 130, 150]
    
    for prog in progi_testowe:
        wr, suk, por = symuluj_kombinacje(probki, prog)
        if wr > najlepszy_wr and (suk + por) >= 5:
            najlepszy_wr = wr
            najlepszy_prog = prog
            najlepszy_wynik = (suk, por)
            
    base_wr = round(najlepszy_wr * 100, 2)
    opt_score = float(najlepszy_prog)
    
    wzor_matematyczny = {
        "base_win_rate": base_wr / 100.0,
        "optimal_score": opt_score,
        "formula_type": "sigmoid_probability",
        "sensitivity": 0.05 # Większa czułość na Solanie
    }
            
    return sym, {
        "optymalny_prog_score": opt_score,
        "przewidywany_win_rate": base_wr,
        "próbki_testowe": sum(najlepszy_wynik),
        "status_predykcji": "BULLISH_ORACLE" if base_wr >= 70.0 else "STANDARD",
        "wzor_predykcji": wzor_matematyczny
    }

def uruchom_optymalizator():
    print(f"\033[96m🔮 START KWANTOWEJ OPTYMALIZACJI DEFI | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\033[0m")
    
    historia = wczytaj_json(PLIK_HISTORII, domyslny=[])
    odrzuty = pobierz_odrzuty_z_archiwum(max_godzin=48)
    
    wszystkie = []
    
    # 1. Historia Snajpera
    for t in historia:
        if 'symbol' in t and 'score' in t:
            wszystkie.append({
                'symbol': t['symbol'],
                'score': float(t.get('score', 0)),
                'sukces': 1 if float(t.get('profit_proc', 0)) > 0 else 0,
                'wymaga_inwersji': float(t.get('score', 0)) < 0 and float(t.get('profit_proc', 0)) > 0
            })
            
    # 2. Odrzuty z Analityka
    for o in odrzuty:
        if 'symbol' in o and 'score' in o:
            sukces = int(o.get('wynik', 0))
            wszystkie.append({
                'symbol': o['symbol'],
                'score': float(o.get('score', 0)),
                'sukces': sukces,
                'wymaga_inwersji': float(o.get('score', 0)) < 0 and sukces == 1
            })
            
    baza_symboli = {}
    for p in wszystkie:
        sym = p['symbol']
        if sym not in baza_symboli: baza_symboli[sym] = []
        baza_symboli[sym].append(p)
        
    # Minimum próbek dla DeFi zmniejszone z 10 do 8 (szybsze wchodzenie do gry)
    pacienci = [(sym, probki) for sym, probki in baza_symboli.items() if len(probki) >= 8]
    
    if not pacienci:
        print("⏳ Zbyt mało danych w archiwum (potrzeba min. 8 próbek/pulę). Czekam...")
        return

    with Pool(cpu_count()) as pool:
        wyniki_surowe = pool.map(optymalizuj_dla_monety, pacienci)
        
    baza_wynikowa = dict(wyniki_surowe)
    zapisz_json_atomic(PLIK_WYNIKOW, baza_wynikowa)
    
    print(f"✅ \033[92mOPTYMALIZACJA ZAKOŃCZONA!\n   Zapisano {len(baza_wynikowa)} profili pul płynności do RAM.\033[0m")

if __name__ == "__main__":
    while True:
        try:
            uruchom_optymalizator()
        except Exception as e:
            print(f"⚠️ Błąd optymalizatora: {e}")
        
        # W DeFi przeliczamy co 30 minut, bo rynek jest o wiele szybszy
        print("\n⏳ Następna globalna optymalizacja za 30 minut...")
        time.sleep(1800)

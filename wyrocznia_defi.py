import os
os.environ['OMP_NUM_THREADS'] = '1'
os.environ['LOKY_MAX_CPU_COUNT'] = '1'

import time
import asyncio
import sys
import requests
from requests.exceptions import RequestException
from datetime import datetime
from dotenv import load_dotenv

from utils import FOLDER_RAM, setup_logger, ZarzadcaStanu

katalog_skryptu = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(katalog_skryptu, '.defi.env'))

PLIK_LOGU = os.path.join(katalog_skryptu, 'wyrocznia_defi.log')
log = setup_logger('WYROCZNIA', PLIK_LOGU)
stan_wyroczni = ZarzadcaStanu(os.path.join(FOLDER_RAM, 'stan_wyroczni.json'), 0.3, {})

SOL_MINT = "So11111111111111111111111111111111111111112"
USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
# Optymalny ładunek testowy (20,000 SOL), wyłapie poślizg, ale nie zadławi serwerów
AMOUNT_TO_DUMP = 20000 * 1000000000 

async def hft_liquidity_scanner():
    os.system('clear')
    print("\033[95m┌──────────────────────────────────────────────────────────────┐\033[0m")
    print("\033[95m│ 👁️  WYROCZNIA V61.4 | DEFI LIQUIDITY & PRICE IMPACT SCANNER │\033[0m")
    print("\033[95m└──────────────────────────────────────────────────────────────┘\033[0m")
    
    last_price_impact = 0.0
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
    
    if not os.path.exists(PLIK_LOGU): open(PLIK_LOGU, 'a').close()
    
    while True:
        try:
            os.utime(PLIK_LOGU, None)
            
            # WRACAMY DO STAREGO ADRESU URL, KTÓRY DZIAŁAŁ NA TWOIM SERWERZE
            url = f"https://api.jup.ag/swap/v1/quote?inputMint={SOL_MINT}&outputMint={USDC_MINT}&amount={AMOUNT_TO_DUMP}&slippageBps=50"
            loop = asyncio.get_running_loop()
            
            odpowiedz = await loop.run_in_executor(None, lambda: requests.get(url, headers=headers, timeout=10))
            
            if odpowiedz.status_code != 200:
                await asyncio.sleep(2)
                continue
                
            dane = odpowiedz.json()
            price_impact = float(dane.get('priceImpactPct', 0.0))
            
            status = "CZYSTO"; poziom_zagrozenia = "NISKI"; komunikat = "Płynność stabilna."
            
            if last_price_impact > 0:
                skok_plynnosci = price_impact / last_price_impact
                if skok_plynnosci > 3.0 and price_impact > 0.5:
                    status = "ANOMALIA"; poziom_zagrozenia = "KRYTYCZNY"
                    komunikat = f"🚨 LIQUIDITY PULL! Wpływ zrzutu wzrósł o {(skok_plynnosci*100):.0f}%!"
                elif price_impact > 1.0:
                    status = "OSTRZEZENIE"; poziom_zagrozenia = "SREDNI"
                    komunikat = f"⚠️ Płytki rynek! Duży poślizg: {price_impact:.3f}%"
                    
            last_price_impact = price_impact
            
            stan_wyroczni.aktualizuj({
                "ts": time.time(), "status": status, "poziom_zagrozenia": poziom_zagrozenia,
                "obi": round(price_impact, 2), "opis": komunikat
            })
            
            kolor = "\033[92m" if status == "CZYSTO" else ("\033[93m" if status == "OSTRZEZENIE" else "\033[91m")
            czas_str = datetime.now().strftime('%H:%M:%S.%f')[:-3]
            
            bar_len = 20
            impact_ratio = min(1.0, price_impact / 2.0) 
            danger_bars = int(impact_ratio * bar_len)
            wizualizacja = f"\033[91m{'█'*danger_bars}\033[92m{'█'*(bar_len - danger_bars)}\033[0m"
            
            out = f"\r\033[K🕒 {czas_str} | {kolor}{status:<12}\033[0m | {wizualizacja} | P.Impact: {price_impact:.3f}% | {komunikat}"
            sys.stdout.write(out); sys.stdout.flush()

            await asyncio.sleep(1.5)

        except RequestException as e:
            sys.stdout.write(f"\r\033[K⚠️ Błąd sieci/DNS: Ponawiam próbę... ({e})")
            sys.stdout.flush()
            await asyncio.sleep(3)
        except Exception as e:
            sys.stdout.write(f"\r\033[K⚠️ Błąd Wyroczni: {e}")
            sys.stdout.flush()
            await asyncio.sleep(2)

if __name__ == "__main__":
    asyncio.run(hft_liquidity_scanner())

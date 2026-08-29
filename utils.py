import os
import json
import logging
import threading
import time
import copy
from datetime import datetime

# ============================================================
# 🛠️ UTILS V2.1 | WSPÓLNY MODUŁ DLA CAŁEGO SYSTEMU (+ RAMDISK & STATE)
# ============================================================

def pobierz_folder_ram():
    """Automatycznie szuka najszybszej pamięci RAM bez uprawnień Roota"""
    # 1. Próba Linux/VPS (Natywny RAM Dysk /dev/shm)
    if os.path.exists('/dev/shm') and os.access('/dev/shm', os.W_OK):
        ram_dir = os.path.join('/dev/shm', 'snajper_ramdisk')
    
    # 2. Próba Termux (Ultraszybka pamięć podręczna Androida)
    elif 'PREFIX' in os.environ or 'TMPDIR' in os.environ:
        tmp_dir = os.environ.get('TMPDIR', '/data/data/com.termux/files/usr/tmp')
        ram_dir = os.path.join(tmp_dir, 'snajper_ramdisk')
    
    # 3. Fallback (Zwykły folder lokalny, jeśli wszystko inne zawiedzie)
    else:
        katalog_skryptu = os.path.dirname(os.path.abspath(__file__))
        ram_dir = os.path.join(katalog_skryptu, 'snajper_ramdisk')
        
    os.makedirs(ram_dir, exist_ok=True)
    return ram_dir

# Zmienna globalna dostępna dla wszystkich skryptów
FOLDER_RAM = pobierz_folder_ram()

def setup_logger(nazwa: str, plik_logu: str) -> logging.Logger:
    logger = logging.getLogger(nazwa)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter('%(asctime)s [%(name)s] %(levelname)s: %(message)s', datefmt='%H:%M:%S')

    fh = logging.FileHandler(plik_logu, encoding='utf-8')
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    ch = logging.StreamHandler()
    ch.setFormatter(fmt)
    logger.addHandler(ch)

    return logger

def wczytaj_json(plik: str, domyslny=None):
    if domyslny is None:
        domyslny = {}
    if not os.path.exists(plik):
        return domyslny
    try:
        with open(plik, 'r', encoding='utf-8') as f:
            zawartosc = f.read().strip()
            if not zawartosc:
                return domyslny
            return json.loads(zawartosc)
    except (json.JSONDecodeError, OSError):
        return domyslny

def zapisz_json_atomic(plik: str, dane) -> bool:
    tmp = plik + ".tmp"
    try:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(dane, f, indent=4, ensure_ascii=False)
        os.replace(tmp, plik)
        return True
    except OSError as e:
        logging.error(f"Błąd zapisu {plik}: {e}")
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False

def czy_stan_rynku_swiezy(plik_stanu: str, max_wiek_sec: int = 180) -> bool:
    if not os.path.exists(plik_stanu):
        return False
    try:
        stan = wczytaj_json(plik_stanu, domyslny={})
        wiek = time.time() - float(stan.get('timestamp', 0))
        return wiek <= max_wiek_sec
    except (ValueError, TypeError):
        return False

def pobierz_stan_rynku(plik_stanu: str, domyslny_sl: float = -1.50, domyslne_biegi: dict = None):
    if domyslne_biegi is None:
        domyslne_biegi = {}
    if not czy_stan_rynku_swiezy(plik_stanu, max_wiek_sec=180):
        return True, domyslny_sl, 1.0, domyslne_biegi, False

    try:
        stan = wczytaj_json(plik_stanu, domyslny={})
        return (
            stan.get('blokada', False),
            stan.get('dynamiczny_sl', domyslny_sl),
            stan.get('mnoznik_smyczy', 1.0),
            stan.get('skrzynia_biegow', domyslne_biegi),
            True 
        )
    except (KeyError, TypeError, ValueError):
        return True, domyslny_sl, 1.0, domyslne_biegi, False

class ZarzadcaStanu:
    def __init__(self, sciezka_pliku, interwal_sync=1.0, domyslny=None):
        self.sciezka = sciezka_pliku
        self.interwal = interwal_sync
        self.lock = threading.RLock()
        self.stan = domyslny if domyslny is not None else ({} if sciezka_pliku.endswith('.json') else [])
        self.ostatnia_modyfikacja = 0.0
        self.wymaga_zapisu = False
        self._wczytaj_z_dysku()
        threading.Thread(target=self._watek_synchronizacji, daemon=True).start()

    def _wczytaj_z_dysku(self):
        if os.path.exists(self.sciezka):
            try:
                mtime = os.path.getmtime(self.sciezka)
                if mtime > self.ostatnia_modyfikacja:
                    with open(self.sciezka, 'r', encoding='utf-8') as f:
                        self.stan = json.load(f)
                    self.ostatnia_modyfikacja = mtime
            except Exception:
                pass

    def pobierz(self):
        with self.lock:
            return copy.deepcopy(self.stan)

    def aktualizuj(self, nowe_dane):
        with self.lock:
            self.stan = copy.deepcopy(nowe_dane)
            self.wymaga_zapisu = True

    def _watek_synchronizacji(self):
        while True:
            time.sleep(self.interwal)
            with self.lock:
                if self.wymaga_zapisu:
                    sciezka_tmp = self.sciezka + ".tmp"
                    try:
                        with open(sciezka_tmp, 'w', encoding='utf-8') as f:
                            json.dump(self.stan, f, indent=4, ensure_ascii=False)
                        os.replace(sciezka_tmp, self.sciezka)
                        self.ostatnia_modyfikacja = os.path.getmtime(self.sciezka)
                        self.wymaga_zapisu = False
                    except Exception:
                        pass
                else:
                    if os.path.exists(self.sciezka):
                        try:
                            mtime = os.path.getmtime(self.sciezka)
                            if mtime > self.ostatnia_modyfikacja:
                                with open(self.sciezka, 'r', encoding='utf-8') as f:
                                    self.stan = json.load(f)
                                self.ostatnia_modyfikacja = mtime
                        except Exception:
                            pass

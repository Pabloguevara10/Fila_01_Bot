import ccxt
import pandas as pd
import os
import time

# CONFIGURACIÓN
SYMBOL = "AAVE/USDT"  # El par que usas
TIMEFRAMES = ['1h', '15m', '5m']
DAYS = 180            # Días de historia
LIMIT = 1000          # Límite por request de Binance

def fetch_and_save(symbol, timeframe):
    print(f"⬇️ Descargando {symbol} [{timeframe}] con VOLUMEN...")
    exchange = ccxt.binance()
    
    # Calcular timestamp de inicio
    since = exchange.milliseconds() - (86400000 * DAYS)
    all_ohlcv = []
    
    while since < exchange.milliseconds():
        try:
            ohlcv = exchange.fetch_ohlcv(symbol, timeframe, since, LIMIT)
            if not ohlcv: break
            
            all_ohlcv.extend(ohlcv)
            since = ohlcv[-1][0] + 1
            # Respetar rate limit
            time.sleep(0.1) 
            print(f"   ...obtenidos {len(all_ohlcv)} registros")
        except Exception as e:
            print(f"   ❌ Error bloque: {e}")
            break
            
    # Convertir a DataFrame
    df = pd.DataFrame(all_ohlcv, columns=['ts', 'open', 'high', 'low', 'close', 'volume'])
    
    # Guardar
    directory = os.path.join('logs', 'data_lab')
    if not os.path.exists(directory): os.makedirs(directory)
    
    clean_symbol = symbol.replace('/', '')
    filename = os.path.join(directory, f"history_{clean_symbol}_{timeframe}.csv")
    df.to_csv(filename, index=False)
    print(f"✅ Guardado: {filename} ({len(df)} velas)")

if __name__ == "__main__":
    for tf in TIMEFRAMES:
        fetch_and_save(SYMBOL, tf)
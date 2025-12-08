import time
import sys
import os
import pandas as pd

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from config.config import Config
from connections.api_manager import APIManager
from logs.system_logger import SystemLogger
from core.financials import Financials
from execution.order_manager import OrderManager
from execution.comptroller import Comptroller
from logic.shooter import Shooter
from logic.brain import Brain
from interfaces.dashboard import Dashboard
from interfaces.telegram_bot import TelegramBot

class BotSupervisor:
    def __init__(self, om, log):
        self.om = om; self.log = log; self.errs = 0
    def reportar_error(self, e):
        self.errs += 1
        self.log.log_error("SUPERVISOR", f"Error #{self.errs}: {e}")
        if self.errs > 10: sys.exit(1)
    def reportar_exito(self): self.errs = 0

def main():
    print("🤖 INICIANDO SENTINEL AI PRO (V7.1 HÍBRIDO)...")
    
    cfg = Config()
    log = SystemLogger()
    conn = APIManager(cfg, log)
    dash = Dashboard()
    
    fin = Financials(cfg, conn)
    om = OrderManager(cfg, conn, log)
    comp = Comptroller(cfg, om, fin, log)
    
    # Inyección de dependencias compatible
    shooter = Shooter(cfg, conn) # V7 solo necesita config + api
    brain = Brain(cfg)           # V7 solo necesita config
    
    supervisor = BotSupervisor(om, log)
    tele = TelegramBot(cfg, shooter, comp, om, log)
    tele.iniciar()

    log.log_operational("MAIN", f"Sistema Online. Modo: {cfg.TRADING_MODE}")

    while True:
        try:
            start = time.time()
            
            # 1. DATOS MULTI-TIMEFRAME (V7 Requisito)
            dfs = {}
            for tf in ['1m', '5m', '15m', '1h', '4h', '1d']:
                limit = 5 if tf == '1m' else 200
                res = conn.get_historical_candles(cfg.SYMBOL, tf, limit)
                if res:
                    dfs[tf] = pd.DataFrame([row[:6] for row in res], columns=['ts','open','high','low','close','volume']).astype(float)
            
            if '5m' in dfs and not dfs['5m'].empty:
                price = dfs['5m'].iloc[-1]['close']
                
                # 2. AUDITORÍA
                if '1m' in dfs: comp.auditar_memoria(price, dfs['1m'])
                
                # 3. CEREBRO HÍBRIDO
                signals = brain.procesar_mercado(dfs)
                
                for sig in signals:
                    strat = sig['strategy']
                    # Filtro de saturación (Max 1 Swing, 1 Intradía)
                    # Aquí podrías consultar om.active_orders para filtrar por tipo
                    
                    dash.add_log(f"Señal: {strat} {sig['side']}")
                    
                    # 4. DISPARO
                    bal = fin.get_balance_total() # Usar balance real
                    plan = shooter.calcular_orden(sig, bal)
                    
                    if plan:
                        ok, res = om.ejecutar_estrategia(plan)
                        if ok: 
                            comp.registrar_posicion(res)
                            msg = f"🚀 Orden {strat} enviada."
                            log.log_operational("MAIN", msg)
                            tele.enviar_mensaje(msg)

            supervisor.reportar_exito()
            # dash.render(...) # Opcional si usas dashboard
            
            time.sleep(cfg.SYNC_CYCLE_SLOW)

        except KeyboardInterrupt:
            print("\nApagando..."); tele.detener(); break
        except Exception as e:
            supervisor.reportar_error(e); time.sleep(5)

if __name__ == "__main__":
    main()
import time
import sys
import os
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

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
from tools.precision_lab import PrecisionLab 

class BotSupervisor:
    def __init__(self, om, log):
        self.om = om; self.log = log; self.errs = 0
    def reportar_error(self, e):
        self.errs += 1
        self.log.log_error("SUPERVISOR", f"Error #{self.errs}: {e}")
        if self.errs > 50: sys.exit(1)
    def reportar_exito(self): self.errs = 0

def main():
    print("🤖 INICIANDO SENTINEL AI PRO (V7.12 Carga Forzada + Minado)...")
    
    cfg = Config()
    log = SystemLogger()
    conn = APIManager(cfg, log) 
    dash = Dashboard()
    
    fin = Financials(cfg, conn)
    om = OrderManager(cfg, conn, log)
    comp = Comptroller(cfg, om, fin, log)
    shooter = Shooter(cfg, conn)
    brain = Brain(cfg)
    lab = PrecisionLab()
    
    supervisor = BotSupervisor(om, log)
    tele = TelegramBot(cfg, shooter, comp, om, log)

    # --- INICIALIZACIÓN Y VERIFICACIÓN (Pre-Bucle) ---

    dfs = {}
    tfs = ['1m', '3m', '5m', '15m', '30m', '1h', '4h', '1d']
    conn_binance_ok = True
    current_price = 0.0
    market_report = {}
    
    tele.iniciar()
    conn_telegram_ok = tele.is_running()

    log.log_operational("MAIN", "Minando y sincronizando datos históricos iniciales (Bloqueante)...")
    
    temp_binance_ok = True
    for tf in tfs:
        limit = 100 if tf == '1m' else 210
        try:
            res = conn.get_historical_candles(cfg.SYMBOL, tf, limit)
            if res: 
                df = pd.DataFrame([row[:6] for row in res], columns=['ts','open','high','low','close','volume']).astype(float)
                # [FIX CRÍTICO 1] ENRIQUECER EL DATAFRAME INMEDIATAMENTE
                dfs[tf] = lab.enriquecer_df_con_indicadores(df)
            else: 
                temp_binance_ok = False
        except Exception as e:
            log.log_error("MAIN", f"Error crítico de sincronización inicial en {tf}: {e}")
            temp_binance_ok = False
            
    conn_binance_ok = temp_binance_ok
    
    # 3. CONEXIÓN BINANCE Y CÁLCULO INICIAL DE DASHBOARD
    try:
        current_price = conn.get_ticker_price(cfg.SYMBOL)
        market_report = lab.generar_dashboard_data(dfs) 
        conn_binance_ok = True
    except Exception as e:
        log.log_error("MAIN", f"Fallo al obtener precio y calcular indicadores iniciales: {e}")
        conn_binance_ok = False
        market_report = {} 
        current_price = 0.0
    
    log.log_operational("MAIN", "Secuencia de ARRANQUE completada. Iniciando bucle de gestión.")
    dash.add_log("Arranque exitoso. Bucle de 1s iniciado.")

    # --- INICIO DEL BUCLE PRINCIPAL ---
    
    log.log_operational("MAIN", f"Sistema Online. Protocolo Estricto Activado.")
    
    cycle_counter = 0 
    sync_interval = cfg.SYNC_CYCLE_SLOW # 10 segundos
    
    while True:
        try:
            # 1. TAREA RÁPIDA (Lectura de Precio) - Cada 1s
            try:
                current_price = conn.get_ticker_price(cfg.SYMBOL)
                conn_binance_ok = True
            except Exception as e:
                log.log_error("MAIN", f"Fallo precio ticker: {e}")
                conn_binance_ok = False
            
            # 2. CONTRALOR AUDITA (Cada 1s)
            if current_price > 0:
                comp.auditar_posiciones(current_price)
            
            # 3. TAREA LENTA (Re-sincronización y Lógica de Trading) - Cada 10s
            if cycle_counter % sync_interval == 0:
                
                log.log_operational("MAIN", "Re-sincronizando velas históricas...")
                tfs = ['1m', '3m', '5m', '15m', '30m', '1h', '4h', '1d']
                temp_binance_ok = True
                
                # A. DESCARGA DE DATOS (Actualiza la caché dfs)
                for tf in tfs:
                    limit = 100 if tf == '1m' else 210
                    try:
                        res = conn.get_historical_candles(cfg.SYMBOL, tf, limit)
                        if res: 
                            df = pd.DataFrame([row[:6] for row in res], columns=['ts','open','high','low','close','volume']).astype(float)
                            dfs[tf] = lab.enriquecer_df_con_indicadores(df)
                        else: 
                            temp_binance_ok = False
                    except Exception as e:
                        log.log_error("MAIN", f"Fallo fetch de {tf}: {e}")
                        temp_binance_ok = False

                conn_binance_ok = temp_binance_ok
                
                # B. CALCULAR DASHBOARD Y CEREBRO (Con datos frescos)
                if current_price > 0 and '5m' in dfs:
                    market_report = lab.generar_dashboard_data(dfs) # Actualiza el reporte lento
                    signal = brain.procesar_mercado(dfs)
                    
                    if signal:
                        plan_de_tiro = shooter.validar_y_crear_plan(signal, fin, comp)
                        
                        if plan_de_tiro:
                            dash.add_log(f"Plan Aprobado: {plan_de_tiro['strategy']}")
                            ok, paquete_confirmado = om.ejecutar_paquete_completo(plan_de_tiro)
                            
                            if ok:
                                comp.aceptar_custodia(paquete_confirmado)
                                msg = f"🚀 Orden Ejecutada ({paquete_confirmado['qty']:.3f}) @ {paquete_confirmado['entry_price']}"
                                tele.enviar_mensaje(msg)
                                dash.add_log(msg)
            
            # 4. DASHBOARD (Visualización - Cada 1s)
            if current_price > 0 and market_report:
                dash.render({
                    'price': current_price,
                    'balance': fin.get_balance_total(),
                    'positions': comp.positions,
                    'market_data': market_report,
                    'conn_binance': conn_binance_ok,
                    'conn_telegram': tele.is_running()
                })

            cycle_counter = (cycle_counter + 1) % sync_interval
            supervisor.reportar_exito()
            time.sleep(cfg.SYNC_CYCLE_FAST)

        except KeyboardInterrupt:
            print("\nApagando..."); 
            tele.detener();
            break
        except Exception as e:
            supervisor.reportar_error(e)
            dash.add_log(f"ERR CRITICO: {str(e)[:40]}")
            time.sleep(cfg.SYNC_CYCLE_SLOW)

if __name__ == "__main__":
    main()
import time
import sys
import os
import pandas as pd
import threading

# Ajuste de path para importaciones absolutas
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from config.config import Config
from connections.api_manager import APIManager
from logs.system_logger import SystemLogger
from data.metrics_manager import MetricsManager
from core.financials import Financials
from execution.order_manager import OrderManager
from execution.comptroller import Comptroller
from logic.shooter import Shooter
from logic.brain import Brain
from interfaces.dashboard import Dashboard
from interfaces.telegram_bot import TelegramBot
from tools.data_miner import DataMiner
from tools.fvg_scanner import FVGScanner

class BotSupervisor:
    """
    SUPERVISOR DE SALUD
    Monitorea la estabilidad del sistema. Si detecta fallos críticos consecutivos,
    ejecuta apagado de emergencia.
    """
    def __init__(self, order_manager, logger):
        self.om = order_manager
        self.log = logger
        self.error_count = 0
        self.MAX_ERRORS = 10 # Aumentado para tolerar fallos de red temporales

    def reportar_error(self, e):
        self.error_count += 1
        self.log.log_error("SUPERVISOR", f"Error Crítico #{self.error_count}: {str(e)}")
        
        if self.error_count >= self.MAX_ERRORS:
            self._protocolo_emergencia()

    def reportar_exito(self):
        if self.error_count > 0:
            self.error_count = 0

    def _protocolo_emergencia(self):
        self.log.log_error("SUPERVISOR", "🚨 LÍMITE DE ERRORES ALCANZADO. APAGADO DE EMERGENCIA.")
        print("\n!!! PROTOCOLO DE EMERGENCIA ACTIVADO !!!")
        try:
            self.om.cancelar_todo()
        except: pass
        sys.exit(1)

def _verificar_y_generar_historia(cfg, log):
    """
    Verifica si existen los datos históricos. Si faltan, ejecuta el DataMiner.
    """
    data_path = os.path.join(cfg.BASE_DIR, 'logs', 'data_lab')
    required_files = [
        f"history_{cfg.SYMBOL}_1m.csv",
        f"history_{cfg.SYMBOL}_5m.csv",
        f"history_{cfg.SYMBOL}_15m.csv",
        f"history_{cfg.SYMBOL}_1h.csv",
        f"history_{cfg.SYMBOL}_4h.csv"
    ]
    
    missing = False
    for f in required_files:
        if not os.path.exists(os.path.join(data_path, f)):
            missing = True
            break
            
    if missing:
        print("\n⚠️  ALERTA: No se encontraron métricas históricas.")
        print("⚙️  Iniciando Protocolo de Generación Automática (90 Días)...")
        log.log_operational("SYSTEM", "Iniciando DataMiner por falta de historia.")
        
        try:
            miner = DataMiner()
            raw_data = miner.descargar_historia_masiva(dias=90)
            miner.generar_dataset_maestro(raw_data)
            print("✅ Datos Históricos Generados Exitosamente.\n")
        except Exception as e:
            print(f"❌ Error Crítico en DataMiner: {e}")
            log.log_error("SYSTEM", f"Fallo DataMiner: {e}")
            sys.exit(1)
    else:
        print("✅ Métricas Históricas Detectadas. Sistema listo para operar.")

def main():
    print("Iniciando SENTINEL AI PRO (V6.0 Master)...")
    
    # 1. CONFIGURACIÓN BASE
    cfg = Config()
    log = SystemLogger()
    
    # Auto-verificación de datos (Self-Healing)
    _verificar_y_generar_historia(cfg, log)

    dash = Dashboard()
    conn = APIManager(cfg, log)
    
    # 2. INICIALIZACIÓN DE MÓDULOS
    metrics_mgr = MetricsManager(cfg, conn)
    financials = Financials(cfg, conn)
    order_mgr = OrderManager(cfg, conn, log)
    comptroller = Comptroller(cfg, order_mgr, financials, log)
    shooter = Shooter(cfg, financials, order_mgr, comptroller, log)
    brain = Brain(cfg, shooter, log)
    supervisor = BotSupervisor(order_mgr, log)
    
    # Escáner FVG (Componente V6)
    fvg_scanner = FVGScanner()

    # 3. INTERFACES
    tele = TelegramBot(cfg, shooter, comptroller, order_mgr, log)
    tele.iniciar()

    # 4. VARIABLES DE CONTROL DE CICLOS
    last_slow_cycle = 0
    last_scan_cycle = 0 # Timer para FVG
    
    mtf_data = {}
    daily_stats = {}
    session_stats = {'wins': 0, 'losses': 0, 'total_ops': 0}

    dash.add_log("Sistema Online. Arquitectura V6.0 Activa.")
    log.log_operational("MAIN", "Sistema Iniciado correctamente.")

    # ==================================================================
    # MAIN LOOP (CICLO INFINITO)
    # ==================================================================
    while True:
        try:
            start_time = time.time()
            
            # A. PRECIO REAL (Síncrono)
            price = conn.get_real_price()
            if price is None:
                supervisor.reportar_error("Fallo obteniendo precio real.")
                time.sleep(cfg.REQUEST_TIMEOUT)
                continue

            con_status = conn.check_heartbeat()

            # B. CICLO DE ESCANEO FVG (Cada 5 Minutos)
            # Actualiza la base de datos de zonas para el Sniper
            if start_time - last_scan_cycle > cfg.SYNC_CYCLE_SCAN:
                dash.add_log("Escaneando FVGs...", "DEBUG")
                try:
                    fvg_scanner.escanear_y_guardar()
                    log.log_operational("MAIN", "Base de Datos FVG Actualizada.")
                except Exception as e:
                    log.log_error("MAIN", f"Fallo Escáner FVG: {e}")
                
                last_scan_cycle = start_time

            # C. CICLO LENTO (Métricas y Sincronización)
            if start_time - last_slow_cycle > cfg.SYNC_CYCLE_SLOW:
                # 1. Actualizar Indicadores MTF
                mtf_data, daily_stats = metrics_mgr.sincronizar_y_calcular()
                
                # 2. Auditoría de Posiciones
                comptroller.sincronizar_estado_externo()
                
                last_slow_cycle = start_time

            # D. CICLO RÁPIDO (Estrategia y Ejecución)
            metrics_1m = mtf_data.get('1m')
            
            # Validación de Tipo Segura (Evita el crash 'dict has no attribute empty')
            datos_validos = isinstance(metrics_1m, pd.DataFrame) and not metrics_1m.empty
            
            # 1. Auditoría Local (TP/SL/Trailing)
            if datos_validos:
                comptroller.auditar_memoria(price, metrics_1m)
            
            # 2. Cerebro (Análisis y Señales)
            brain_msg = ""
            if datos_validos:
                # Solo ejecutamos lógica si tenemos datos reales
                resultado_brain = brain.procesar_mercado(mtf_data, price)
                
                if isinstance(resultado_brain, str):
                    brain_msg = resultado_brain
                else:
                    # Es una confirmación de ejecución
                    brain_msg = resultado_brain
                    dash.add_log(brain_msg)
                    session_stats['total_ops'] += 1
            else:
                brain_msg = "Cargando Buffer de Datos..."

            # E. REPORTAR SALUD Y RENDERIZAR
            supervisor.reportar_exito()
            dash.render(price, mtf_data, daily_stats, comptroller.positions, financials, con_status, brain_msg, session_stats)

            # F. CONTROL DE TIEMPO
            elapsed = time.time() - start_time
            sleep_time = max(0, cfg.SYNC_CYCLE_FAST - elapsed)
            time.sleep(sleep_time)

        except KeyboardInterrupt:
            print("\nApagando sistema ordenadamente...")
            log.log_operational("MAIN", "Apagado por usuario.")
            tele.detener()
            break
            
        except Exception as e:
            supervisor.reportar_error(e)
            time.sleep(5)

if __name__ == "__main__":
    main()
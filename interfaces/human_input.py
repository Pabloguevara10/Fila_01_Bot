import sys
import os
import uuid

# Asegura que los módulos se puedan importar
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

class HumanInputInterface:
    """
    HUMAN INTERFACE V1.1 (MODO MANUAL AUDITORÍA)
    Permite instruir órdenes manualmente para auditar OrderManager y Comptroller.
    """
    def __init__(self, bot_instance):
        # La instancia del bot debe tener referencias a financials, om, comp, log
        self.bot = bot_instance 
        self.om = self.bot.om
        self.comp = self.bot.comp
        self.fin = self.bot.fin
        self.log = self.bot.log

    def instruir_orden_manual(self, side, entry, sl, tp1_price, tp1_qty_pct=0.5, strategy='MANUAL_AUDIT'):
        """
        [ACTUALIZADO PARA AUDITORÍA]
        Crea y ejecuta un plan de tiro simulado para auditar el flujo.
        """
        try:
            self.log.log_operational("MANUAL", "Iniciando auditoría manual de ejecución...")

            # --- SIMULACIÓN DEL CÁLCULO DEL SHOOTER ---
            # Nota: Usamos valores fijos para simplificar, el shooter real usa lógica de riesgo.
            
            # Cálculo de Qty (para pasar la validación del OrderManager)
            qty_base = 0.5 
            
            if entry is None or sl is None or tp1_price is None:
                 self.log.log_error("MANUAL", "Debe proporcionar precios válidos (entry, sl, tp1_price).")
                 return
                 
            # Simular el cálculo de QTY si la distancia SL es conocida
            try:
                risk_per_trade = 0.01 
                balance = self.fin.get_balance_total()
                sl_distance_usd = abs(entry - sl)
                qty = balance * risk_per_trade / sl_distance_usd
                if qty < 0.001: qty = 0.001 
            except:
                qty = qty_base # Fallback si el cálculo de riesgo falla
                
            # Simular el plan de tiro completo
            tp_plan = [
                {
                    'price': tp1_price, 
                    'qty': round(qty * tp1_qty_pct, 3), # Qty ABSOLUTA para OM
                    'type': 'LIMIT',
                    'be_trigger': 0.02
                },
                {
                    'price': entry * (1.05) if side == 'LONG' else entry * (0.95), # TP2 5% de distancia
                    'qty': round(qty * (1.0 - tp1_qty_pct), 3), # Qty ABSOLUTA para OM
                    'type': 'LIMIT',
                    'be_trigger': 0.02
                }
            ]
            
            plan_tiro = {
                'strategy': strategy,
                'side': side,
                'qty': round(qty, 3),
                'entry_price': entry,
                'sl_price': sl,
                'take_profit_plan': tp_plan,
                'mode': 'MANUAL'
            }

            self.log.log_operational("MANUAL", f"Plan de tiro generado: {plan_tiro}")

            # 2. Ejecutar plan a través de OrderManager (El punto de auditoría)
            ok, plan_confirmado = self.om.ejecutar_paquete_completo(plan_tiro)

            if ok:
                self.log.log_operational("MANUAL", "✅ Orden base enviada. Entregando a Contralor.")
                
                # 3. Entregar al Comptroller
                self.comp.aceptar_custodia(plan_confirmado)
                
                self.log.log_operational("MANUAL", f"✅ Auditoría manual completada. Posición {plan_confirmado['id'][:8]} en custodia.")
                self.log.log_operational("MANUAL", f"Posiciones Activas (Contralor): {self.comp.get_open_positions_count()}")
            else:
                self.log.log_error("MANUAL", f"❌ Fallo crítico al ejecutar plan en OrderManager.")
                
        except Exception as e:
            self.log.log_error("MANUAL", f"❌ Fallo en instruir_orden_manual: {e}")
            
    def menu_auditoria(self):
        """Menú básico para la auditoría manual."""
        print("\n=== Menú de Auditoría Manual de Órdenes ===")
        print("Instrucciones: Ingrese los parámetros para simular un plan de tiro.")
        
        try:
            side = input("Lado (LONG/SHORT): ").upper()
            entry = float(input("Precio de Entrada (Entry Price): "))
            sl = float(input("Precio de Stop Loss (SL Price): "))
            tp1_price = float(input("Precio Take Profit 1 (TP1 Price): "))
            
            self.instruir_orden_manual(side, entry, sl, tp1_price)
            
        except ValueError:
            print("Entrada inválida. Asegúrese de ingresar números para los precios.")
        except Exception as e:
            print(f"Error inesperado: {e}")
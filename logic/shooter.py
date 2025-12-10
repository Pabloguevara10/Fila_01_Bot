import uuid

class Shooter:
    """
    SHOOTER V7.9 (GATEKEEPER & SNIPER - FIX CRÍTICO DE CÁLCULO DE LOTE)
    Responsabilidad: Validar viabilidad financiera, riesgo y generar el plan de tiro.
    """
    def __init__(self, config, exchange_api):
        self.cfg = config
        self.api = exchange_api
        
        # Parámetros Estratégicos
        self.strategies = {
            'SNIPER': {
                'risk_per_trade': 0.02, # 2% riesgo por operación
                'stop_loss_pct': 0.05,
                'tp_logic': 'ESCALONADO_12'
            },
            'TREND': {
                'risk_per_trade': 0.015,
                'stop_loss_pct': 0.06,
                'tp_logic': 'TACTICO_TRAIL'
            }
        }
        self.log = None # Se inicializará desde main.py

    # Método asumido que se llama desde main (no se cambia, solo se añade log para evitar errores)
    def set_logger(self, logger):
        self.log = logger

    def validar_y_crear_plan(self, signal, financials, comptroller):
        """
        ÚNICO PUNTO DE DECISIÓN DE ENTRADA.
        Valida: Capital, Pérdida Diaria, Duplicados y Cupos Disponibles.
        """
        strat_name = signal['strategy']
        params = self.strategies.get(strat_name)
        if not params: return None

        # 1. VALIDACIÓN FINANCIERA (Financials)
        can_trade, reason = financials.puedo_operar()
        if not can_trade: 
            self.log.log_operational("SHOOTER", f"Plan Rechazado (Financiero): {reason}")
            return None
            
        # 2. VALIDACIÓN DE CUPOS ABIERTOS (Comptroller)
        # [FIX CRÍTICO #2] El método get_open_positions_count() ahora existe en Comptroller.
        if comptroller.get_open_positions_count() >= self.cfg.MAX_OPEN_POSITIONS:
            self.log.log_operational("SHOOTER", "Plan Rechazado (Cupos): Posiciones abiertas al máximo.")
            return None

        balance_total = financials.get_balance_total()
        entry_price = signal['price']
        side = signal['side']
        
        # Cálculo de Riesgo
        risk_amount = balance_total * params['risk_per_trade']
        sl_pct = params['stop_loss_pct']
        
        # Cálculo de precios SL
        sl_price = entry_price * (1 - sl_pct) if side == 'LONG' else entry_price * (1 + sl_pct)
        
        # Distancia del SL en USD (dólares)
        sl_distance_usd = abs(entry_price - sl_price)

        # FIX: Evitar División por Cero o distancias mínimas no operables
        if sl_distance_usd == 0 or sl_distance_usd < 0.001: 
            self.log.log_operational("SHOOTER", "Plan Rechazado: Distancia SL nula o muy pequeña.")
            return None
        
        # [FIX CRÍTICO DE LÓGICA] Cálculo de QTY = Risk_USD / SL_Distance_USD
        qty = risk_amount / sl_distance_usd
        
        # FIX CRÍTICO FINAL: Validación de Coherencia y Mínimo Lote
        if qty < 0.0005: 
            self.log.log_operational("SHOOTER", f"Plan Rechazado: Cantidad mínima ({qty:.6f}) no alcanzada.")
            # Si se rechaza, retornamos None, lo que evitará el ValueError en OrderManager.
            return None 

        # Plan de Take Profit (Hard Limits para OrderManager)
        tp_plan = []
        # Parámetros por defecto para SNIPER (tomado de la lógica previa)
        if strat_name == 'SNIPER':
            targets = [0.06, 0.09, 0.12] # 6%, 9%, 12%
            qtys = [0.30, 0.40, 0.30] # Porcentaje del lote total (qty)
            for i, t in enumerate(targets):
                price = entry_price * (1 + t) if side == 'LONG' else entry_price * (1 - t)
                tp_plan.append({
                    'price': price, 
                    'qty_pct': qtys[i], 
                    'type': 'LIMIT',
                    'be_trigger': 0.04 
                })

        final_plan = {
            'strategy': strat_name,
            'entry_price': entry_price, 
            'side': side,
            'qty': qty,                 
            'sl_price': sl_price,       
            'take_profit_plan': tp_plan 
        }
        
        # --- CONVERSIÓN DE PORCENTAJE A QTY FINAL (Sincronía con OrderManager/Comptroller) ---
        # El OrderManager y Comptroller esperan el valor absoluto de QTY para los TPs.
        for tp in final_plan['take_profit_plan']:
            # FIX DE SINCRONÍA: Convertir el porcentaje del lote al valor absoluto del lote (qty)
            tp['qty'] = round(tp['qty_pct'] * final_plan['qty'], 3)
            del tp['qty_pct'] 
            
        return final_plan
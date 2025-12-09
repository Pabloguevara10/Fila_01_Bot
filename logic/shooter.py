import uuid

class Shooter:
    """
    SHOOTER V7.7 (GATEKEEPER & SNIPER)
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

    def validar_y_crear_plan(self, signal, financials, comptroller):
        """
        ÚNICO PUNTO DE DECISIÓN DE ENTRADA.
        Valida: Capital, Pérdida Diaria, Duplicados y Cupos Disponibles.
        """
        strat_name = signal['strategy']
        params = self.strategies.get(strat_name)
        if not params: return None

        # 1. VALIDACIÓN FINANCIERA (Financials)
        # ¿Tengo permiso para operar hoy?
        can_trade, reason = financials.puedo_operar()
        if not can_trade:
            print(f"⛔ SHOOTER RECHAZA: {reason}")
            return None

        # 2. VALIDACIÓN DE POSICIONES (Comptroller)
        # Regla: No duplicar la misma estrategia si está activa
        # Regla: Liberar cupo si está en Break Even (Riesgo 0)
        
        posiciones_activas_riesgo = 0
        
        for pid, record in comptroller.positions.items():
            data = record['data']
            
            # A. Anti-Duplicado Estricto
            if data['strategy'] == strat_name:
                # Si ya tengo un SNIPER corriendo, no abro otro SNIPER idéntico
                return None 

            # B. Conteo de Cupo (Riesgo)
            # Si NO está en B/E, ocupa un lugar de riesgo.
            if not record.get('be_active', False):
                posiciones_activas_riesgo += 1

        # C. Verificar Máximo de Posiciones con Riesgo
        if posiciones_activas_riesgo >= self.cfg.MAX_OPEN_POSITIONS:
            # Cupo lleno, no se dispara hasta que alguien toque TP o pase a B/E
            return None

        # --- SI PASA TODO LO ANTERIOR, PROCEDEMOS AL CÁLCULO ---
        
        balance_total = financials.get_balance_total()
        entry_price = signal['price']
        side = signal['side']
        
        # Cálculo de Riesgo
        risk_amount = balance_total * params['risk_per_trade']
        sl_pct = params['stop_loss_pct']
        
        # Tamaño de Posición = Riesgo / % Distancia SL
        position_size_usd = risk_amount / sl_pct
        qty = position_size_usd / entry_price
        
        # Cálculo de precios SL
        sl_price = entry_price * (1 - sl_pct) if side == 'LONG' else entry_price * (1 + sl_pct)
        
        # Plan de Take Profit (Hard Limits para OrderManager)
        tp_plan = []
        if strat_name == 'SNIPER':
            targets = [0.06, 0.09, 0.12] # 6%, 9%, 12%
            qtys = [0.30, 0.40, 0.30]
            for i, t in enumerate(targets):
                price = entry_price * (1 + t) if side == 'LONG' else entry_price * (1 - t)
                tp_plan.append({
                    'price': price, 
                    'qty_pct': qtys[i], 
                    'type': 'LIMIT',
                    'be_trigger': 0.04 # Activar B/E al 4% de ganancia
                })

        return {
            'id': str(uuid.uuid4()),
            'strategy': strat_name,
            'side': side,
            'entry_price': entry_price,
            'qty': round(qty, 6),
            'stop_loss': round(sl_price, 5),
            'take_profit_plan': tp_plan,
            'timestamp': signal['ts'],
            'status': 'CREATED'
        }
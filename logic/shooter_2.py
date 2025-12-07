import uuid

class Shooter:
    """
    SHOOTER V1.0 (PRODUCCIÓN)
    -------------------------
    Ejecuta las órdenes basándose estrictamente en los parámetros validados
    en las simulaciones V11 (Sniper) y V12.2 (Trend).
    """
    def __init__(self, config, exchange_api):
        self.cfg = config
        self.api = exchange_api
        
        # --- CONFIGURACIÓN DE ESTRATEGIAS VALIDADA ---
        self.strategies = {
            'SNIPER': {
                'risk_per_trade': 0.05, # Riesgo: 5% del Balance (V11)
                'stop_loss_pct': 0.05,  # SL: 5% Distancia (V11)
                'tp_logic': 'ESCALONADO_12' # 6% / 9% / 12%
            },
            'TREND': {
                'risk_per_trade': 0.03, # Riesgo: 3% del Balance (V12.2)
                'stop_loss_pct': 0.05,  # SL: 5% Distancia (V12.2)
                'tp_logic': 'TACTICO_TRAIL' # 2.5% + Trailing
            },
            # --- ESTRATEGIA DORMIDA ---
            'SCALP': {
                'risk_per_trade': 0.01, # Riesgo Mínimo
                'stop_loss_pct': 0.02,  # SL: 2% (V17 Ajustado)
                'tp_logic': 'RAPIDO'    # 1.5% + 2.5%
            }
        }

    def calcular_orden(self, signal, balance_total):
        """Genera el plan de trading."""
        strat_name = signal['strategy']
        params = self.strategies.get(strat_name)
        
        if not params: return None
        
        entry_price = signal['price']
        side = signal['side']
        
        # 1. Cálculo de Tamaño de Posición (Risk Management)
        # Dinero a arriesgar = Balance Total * %Riesgo Configurado
        risk_amount = balance_total * params['risk_per_trade']
        
        # Tamaño de la Posición ($) = Riesgo ($) / % Distancia al SL
        # Ejemplo Sniper: $50 riesgo / 0.05 SL = $1000 Posición
        position_size_usd = risk_amount / params['stop_loss_pct']
        
        # Calcular cantidad del activo
        qty = position_size_usd / entry_price
        
        # 2. Cálculo de Stop Loss
        sl_dist = params['stop_loss_pct']
        sl_price = entry_price * (1 - sl_dist) if side == 'LONG' else entry_price * (1 + sl_dist)
        
        # 3. Definición de Take Profits (Metadata para el Gestor de Posiciones)
        tp_plan = []
        
        if strat_name == 'SNIPER':
            # V11: 30% al 6%, 40% al 9%, 30% al 12%
            targets = [0.06, 0.09, 0.12]
            qtys = [0.30, 0.40, 0.30]
            for i, t in enumerate(targets):
                price = entry_price * (1 + t) if side == 'LONG' else entry_price * (1 - t)
                tp_plan.append({'price': price, 'qty_pct': qtys[i], 'type': 'LIMIT'})
                
        elif strat_name == 'TREND':
            # V12.2: 50% al 2.5% (BE), 50% Trailing
            t1 = 0.025
            p1 = entry_price * (1 + t1) if side == 'LONG' else entry_price * (1 - t1)
            tp_plan.append({'price': p1, 'qty_pct': 0.50, 'action': 'MOVE_SL_BE'})
            tp_plan.append({'price': 'OPEN', 'qty_pct': 0.50, 'action': 'ACTIVATE_TRAILING'})

        elif strat_name == 'SCALP':
            # V17: 50% al 1.5%, 50% al 2.5%
            targets = [0.015, 0.025]
            for t in targets:
                p = entry_price * (1 + t) if side == 'LONG' else entry_price * (1 - t)
                tp_plan.append({'price': p, 'qty_pct': 0.50, 'type': 'LIMIT'})

        # Construir Orden
        order = {
            'id': str(uuid.uuid4()),
            'strategy': strat_name,
            'side': side,
            'entry_price': entry_price,
            'qty': round(qty, 5),
            'stop_loss': round(sl_price, 2),
            'take_profit_plan': tp_plan,
            'leverage_implied': position_size_usd / balance_total, # Dato informativo
            'timestamp': signal['ts']
        }
        
        return order

    def ejecutar_orden(self, order):
        """Simula o envía la orden al exchange."""
        # Aquí conectas con ccxt o tu wrapper de Binance
        print(f"🔫 SHOOTER: FUEGO! {order['side']} | {order['strategy']}")
        print(f"   Cant: {order['qty']} @ {order['entry_price']}")
        print(f"   SL: {order['stop_loss']}")
        print(f"   Plan TP: {order['take_profit_plan']}")
        return True
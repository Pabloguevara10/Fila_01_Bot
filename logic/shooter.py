import uuid

class Shooter:
    """
    SHOOTER V4.0 (CALCULADORA DE TIRO)
    Transforma señales en planes de ejecución precisos.
    """
    def __init__(self, config, exchange_api=None, *args):
        self.cfg = config
        
        # Parámetros por Estrategia
        self.params = {
            'INTRADAY_SNIPER': {'buffer': 0.003, 'risk': 0.01, 'rr': 2.0},
            'SWING_HUNTER':    {'buffer': 0.005, 'risk': 0.01, 'rr': 4.0, 'max_sl': 0.015}
        }

    def calcular_orden(self, signal, balance_total):
        strat = signal['strategy']
        p = self.params.get(strat, self.params['INTRADAY_SNIPER'])
        
        entry = float(signal['price'])
        sl_ref = float(signal.get('sl_ref', entry))
        side = signal['side']
        
        # 1. STOP LOSS
        if side == 'LONG':
            sl = sl_ref * (1 - p['buffer'])
            if strat == 'SWING_HUNTER':
                max_sl = entry * (1 - p.get('max_sl', 0.02))
                if sl < max_sl: sl = max_sl
        else:
            sl = sl_ref * (1 + p['buffer'])
            if strat == 'SWING_HUNTER':
                max_sl = entry * (1 + p.get('max_sl', 0.02))
                if sl > max_sl: sl = max_sl
        
        dist = abs(entry - sl)
        if dist == 0: return None
        
        # 2. SIZING
        risk_amt = balance_total * p['risk']
        qty_usd = risk_amt / (dist / entry)
        if qty_usd > (balance_total * 5): qty_usd = balance_total * 5
        
        # 3. TAKE PROFIT
        tp = entry + (dist * p['rr']) if side == 'LONG' else entry - (dist * p['rr'])
        
        # Plan de Salida
        tp_plan = [{'price': tp, 'qty_pct': 1.0, 'type': 'LIMIT'}]
        if strat == 'SWING_HUNTER':
            tp_plan[0]['be_trigger'] = 0.02 # Activar BE al 2% ganancia

        return {
            'id': str(uuid.uuid4()),
            'strategy': strat,
            'side': side,
            'entry_price': entry,
            'qty': round(qty_usd / entry, 6),
            'stop_loss': round(sl, 5),
            'take_profit_plan': tp_plan,
            'timestamp': signal['ts'],
            'status': 'CREATED'
        }
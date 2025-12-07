import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    """
    Configuración Sentinel AI Pro V6.1 (Ajuste de Precisión y Volumen).
    """
    
    # CREDENCIALES
    API_KEY = os.getenv('BINANCE_API_KEY', '')
    API_SECRET = os.getenv('BINANCE_API_SECRET', '')
    TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN', '')
    TELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID', '')
    
    # RED
    REQUEST_TIMEOUT = 2
    MAX_RETRIES = 3
    SYNC_CYCLE_FAST = 1
    SYNC_CYCLE_SLOW = 10    # Ciclo de métricas
    SYNC_CYCLE_SCAN = 300   # Ciclo de Escáner FVG (5 min)

    # GENERAL
    MODE = 'TESTNET'      
    SYMBOL = 'AAVEUSDT'   
    LEVERAGE = 5          
    LOG_LEVEL = 'INFO'

    # GESTIÓN DE CAPITAL
    USE_FIXED_CAPITAL = True
    FIXED_CAPITAL_AMOUNT = 1000.0 
    ENABLE_COMPOUND_INTEREST = True  
    
    MAX_DAILY_LOSS_PCT = 0.05
    DAILY_TARGET_PCT = 0.08
    MAX_OPEN_POSITIONS = 3

    # CONFIGURACIÓN CEREBRO
    class BrainConfig:
        USE_4H_TREND_FILTER = True
        STOCH_1H_OVERBOUGHT = 80 
        STOCH_1H_OVERSOLD = 20
        ADX_MIN_STRENGTH = 20.0
        
        # Filtros Específicos
        # RELAJADO: Antes 0.75, Ahora 0.40 para permitir más Scalping
        SCALP_BB_WIDTH_MIN = 0.40   
        TREND_ADX_MIN = 25.0
        FVG_TIMEFRAMES = ['15m', '1h', '4h']

    # CONFIGURACIÓN TIRADOR
    class ShooterConfig:
        MODES = {
            # --- 1. SNIPER FVG (Ajustado) ---
            'SNIPER_FVG': {
                'wallet_pct': 0.25,
                'stop_loss_pct': 0.05,
                'take_profit_pct': 0.12,
                'entry_offset_pct': 0.003,  # <--- CAMBIO: 0.3% (Antes 1%)
                'take_profit_type': 'FIXED_LEVELS'
            },
            
            # --- 2. TREND MOMENTUM ---
            'TREND_FOLLOWING': {
                'wallet_pct': 0.15,   
                'stop_loss_pct': 0.035,
                'take_profit_pct': 0.10,
                'entry_offset_pct': 0.0,    # Market
                'take_profit_type': 'FIXED_LEVELS' 
            },
            
            # --- 3. SCALP REVERSION (Relajado) ---
            'SCALP_BB': {
                'wallet_pct': 0.05,
                'stop_loss_pct': 0.02,
                'take_profit_pct': 0.025,   # TP Corto (2.5%)
                'entry_offset_pct': 0.0,    # <--- CAMBIO: Market para asegurar entrada
                'take_profit_type': 'DYNAMIC_BB'
            },
            
            'MANUAL': {
                'wallet_pct': 0.05,
                'stop_loss_pct': 0.02,
                'take_profit_pct': 0.04,
                'entry_offset_pct': 0.0,
                'take_profit_type': 'FIXED_LEVELS'
            }
        }
        
        TP_DISTANCES = [0.015, 0.030, 0.060] 
        TP_SPLIT = [0.30, 0.40, 0.30] 
        BE_TRIGGER_PCT = 0.015

        DCA_ENABLED = False
        DCA_MAX_ADDS = 0
        DCA_TRIGGER_DIST_PCT = 0.0
        DCA_MULTIPLIER = 1.0

    # RUTAS
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    LOG_PATH = os.path.join(BASE_DIR, 'logs', 'bitacoras')
    
    FILE_STATE = os.path.join(LOG_PATH, 'bot_state.json')
    FILE_METRICS = os.path.join(LOG_PATH, 'metrics_history.csv')
    FILE_WALLET = os.path.join(LOG_PATH, 'virtual_wallet.json')
    FILE_ORDERS = os.path.join(LOG_PATH, 'orders_positions.csv')
    FILE_ERRORS = os.path.join(LOG_PATH, 'system_errors.csv')
    FILE_ACTIVITY = os.path.join(LOG_PATH, 'bot_activity.log')
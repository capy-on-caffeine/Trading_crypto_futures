#!/usr/bin/env python3
"""
Crypto Futures Trading Bot
Main entry point for the trading bot application with enhanced strategies
"""

# Initialize logger first, before any other imports
from src.utils.logger import setup_logger
logger = setup_logger()

import asyncio
import json
import yaml
import argparse
from flask import Flask, jsonify, send_from_directory, request
from flask_socketio import SocketIO
import os
import signal
import threading
from datetime import datetime, timedelta

# Import custom components
from src.exchange.coindcx_client import CoinDCXClient
from src.data.fetcher import CoinDCXFetcher
from src.trading.signal_validator import SignalValidator
from src.trading.enhanced_executor import EnhancedExecutor
from src.trading.trade_manager import TradeManager

# Global variables for state
active_trades = {}
last_signals = []
monitoring_data = {}

# Initialize Flask app
app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*")

def load_config():
    """Load configuration from YAML file"""
    try:
        with open('config/config.yaml', 'r') as file:
            return yaml.safe_load(file)
    except Exception as e:
        logger.error(f"Error loading config: {str(e)}")
        return {}

async def initialize_components(config):
    """Initialize all trading components"""
    # Initialize exchange client
    exchange_client = CoinDCXClient(
        api_key=config['exchange']['api_key'],
        api_secret=config['exchange']['api_secret'],
        testnet=config['exchange'].get('testnet', True)
    )
    
    # Initialize market data fetcher
    market_data_provider = CoinDCXFetcher()
    
    # Initialize signal validator with enhanced scoring
    signal_validator = SignalValidator(
        config=config['trading']['signal_validation']
    )
    
    # Initialize enhanced executor with improved execution strategies
    enhanced_executor = EnhancedExecutor(
        exchange_client=exchange_client,
        config=config['trading']['execution']
    )
    
    # Initialize trade manager with advanced monitoring
    trade_manager = TradeManager(
        exchange_client=exchange_client,
        enhanced_executor=enhanced_executor,
        config=config['trading']['management']
    )
    
    # Start the trade manager
    await trade_manager.start()
    
    return {
        "exchange_client": exchange_client,
        "market_data_provider": market_data_provider,
        "signal_validator": signal_validator,
        "enhanced_executor": enhanced_executor,
        "trade_manager": trade_manager
    }

async def get_market_data(market_data_provider, config):
    """Fetch market data for multiple timeframes"""
    market_data = {}
    symbols = config['market_data']['symbols']
    timeframes = config['market_data']['timeframes']
    
    for timeframe in timeframes:
        market_data[timeframe] = {}
        for symbol in symbols:
            try:
                data = await market_data_provider.fetch_historical_data(symbol, timeframe)
                market_data[timeframe][symbol] = data
            except Exception as e:
                logger.error(f"Error fetching market data for {symbol} on {timeframe}: {str(e)}")
    
    return market_data

async def check_signals(components, config):
    """Check for trading signals and execute trades"""
    global last_signals
    
    try:
        logger.info("Checking for trading signals...")
        
        # Get market data for multiple timeframes
        market_data = await get_market_data(components["market_data_provider"], config)
        
        # Read raw signals from latest_signals.json
        try:
            with open('latest_signals.json', 'r') as file:
                raw_signals = json.load(file)
        except (FileNotFoundError, json.JSONDecodeError):
            logger.warning("No valid signals file found, using empty list")
            raw_signals = []
        
        # Validate and score signals
        validated_signals = await components["signal_validator"].validate_signals(raw_signals, market_data)
        
        # Sort signals by confidence score (highest first)
        validated_signals = sorted(validated_signals, key=lambda x: x.get('confidence_score', 0), reverse=True)
        
        # Save validated signals for API endpoint
        last_signals = validated_signals
        
        # Save validated signals to file
        with open('validated_signals.json', 'w') as file:
            json.dump(validated_signals, file, indent=2)
        
        # Execute trades for high-confidence signals
        max_trades = config['trading']['management'].get('max_active_trades', 3)
        min_confidence = config['trading']['signal_validation'].get('min_confidence_score', 80)
        
        for signal in validated_signals[:max_trades]:  # Take top N signals based on config
            if signal.get('confidence_score', 0) >= min_confidence:  # Minimum confidence threshold
                symbol = signal.get('symbol')
                direction = signal.get('direction')
                score = signal.get('confidence_score', 0)
                
                logger.info(f"Executing trade for signal: {symbol} ({direction}) with confidence {score}")
                trade_result = await components["trade_manager"].execute_trade(signal, market_data)
                logger.info(f"Trade execution result: {trade_result.get('status')}")
            
        logger.info(f"Signal check complete. Found {len(validated_signals)} valid signals.")
        
        return validated_signals
        
    except Exception as e:
        logger.error(f"Error checking signals: {str(e)}", exc_info=True)
        return []

async def get_monitoring_data(components):
    """Get monitoring data for the dashboard"""
    global monitoring_data
    
    try:
        # Get account balance
        balance = await components["exchange_client"].get_account_balance()
        
        # Get active trades
        active_trades = await components["trade_manager"].get_active_trades()
        
        # Get performance metrics
        performance = await components["trade_manager"].get_performance_metrics()
        
        # Get last 20 completed trades
        completed_trades = await components["trade_manager"].get_completed_trades()
        recent_completed = completed_trades[-20:] if len(completed_trades) > 20 else completed_trades
        
        # Calculate daily PnL
        today = datetime.now().date()
        today_trades = [
            t for t in completed_trades 
            if datetime.fromisoformat(t.get('close_time', '')).date() == today
        ]
        
        daily_pnl = sum(t.get('pnl', 0) for t in today_trades)
        daily_win_rate = 0
        if today_trades:
            win_count = sum(1 for t in today_trades if t.get('pnl', 0) > 0)
            daily_win_rate = win_count / len(today_trades) * 100
        
        # Calculate win streaks
        current_streak = 0
        max_streak = 0
        for trade in reversed(completed_trades):
            if trade.get('pnl', 0) > 0:
                current_streak += 1
                max_streak = max(max_streak, current_streak)
            else:
                current_streak = 0
        
        monitoring_data = {
            "timestamp": datetime.now().isoformat(),
            "account_balance": balance,
            "active_trades": active_trades,
            "performance": performance,
            "recent_completed_trades": recent_completed,
            "daily_stats": {
                "pnl": daily_pnl,
                "trade_count": len(today_trades),
                "win_rate": daily_win_rate
            },
            "current_win_streak": current_streak,
            "max_win_streak": max_streak
        }
        
        # Save monitoring data to file
        with open('latest_monitoring_data.json', 'w') as file:
            json.dump(monitoring_data, file, indent=2)
        
        return monitoring_data
        
    except Exception as e:
        logger.error(f"Error getting monitoring data: {str(e)}", exc_info=True)
        return {
            "timestamp": datetime.now().isoformat(),
            "error": str(e)
        }

# API routes
@app.route('/api/signals', methods=['GET'])
def get_signals():
    global last_signals
    return jsonify(last_signals)

@app.route('/api/monitoring', methods=['GET'])
def get_monitoring():
    global monitoring_data
    return jsonify(monitoring_data)

@app.route('/api/balance', methods=['GET'])
async def get_balance():
    try:
        balance = await components["exchange_client"].get_account_balance()
        return jsonify(balance)
    except Exception as e:
        logger.error(f"Error getting balance: {str(e)}")
        return jsonify({"error": str(e)}), 500

@app.route('/api/close_trade', methods=['POST'])
async def close_trade():
    data = request.json
    symbol = data.get('symbol')
    
    if not symbol:
        return jsonify({"status": "error", "message": "Symbol is required"}), 400
    
    try:
        result = await components["trade_manager"].close_trade(symbol, "manual_close")
        return jsonify(result)
    except Exception as e:
        logger.error(f"Error closing trade: {str(e)}")
        return jsonify({"status": "error", "message": str(e)}), 500

# Socket.IO events
@socketio.on('connect')
def socket_connect():
    logger.info('Client connected to Socket.IO')

@socketio.on('disconnect')
def socket_disconnect():
    logger.info('Client disconnected from Socket.IO')

# Main signal checking loop
async def main_loop(components, config):
    while True:
        try:
            # Check for signals
            await check_signals(components, config)
            
            # Get and emit monitoring data
            monitoring_data = await get_monitoring_data(components)
            socketio.emit('monitoring_update', monitoring_data)
            
        except Exception as e:
            logger.error(f"Error in main loop: {str(e)}", exc_info=True)
        
        # Wait for next check
        await asyncio.sleep(config['general'].get('check_interval_seconds', 60))

# Create an asyncio-compatible wrapper for socketio.run
def run_socketio_server(app, config):
    host = config['api'].get('host', '0.0.0.0')
    port = config['api'].get('port', 5000)
    logger.info(f"Starting API server on {host}:{port}")
    socketio.run(app, host=host, port=port, debug=False, use_reloader=False)

# Main function
async def main():
    logger.info("Starting enhanced trading bot...")
    
    # Load configuration
    config = load_config()
    
    # Initialize components
    global components
    components = await initialize_components(config)
    
    # Start the API server in a separate thread
    api_thread = threading.Thread(
        target=run_socketio_server,
        args=(app, config),
        daemon=True
    )
    api_thread.start()
    
    # Start the main loop
    await main_loop(components, config)

# Entry point
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Crypto Futures Trading Bot')
    parser.add_argument('--test', action='store_true', help='Run in test mode')
    args = parser.parse_args()
    
    # Set up asyncio event loop
    loop = asyncio.get_event_loop()
    
    try:
        loop.run_until_complete(main())
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    finally:
        loop.close()

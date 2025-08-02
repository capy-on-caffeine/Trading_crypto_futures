import asyncio
import logging
from datetime import datetime, timedelta
import json
from typing import Dict, List, Optional, Any
import os

class TradeManager:
    """
    Manages and monitors active trades, handling profit optimization and risk management.
    """
    
    def __init__(self, exchange_client, enhanced_executor, config: Dict = None):
        """
        Initialize trade manager with exchange client and configuration.
        
        Args:
            exchange_client: Client for interacting with the exchange API
            enhanced_executor: Instance of EnhancedExecutor
            config: Dictionary containing configuration parameters
        """
        self.exchange = exchange_client
        self.executor = enhanced_executor
        self.config = config if config else {}
        self.logger = logging.getLogger("TradeManager")
        
        self.active_trades = {}
        self.completed_trades = []
        
        # Performance metrics
        self.performance = {
            "win_count": 0,
            "loss_count": 0,
            "profit_sum": 0,
            "loss_sum": 0,
            "largest_win": 0,
            "largest_loss": 0,
            "avg_win": 0,
            "avg_loss": 0,
            "win_rate": 0,
            "profit_factor": 0,
            "total_trades": 0
        }
        
        # Configuration parameters
        self.check_interval = self.config.get("trade_check_interval", 5)  # seconds
        self.max_active_trades = self.config.get("max_active_trades", 5)
        self.min_profit_to_close = self.config.get("min_profit_to_close", 5.0)  # 5% profit
        self.max_trade_duration = self.config.get("max_trade_duration", 24 * 60 * 60)  # 24 hours in seconds
        self.state_file = self.config.get("state_file", "trade_manager_state.json")
        
    async def start(self):
        """Start the trade manager monitoring loop."""
        self.logger.info("Starting trade manager monitoring loop")
        try:
            await self._load_state()
            asyncio.create_task(self._monitor_loop())
            self.logger.info(f"Trade manager started with {len(self.active_trades)} active trades")
        except Exception as e:
            self.logger.error(f"Error starting trade manager: {str(e)}")
    
    async def stop(self):
        """Stop the trade manager and save state."""
        self.logger.info("Stopping trade manager")
        await self._save_state()
    
    async def execute_trade(self, signal: Dict, market_data: Dict) -> Dict:
        """
        Execute a trade based on the validated signal.
        
        Args:
            signal: Validated trading signal
            market_data: Dict containing market data
            
        Returns:
            Trade execution result
        """
        # Check if we can take on more trades
        if len(self.active_trades) >= self.max_active_trades:
            self.logger.info(f"Maximum active trades ({self.max_active_trades}) reached, skipping signal")
            return {"status": "skipped", "reason": "max_trades_reached"}
        
        # Check if we already have an active trade for this symbol
        symbol = signal.get("symbol")
        if symbol in self.active_trades:
            self.logger.info(f"Already have an active trade for {symbol}, skipping signal")
            return {"status": "skipped", "reason": "symbol_already_traded"}
        
        # Execute the trade
        trade_result = await self.executor.execute_trade(signal, market_data)
        
        # If trade was successful, add it to active trades
        if trade_result["status"] == "active":
            trade_result["start_time"] = datetime.now().isoformat()
            trade_result["last_checked"] = datetime.now().isoformat()
            self.active_trades[symbol] = trade_result
            
            # Save state after adding a trade
            await self._save_state()
            
        return trade_result
    
    async def get_active_trades(self) -> Dict:
        """Get all active trades."""
        return self.active_trades
    
    async def get_completed_trades(self) -> List:
        """Get all completed trades."""
        return self.completed_trades
    
    async def get_performance_metrics(self) -> Dict:
        """Get performance metrics."""
        return self.performance
    
    async def close_trade(self, symbol: str, reason: str = "manual_close") -> Dict:
        """
        Close a trade manually.
        
        Args:
            symbol: Symbol of the trade to close
            reason: Reason for closing the trade
            
        Returns:
            Result of closing the trade
        """
        if symbol not in self.active_trades:
            return {"status": "error", "message": f"No active trade found for {symbol}"}
        
        trade = self.active_trades[symbol]
        
        try:
            # Cancel any existing orders
            for order_id in [trade.get("stop_loss_order_id"), trade.get("take_profit_order_id")]:
                if order_id:
                    try:
                        await self.exchange.cancel_order(order_id, symbol)
                    except Exception as e:
                        self.logger.warning(f"Error canceling order {order_id} for {symbol}: {str(e)}")
            
            # Close the position
            close_result = await self.exchange.close_position(symbol)
            
            # Process the closed trade
            await self._process_closed_trade(symbol, close_result, reason)
            
            return {"status": "success", "message": f"Trade for {symbol} closed successfully", "details": close_result}
            
        except Exception as e:
            self.logger.error(f"Error closing trade for {symbol}: {str(e)}")
            return {"status": "error", "message": f"Failed to close trade: {str(e)}"}
    
    async def _monitor_loop(self):
        """Monitor active trades and update status."""
        while True:
            try:
                symbols_to_remove = []
                
                for symbol, trade in self.active_trades.items():
                    try:
                        # Update the trade status
                        updated_trade = await self._update_trade_status(symbol, trade)
                        
                        # Check if the trade has been closed
                        if updated_trade["status"] != "active":
                            symbols_to_remove.append(symbol)
                            
                        # Update trailing stop if applicable
                        if updated_trade["status"] == "active" and updated_trade.get("trailing_stop", False):
                            updated_trade = await self.executor.monitor_trade(updated_trade)
                            
                        # Check for time-based exit
                        if updated_trade["status"] == "active":
                            start_time = datetime.fromisoformat(updated_trade["start_time"])
                            elapsed_time = (datetime.now() - start_time).total_seconds()
                            
                            if elapsed_time > self.max_trade_duration:
                                self.logger.info(f"Trade for {symbol} reached maximum duration, closing")
                                await self.close_trade(symbol, "max_duration_reached")
                                symbols_to_remove.append(symbol)
                            
                        # Update the trade in active_trades
                        self.active_trades[symbol] = updated_trade
                        
                    except Exception as e:
                        self.logger.error(f"Error monitoring trade for {symbol}: {str(e)}")
                
                # Remove closed trades from active trades
                for symbol in symbols_to_remove:
                    if symbol in self.active_trades:
                        del self.active_trades[symbol]
                
                # Save state after updates
                await self._save_state()
                
            except Exception as e:
                self.logger.error(f"Error in trade monitor loop: {str(e)}")
            
            # Sleep before next check
            await asyncio.sleep(self.check_interval)
    
    async def _update_trade_status(self, symbol: str, trade: Dict) -> Dict:
        """
        Update the status of a trade.
        
        Args:
            symbol: Symbol of the trade
            trade: Trade details
            
        Returns:
            Updated trade details
        """
        try:
            # Get current position
            position = await self.exchange.get_position(symbol)
            
            # Check if position is closed
            if not position or position.get("size", 0) == 0:
                # Position is closed, get the PnL
                if position and "realizedPnl" in position:
                    pnl = position["realizedPnl"]
                    pnl_percent = position.get("realizedPnlPercent", 0)
                else:
                    # If we can't get PnL from position, calculate it
                    pnl = None
                    pnl_percent = None
                
                # Check if this was a stop-loss, take-profit, or manual close
                close_reason = "unknown"
                if "lastPrice" in position:
                    last_price = position["lastPrice"]
                    
                    if trade["direction"] == "long":
                        if last_price <= trade.get("stop_loss", 0):
                            close_reason = "stop_loss_triggered"
                        elif last_price >= trade.get("take_profit", float('inf')):
                            close_reason = "take_profit_triggered"
                    else:
                        if last_price >= trade.get("stop_loss", float('inf')):
                            close_reason = "stop_loss_triggered"
                        elif last_price <= trade.get("take_profit", 0):
                            close_reason = "take_profit_triggered"
                
                # Process the closed trade
                await self._process_closed_trade(symbol, {
                    "pnl": pnl,
                    "pnl_percent": pnl_percent,
                    "close_price": position.get("lastPrice"),
                    "close_time": datetime.now().isoformat()
                }, close_reason)
                
                # Mark trade as closed
                trade["status"] = "closed"
                trade["close_reason"] = close_reason
                trade["pnl"] = pnl
                trade["pnl_percent"] = pnl_percent
            else:
                # Update trade with current information
                trade["current_price"] = position.get("lastPrice")
                trade["unrealized_pnl"] = position.get("unrealizedPnl")
                trade["unrealized_pnl_percent"] = position.get("unrealizedPnlPercent")
                trade["last_checked"] = datetime.now().isoformat()
                
                # Check for profit-taking opportunity
                if position.get("unrealizedPnlPercent", 0) >= self.min_profit_to_close:
                    trade["high_profit_opportunity"] = True
            
            return trade
            
        except Exception as e:
            self.logger.error(f"Error updating trade status for {symbol}: {str(e)}")
            trade["last_checked"] = datetime.now().isoformat()
            trade["status_check_error"] = str(e)
            return trade
    
    async def _process_closed_trade(self, symbol: str, close_result: Dict, reason: str):
        """
        Process a closed trade and update performance metrics.
        
        Args:
            symbol: Symbol of the closed trade
            close_result: Result of closing the trade
            reason: Reason for closing the trade
        """
        if symbol not in self.active_trades:
            return
        
        trade = self.active_trades[symbol]
        
        # Update trade with close information
        trade["status"] = "closed"
        trade["close_reason"] = reason
        trade["close_time"] = close_result.get("close_time", datetime.now().isoformat())
        trade["close_price"] = close_result.get("close_price")
        trade["pnl"] = close_result.get("pnl")
        trade["pnl_percent"] = close_result.get("pnl_percent")
        
        # Calculate trade duration
        start_time = datetime.fromisoformat(trade["start_time"])
        close_time = datetime.fromisoformat(trade["close_time"])
        trade["duration_seconds"] = (close_time - start_time).total_seconds()
        trade["duration_str"] = str(timedelta(seconds=trade["duration_seconds"]))
        
        # Add to completed trades
        self.completed_trades.append(trade)
        
        # Update performance metrics
        self._update_performance_metrics(trade)
        
        # Log the trade
        self._log_trade_summary(trade)
    
    def _update_performance_metrics(self, trade: Dict):
        """
        Update performance metrics with a completed trade.
        
        Args:
            trade: Completed trade details
        """
        pnl = trade.get("pnl", 0)
        pnl_percent = trade.get("pnl_percent", 0)
        
        self.performance["total_trades"] += 1
        
        if pnl > 0:
            self.performance["win_count"] += 1
            self.performance["profit_sum"] += pnl
            self.performance["largest_win"] = max(self.performance["largest_win"], pnl)
        else:
            self.performance["loss_count"] += 1
            self.performance["loss_sum"] += abs(pnl)
            self.performance["largest_loss"] = max(self.performance["largest_loss"], abs(pnl))
        
        # Recalculate averages
        if self.performance["win_count"] > 0:
            self.performance["avg_win"] = self.performance["profit_sum"] / self.performance["win_count"]
        
        if self.performance["loss_count"] > 0:
            self.performance["avg_loss"] = self.performance["loss_sum"] / self.performance["loss_count"]
        
        # Recalculate win rate
        if self.performance["total_trades"] > 0:
            self.performance["win_rate"] = self.performance["win_count"] / self.performance["total_trades"]
        
        # Recalculate profit factor
        if self.performance["loss_sum"] > 0:
            self.performance["profit_factor"] = self.performance["profit_sum"] / self.performance["loss_sum"]
    
    def _log_trade_summary(self, trade: Dict):
        """
        Log a summary of a completed trade.
        
        Args:
            trade: Completed trade details
        """
        symbol = trade["symbol"]
        direction = trade["direction"]
        entry_price = trade["entry_price"]
        close_price = trade["close_price"]
        pnl = trade.get("pnl", 0)
        pnl_percent = trade.get("pnl_percent", 0)
        close_reason = trade["close_reason"]
        duration = trade["duration_str"]
        
        message = (
            f"Trade Completed: {symbol} {direction.upper()} | "
            f"Result: {'PROFIT' if pnl > 0 else 'LOSS'} | "
            f"PnL: {pnl:.2f} ({pnl_percent:.2f}%) | "
            f"Entry: {entry_price:.4f} | Close: {close_price:.4f} | "
            f"Reason: {close_reason} | Duration: {duration}"
        )
        
        if pnl > 0:
            self.logger.info(message)
        else:
            self.logger.warning(message)
    
    async def _save_state(self):
        """Save the current state of the trade manager."""
        try:
            state = {
                "active_trades": self.active_trades,
                "completed_trades": self.completed_trades[-100:] if len(self.completed_trades) > 100 else self.completed_trades,
                "performance": self.performance,
                "last_updated": datetime.now().isoformat()
            }
            
            with open(self.state_file, "w") as f:
                json.dump(state, f, indent=2)
                
        except Exception as e:
            self.logger.error(f"Error saving trade manager state: {str(e)}")
    
    async def _load_state(self):
        """Load the previous state of the trade manager if available."""
        try:
            if os.path.exists(self.state_file):
                with open(self.state_file, "r") as f:
                    state = json.load(f)
                    
                self.active_trades = state.get("active_trades", {})
                self.completed_trades = state.get("completed_trades", [])
                self.performance = state.get("performance", self.performance)
                
                self.logger.info(f"Loaded trade manager state with {len(self.active_trades)} active trades and {len(self.completed_trades)} completed trades")
            else:
                self.logger.info("No previous trade manager state found, starting fresh")
            
        except Exception as e:
            self.logger.error(f"Error loading trade manager state: {str(e)}")

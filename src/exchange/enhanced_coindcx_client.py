import requests
import yaml
import time
import json
import hmac
import hashlib
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime, timezone, timedelta
import pandas as pd
import numpy as np

class CoinDCXClient:
    """
    Enhanced CoinDCX API Client with additional methods for trading futures.
    """
    
    def __init__(self, api_key: str = None, api_secret: str = None, testnet: bool = True):
        """
        Initialize the CoinDCX API client.
        
        Args:
            api_key: API key for authentication
            api_secret: API secret for authentication
            testnet: Whether to use testnet (default: True)
        """
        # Load config if API key not provided
        if api_key is None or api_secret is None:
            with open("config/config.yaml", "r") as file:
                config = yaml.safe_load(file)
                api_key = config.get("exchange", {}).get("api_key")
                api_secret = config.get("exchange", {}).get("api_secret")
        
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        
        # Set API URLs
        self.public_base_url = "https://public.coindcx.com"  # Public endpoints
        self.api_base_url = "https://api.coindcx.com"       # Authenticated endpoints
        
        # Use testnet URL if in test mode
        if self.testnet:
            self.logger = logging.getLogger("CoinDCXClient-Testnet")
            self.logger.info("Using CoinDCX testnet")
            # Note: Actual testnet URLs would be different, this is a placeholder
        else:
            self.logger = logging.getLogger("CoinDCXClient")
        
    def _generate_signature(self, data: Dict) -> str:
        """
        Generate HMAC SHA256 signature for API request.
        
        Args:
            data: Request parameters
            
        Returns:
            HMAC SHA256 signature
        """
        json_body = json.dumps(data)
        signature = hmac.new(
            self.api_secret.encode('utf-8'),
            json_body.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
        
        return signature
    
    async def _make_authenticated_request(self, endpoint: str, method: str = "POST", data: Dict = None) -> Dict:
        """
        Make authenticated request to CoinDCX API.
        
        Args:
            endpoint: API endpoint
            method: HTTP method (GET, POST)
            data: Request data
            
        Returns:
            API response
        """
        if data is None:
            data = {}
        
        # Add timestamp to data
        data["timestamp"] = int(time.time() * 1000)
        
        # Generate signature
        signature = self._generate_signature(data)
        
        headers = {
            "Content-Type": "application/json",
            "X-AUTH-APIKEY": self.api_key,
            "X-AUTH-SIGNATURE": signature
        }
        
        url = f"{self.api_base_url}/{endpoint}"
        
        try:
            if self.testnet:
                # In testnet mode, simulate API responses
                return await self._simulate_api_response(endpoint, data)
            
            # Make actual API request
            if method == "POST":
                response = requests.post(url, headers=headers, json=data, timeout=10)
            elif method == "GET":
                response = requests.get(url, headers=headers, json=data, timeout=10)
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")
            
            response.raise_for_status()
            return response.json()
        except requests.exceptions.RequestException as e:
            self.logger.error(f"API request failed: {str(e)}")
            return {"error": str(e)}
    
    async def _simulate_api_response(self, endpoint: str, data: Dict) -> Dict:
        """
        Simulate API responses in testnet mode.
        
        Args:
            endpoint: API endpoint
            data: Request data
            
        Returns:
            Simulated API response
        """
        # Simulate different API responses based on endpoint
        if endpoint == "v1/exchange/ticker":
            # Simulate ticker response
            symbol = data.get("pair", "BTCUSDT")
            price = 50000 + (hash(str(time.time())) % 1000)  # Random price
            return {"price": price, "volume": 100.0, "symbol": symbol}
        
        elif "place_order" in endpoint:
            # Simulate order placement
            order_id = f"test-{int(time.time())}"
            return {
                "order_id": order_id,
                "status": "filled",
                "average_price": 50000.0,
                "executed_qty": data.get("quantity", 0.0),
                "side": data.get("side", "buy")
            }
        
        elif "order_status" in endpoint:
            # Simulate order status
            return {
                "order_id": data.get("order_id", ""),
                "status": "filled",
                "average_price": 50000.0,
                "executed_qty": 1.0
            }
        
        elif "cancel_order" in endpoint:
            # Simulate order cancellation
            return {"order_id": data.get("order_id", ""), "status": "cancelled"}
        
        elif "account" in endpoint:
            # Simulate account information
            return {
                "asset": "USDT",
                "balance": 10000.0,
                "available_balance": 9000.0,
                "unrealized_profit": 500.0
            }
        
        elif "position" in endpoint:
            # Simulate position information
            return {
                "symbol": data.get("symbol", "BTCUSDT"),
                "size": 1.0,
                "entry_price": 50000.0,
                "unrealized_pnl": 100.0,
                "unrealized_pnl_percent": 2.0,
                "leverage": 5,
                "last_price": 51000.0
            }
        
        elif "leverage" in endpoint:
            # Simulate leverage setting
            return {"symbol": data.get("symbol"), "leverage": data.get("leverage", 1)}
        
        elif "stop_loss" in endpoint:
            # Simulate stop-loss placement
            return {"order_id": f"sl-{int(time.time())}", "status": "new"}
        
        elif "take_profit" in endpoint:
            # Simulate take-profit placement
            return {"order_id": f"tp-{int(time.time())}", "status": "new"}
        
        # Default response
        return {"status": "success", "message": "Simulated response"}
    
    def get_ticker(self, symbol: str, retries: int = 3) -> Optional[float]:
        """
        Get current market price for a futures symbol with retries.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            retries: Number of retry attempts
            
        Returns:
            Current price or None if failed
        """
        for attempt in range(retries):
            try:
                response = requests.get(f"{self.public_base_url}/market_data/v3/current_prices/futures/rt", timeout=5)
                response.raise_for_status()
                data = response.json()
                if symbol in data.get("prices", {}):
                    price_data = data["prices"][symbol]
                    return float(price_data.get("ls", 0))
                self.logger.error(f"Symbol {symbol} not found in market data")
                return None
            except Exception as e:
                self.logger.error(f"Attempt {attempt + 1}/{retries} - Error fetching ticker for {symbol}: {e}")
                if attempt < retries - 1:
                    time.sleep(1)
                continue
        self.logger.error(f"Failed to fetch ticker for {symbol} after {retries} attempts")
        return None
    
    def get_candles(self, symbol: str, timeframe: str, limit: int = 100, retries: int = 3) -> List[Dict]:
        """
        Get historical candlestick data with retries.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            timeframe: Candle interval (e.g., 5m, 15m, 1h, 1D)
            limit: Number of candles to fetch
            retries: Number of retry attempts
            
        Returns:
            List of candlestick data
        """
        for attempt in range(retries):
            try:
                # Map timeframe to resolution (e.g., '5m' to '5', '1h' to '60', '1D' to '1D')
                time_map = {"5m": "5", "15m": "15", "1h": "60", "1D": "1D", "1m": "1", "4h": "240"}
                resolution = time_map.get(timeframe, timeframe)
                
                if resolution not in ["1", "5", "15", "60", "240", "1D"]:
                    raise ValueError(f"Invalid resolution: {resolution} for {symbol}")
                
                # Calculate from and to timestamps in seconds (EPOCH)
                to_time = int(time.time())
                from_time = to_time - (limit * int(resolution if resolution.isdigit() else 1440))  # 1440 min = 1 day for '1D'
                
                response = requests.get(
                    f"{self.public_base_url}/market_data/candlesticks",
                    params={
                        "pair": symbol,
                        "interval": resolution,
                        "startTime": from_time,
                        "endTime": to_time,
                        "limit": limit
                    },
                    timeout=10
                )
                response.raise_for_status()
                data = response.json()
                
                # Format the response
                candles = []
                for candle in data:
                    candles.append({
                        "timestamp": candle[0],
                        "open": float(candle[1]),
                        "high": float(candle[2]),
                        "low": float(candle[3]),
                        "close": float(candle[4]),
                        "volume": float(candle[5])
                    })
                
                return candles
                
            except Exception as e:
                self.logger.error(f"Attempt {attempt + 1}/{retries} - Error fetching candles for {symbol}: {e}")
                if attempt < retries - 1:
                    time.sleep(1)
                continue
                
        self.logger.error(f"Failed to fetch candles for {symbol} after {retries} attempts")
        return []
    
    async def get_current_price(self, symbol: str) -> float:
        """
        Get current price for a symbol.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            
        Returns:
            Current price
        """
        price = self.get_ticker(symbol)
        if price is None:
            self.logger.warning(f"Could not get price for {symbol}, using simulated price")
            # Return a simulated price in case of failure
            price = 50000.0 if "BTC" in symbol else (2000.0 if "ETH" in symbol else 1.0)
            
        return price
    
    async def get_account_balance(self) -> Dict:
        """
        Get account balance.
        
        Returns:
            Account balance information
        """
        response = await self._make_authenticated_request("v1/futures/account/balance")
        
        if self.testnet:
            # Return simulated balance in testnet mode
            return response
        
        # Process and return the actual balance
        return {
            "asset": "USDT",
            "balance": float(response.get("balance", 0)),
            "available_balance": float(response.get("availableBalance", 0)),
            "unrealized_profit": float(response.get("unrealizedProfit", 0))
        }
    
    async def set_leverage(self, symbol: str, leverage: int) -> Dict:
        """
        Set leverage for a symbol.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            leverage: Leverage value (1-125)
            
        Returns:
            Response from the API
        """
        data = {
            "symbol": symbol,
            "leverage": leverage
        }
        
        response = await self._make_authenticated_request("v1/futures/leverage", data=data)
        return response
    
    async def place_market_order(self, symbol: str, side: str, quantity: float) -> Dict:
        """
        Place a market order.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            side: Order side (buy or sell)
            quantity: Order quantity
            
        Returns:
            Order details
        """
        data = {
            "symbol": symbol,
            "side": side.upper(),
            "type": "MARKET",
            "quantity": quantity
        }
        
        response = await self._make_authenticated_request("v1/futures/order", data=data)
        
        return {
            "order_id": response.get("orderId", response.get("order_id", "")),
            "status": response.get("status", ""),
            "executed_qty": float(response.get("executedQty", response.get("executed_qty", 0))),
            "average_price": float(response.get("avgPrice", response.get("average_price", 0))),
            "side": response.get("side", side),
            "type": response.get("type", "MARKET")
        }
    
    async def place_limit_order(self, symbol: str, side: str, quantity: float, price: float) -> Dict:
        """
        Place a limit order.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            side: Order side (buy or sell)
            quantity: Order quantity
            price: Limit price
            
        Returns:
            Order details
        """
        data = {
            "symbol": symbol,
            "side": side.upper(),
            "type": "LIMIT",
            "quantity": quantity,
            "price": price,
            "timeInForce": "GTC"  # Good Till Cancel
        }
        
        response = await self._make_authenticated_request("v1/futures/order", data=data)
        
        return {
            "order_id": response.get("orderId", response.get("order_id", "")),
            "status": response.get("status", ""),
            "price": float(response.get("price", price)),
            "quantity": float(response.get("quantity", quantity)),
            "side": response.get("side", side),
            "type": response.get("type", "LIMIT")
        }
    
    async def get_order(self, order_id: str, symbol: str) -> Dict:
        """
        Get order details.
        
        Args:
            order_id: Order ID
            symbol: Trading pair (e.g., BTCUSDT)
            
        Returns:
            Order details
        """
        data = {
            "orderId": order_id,
            "symbol": symbol
        }
        
        response = await self._make_authenticated_request("v1/futures/order/status", data=data)
        
        return {
            "order_id": response.get("orderId", response.get("order_id", order_id)),
            "status": response.get("status", ""),
            "executed_qty": float(response.get("executedQty", response.get("executed_qty", 0))),
            "average_price": float(response.get("avgPrice", response.get("average_price", 0)))
        }
    
    async def cancel_order(self, order_id: str, symbol: str) -> Dict:
        """
        Cancel an order.
        
        Args:
            order_id: Order ID
            symbol: Trading pair (e.g., BTCUSDT)
            
        Returns:
            Cancellation result
        """
        data = {
            "orderId": order_id,
            "symbol": symbol
        }
        
        response = await self._make_authenticated_request("v1/futures/order/cancel", data=data)
        
        return {
            "order_id": response.get("orderId", response.get("order_id", order_id)),
            "status": response.get("status", "")
        }
    
    async def place_stop_loss(self, symbol: str, side: str, quantity: float, stop_price: float) -> Dict:
        """
        Place a stop-loss order.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            side: Order side (buy or sell)
            quantity: Order quantity
            stop_price: Stop price
            
        Returns:
            Order details
        """
        data = {
            "symbol": symbol,
            "side": side.upper(),
            "type": "STOP_MARKET",
            "quantity": quantity,
            "stopPrice": stop_price
        }
        
        response = await self._make_authenticated_request("v1/futures/order", data=data)
        
        return {
            "order_id": response.get("orderId", response.get("order_id", "")),
            "status": response.get("status", ""),
            "stop_price": float(response.get("stopPrice", response.get("stop_price", stop_price))),
            "quantity": float(response.get("quantity", quantity)),
            "side": response.get("side", side),
            "type": response.get("type", "STOP_MARKET")
        }
    
    async def place_take_profit(self, symbol: str, side: str, quantity: float, price: float) -> Dict:
        """
        Place a take-profit order.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            side: Order side (buy or sell)
            quantity: Order quantity
            price: Take-profit price
            
        Returns:
            Order details
        """
        data = {
            "symbol": symbol,
            "side": side.upper(),
            "type": "TAKE_PROFIT_MARKET",
            "quantity": quantity,
            "stopPrice": price
        }
        
        response = await self._make_authenticated_request("v1/futures/order", data=data)
        
        return {
            "order_id": response.get("orderId", response.get("order_id", "")),
            "status": response.get("status", ""),
            "stop_price": float(response.get("stopPrice", response.get("stop_price", price))),
            "quantity": float(response.get("quantity", quantity)),
            "side": response.get("side", side),
            "type": response.get("type", "TAKE_PROFIT_MARKET")
        }
    
    async def update_stop_loss(self, symbol: str, order_id: str, stop_price: float) -> Dict:
        """
        Update a stop-loss order.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            order_id: Order ID
            stop_price: New stop price
            
        Returns:
            Updated order details
        """
        # First cancel the existing order
        await self.cancel_order(order_id, symbol)
        
        # Get position to determine side and quantity
        position = await self.get_position(symbol)
        if not position:
            return {"status": "error", "message": "No position found"}
        
        # Determine the side (opposite of position)
        side = "sell" if position.get("side", "") == "buy" else "buy"
        
        # Place a new stop-loss order
        return await self.place_stop_loss(
            symbol=symbol,
            side=side,
            quantity=abs(float(position.get("size", 0))),
            stop_price=stop_price
        )
    
    async def get_position(self, symbol: str) -> Dict:
        """
        Get position details.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            
        Returns:
            Position details
        """
        data = {
            "symbol": symbol
        }
        
        response = await self._make_authenticated_request("v1/futures/position", data=data)
        
        # Check if position exists (size not zero)
        if float(response.get("size", 0)) == 0:
            return None
        
        return {
            "symbol": response.get("symbol", symbol),
            "size": float(response.get("size", 0)),
            "side": "buy" if float(response.get("size", 0)) > 0 else "sell",
            "entry_price": float(response.get("entryPrice", response.get("entry_price", 0))),
            "unrealizedPnl": float(response.get("unrealizedPnl", response.get("unrealized_pnl", 0))),
            "unrealizedPnlPercent": float(response.get("unrealizedPnlPercent", response.get("unrealized_pnl_percent", 0))),
            "leverage": int(response.get("leverage", 1)),
            "lastPrice": float(response.get("lastPrice", response.get("last_price", 0)))
        }
    
    async def close_position(self, symbol: str) -> Dict:
        """
        Close a position.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            
        Returns:
            Close position result
        """
        # Get current position
        position = await self.get_position(symbol)
        if not position:
            return {"status": "error", "message": "No position found"}
        
        # Determine closing side (opposite of position)
        side = "sell" if position.get("side", "") == "buy" else "buy"
        
        # Place market order to close position
        close_result = await self.place_market_order(
            symbol=symbol,
            side=side,
            quantity=abs(float(position.get("size", 0)))
        )
        
        # Add PnL information
        close_result["pnl"] = position.get("unrealizedPnl", 0)
        close_result["pnl_percent"] = position.get("unrealizedPnlPercent", 0)
        close_result["close_price"] = close_result.get("average_price", position.get("lastPrice", 0))
        close_result["close_time"] = datetime.now().isoformat()
        
        return close_result

import pandas as pd
import numpy as np
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Union
import asyncio

class EnhancedMarketDataProvider:
    """
    Enhanced market data provider with support for multi-timeframe analysis.
    """
    
    def __init__(self, exchange_client, config: Dict = None):
        """
        Initialize the market data provider.
        
        Args:
            exchange_client: Client for interacting with the exchange API
            config: Dictionary containing configuration parameters
        """
        self.exchange = exchange_client
        self.config = config if config else {}
        self.logger = logging.getLogger("EnhancedMarketDataProvider")
        
        # Cache settings
        self.use_cache = self.config.get("use_cache", True)
        self.cache_duration = self.config.get("cache_duration_seconds", 300)  # 5 minutes
        
        # Initialize cache
        self.data_cache = {}
        self.cache_timestamps = {}
    
    async def get_market_data(self) -> Dict:
        """
        Fetch market data for all symbols and timeframes defined in config.
        
        Returns:
            Dict containing market data for each timeframe and symbol
        """
        symbols = self.config.get("symbols", ["BTCUSDT"])
        timeframes = self.config.get("timeframes", ["1m", "15m", "1h"])
        max_candles = self.config.get("max_candles", 500)
        
        market_data = {}
        
        # Initialize structure
        for timeframe in timeframes:
            market_data[timeframe] = {}
        
        # Fetch data for each timeframe and symbol
        for timeframe in timeframes:
            for symbol in symbols:
                try:
                    # Check if we can use cached data
                    if (self.use_cache and 
                        timeframe in self.data_cache and 
                        symbol in self.data_cache[timeframe] and
                        (time.time() - self.cache_timestamps.get((timeframe, symbol), 0) < self.cache_duration)):
                        
                        market_data[timeframe][symbol] = self.data_cache[timeframe][symbol]
                        continue
                    
                    # Fetch data
                    df = await self.fetch_historical_data(symbol, timeframe, max_candles)
                    
                    if df is not None and not df.empty:
                        # Cache the data
                        if self.use_cache:
                            if timeframe not in self.data_cache:
                                self.data_cache[timeframe] = {}
                            self.data_cache[timeframe][symbol] = df
                            self.cache_timestamps[(timeframe, symbol)] = time.time()
                        
                        market_data[timeframe][symbol] = df
                    else:
                        self.logger.warning(f"Empty data for {symbol} on {timeframe}")
                except Exception as e:
                    self.logger.error(f"Error fetching data for {symbol} on {timeframe}: {str(e)}")
        
        return market_data
    
    async def fetch_historical_data(self, symbol: str, timeframe: str, limit: int = 500) -> Optional[pd.DataFrame]:
        """
        Fetch historical data for a symbol and timeframe.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            timeframe: Candle interval (e.g., 1m, 15m, 1h)
            limit: Number of candles to fetch
            
        Returns:
            DataFrame containing OHLCV data
        """
        try:
            candles = self.exchange.get_candles(symbol, timeframe, limit)
            
            if not candles:
                return None
            
            # Convert to DataFrame
            df = pd.DataFrame(candles)
            
            # Rename columns
            df.columns = ['timestamp', 'open', 'high', 'low', 'close', 'volume']
            
            # Convert timestamp to datetime
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            
            # Set timestamp as index
            df.set_index('timestamp', inplace=True)
            
            return df
        except Exception as e:
            self.logger.error(f"Error fetching historical data for {symbol} on {timeframe}: {str(e)}")
            return None
    
    async def get_latest_candle(self, symbol: str, timeframe: str) -> Optional[Dict]:
        """
        Get the latest candle for a symbol and timeframe.
        
        Args:
            symbol: Trading pair (e.g., BTCUSDT)
            timeframe: Candle interval (e.g., 1m, 15m, 1h)
            
        Returns:
            Dict containing latest candle data
        """
        try:
            candles = self.exchange.get_candles(symbol, timeframe, 1)
            
            if not candles:
                return None
            
            return candles[0]
        except Exception as e:
            self.logger.error(f"Error fetching latest candle for {symbol} on {timeframe}: {str(e)}")
            return None
    
    async def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate technical indicators on a DataFrame.
        
        Args:
            df: DataFrame containing OHLCV data
            
        Returns:
            DataFrame with additional indicator columns
        """
        try:
            # Make a copy to avoid modifying the original
            result = df.copy()
            
            # RSI
            result['rsi_14'] = self._calculate_rsi(result['close'], 14)
            
            # MACD
            macd_line, signal_line, histogram = self._calculate_macd(result['close'], 12, 26, 9)
            result['macd'] = macd_line
            result['macd_signal'] = signal_line
            result['macd_histogram'] = histogram
            
            # Bollinger Bands
            result['bb_upper'], result['bb_middle'], result['bb_lower'] = self._calculate_bollinger_bands(result['close'], 20, 2)
            
            # ATR
            result['atr_14'] = self._calculate_atr(result, 14)
            
            # Simple Moving Averages
            result['sma_20'] = result['close'].rolling(20).mean()
            result['sma_50'] = result['close'].rolling(50).mean()
            result['sma_200'] = result['close'].rolling(200).mean()
            
            return result
        except Exception as e:
            self.logger.error(f"Error calculating indicators: {str(e)}")
            return df
    
    def _calculate_rsi(self, series: pd.Series, period: int = 14) -> pd.Series:
        """
        Calculate Relative Strength Index.
        
        Args:
            series: Price series
            period: RSI period
            
        Returns:
            Series containing RSI values
        """
        delta = series.diff()
        gain = delta.where(delta > 0, 0)
        loss = -delta.where(delta < 0, 0)
        
        avg_gain = gain.rolling(period).mean()
        avg_loss = loss.rolling(period).mean()
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        
        return rsi
    
    def _calculate_macd(self, series: pd.Series, fast_period: int = 12, slow_period: int = 26, signal_period: int = 9) -> tuple:
        """
        Calculate MACD (Moving Average Convergence Divergence).
        
        Args:
            series: Price series
            fast_period: Fast period
            slow_period: Slow period
            signal_period: Signal period
            
        Returns:
            Tuple of (MACD line, Signal line, Histogram)
        """
        ema_fast = series.ewm(span=fast_period, adjust=False).mean()
        ema_slow = series.ewm(span=slow_period, adjust=False).mean()
        
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal_period, adjust=False).mean()
        histogram = macd_line - signal_line
        
        return macd_line, signal_line, histogram
    
    def _calculate_bollinger_bands(self, series: pd.Series, period: int = 20, std_dev: int = 2) -> tuple:
        """
        Calculate Bollinger Bands.
        
        Args:
            series: Price series
            period: Period for moving average
            std_dev: Number of standard deviations
            
        Returns:
            Tuple of (Upper band, Middle band, Lower band)
        """
        middle_band = series.rolling(period).mean()
        std = series.rolling(period).std()
        
        upper_band = middle_band + std_dev * std
        lower_band = middle_band - std_dev * std
        
        return upper_band, middle_band, lower_band
    
    def _calculate_atr(self, df: pd.DataFrame, period: int = 14) -> pd.Series:
        """
        Calculate Average True Range.
        
        Args:
            df: DataFrame containing OHLCV data
            period: ATR period
            
        Returns:
            Series containing ATR values
        """
        high = df['high']
        low = df['low']
        close = df['close'].shift(1)
        
        tr1 = high - low
        tr2 = (high - close).abs()
        tr3 = (low - close).abs()
        
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr = tr.rolling(period).mean()
        
        return atr

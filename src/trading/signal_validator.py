import pandas as pd
import numpy as np
import pandas_ta as ta
from typing import Dict, List, Tuple, Union
import logging

class SignalValidator:
    """
    Validates and scores trading signals using multiple indicators and timeframes.
    """
    
    def __init__(self, config: Dict = None):
        """
        Initialize signal validator with configuration parameters.
        
        Args:
            config: Dictionary containing configuration parameters
        """
        if config is None:
            config = {}
            
        self.logger = logging.getLogger("SignalValidator")
        self.min_confidence_score = config.get("min_confidence_score", 80)
        self.required_timeframes = config.get("validation_timeframes", ["1m", "15m", "1h"])
        self.rsi_thresholds = config.get("rsi_thresholds", {"oversold": 30, "overbought": 70})
        self.volume_factor = config.get("volume_factor", 1.5)
        
    def score_signal(self, signal: Dict, market_data: Dict) -> Dict:
        """
        Score a trading signal based on multiple indicators and timeframes.
        
        Args:
            signal: The original trading signal
            market_data: Dict containing market data for multiple timeframes
            
        Returns:
            Enhanced signal with confidence score and additional metrics
        """
        # Start with base score
        base_score = 50
        signal_points = 0
        max_points = 0
        
        # Extract signal direction (long or short)
        direction = signal.get("direction", "").lower()
        symbol = signal.get("symbol", "")
        
        if not direction or direction not in ["long", "short"]:
            signal["is_valid"] = False
            signal["confidence_score"] = 0
            return signal
            
        # Validate across multiple timeframes
        timeframe_scores = {}
        
        for timeframe in self.required_timeframes:
            if timeframe not in market_data or symbol not in market_data[timeframe]:
                continue
                
            df = market_data[timeframe][symbol]
            if df.empty:
                continue
                
            timeframe_score = 0
            max_timeframe_points = 0
            
            # 1. RSI validation
            try:
                rsi = ta.rsi(df['close'], length=14).iloc[-1]
                if direction == "long" and rsi <= self.rsi_thresholds["oversold"]:
                    timeframe_score += 20
                elif direction == "short" and rsi >= self.rsi_thresholds["overbought"]:
                    timeframe_score += 20
                max_timeframe_points += 20
            except Exception as e:
                self.logger.warning(f"Error calculating RSI for {symbol} on {timeframe}: {str(e)}")
            
            # 2. MACD validation
            try:
                macd = ta.macd(df['close'])
                macd_val = macd['MACD_12_26_9'].iloc[-1]
                macd_signal = macd['MACDs_12_26_9'].iloc[-1]
                macd_hist = macd['MACDh_12_26_9'].iloc[-1]
                
                if direction == "long" and macd_val > macd_signal and macd_hist > 0:
                    timeframe_score += 15
                elif direction == "short" and macd_val < macd_signal and macd_hist < 0:
                    timeframe_score += 15
                max_timeframe_points += 15
            except Exception as e:
                self.logger.warning(f"Error calculating MACD for {symbol} on {timeframe}: {str(e)}")
            
            # 3. Bollinger Bands validation
            try:
                bbands = ta.bbands(df['close'], length=20)
                lower_band = bbands['BBL_20_2.0'].iloc[-1]
                upper_band = bbands['BBU_20_2.0'].iloc[-1]
                
                if direction == "long" and df['close'].iloc[-1] <= lower_band * 1.01:
                    timeframe_score += 15
                elif direction == "short" and df['close'].iloc[-1] >= upper_band * 0.99:
                    timeframe_score += 15
                max_timeframe_points += 15
            except Exception as e:
                self.logger.warning(f"Error calculating Bollinger Bands for {symbol} on {timeframe}: {str(e)}")
            
            # 4. Volume validation
            try:
                avg_volume = df['volume'].rolling(10).mean().iloc[-1]
                if df['volume'].iloc[-1] >= avg_volume * self.volume_factor:
                    timeframe_score += 10
                max_timeframe_points += 10
            except Exception as e:
                self.logger.warning(f"Error calculating volume validation for {symbol} on {timeframe}: {str(e)}")
            
            # 5. Trend alignment with higher timeframe
            try:
                if timeframe != self.required_timeframes[-1]:  # Not the highest timeframe
                    next_tf_idx = self.required_timeframes.index(timeframe) + 1
                    if next_tf_idx < len(self.required_timeframes):
                        higher_tf = self.required_timeframes[next_tf_idx]
                        if higher_tf in market_data and symbol in market_data[higher_tf]:
                            higher_df = market_data[higher_tf][symbol]
                            if not higher_df.empty:
                                higher_sma = higher_df['close'].rolling(20).mean().iloc[-1]
                                
                                if direction == "long" and higher_df['close'].iloc[-1] > higher_sma:
                                    timeframe_score += 10
                                elif direction == "short" and higher_df['close'].iloc[-1] < higher_sma:
                                    timeframe_score += 10
                                max_timeframe_points += 10
            except Exception as e:
                self.logger.warning(f"Error calculating trend alignment for {symbol} on {timeframe}: {str(e)}")
            
            # Calculate normalized timeframe score (0-100)
            normalized_score = (timeframe_score / max_timeframe_points * 100) if max_timeframe_points > 0 else 0
            timeframe_scores[timeframe] = normalized_score
            
            # Weighted contribution to overall score (higher timeframes have more weight)
            timeframe_weight = (self.required_timeframes.index(timeframe) + 1) / sum(range(1, len(self.required_timeframes) + 1))
            signal_points += normalized_score * timeframe_weight
            max_points += 100 * timeframe_weight
        
        # Calculate final confidence score
        confidence_score = base_score + (signal_points / max_points * 50) if max_points > 0 else base_score
        
        # Update signal with confidence score and validation details
        signal["confidence_score"] = round(confidence_score, 2)
        signal["is_valid"] = confidence_score >= self.min_confidence_score
        signal["timeframe_scores"] = timeframe_scores
        
        # Add validation details where available
        validation_details = {}
        try:
            for tf in timeframe_scores.keys():
                if symbol in market_data.get(tf, {}) and not market_data[tf][symbol].empty:
                    df = market_data[tf][symbol]
                    validation_details[tf] = {
                        "rsi": ta.rsi(df['close'], length=14).iloc[-1],
                        "macd": {
                            "value": ta.macd(df['close'])['MACD_12_26_9'].iloc[-1],
                            "signal": ta.macd(df['close'])['MACDs_12_26_9'].iloc[-1],
                            "histogram": ta.macd(df['close'])['MACDh_12_26_9'].iloc[-1]
                        },
                        "bbands": {
                            "lower": ta.bbands(df['close'], length=20)['BBL_20_2.0'].iloc[-1],
                            "middle": ta.bbands(df['close'], length=20)['BBM_20_2.0'].iloc[-1],
                            "upper": ta.bbands(df['close'], length=20)['BBU_20_2.0'].iloc[-1]
                        },
                        "volume_increase": df['volume'].iloc[-1] / df['volume'].rolling(10).mean().iloc[-1]
                    }
        except Exception as e:
            self.logger.warning(f"Error adding validation details for {symbol}: {str(e)}")
            
        signal["validation_details"] = validation_details
        
        return signal
    
    def validate_signals(self, signals: List[Dict], market_data: Dict) -> List[Dict]:
        """
        Validate a list of trading signals.
        
        Args:
            signals: List of trading signals
            market_data: Dict containing market data for multiple timeframes
            
        Returns:
            List of validated and scored signals
        """
        validated_signals = []
        
        for signal in signals:
            try:
                validated_signal = self.score_signal(signal, market_data)
                if validated_signal.get("is_valid", False):
                    validated_signals.append(validated_signal)
            except Exception as e:
                self.logger.error(f"Error validating signal {signal.get('symbol')}: {str(e)}")
                
        # Sort signals by confidence score (descending)
        validated_signals = sorted(validated_signals, key=lambda x: x.get("confidence_score", 0), reverse=True)
        
        return validated_signals

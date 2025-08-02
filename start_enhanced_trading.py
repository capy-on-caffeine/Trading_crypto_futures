#!/usr/bin/env python3
"""
Start the enhanced trading bot with improved strategies
"""

import asyncio
import logging
import sys
import os
import argparse

# Add project root to path to ensure imports work
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("logs/enhanced_trading_bot.log"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("EnhancedTrading")

def main():
    """Main function to start the enhanced trading bot"""
    parser = argparse.ArgumentParser(description="Enhanced Crypto Futures Trading Bot")
    parser.add_argument("--config", default="config/enhanced_config.yaml", help="Path to configuration file")
    parser.add_argument("--test", action="store_true", help="Run in test mode")
    args = parser.parse_args()
    
    logger.info("Starting Enhanced Trading Bot")
    logger.info(f"Using configuration from {args.config}")
    
    if args.test:
        logger.info("Running in TEST mode - no real trades will be executed")
    
    # Import here to ensure logging is set up first
    from enhanced_main import main as enhanced_main
    
    # Run the enhanced main loop
    asyncio.run(enhanced_main())

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.error(f"Fatal error: {str(e)}", exc_info=True)
        sys.exit(1)

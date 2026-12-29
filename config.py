"""Change the saved token / owner id / API keys."""
import os
import bot

os.chdir(os.path.dirname(os.path.abspath(__file__)))
bot.setup(force=True)

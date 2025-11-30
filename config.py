import os
from dotenv import load_dotenv

load_dotenv()

# OpenAI API key for GPT-4o vision
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

# Alternative: Google Gemini API key
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")

# Model selection: "openai" or "gemini"
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "openai")

# OpenAI model name
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")

# Gemini model name
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")

# Enable OCR fallback
USE_OCR_FALLBACK = os.getenv("USE_OCR_FALLBACK", "true").lower() == "true"

# Debug mode
DEBUG = os.getenv("DEBUG", "false").lower() == "true"

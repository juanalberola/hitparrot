import sys

try:
    from hitparrot.ui import main
except ImportError as e:
    if "PySide6" not in str(e):
        raise
    sys.exit("Falta PySide6. Instálalo con:  python -m pip install -r requirements.txt")

if __name__ == "__main__":
    sys.exit(main())

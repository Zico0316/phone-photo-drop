"""Task Scheduler entry point: no console, logs kept beside the project."""
import os
import sys
from pathlib import Path

def main():
    project = Path(__file__).resolve().parent
    os.chdir(project)
    log = project / 'background.log'
    if log.exists() and log.stat().st_size > 1024 * 1024:
        log.replace(project / 'background.previous.log')
    with log.open('a', encoding='utf-8', buffering=1) as output:
        sys.stdout = output
        sys.stderr = output
        sys.argv = [str(project / 'app.py')]
        from app import main as receive
        receive()

if __name__ == '__main__':
    main()
